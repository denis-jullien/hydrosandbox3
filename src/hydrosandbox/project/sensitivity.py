"""The derivatives of the outputs of a trim to the parameters of a craft file: `hs.sensitivity`
(design 7.4).

`hs.sensitivity(path, of, to, *, trim, store=None, device=None, params=None, fractions=(0.01,
0.02)) -> hs.Sensitivity` gives, for each output of `of` and each parameter of `to`, the
derivative of the output to the parameter by central differences of trims, with two step sizes.

- `path`: a craft file with `craft(p)` and `solve(p)` (`hs.load`).
- `of`: the outputs, by name. An output is a value of the trim by the text of its handle
  (`"pitch"`, `"rake_cmd"`, `"heave"`: `Trim[handle]`), or a row of `hs.rows` that the trim
  does not solve (`"force_x"`, `"force_y"`, `"moment_x"`, `"moment_z"`: `Trim.row_left`).
- `to`: the parameters, by the names of `p.number` of the craft file.
- `trim`: the trim problem (`hs.TrimCase`). Its handles are compared by name (`Quantity`,
  `Control`), so one case is good for the crafts of each load of the file.
- `store`: the store of the kept results (`hs.Store`). None: one store in memory for the call.
- `device`: the CUDA device of the engine `"warp"` (`hs.build`).
- `params`: the base values, as `hs.load` takes them (None: the set in use of the params file).
- `fractions`: the two steps, each as a fraction of the range `high - low` of the parameter.

The algorithm. The base value `v` of a parameter is its value in the load with `params`. For a
parameter of range `low` to `high` and each fraction `f`: `step = f * (high - low)`; the crafts
and solves of `hs.load(path, params={**base, name: v + step})` and of `{**base, name: v -
step}`, where `base` holds the base value of each parameter of the file; for each output
`(out_plus - out_minus) / (2.0 * step)`. Each output comes from one trim of the case `trim`
(`hs.mesh` and `hs.build` with the store, `sim.trim_problem(motion=, ties=).solve(pins,
guess=)`). The trim at the base values is made too: `Sensitivity.base` holds its outputs.

With the default fractions the large step is two times the small one. For a smooth output, the
two central differences then differ by three quarters of the truncation error of the large step,
and the difference gets about 4 times smaller when the steps get 2 times smaller. A difference
that is not small against the derivative shows that the output is not smooth at this step: the
noise of the trims (it gets larger when the step gets smaller) or a kink (a limit, a change of
branch). `table()` gives the difference relative to the derivative with the small step. The
function does not choose a step and does not smooth or fit.

The unit of a parameter. `Parameter` has no unit: `table()` takes it from the end of the name
after its last `_`, by the names of the project (`mass_kg`: kg, `speed_ms`: m/s, `twist_deg`:
deg; the list `_UNITS`). A name with no such end shows no unit, and a name whose end is a unit
by chance (`count_n`) shows that unit (N). The numbers do not depend on it.

The health lines. A trim can succeed with health lines (a command outside its travel, a row
that the motion cannot trim, a line of the section tables). `Sensitivity.health_lines` holds the
records (`hydrosandbox.health`) of the base trim (label `"base"`) and of each side trim (label
`"<parameter> +<fraction>"` or `"<parameter> -<fraction>"`, for example `"mass_kg +0.01"`), and
`Sensitivity.health` their texts. `table()` shows the lines of the base trim, then for each side
trim the lines of a condition (the kind, the subject, the origin and the start-state flag,
design 19.46) that the base trim does not have, and each condition of the base trim that the
side trim does not have (change 13). A line of a condition of the base with other numbers is
not shown again; the same kind on other strips is another condition.

The kept results. Each trim goes through the store: a trim with the same ids and case is read
back with no march (`hydrosandbox.sim.kept`), and a mesh with the same shape and mesh settings
is read back with no build of the mesh. So a second call with the same store makes no trim, and
a parameter that does not move the shape makes no new mesh in the call.

The count. At most `1 + 4 * len(to)` simulators, one at a time: each is built, makes or reads
its trim, gives its outputs as floats and is dropped (with its trim) before the next build. The
GPU is shared: one call holds one simulator at a time.

The refusals. These come before the first mesh and the first build (`InvalidDefinition`, or
`UnknownKeys` for a name that is not known; each message gives the reason):

- `of` or `to` that is not a list or a tuple of names, is empty, or gives a name two times;
  `trim` that is not an `hs.TrimCase`; `store` that is not an `hs.Store`; `fractions` that is
  not two finite numbers above 0 with the first below the second;
- a craft file with no `solve(p)`;
- a name of `to` that the craft file does not ask (the message gives the parameters);
- a name of `of` that no trim of the craft can give: not a flight quantity, a command of the
  craft or a row of `hs.rows` (`UnknownKeys` with the nearest name). A trim holds no signal: the
  angle of a joint or a flap and the speed of a propeller are their commands, so for a name
  such as `"rake.angle"` the message gives the command (`"rake_cmd"`);
- a step that goes outside the range: `v + step` above `high` or `v - step` below `low`;
- a step that moves no id that a trim reads. The key of a kept trim holds the layer ids
  `TRIM_LAYERS` of the craft and the mesh, flow and viscous ids of the solve. Each side of each
  step is compared with the base. When a side moves no such id, the craft file is loaded at
  `low` and at `high` of the parameter (a load only) to find the cause, and the message gives
  it: a parameter that moves no such id at the two ends of its range (only the actuators, the
  sensors or the references read it, or nothing reads it) has a derivative of 0: remove it from
  `to`; else the step is below the 9th significant digit of the value (an id holds 9
  significant digits, so a kept trim of the base would be read for this side and the derivative
  would be 0 with no message): give a larger fraction.

These come after the base trim, before the other builds (the names of a trim are known only
from the trim problem of the craft):

- a value of the trim that the case pins (also a pin with no effect, and a command tied to a
  pinned command): its derivative is 0 by definition;
- a row that the trim solves: the trim holds it within its tolerance, so its derivative is 0
  by definition;
- a name that is not an output of the trim (the message gives the outputs).

An error of a trim (`TrimFailed`, `RankDeficient`) comes back as it is, with a note that names
the parameter values of the trim.

Stated limits. A kept trim of a craft that differs from this one below the 9th significant
digit of a value is read as the trim of this craft (the identity of a layer holds 9 digits).
Each side is one trim of today's code: a trim that converges to another branch on one side
gives a large difference between the two step sizes; the function reports it and does not
check it.

This module does no physics.
"""

