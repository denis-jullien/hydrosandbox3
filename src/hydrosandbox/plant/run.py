"""The run record of the plant and the loader of a run file (ROS node design 5.1 and 9).

A run is what the plant flies: the simulator (the craft with its sensor suite, the mesh and the
solve settings), the trim at the start, the sea at the start, the period of the controller, the
origin of the model of the controller and, for some crafts, a drive.

A run file is a Python file, in the style of a craft file, with a module-level name `run`: a
`Run`, or a function with no argument that gives one. `load_run(path)` runs the file and gives
that run. The code of the file is compiled with the real path of the file and runs as a module
whose name is outside the package (`hs_run_file_<stem>`; the loader is in
`hydrosandbox._python_file`), so the declaration site of each object is a line of the run file.
The module is in `sys.modules` only while the file and its `run` run.
`load_run` does not change `sys.path` or the current folder: a relative path in the file is
from the current folder, so a run file gives its paths from `__file__`.

The refusals of `load_run` (`InvalidDefinition`, the text names the file): a path that is not a
file, a file whose name does not end with `.py`, a file with no name `run`, a `run` that is not
a `Run` or a function, and a function `run` that does not give a `Run`. An error of the file
itself (also a syntax error, or a trim that does not converge) comes back with the path and the
line of the run file in its text: an `HsError` keeps its class, another error becomes an
`InvalidDefinition`. The data of the error has `file` and `line` (None when no line of the file
is in the traceback).

`with_ventilation(run, setting)` gives a run with another `Solve.ventilation`: the start of a plant
can set it, and the run file does not change. `with_cavitation(run, on)` does the same for the
cavitation warning and its "what if" loss of lift (`hs.build(..., cavitation=, cavitation_loss=)`).
"""

from __future__ import annotations

import math
import os
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path
from types import MappingProxyType
from typing import Final, cast

from hydrosandbox._checks import is_real, refused
from hydrosandbox._python_file import compiled, located, module_while_running
from hydrosandbox._site import caller_site
from hydrosandbox.definition.craft import command_map_of, laws_of
from hydrosandbox.definition.parts import Flap, MovingPanel, Propeller
from hydrosandbox.errors import InvalidDefinition
from hydrosandbox.health import HealthLine, Kind
from hydrosandbox.plant.drive import Drive
from hydrosandbox.plant.failures import DriveFailures, Failure, clash, planned
from hydrosandbox.sea import Sea
from hydrosandbox.sim.actuators import Command
from hydrosandbox.sim.advance import State
from hydrosandbox.sim.linearize import JACOBIAN_SPREAD_KIND, Jacobian
from hydrosandbox.sim.simulator import VISCOUS_SETTING_KIND, Simulator
from hydrosandbox.sim.trim import TRIM_NOT_SYMMETRIC_KIND, Trim, rows
from hydrosandbox.solver.drag_tables import (
    DRAG_TABLE_LOW_CONFIDENCE_KIND,
    DRAG_TABLE_OPEN_SWEEP_KIND,
)
from hydrosandbox.solver.surface import WAKE_ON_PLANE_KIND

__all__ = [
    "Findings",
    "Rest",
    "Run",
    "findings_of",
    "load_run",
    "with_cavitation",
    "with_ventilation",
]

_MODULE_PREFIX: Final = "hs_run_file"
"""The start of the module name of a run file while it runs (a name outside the package)."""

_PERIOD_TOLERANCE_S: Final = 1e-9
"""The tolerance of `controller_period_s` against a whole count of steps of the solve (the
value of the plan, task 2; no source)."""


@dataclass(frozen=True)
class Rest:
    """A start at rest (`Simulator.rest_state`): the height of the body origin above calm water,
    m (negative: below it), and the pitch, rad."""

    height_m: float
    pitch_rad: float = 0.0


