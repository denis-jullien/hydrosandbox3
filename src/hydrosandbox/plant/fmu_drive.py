"""A drive whose model is an FMU (POC hydraulics design 5.3 and 5.4,
`docs/superpowers/specs/2026-12-22-poc-hydraulics-design.md`): an FMI 2.0 co-simulation unit with
one rod for each thing, for example the Hopsan model `vessels/poc/hydraulics/poc_fmu.fmu`.

- `RodLink`: the map between the angle and the load of a thing and the rod of its actuator.
- `InputFailure`: a failure of the model, as the value of an input of the FMU.
- `FmuDrive`: the drive (`hydrosandbox.plant.drive.Drive`).

FMPy drives the FMU. It is imported only when a drive is made.

The variables of the FMU, for the prefix of a link:

- `<prefix>_ref_in`: the reference of the rod in m;
- `<prefix>_force_in`: the force on the rod in N, positive when it retracts the rod;
- `<prefix>_mass_in`, `<prefix>_damp_in`, `<prefix>_stiff_in`: the mass in kg, the damping in
  N s/m and the stiffness in N/m that the load adds at the rod (`RodLink.law`). With them the
  force input is the force at the position 0, at rest;
- `out_<prefix>_x`: the position of the rod in m, positive when it extends;
- the parameter `timestep`: the internal step in s.

Two rules of the FMUs that Hopsan 2.24.4 exports (`vessels/poc/hydraulics/README.md`, and
measured with that file):

- The inputs must be set before `fmi2EnterInitializationMode`. If not, each block with memory
  starts from the controller output for a zero reference, and the actuators run away.
- A simulation that stopped gives the status "ok" at each step. Only the messages of the FMU tell
  it, and the FMU sends them only with its log on. So the log is on, and an error message is a
  fault as an error status is.
"""

from __future__ import annotations

import math
import os
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from types import MappingProxyType
from typing import Any, Final

from hydrosandbox._checks import check_positive, check_real, refused
from hydrosandbox._site import absolute_path, caller_folder, caller_site
from hydrosandbox.plant.drive import NO_LAWS, DriveFault, DriveStep, LoadLaw

__all__ = ["FmuDrive", "InputFailure", "RodLink"]

_SETTLE_STEP_S: Final = 0.01
"""The exchange step of the settling: that of the spike (design 4). An internal step above it is
refused: with 1 s the start gave 0 deg for each thing and no error."""

_STEP_PARAMETER: Final = "timestep"

_ERROR_STATUS: Final = 3
"""`fmi2Error` of FMI 2.0. Only `fmi2Fatal` (4) and `fmi2Pending` (5) are above it."""

_STOPPED: Final = "Simulation was stopped"
"""The text of the message of Hopsan when a simulation stops before its end. Its status is "ok"."""


@dataclass(frozen=True)
class RodLink:
    """The rod that moves a thing.

    - `thing`: the name of the joint or the flap.
    - `prefix`: the prefix of its variables in the FMU (module docstring).
    - `lever_m`: the lever in m.
    - `end_rad`: the end angle in rad. The rod is at 0 at `+end_rad` when `retract_is_plus`, and at
      `-end_rad` when not.
    - `retract_is_plus`: True when the rod retracts for a positive angle.

    With the angle `a`, the lever `L` and the end angle `e`, the rod is `L (sin e - sin a)` when
    retract is plus and `L (sin e + sin a)` when extend is plus (design 5.3)."""

    thing: str
    prefix: str
    lever_m: float
    end_rad: float
    retract_is_plus: bool

    def __post_init__(self) -> None:
        site, owner = caller_site(), f"rod link {self.thing!r}"
        check_positive(owner, "lever_m", self.lever_m, site)
        check_real(owner, "end_rad", self.end_rad, site)

    @property
    def _extend(self) -> float:
        """+1 when the rod extends for a positive angle, else -1."""
        return -1.0 if self.retract_is_plus else 1.0

    def rod_m(self, angle_rad: float) -> float:
        """The rod position in m at the angle."""
        return self.lever_m * (math.sin(self.end_rad) + self._extend * math.sin(angle_rad))

    def angle_rad(self, rod_m: float) -> float:
        """The angle in rad at the rod position; NaN for a rod that the lever cannot reach."""
        sine = self._extend * (rod_m / self.lever_m - math.sin(self.end_rad))
        return math.asin(sine) if abs(sine) <= 1.0 else math.nan

    def force_n(self, angle_rad: float, load_nm: float) -> float:
        """The force on the rod in N of the load `load_nm` (N m, positive toward a positive angle)
        at the angle. It is positive when it retracts the rod. It is that of virtual work:
        `force dx = -load da`, with `dx` the extension of the rod."""
        return -self._extend * load_nm / (self.lever_m * math.cos(angle_rad))


    def law(self, angle_rad: float, load_nm: float, law: LoadLaw | None
            ) -> tuple[float, float, float, float]:
        """The inputs force, mass, damping and stiffness of the FMU for the load `load_nm` at the
        angle, with the load law `law` (None: the load is held, and the last three are 0).

        With `q = lever cos(angle)` held over the step, a change `dx` of the rod is a change
        `+-dx / q` of the angle, and the force on the rod is `-+load / q`. So the force of the
        law is `force + mass x'' + damping x' + stiffness x`, with each slope times `-1 / q^2`."""
        force = self.force_n(angle_rad, load_nm)
        if law is None:
            return force, 0.0, 0.0, 0.0
        arm = self._extend * self.lever_m * math.cos(angle_rad)
        stiff, damp, mass = (-slope / arm**2 for slope in law.slopes)
        force -= (stiff * self.rod_m(angle_rad) + damp * arm * law.rate_rad_s
                  + mass * arm * law.accel_rad_s2)
        return force, mass, damp, stiff