from __future__ import annotations

import gc
import math
import os
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any, Final, cast

from hydrosandbox._checks import check_type, is_real, refused
from hydrosandbox._site import caller_site
from hydrosandbox.definition.craft import Craft, CraftIds, command_map_of
from hydrosandbox.definition.parts import Propeller
from hydrosandbox.errors import HsError, UnknownKeys, nearest
from hydrosandbox.flight import FlightQuantities
from hydrosandbox.handles import Control, Handle, Quantity
from hydrosandbox.health import HealthLine, Kind, Origin, grouped, texts
from hydrosandbox.mesh.mesh import Mesh, mesh
from hydrosandbox.mesh.solve import Solve
from hydrosandbox.project.load import Loaded, Parameter, load
from hydrosandbox.sim.simulator import TRIM_LAYERS, Simulator, build
from hydrosandbox.sim.trim import (
    ROLE_NO_EFFECT,
    ROLE_PINNED,
    ROW_ORDER,
    Role,
    Trim,
    TrimCase,
    TrimProblem,
    health_records,
)
from hydrosandbox.store import Store

__all__ = ["BASE", "FRACTIONS", "Sensitivity", "sensitivity", "side_label"]

OWNER: Final = "hs.sensitivity"

FRACTIONS: Final = (0.01, 0.02)
"""The default steps, as fractions of the range of a parameter: the large step is two times the
small one (module docstring)."""

_FLIGHT: Final = tuple(q for q in vars(FlightQuantities).values() if isinstance(q, Quantity))
"""The flight quantities of `hs.flight`."""

_ROWS: Final[Mapping[str, Quantity]] = MappingProxyType({row.name: row for row in ROW_ORDER})

_UNITS: Final[Mapping[str, str]] = MappingProxyType({
    "kg": "kg", "deg": "deg", "rad": "rad", "m": "m", "mm": "mm", "ms": "m/s", "s": "s",
    "n": "N", "nm": "N m", "revps": "rev/s", "kgm2": "kg m2", "kgm3": "kg/m3", "hz": "Hz",
})
"""The unit of a parameter by the end of its name after the last `_` (`mass_kg`: kg)."""