@dataclass(frozen=True)
class Run:
    """What the plant flies (module docstring). `sea`: the sea at the start (None: calm water).
    `controller_period_s`: the period of the controller, a whole count of steps of the solve;
    the default 0.02 s is the period of the MPC task of the firmware (`FCS_MPC_PERIOD_MS` in
    `fw/a55-mpc/Kconfig` at 86d15a9; design 9.4, ruling P18 of 2026-12-16).
    `controller_point_m`: the origin of the model of the controller in body axes (forward,
    starboard, down) from the body origin, m (MiniPOC loop design 5.3 and 5.5,
    `docs/superpowers/specs/2026-12-20-minipoc-poc-loop-design.md`). The gates and the
    identification record read it; the plant does not use it. The default is the body origin.
    `drive`: a function that makes the drive of the run (`hydrosandbox.plant.drive`; None: the
    actuators of the craft move all things). It is a function because each plant and each reset
    makes a new drive. `Run` makes one drive, reads its `things` and its
        `failures` and closes it, so an error of
    the constructor comes when the run is made.
    `rest`: the plant starts at rest and not at the trim (None: at the trim). The command of step
    0 is then 0 for each control. The trim stays the flight that the run is for: the gates take
    their setpoint from it.
    `failures`: the failures of the flight (`hydrosandbox.plant.failures`), each with its time in
    s. A failure starts at the first step at or after its time and stays until the reset; after a
    reset it starts again at its time.
    `drive_failures` (not given): the failures that the drive can have (`Drive.failures`).

    Refused (`InvalidDefinition`): a trim that is not of the simulator (its `made_by`), a
    `controller_period_s` that is not a whole count (1 or more) of `simulator.solve.dt_s`
    (tolerance 1e-9 s), a `controller_point_m` that is not 3 finite real numbers, and (field
    `drive`) a drive that moves a thing that is not in the craft, a propeller, a thing with an
    actuator (`Craft.without_actuators`), or a flap or a moving panel with no hinge load (a flap
    has one with the section tables of the solve, a moving panel has none), a `rest` with a
    drive (a drive starts at the trim), a drive with a failure that the plant has too (field
    `drive`), a `rest` that `Simulator.rest_state` refuses, and `failures`
    that are not a plan (`plant.failures.planned`). A craft
    with hulls whose tables are not in the store: `MissingHullTables`."""

    simulator: Simulator
    trim: Trim
    sea: Sea | None = None
    controller_period_s: float = 0.02
    controller_point_m: tuple[float, float, float] = (0.0, 0.0, 0.0)
    drive: Callable[[], Drive] | None = None
    rest: Rest | None = None
    failures: tuple[tuple[float, Failure], ...] = ()
    drive_failures: DriveFailures = field(
        default=MappingProxyType({}), init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        site = caller_site()
        try:
            self.simulator.command(self.trim)  # refuses a trim of another simulator
        except InvalidDefinition as error:
            raise refused("run", f"the trim is not a trim of this simulator ({error.message})",
                          site, field="trim") from error
        self._check_period(site)
        self._check_point(site)
        self._check_drive(site)
        problem = planned(self.failures, self.simulator, self.drive_failures)
        if problem is not None:
            raise refused("run", f"failures {problem}", site, field="failures")
        if self.rest is not None and self.drive is not None:
            raise refused("run", "a run with a drive cannot start at rest: a drive starts at "
                          "the trim", site, field="rest")
        self.start_state()

    def start_state(self) -> State:
        """A new state of the start: `rest`, or the trim."""
        if self.rest is None:
            return self.simulator.state(self.trim)
        return self.simulator.rest_state(height_m=self.rest.height_m,
                                         pitch_rad=self.rest.pitch_rad)

    def start_command(self) -> Command:
        """The command of the start: 0 for each control with `rest`, else that of the trim."""
        base = self.simulator.command(self.trim)
        return base if self.rest is None else replace(base, values=dict.fromkeys(base.values, 0.0))

    def _check_drive(self, site: str) -> None:
        if self.drive is None:
            return
        drive = self.drive()
        try:
            names = drive.things
            failures: Mapping[str, Mapping[str, str]] = drive.failures
        finally:
            drive.close()
        twice = clash(self.simulator, failures)
        if twice is not None:
            raise refused("run", f"the drive has the failure {twice}, which the plant has too",
                          site, field="drive")
        object.__setattr__(self, "drive_failures", failures)
        craft = self.simulator.craft
        things = {thing.name: thing for thing in craft.things()}
        lagged = {thing.name
                  for entry, law in zip(command_map_of(craft), laws_of(craft), strict=True)
                  if law is not None for thing in entry.things}
        for name in names:
            thing = things.get(name)
            if thing is None:
                problem = "is not in the craft"
            elif isinstance(thing, Propeller):
                problem = "is a propeller; a drive moves joints and flaps"
            elif name in lagged:
                problem = "has an actuator; give the craft `craft.without_actuators(...)`"
            elif isinstance(thing, MovingPanel):
                problem = "is a moving panel, which has no hinge load"
            elif isinstance(thing, Flap) and self.simulator.solve.tables is None:
                problem = "is a flap, and with no section tables in the solve it has no hinge load"
            else:
                continue
            raise refused("run", f"the drive moves {name!r}, which {problem}", site,
                          field="drive", thing=name)

    def _check_point(self, site: str) -> None:
        point: object = self.controller_point_m
        values = tuple(cast(tuple[object, ...], point)) \
            if isinstance(point, tuple | list) else ()
        if len(values) != 3 or not all(is_real(v) and math.isfinite(float(cast(float, v)))
                                       for v in values):
            raise refused(
                "run", f"controller_point_m={point!r} is not 3 finite numbers; give (forward, "
                "starboard, down) in m from the body origin", site,
                field="controller_point_m", value=repr(point))
        object.__setattr__(self, "controller_point_m",
                           tuple(float(cast(float, v)) for v in values))

    def _check_period(self, site: str) -> None:
        dt_s = self.simulator.solve.dt_s
        period_s = self.controller_period_s
        count = round(period_s / dt_s) if math.isfinite(period_s) else 0
        if count < 1 or abs(period_s - count * dt_s) > _PERIOD_TOLERANCE_S:
            raise refused(
                "run", f"controller_period_s={period_s!r} is not a whole count of steps of "
                f"dt_s={dt_s!r}; give n * {dt_s!r} s with n = 1, 2, ...", site,
                field="controller_period_s", value=period_s, dt_s=dt_s)


def load_run(path: str | os.PathLike[str]) -> Run:
    """The run of the run file `path` (module docstring)."""
    if not isinstance(path, str | os.PathLike) or not os.fspath(path):
        raise InvalidDefinition(f"load_run: path={path!r} is not a path",
                                data={"owner": "load_run", "path": repr(path), "file": None})
    file = Path(os.fspath(path)).expanduser().resolve()
    if not file.is_file():
        raise _refused(file, f"there is no file at {os.fspath(path)!r}")
    if file.suffix != ".py":
        raise _refused(file, "is not a Python file: the name of a run file ends with .py")
    module, code = compiled(file, _MODULE_PREFIX, "run file")
    with module_while_running(module):
        try:
            exec(code, module.__dict__)  # noqa: S102 (to run the run file is the task of load_run)
        except Exception as error:
            raise located(error, file, "run file") from error
        if "run" not in module.__dict__:
            raise _refused(file, "the run file has no name `run`; give `run = Run(...)` or "
                           "`def run() -> Run`")
        value = module.__dict__["run"]
        if isinstance(value, Run):
            return value
        if not callable(value):
            raise _refused(file, f"`run` is a {type(value).__name__}, not a Run or a function "
                           "with no argument that gives a Run")
        try:
            made = cast(Callable[[], object], value)()
        except Exception as error:
            raise located(error, file, "run file") from error
    if not isinstance(made, Run):
        raise _refused(file, f"run() gives a {type(made).__name__}, not a Run")
    return made


def with_ventilation(run: Run, setting: str) -> Run:
    """`run` with the ventilation `setting` (`hs.Solve.ventilation`): `run` itself when it has it,
    else a run on `Simulator.with_ventilation(setting)`. The flow id of a trim has the setting, so
    the trim is solved again for the same case (motion, ties, pins and guess). A trim has no air,
    so its values are the same. The other fields of the run stay. The `Solve` refuses an unknown
    setting."""
    simulator = run.simulator.with_ventilation(setting)
    if simulator is run.simulator:
        return run
    case = run.trim.case
    trim = simulator.trim_problem(motion=case.motion, ties=case.ties).solve(
        case.pins, guess=case.guess)
    return replace(run, simulator=simulator, trim=trim)


def with_cavitation(run: Run, on: bool | None = None, loss: str = "") -> Run:
    """`run` with the cavitation warning (`sim.cavitation`) when `on` is True, without it when it is
    False. None: as the run, or True when `loss` is a curve.

    `loss`: the "what if" loss of lift (`sim.cavitation_loss`): the name of a curve, `"off"`, or
    `""` (as the run). A curve with `on` False is refused by the build.

    It gives `run` itself when it is so, else a run on `Simulator.with_cavitation`. The two change
    no id, so the trim and the other fields of the run stay."""
    simulator, curve = run.simulator, loss not in ("", "off")
    if on is None:
        on = curve or simulator.has_cavitation
    if not curve:
        loss_name = simulator.cavitation_loss if on and loss == "" else None
    else:
        loss_name = loss
    simulator = simulator.with_cavitation(on, loss_name)
    return run if simulator is run.simulator else replace(run, simulator=simulator)


def _refused(file: Path, problem: str) -> InvalidDefinition:
    return InvalidDefinition(f"run file {file}: {problem}",
                             data={"owner": "load_run", "file": str(file)})


ACCEPTED_BUILD_NOTE_KINDS: Final = (VISCOUS_SETTING_KIND, DRAG_TABLE_LOW_CONFIDENCE_KIND,
                                    DRAG_TABLE_OPEN_SWEEP_KIND)
"""The kinds of the "viscous:" build notes of the kept section tables (origin "build")."""

LATERAL_ROWS: Final = (rows.force_y, rows.moment_x, rows.moment_z)
"""The rows that the straight motion does not solve (`sim/trim.py`, `TRIM_NOT_SYMMETRIC_KIND`)."""

LONGITUDINAL_ROWS: Final = (rows.force_x, rows.force_z, rows.moment_y)
"""The rows that the straight motion solves."""


@dataclass(frozen=True)
class Findings:
    """The health lines of a trim or of a linearization, sorted by `findings_of`.

    - `notes`: the lines that are accepted, as records (`HealthLine`), in their order.
    - `stops`: the texts of the lines that stop, in their order, then for a trim the text of
      each longitudinal row outside its tolerance. An empty tuple: the trim or the
      linearization is accepted."""

    notes: tuple[HealthLine, ...]
    stops: tuple[str, ...]


def findings_of(found: Trim | Jacobian) -> Findings:
    """The notes and the stops of a trim of a run file (`Trim`) or of its linearization
    (`Jacobian`). The rule reads the fields of the records (`HealthLine.kind`, `origin`,
    `subject`) and the rows of a trim, not the texts.

    Notes of a trim:
    (a) a build note (origin "build") of a kind of `ACCEPTED_BUILD_NOTE_KINDS`;
    (b) a line of `TRIM_NOT_SYMMETRIC_KIND` whose subject is a lateral row (force_y, moment_x,
        moment_z);
    (c) a line of one of the two wake kinds (`wake_buffer_full`, `wake_on_plane`).
    Notes of a linearization: the same, and the lines of `JACOBIAN_SPREAD_KIND`.

    Each other line is a stop (for example a command at its travel limit, a strut or flow line,
    a fault), and so is a longitudinal row (force_x, force_z, moment_y) of a trim outside its
    tolerance.

    Why: the trims of the MiniPOC at 4.5 to 8 m/s, with the pins of the run file and with the
    pins of `main` before (height 0.15 m, flap 0), have these lines and only these (measured
    2026-12-20; rulings of the controller of 2026-12-20). So a stop is a line that those trims
    do not have.
    The 15 trims and linearizations of the POC at 20, 25 and 30 kt and 0.6 to 1.4 m (2026-12-22)
    gave lines of the accepted kinds only.

    Users: the test of the MiniPOC run file (`tests/plant/test_run.py`) and the identification
    record (`scripts/identification_record.py`)."""
    # The module of the Warp step defines `wake_buffer_full` and imports Warp: it is read here,
    # not at the import of this module (`import hydrosandbox` imports no Warp,
    # tests/test_import_boundary.py).
    from hydrosandbox.solver.device.step import WAKE_BUFFER_FULL_KIND

    linearization = isinstance(found, Jacobian)
    lateral = tuple((str(row),) for row in LATERAL_ROWS)  # the subject of such a line: its row
    accepted: tuple[Kind, ...] = (WAKE_BUFFER_FULL_KIND, WAKE_ON_PLANE_KIND,
                                  *((JACOBIAN_SPREAD_KIND,) if linearization else ()))

    def is_note(line: HealthLine) -> bool:
        return ((line.origin == "build" and line.kind in ACCEPTED_BUILD_NOTE_KINDS)
                or (line.kind == TRIM_NOT_SYMMETRIC_KIND and line.subject in lateral)
                or line.kind in accepted)

    notes = tuple(line for line in found.health_lines if is_note(line))
    stops = [line.text for line in found.health_lines if not is_note(line)]
    if not isinstance(found, Jacobian):
        stops.extend(
            f"{row} is {found.row_left(row):g}, above its tolerance {found.tolerance_of(row):g}"
            for row in LONGITUDINAL_ROWS
            if abs(found.row_left(row)) > found.tolerance_of(row))
    return Findings(notes, tuple(stops))