@dataclass(frozen=True)
class InputFailure:
    """A failure of the model: from its start the input `input` of the FMU has the `value`. `text`:
    the words of its health line, after the name that fails."""

    input: str
    value: float
    text: str


class FmuDrive:
    """A drive (`hydrosandbox.plant.drive.Drive`) that moves the things of `links` with one
    instance of the FMU `fmu`. A relative path is from the folder of the calling file.

    - `internal_step_s`: the internal step of the FMU in s.
    - `settle_s`: the time in s that the FMU runs in `start`, with the start angles as references
      and the start loads, both constant (rounded up to whole steps of 0.01 s). An FMU does not
      start at its reference.
    - `failures`: the failures that the FMU can have: for each name its modes, each with its
      input. An input that no failure sets keeps its start value.

    The constructor only reads the model description. `start` unpacks the FMU into a temporary
    folder, makes the instance and lets it settle. `close` frees the instance and removes the
    folder; it can be called at any time and more than one time. A `start` that fails closes the
    drive.

    The signals of a step are the real outputs of the FMU that are not the rod of a link, by their
    names without `out_`, in the units of the FMU. An input of the FMU that is in no link and in no
    failure that acts keeps its start value.

    Refused (`InvalidDefinition`): a path that is not a file, an FMU that is not FMI 2.0
    co-simulation, a variable that the FMU does not have, two links of one thing or of one prefix,
    an `internal_step_s` or a `settle_s` that is not above 0, and an `internal_step_s` above 0.01 s
    (the exchange step of the settling).

    `DriveFault`: a file that FMPy cannot read, an FMU that gives an error or stops, a reference,
    an angle or a load that is not finite, a `dt_s` that is not finite and above 0, and a call that
    does not agree with the order start, step, close. After a fault of `step`, each later `step`
    gives the same fault, also when the cause was a bad argument (a `dt_s`, a reference or a load).

    Each drive unpacks its own copy of the FMU: the library of a Hopsan FMU has its state and its
    messages in global variables, and two instances from one folder share one library, so two
    drives would mix them.

    Limits:

    - FMPy changes the current folder of the process for a moment while `start` loads the library
      of the FMU. So do not start two drives at the same time in two threads: the process can stay
      in a folder that is then removed.
    - The wrapper that Hopsan writes does not free its model: each start and close then leaves
      2.7 MB of memory in the process. The export of `vessels/poc/hydraulics` patches the wrapper;
      with it, a start leaves 0.001 MB (200 starts each, 2026-12-24). An FMU that is exported in
      another way can have the leak. One reset of a plant is one start."""

    def __init__(self, fmu: str | os.PathLike[str], links: Sequence[RodLink], *,
                 internal_step_s: float, settle_s: float,
                 failures: Mapping[str, Mapping[str, InputFailure]] = MappingProxyType({}),
                 ) -> None:
        site = caller_site()
        path = Path(absolute_path(os.fspath(fmu), caller_folder()))
        self._owner = f"FMU drive {path.name!r}"
        self._links = tuple(links)
        self._internal_step_s = check_positive(self._owner, "internal_step_s", internal_step_s,
                                               site)
        if self._internal_step_s > _SETTLE_STEP_S:
            raise refused(self._owner, f"internal_step_s={self._internal_step_s:g} is above "
                          f"{_SETTLE_STEP_S:g} s, the exchange step of the settling", site,
                          field="internal_step_s")
        self._settle_s = check_positive(self._owner, "settle_s", settle_s, site)
        for label in ("thing", "prefix"):
            names = [getattr(link, label) for link in self._links]
            twice = sorted({name for name in names if names.count(name) > 1})
            if twice:
                raise refused(self._owner, f"two links have the {label} {twice[0]!r}", site,
                              field="links")
        if not path.is_file():
            raise refused(self._owner, f"the path {str(path)!r} is not a file", site, field="fmu")
        self._path = path
        self._failures = {name: dict(modes) for name, modes in failures.items()}
        self._read_description(site)

        self._messages: list[str] = []
        self._folder: TemporaryDirectory[str] | None = None
        self._slave: Any = None
        self._closed = False
        self._fault: str | None = None   # the text of the first fault of `step`
        self._time_s = 0.0
        self._angles: dict[str, float] = {}
        self._failed: dict[int, float] = {}   # the inputs of the failures that act

    def _read_description(self, site: str) -> None:
        """Read the model description, and find the value references of the variables."""
        import fmpy

        try:
            description = fmpy.read_model_description(self._path)
        except Exception as error:   # FMPy raises plain `Exception` too
            raise DriveFault(f"{self._owner}: the model description cannot be read: {error}"
                             ) from error
        if description.fmiVersion != "2.0" or description.coSimulation is None:
            raise refused(self._owner, "the FMU is not an FMI 2.0 co-simulation unit", site,
                          field="fmu")
        self._guid = description.guid
        self._model = description.coSimulation.modelIdentifier
        references = {v.name: v.valueReference for v in description.modelVariables}
        inputs = [f"{link.prefix}_{kind}_in" for link in self._links 
                  for kind in ("ref", "force", "mass", "damp", "stiff")]
        rods = [f"out_{link.prefix}_x" for link in self._links]
        failing = [f.input for modes in self._failures.values() for f in modes.values()]
        missing = [n for n in (_STEP_PARAMETER, *inputs, *rods, *dict.fromkeys(failing))
                   if n not in references]
        if missing:
            raise refused(self._owner, f"the FMU has no variable {', '.join(missing)}", site,
                          field="failures" if set(missing) <= set(failing) else "links",
                          missing=missing)
        others = [v.name for v in description.modelVariables
                  if v.causality == "output" and v.type == "Real" and v.name not in rods]
        self._step_reference = [references[_STEP_PARAMETER]]
        self._input_references = [references[n] for n in inputs]
        self._output_references = [references[n] for n in (*rods, *others)]
        self._failure_references = {name: references[name] for name in failing}
        self._signal_names = tuple(n.removeprefix("out_") for n in others)

    @property
    def things(self) -> tuple[str, ...]:
        return tuple(link.thing for link in self._links)

    @property
    def failures(self) -> Mapping[str, Mapping[str, str]]:
        return {name: {mode: failure.text for mode, failure in modes.items()}
                for name, modes in self._failures.items()}

    def fail(self, name: str, mode: str) -> None:
        failure = self._failures[name][mode]
        self._failed[self._failure_references[failure.input]] = failure.value

    def start(self, angles: Mapping[str, float], loads: Mapping[str, float]) -> DriveStep:
        if self._closed:
            raise DriveFault(f"{self._owner}: the drive is closed")
        if self._slave is not None:
            raise DriveFault(f"{self._owner}: a drive can start one time only")
        try:
            inputs = self._inputs(angles, angles, loads)
            slave = self._make_instance()
            with self._guarded("the start"):
                slave.setReal(self._step_reference, [self._internal_step_s])
                slave.setupExperiment(startTime=0.0)
                # Before the initialisation: the first rule of the module docstring.
                slave.setReal(self._input_references, inputs)
                slave.enterInitializationMode()
                slave.exitInitializationMode()
            # The tolerance keeps 2.0 s at 200 steps; it is far below one step (no source).
            count = max(1, math.ceil(self._settle_s / _SETTLE_STEP_S - 1e-9))
            for _ in range(count - 1):
                self._stepped(inputs, _SETTLE_STEP_S)
            return self._stepped(inputs, _SETTLE_STEP_S)
        except BaseException:
            self.close()
            raise

    def step(self, references: Mapping[str, float], loads: Mapping[str, float],
             dt_s: float, laws: Mapping[str, LoadLaw] = NO_LAWS) -> DriveStep:
        if self._closed:
            raise DriveFault(f"{self._owner}: the drive is closed")
        if self._slave is None:
            raise DriveFault(f"{self._owner}: call start before the first step")
        if self._fault is not None:
            raise DriveFault(self._fault)
        try:
            if not (math.isfinite(dt_s) and dt_s > 0.0):
                raise DriveFault(f"{self._owner}: dt_s={dt_s!r}; give a finite value above 0")
            return self._stepped(self._inputs(references, self._angles, loads, laws), dt_s)
        except DriveFault as fault:
            # An FMU that stopped gives no message at its next step, only frozen values.
            self._fault = fault.message
            raise

    def close(self) -> None:
        self._closed = True
        slave, self._slave = self._slave, None
        folder, self._folder = self._folder, None
        if slave is not None:
            if slave.component is None:   # the library is loaded, but it made no instance
                slave.freeLibrary()
            else:
                with suppress(Exception):   # an FMU after an error can refuse to end
                    slave.terminate()
                slave.freeInstance()   # it also frees the library
        if folder is not None:
            folder.cleanup()

    def _inputs(self, references: Mapping[str, float], angles: Mapping[str, float],
                loads: Mapping[str, float], laws: Mapping[str, LoadLaw] = NO_LAWS
                ) -> list[float]:
        """The inputs of the FMU, in the order of `_input_references`: the rod of each reference,
        and the load law of each thing at the angle in `angles` (`RodLink.law`).
        A value that is not finite is a `DriveFault`."""
        values: list[float] = []
        for link in self._links:
            name = link.thing
            reference, angle, load = references[name], angles[name], loads[name]
            for label, value in (("reference", reference), ("angle", angle), ("load", load)):
                if not math.isfinite(value):
                    raise DriveFault(f"{self._owner}: the {label} of {name} is {value!r}; it must "
                                     "be finite")
            inputs = link.law(angle, load, laws.get(name))
            if not all(map(math.isfinite, inputs)):
                raise DriveFault(f"{self._owner}: the load law of {name} is not finite")
            values += (link.rod_m(reference), *inputs)
        return values

    def _make_instance(self) -> Any:
        """Unpack the FMU, load its library and make the instance. FMPy has no types."""
        import fmpy
        from fmpy import fmi2

        callbacks = fmi2.fmi2CallbackFunctions()
        # The callbacks of FMPy print the messages. Its proxy for the format of a message keeps
        # one logger for the process, so it cannot serve two drives. It is not necessary here:
        # Hopsan gives complete texts.
        callbacks.logger = fmi2.fmi2CallbackLoggerTYPE(_logger(self._messages))
        callbacks.allocateMemory = fmi2.fmi2CallbackAllocateMemoryTYPE(fmpy.calloc)
        callbacks.freeMemory = fmi2.fmi2CallbackFreeMemoryTYPE(fmpy.free)
        here = os.getcwd()
        with self._guarded("the start"):
            self._folder = TemporaryDirectory(prefix="hs_fmu_")
            fmpy.extract(self._path, self._folder.name)
            try:
                self._slave = fmi2.FMU2Slave(
                    guid=self._guid, unzipDirectory=self._folder.name,
                    modelIdentifier=self._model, instanceName=self._model)
            finally:
                os.chdir(here)   # FMPy stays in the folder of the library if it cannot load it
            # The log is on: the second rule of the module docstring.
            self._slave.instantiate(callbacks=callbacks, loggingOn=True)
        return self._slave

    def _stepped(self, inputs: Sequence[float], dt_s: float) -> DriveStep:
        """One step of `dt_s` with the inputs held."""
        with self._guarded(f"the step at {self._time_s:g} s of its time"):
            self._slave.setReal(self._input_references, inputs)
            if self._failed:
                self._slave.setReal(list(self._failed), list(self._failed.values()))
            self._slave.doStep(self._time_s, dt_s)
            values: list[float] = self._slave.getReal(self._output_references)
        self._time_s += dt_s
        count = len(self._links)
        self._angles = {link.thing: link.angle_rad(rod)
                        for link, rod in zip(self._links, values[:count], strict=True)}
        return DriveStep(self._angles,
                         dict(zip(self._signal_names, values[count:], strict=True)))

    @contextmanager
    def _guarded(self, what: str) -> Iterator[None]:
        """Calls of FMPy in `what`: an error, or an error message of the FMU, is a `DriveFault`
        with the messages of the FMU."""
        self._messages.clear()
        cause: Exception | None = None
        try:
            yield
        except Exception as error:  # noqa: BLE001 - FMPy raises plain `Exception` too
            cause = error
        texts = [*([str(cause)] if cause is not None else []), *self._messages]
        if texts:
            raise DriveFault(f"{self._owner}: error in {what}: {'; '.join(texts)}") from cause


def _logger(messages: list[str]) -> Callable[..., None]:
    """The logger of an instance: it adds the text of each error, and of a stop of the simulation,
    to `messages`, and drops the other messages."""
    def log(_environment: object, _instance: object, status: int, _category: object,
            message: bytes | None) -> None:
        text = (message or b"").decode("utf-8", "replace")
        if status >= _ERROR_STATUS or _STOPPED in text:
            messages.append(text)

    return log