def parameter_unit(name: str) -> str:
    """The unit that the name of a parameter gives (`"mass_kg"`: `"kg"`, `"speed_ms"`:
    `"m/s"`); an empty text when the name gives none."""
    _, sep, end = name.rpartition("_")
    return _UNITS.get(end.lower(), "") if sep else ""


@dataclass(frozen=True)
class Sensitivity:
    """The derivatives of the outputs of a trim to the parameters of a craft file
    (`hs.sensitivity`).

    - `outputs`: the names of the outputs, in the order of `of`.
    - `parameters`: the names of the parameters, in the order of `to`.
    - `fractions`: the two fractions of the range of a parameter that give the steps.
    - `steps`: for each parameter, the two steps (in the unit of the parameter).
    - `base`: for each output, its value in the trim at the base values.
    - `derivatives`: for each output, for each parameter, the two central differences, one for
      each step, in the order of `fractions`.
    - `units`: for each output, the unit of its handle or row (an empty text: no unit).
    - `values`: for each parameter, its base value (in the unit of the parameter).
    - `health_lines`: the health lines of each trim (`Trim.health_lines`, records), by the label
      of the trim: `"base"`, then for each parameter and fraction `"<parameter> +<fraction>"`
      and `"<parameter> -<fraction>"` (for example `"mass_kg +0.01"`; `side_label`). An empty
      tuple: a trim with no line. `health` (a property) gives the texts of each trim by the same
      labels (`Trim.health`).
    - `path`: the craft file as the call was given it (a text; None: not known).
    - `trim`: the trim case of the call (`hs.TrimCase`; None: not known).
    - `set_name`: the name of the set of the params file that gave the base values; None: no
      set (the values written in the craft file, or a mapping given as `params`).

    `derivative(output, parameter)` gives the two values; `difference(output, parameter)` gives
    the derivative with the small step minus the derivative with the large step. `table()` is a
    text for a person; `document()` is plain JSON data."""

    outputs: tuple[str, ...]
    parameters: tuple[str, ...]
    fractions: tuple[float, float]
    steps: Mapping[str, tuple[float, float]]
    base: Mapping[str, float]
    derivatives: Mapping[str, Mapping[str, tuple[float, float]]]
    units: Mapping[str, str] = field(default_factory=dict[str, str])
    values: Mapping[str, float] = field(default_factory=dict[str, float])
    health_lines: Mapping[str, tuple[HealthLine, ...]] = field(
        default_factory=dict[str, tuple[HealthLine, ...]])
    path: str | None = None
    trim: TrimCase | None = None
    set_name: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "steps", MappingProxyType(dict(self.steps)))
        object.__setattr__(self, "base", MappingProxyType(dict(self.base)))
        object.__setattr__(self, "units", MappingProxyType(dict(self.units)))
        object.__setattr__(self, "values", MappingProxyType(dict(self.values)))
        object.__setattr__(self, "health_lines", MappingProxyType(
            {label: health_records(lines, f"the trim {label!r} of a Sensitivity")
             for label, lines in self.health_lines.items()}))
        object.__setattr__(self, "derivatives", MappingProxyType(
            {name: MappingProxyType(dict(by)) for name, by in self.derivatives.items()}))

    @property
    def health(self) -> Mapping[str, tuple[str, ...]]:
        """The texts of the health lines of each trim, by label (`health.texts`; read-only)."""
        return MappingProxyType({label: texts(lines)
                                 for label, lines in self.health_lines.items()})

    def derivative(self, output: str, parameter: str) -> tuple[float, float]:
        """The two central differences of `output` to `parameter`, one for each step (in the
        order of `fractions`), in the unit of the output over the unit of the parameter. An
        unknown name: `UnknownKeys`."""
        for what, name, known in (("output", output, self.outputs),
                                  ("parameter", parameter, self.parameters)):
            if name not in known:
                hint = nearest(name, known) if isinstance(name, str) else None
                shown = "" if hint is None else f" (did you mean {hint!r}?)"
                raise UnknownKeys(
                    f"{OWNER}: {name!r} is not an {what} of this sensitivity{shown}; the "
                    f"{what}s are {', '.join(known)}",
                    data={"owner": OWNER, "field": what, "unknown": [repr(name)],
                          "nearest": [hint], "known": list(known)})
        return self.derivatives[output][parameter]

    def difference(self, output: str, parameter: str) -> float:
        """The derivative with the small step minus the derivative with the large step."""
        small, large = self.derivative(output, parameter)
        return small - large

    def table(self) -> str:
        """A text for a person: a line with the fractions; for each parameter a line with its
        base value and its two steps; one row for each output and parameter (the output, the
        parameter, the base value of the output, the two derivatives, their difference, the
        difference over the derivative with the small step (a dash when that derivative is 0)
        and the unit of a derivative); then the health lines of the base trim and, for each
        side trim, the lines that differ from those of the base trim (no such block when there
        is no line). Two lines are compared by their condition (the kind, the subject, the
        origin and the start-state flag; design 19.46, change 13), so a line of a side trim
        that differs from a line of the base trim only by its numbers is not shown again. A
        condition of the base trim that the side trim does not have shows as `without: <line>`.
        `health` and `document()` hold each line as it is."""
        small, large = self.fractions
        out = [(f"derivatives of the trim by central differences, steps {small:g} and "
                f"{large:g} of the range of each parameter")]
        for name in self.parameters:
            unit = parameter_unit(name)
            first, second = self.steps[name]
            at = f" = {self.values[name]:.9g}{' ' + unit if unit else ''}" \
                if name in self.values else ""
            out.append(f"  {name}{at}: steps {first:.6g} and {second:.6g}"
                       f"{' ' + unit if unit else ''}")
        rows = [("output", "parameter", "base", f"d (step {small:g})", f"d (step {large:g})",
                 "difference", "difference / d", "unit")]
        for output in self.outputs:
            unit = self.units.get(output, "")
            for name in self.parameters:
                one, two = self.derivatives[output][name]
                rows.append((output, name,
                             f"{self.base[output]:.6g}{' ' + unit if unit else ''}",
                             f"{one:.6g}", f"{two:.6g}", f"{one - two:.2g}",
                             "-" if one == 0.0 else f"{(one - two) / one:.2g}",
                             _ratio(unit, parameter_unit(name))))
        widths = [max(len(row[k]) for row in rows) for k in range(len(rows[0]))]
        out += ["  " + "  ".join(cell.ljust(width) for cell, width in zip(row, widths, strict=True))
                .rstrip() for row in rows]
        return "\n".join(out + self._health_lines())

    def _health_lines(self) -> list[str]:
        """The health block of `table()` (its docstring)."""
        base = _conditions(self.health_lines.get(BASE, ()))
        out: list[str] = []
        if base:
            out.append("health lines of the base trim:")
            out += [f"  {text}" for _, text in base]
        base_keys = {key for key, _ in base}
        sides: list[str] = []
        for name in self.parameters:
            for index, fraction in enumerate(self.fractions):
                for sign in (+1, -1):
                    label = side_label(name, fraction, sign)
                    lines = _conditions(self.health_lines.get(label, ()))
                    keys = {key for key, _ in lines}
                    new = [text for key, text in lines if key not in base_keys]
                    new += [f"without: {text}" for key, text in base if key not in keys]
                    if not new:
                        continue
                    at = ""
                    if name in self.values:
                        value = self.values[name] + sign * self.steps[name][index]
                        at = f" ({name}={value:.9g})"
                    sides.append(f"  {label}{at}:")
                    sides += [f"    {line}" for line in new]
        if sides:
            out.append("health lines of the side trims that differ from those of the base "
                       "trim:")
            out += sides
        return out

    def document(self) -> dict[str, Any]:
        """The sensitivity as plain JSON data: the craft file (`path`), the trim case (`trim`,
        `TrimCase.document()`, or None), the name of the set of the base values (`set`, or None),
        the names, the fractions, the steps and the base value by parameter, the base value and
        the unit of each output, the two derivatives by output and parameter, and the health
        lines by trim label: `health` the texts, `health_lines` the document of each group of
        `health.grouped` (the document of its worst line with `first`, `last` and `count`;
        design 19.46, D6)."""
        return {
            "type": "Sensitivity",
            "path": self.path,
            "trim": None if self.trim is None else self.trim.document(),
            "set": self.set_name,
            "outputs": list(self.outputs),
            "parameters": list(self.parameters),
            "fractions": list(self.fractions),
            "steps": {name: list(self.steps[name]) for name in self.parameters},
            "base": {name: self.base[name] for name in self.outputs},
            "units": {name: self.units.get(name, "") for name in self.outputs},
            "values": {name: self.values[name] for name in self.parameters
                       if name in self.values},
            "health": {label: list(lines) for label, lines in self.health.items()},
            "health_lines": {label: [group.document() for group in grouped(lines)]
                             for label, lines in self.health_lines.items()},
            "derivatives": {output: {name: list(self.derivatives[output][name])
                                     for name in self.parameters} for output in self.outputs},
        }


BASE: Final = "base"
"""The label of the base trim in `Sensitivity.health_lines` and `Sensitivity.health`."""


def side_label(parameter: str, fraction: float, sign: int) -> str:
    """The label of a side trim in `Sensitivity.health_lines`: `"mass_kg +0.01"` for the plus side
    (`sign` +1) of the fraction 0.01 of `mass_kg`, `"mass_kg -0.01"` for the minus side. The
    fraction is written with all its digits (`repr`), so two fractions give two labels."""
    return f"{parameter} {'+' if sign > 0 else '-'}{fraction!r}"


type _Condition = tuple[Kind, tuple[str, ...], Origin, bool]
"""The condition of a health line: its kind, its subject, its origin and its start-state flag
(design 19.46, "A condition")."""


def _conditions(lines: Iterable[HealthLine]) -> list[tuple[_Condition, str]]:
    """The condition and the text of each group of `lines` (`health.grouped` and `health.texts`,
    in their order). The key of a build note is its condition too, so a build note of a side
    trim that the base trim has is not new."""
    found = tuple(lines)
    return [((group.line.kind, group.line.subject, group.line.origin, group.line.start_state),
             text) for group, text in zip(grouped(found), texts(found), strict=True)]


def _ratio(output: str, parameter: str) -> str:
    """The unit of a derivative: the unit of the output over the unit of the parameter."""
    if not parameter:
        return f"{output} per unit" if output else "per unit"
    return f"{output or '1'}/{parameter}"


type _Side = tuple[Loaded, str]
"""One load of the craft file and a text of its values (for the note of an error)."""


def sensitivity(path: str | os.PathLike[str], of: Sequence[str], to: Sequence[str], *,
                trim: TrimCase, store: Store | None = None, device: str | None = None,
                params: str | Mapping[str, float] | None = None,
                fractions: tuple[float, float] = FRACTIONS) -> Sensitivity:
    """The derivatives of the outputs `of` of the trim `trim` of the craft file `path` to its
    parameters `to`, by central differences with the two steps `fractions` of the range of
    each parameter (module docstring: the algorithm, the store, the count and the refusals)."""
    site = caller_site()
    outputs = _names("of", of, site)
    names = _names("to", to, site)
    check_type(OWNER, "trim", trim, TrimCase, site)
    if store is not None:
        check_type(OWNER, "store", store, Store, site)
    pair = _fractions(fractions, site)
    base = load(path, params=params)
    _solve_of(base, site)
    asked = {each.name: each for each in base.params}
    _check_asked(names, asked, base, site)
    _check_names(outputs, base.craft, trim, site)
    values = {name: each.value for name, each in asked.items()}
    steps = {name: (pair[0] * (asked[name].high - asked[name].low),
                    pair[1] * (asked[name].high - asked[name].low)) for name in names}
    for name in names:
        for fraction, step in zip(pair, steps[name], strict=True):
            _check_range(asked[name], fraction, step, site)
    base_ids = _trim_ids(base, site)
    sides: dict[str, list[tuple[_Side, _Side]]] = {}
    for name in names:
        v = asked[name].value
        sides[name] = []
        for fraction, step in zip(pair, steps[name], strict=True):
            both: list[_Side] = []
            for value, word in ((v + step, "plus"), (v - step, "minus")):
                loaded = load(path, params={**values, name: value})
                if _trim_ids(loaded, site) == base_ids:
                    raise _no_id_moved(path, values, base_ids, asked[name], fraction, step, value,
                                       word, site)
                both.append((loaded, f"{name}={value!r}"))
            sides[name].append((both[0], both[1]))
    kept = Store() if store is None else store
    base_values, units, lines = _outputs((base, "the base values"), outputs, trim, kept, device,
                                         site, check=True)
    health: dict[str, tuple[HealthLine, ...]] = {BASE: lines}
    derivatives: dict[str, dict[str, tuple[float, float]]] = {out: {} for out in outputs}
    for name in names:
        found: list[dict[str, float]] = []
        for (plus, minus), fraction, step in zip(sides[name], pair, steps[name], strict=True):
            up, _, health[side_label(name, fraction, +1)] = _outputs(
                plus, outputs, trim, kept, device, site, check=False)
            down, _, health[side_label(name, fraction, -1)] = _outputs(
                minus, outputs, trim, kept, device, site, check=False)
            found.append({out: (up[out] - down[out]) / (2.0 * step) for out in outputs})
        for out in outputs:
            derivatives[out][name] = (found[0][out], found[1][out])
    return Sensitivity(outputs, names, pair, steps, base_values, derivatives, units,
                       {name: values[name] for name in names}, health, path=str(path), trim=trim,
                       set_name=base.set_name)


def _names(label: str, given: object, site: str) -> tuple[str, ...]:
    """`given` (a list or a tuple of names) as a tuple; refuse a text, an empty list, a name
    that is not a text and a name given two times."""
    if not isinstance(given, list | tuple):
        raise refused(OWNER, f"{label}={given!r} is a {type(given).__name__}; give a list or a "
                      "tuple of names", site, field=label)
    items = cast(Sequence[object], given)
    if not items:
        raise refused(OWNER, f"{label} is empty; give one name or more", site, field=label)
    bad = [item for item in items if not isinstance(item, str) or not item]
    if bad:
        raise refused(OWNER, f"{label}: {bad[0]!r} is not a name; give texts", site, field=label)
    names = cast(Sequence[str], items)
    twice = sorted({name for name in names if names.count(name) > 1})
    if twice:
        raise refused(OWNER, f"{label} gives {', '.join(map(repr, twice))} two times; give each "
                      "name one time", site, field=label, names=twice)
    return tuple(names)


def _fractions(given: object, site: str) -> tuple[float, float]:
    """The two fractions of the steps: two finite numbers above 0, the first below the second."""
    items = cast(Sequence[object], given) if isinstance(given, list | tuple) else ()
    if len(items) != 2 or not all(is_real(item) for item in items):
        raise refused(OWNER, f"fractions={given!r}; give two numbers, the small fraction of the "
                      "range first (for example (0.01, 0.02))", site, field="fractions")
    small, large = (float(cast(float, item)) for item in items)
    if not (math.isfinite(small) and math.isfinite(large) and 0.0 < small < large):
        raise refused(OWNER, f"fractions={given!r}; give two finite numbers above 0, the small "
                      "fraction of the range first (for example (0.01, 0.02))", site,
                      field="fractions")
    return small, large


def _solve_of(loaded: Loaded, site: str) -> Solve:
    """The solve of a load of the craft file; refuse a file with no `solve(p)`."""
    if loaded.solve is None:
        raise refused(OWNER, f"the craft file {loaded.path} has no solve(p); a trim needs the "
                      "solve settings: give `def solve(p: hs.Params) -> hs.Solve`", site,
                      field="path", path=str(loaded.path))
    return loaded.solve


def _check_asked(names: Sequence[str], asked: Mapping[str, Parameter], base: Loaded,
                 site: str) -> None:
    """Refuse a name of `to` that the craft file does not ask."""
    unknown = [name for name in names if name not in asked]
    if unknown:
        known = list(asked)
        near = [nearest(name, known) for name in unknown]
        shown = ", ".join(f"{name!r}" + ("" if hint is None else f" (did you mean {hint!r}?)")
                          for name, hint in zip(unknown, near, strict=True))
        raise UnknownKeys(
            f"{OWNER}: to names the parameter(s) {shown} that the craft file {base.path} does "
            f"not ask; its parameters are {', '.join(map(repr, known)) or 'none'}, declared at "
            f"{site}",
            data={"owner": OWNER, "field": "to", "unknown": unknown, "nearest": near,
                  "known": known, "site": site})


def _check_range(parameter: Parameter, fraction: float, step: float, site: str) -> None:
    """Refuse a step that goes outside the range of the parameter from its base value."""
    v, low, high = parameter.value, parameter.low, parameter.high
    if v + step <= high and v - step >= low:
        return
    where = (f"{v + step!r} is above {high:g}" if v + step > high
             else f"{v - step!r} is below {low:g}")
    raise refused(OWNER, f"the step {step:g} of the parameter {parameter.name!r} (fraction "
                  f"{fraction:g} of its range {low:g} to {high:g}) goes outside the range from "
                  f"the base value {v!r}: {where}; give a smaller fraction, or a base value "
                  "farther from the limit", site, field="fractions", parameter=parameter.name,
                  step=step, value=v, low=low, high=high)


def _trim_ids(loaded: Loaded, site: str) -> tuple[str, ...]:
    """The ids of a load that the key of a kept trim holds and that a step must move: the layers
    `TRIM_LAYERS` of the craft and the mesh, flow and viscous ids of the solve (the settings as
    the file gives them; `tables="kept"` stays a setting). The ids of `simulator.TRIM_IDS` but
    the engine, the platform and the code id, which a parameter does not move."""
    ids = loaded.craft.ids
    solve = _solve_of(loaded, site)
    return (*(getattr(ids, name) for name in TRIM_LAYERS), solve.mesh_id, solve.flow_id,
            solve.viscous_id)


def _no_id_moved(path: str | os.PathLike[str], values: Mapping[str, float],
                 base_ids: tuple[str, ...], parameter: Parameter, fraction: float, step: float,
                 value: float, side: str, site: str) -> HsError:
    """The refusal of a step that moves no id that a trim reads, with its cause (module
    docstring): the craft file is loaded at `low` and at `high` of the parameter (no mesh, no
    build). When the ids that a trim reads are those of the base at the two ends of the range,
    the parameter moves nothing that a trim reads (a parameter that moves an id only inside its
    range is not found); else the step is below the 9th digit of an id."""
    name = parameter.name
    ends = [load(path, params={**values, name: end}) for end in (parameter.low, parameter.high)]
    trim_ids = ", ".join(TRIM_LAYERS)
    if all(_trim_ids(end, site) == base_ids for end in ends):
        low_ids, high_ids = (end.craft.ids for end in ends)
        moved = [layer for layer in CraftIds._fields
                 if layer not in (*TRIM_LAYERS, "whole")
                 and getattr(low_ids, layer) != getattr(high_ids, layer)]
        what = (f"it moves the {', '.join(moved)} id{'s' if len(moved) > 1 else ''} only"
                if moved else "it moves no id of the craft and of the solve")
        return refused(
            OWNER,
            f"the parameter {name!r} moves nothing that a trim reads: at the two ends of its "
            f"range ({parameter.low:g} and {parameter.high:g}) the layer ids ({trim_ids}) and "
            f"the solve ids (mesh, flow, viscous) are those of the base value; {what}. A trim "
            "then reads nothing that the parameter moves, and its derivative is 0 for each "
            "output; remove it from `to`",
            site, field="to", parameter=name, moved=moved)
    return refused(
        OWNER,
        f"the step {step:g} of the parameter {name!r} (fraction {fraction:g} of its range "
        f"{parameter.low:g} to {parameter.high:g}) moves no id that a trim reads: at "
        f"{name}={value!r} (the {side} side) the layer ids ({trim_ids}) and the solve ids "
        f"(mesh, flow, viscous) are those of the base value {parameter.value!r}. The step is "
        "below the 9th significant digit of the value: an id holds 9 significant digits, so the "
        "kept trim of the base would be read for this side and the derivative would be 0 with no "
        "message; give a larger fraction",
        site, field="fractions", parameter=name, step=step, value=value)


def _outputs(side: _Side, outputs: Sequence[str], case: TrimCase, store: Store,
             device: str | None, site: str, *, check: bool
             ) -> tuple[dict[str, float], dict[str, str], tuple[HealthLine, ...]]:
    """The outputs, their units and the health lines of the trim of `case` for one load of the
    craft file: the mesh and the simulator with `store`, the trim, the values as floats. The
    trim and the mesh are dropped before the return, also on an error (the GPU is shared).
    `check`: refuse an output that is not a free output of this trim (module docstring)."""
    loaded, label = side
    craft, solve = loaded.craft, _solve_of(loaded, site)
    made: Mesh | None = None
    sim: Simulator | None = None
    problem: TrimProblem | None = None
    solved: Trim | None = None
    try:
        try:
            made = mesh(craft, solve, store=store)
            sim = build(craft, made, solve, device=device, store=store)
            problem = sim.trim_problem(motion=case.motion, ties=case.ties)
            solved = problem.solve(case.pins, guess=case.guess)
        except HsError as error:
            error.add_note(f"{OWNER}: the mesh, the build or the trim of the craft file "
                           f"{loaded.path} at {label}")
            raise
        by_name: dict[str, Handle] = {handle.name: handle for handle in solved.values}
        if check:
            _check_outputs(outputs, by_name, _pinned(solved.roles, case.ties),
                           {row.name for row in problem.solved_rows}, case, site)
        values = {name: (solved.row_left(_ROWS[name]) if name in _ROWS
                         else solved[by_name[name]]) for name in outputs}
        units = {name: (_ROWS[name].unit if name in _ROWS else by_name[name].unit) or ""
                 for name in outputs}
        lines = solved.health_lines
    finally:
        del solved, problem, sim, made
        gc.collect()
    return values, units, lines


def _pinned(roles: Mapping[Handle, Role], ties: Mapping[Control, Control]) -> dict[str, str]:
    """The name of each value of a trim that its case pins, with how the case pins it: a pin
    (also a pin with no effect), or a tie to a pinned command. A command tied to a solved
    command is not pinned: it has the value and the derivative of its master."""
    pinned = {handle.name: "pins" for handle, role in roles.items()
              if role in (ROLE_PINNED, ROLE_NO_EFFECT)}
    pinned |= {a.name: f"ties to the pinned command {b.name!r}" for a, b in ties.items()
               if b.name in pinned}
    return pinned


def _known_outputs(craft: Craft, case: TrimCase) -> list[str]:
    """Each name that an output of a trim of `craft` for `case` can have: the flight
    quantities, the commands of the craft, the handles of the case and the rows of `hs.rows`.
    A trim holds no signal: the angle of a joint or a flap and the speed of a propeller are
    their commands. The trim gives fewer (`_check_outputs`)."""
    names = {entry.command.name: None for entry in command_map_of(craft)}
    handles = (*case.pins, *case.guess, *case.ties, *case.ties.values())
    names |= {handle.name: None for handle in (*_FLIGHT, *handles)}
    return [*names, *_ROWS]


def _commands_of_signals(craft: Craft) -> dict[str, str]:
    """The text of the signal of each thing of `craft` that a command drives (`"rake.angle"`,
    `"prop.speed"`) to the name of that command, which a trim gives in its place."""
    return {str(thing.speed if isinstance(thing, Propeller) else thing.angle): entry.command.name
            for entry in command_map_of(craft) for thing in entry.things}


def _check_names(outputs: Sequence[str], craft: Craft, case: TrimCase, site: str) -> None:
    """Refuse a name of `of` that no trim of `craft` can give (`_known_outputs`), before any
    mesh or build. For the signal of a thing the hint is the command of the thing."""
    known = _known_outputs(craft, case)
    unknown = [name for name in outputs if name not in known]
    if unknown:
        commands = _commands_of_signals(craft)
        near = [commands.get(name) or nearest(name, known) for name in unknown]
        shown = ", ".join(f"{name!r}" + ("" if hint is None else f" (did you mean {hint!r}?)")
                          for name, hint in zip(unknown, near, strict=True))
        raise UnknownKeys(
            f"{OWNER}: of names {shown}, which no trim of the craft {craft.name!r} gives; an "
            "output is a flight quantity or a command of the craft (the angle of a joint or a "
            "flap and the speed of a propeller are their commands), or a row "
            f"({', '.join(_ROWS)}), declared at {site}",
            data={"owner": OWNER, "field": "of", "unknown": unknown, "nearest": near,
                  "known": known, "site": site})


def _check_outputs(outputs: Sequence[str], by_name: Mapping[str, Handle],
                   pinned: Mapping[str, str], solved_rows: set[str], case: TrimCase,
                   site: str) -> None:
    """Refuse a pinned value (`pinned`: each name with how the case pins it), a solved row and
    a name that is not an output of the trim."""
    free = [name for name in by_name if name not in pinned]
    rows = [name for name in _ROWS if name not in solved_rows]
    known = [*free, *rows]
    text = (f"the outputs of this trim are the values {', '.join(free)} and the rows "
            f"{', '.join(rows)}")
    for name in outputs:
        if name in pinned:
            raise refused(OWNER, f"of names {name!r}, which the trim case {pinned[name]} "
                          f"({case.label}): its derivative is 0 by definition; {text}", site,
                          field="of", output=name, known=known)
        if name in solved_rows:
            raise refused(OWNER, f"of names the row {name!r}, which the trim solves: the trim "
                          f"holds it within its tolerance, so its derivative is 0 by definition; "
                          f"{text}", site, field="of", output=name, known=known)
        if name not in by_name and name not in _ROWS:
            hint = nearest(name, known)
            shown = "" if hint is None else f" (did you mean {hint!r}?)"
            raise UnknownKeys(f"{OWNER}: of names {name!r}, which is not an output of the "
                              f"trim{shown}; {text}",
                              data={"owner": OWNER, "field": "of", "unknown": [name],
                                    "nearest": [hint], "known": known})
