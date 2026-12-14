"""The kept trim, the kept linear model and the kept result of a prescribed case (design 6.7).

A simulator that has a store (`hs.build(..., store=)`) keeps each trim that it makes
in the store, kind `TRIM_KIND`, under the key `trim_key(made_by, case)`: the ids of what the trim
reads (`Trim.made_by`: the layers of the craft that a trim reads, the three ids of the solve,
the engine, the platform and the code id) and the document of its case (`TrimCase.document()`).
A solve of the same case reads it back and makes no step (`TrimProblem.solve`). A simulator with
no store keeps nothing and reads nothing.

What is kept: the solution, the loads and the settled state of the flow.

- The arrays hold each float of the trim at full precision: the values, the straight-wake
  values, the joint and flap angles, the propeller speeds, the buoyancy of each part, the
  thrust, the weight and the buoyancy with their points, the conditioning, `nu`, the rows left,
  the tolerances, and the flow state of the engine (`host_state` of the engine; the names start
  with `FLOW`).
- The record holds the plain fields: the text of each handle with its kind
  (`"quantity:pitch"`, `"control:rake_cmd"`, `"signal:rake.angle"`) and its role, the weakest
  unknown, the count of steps and corrections, the fall back, the health lines (the key
  `health_lines`: `HealthLine.document()` of each line, design 19.46, D6), the names of the
  parts with a buoyancy, a flag for a buoyancy point of None, and the record of the flow state.
  Its only floats are the numbers of the health lines (a float, the text `"inf"` or `"-inf"`, or
  None); it has no field that changes from run to run (no time, no step time, no device
  name): two processes that keep one key write equal arrays and an equal record. The files are
  not equal byte for byte: the store adds the entry with its time (`made_at`) to the `.json`,
  and the `.npz` holds the time of each zip member.

A trim read back (`trim_from`) is a trim of the problem that asks:

- each handle is the object of that call: a pin and a tie of the case that asks, a free
  unknown of `TrimProblem.candidates`, a flight quantity of `hs.flight`, a joint, flap or
  propeller signal of the command map of the craft (the objects of a solve; never a handle made
  from text);
- `case` is the case of the call, `made_by` the ids of the problem;
- `values`, `roles` and `straight_wake` are in the order of a solve of that call: the pins in
  the order of the case, the free unknowns, the tied commands in the order of the ties, then
  the derived flight quantities. Two cases with their pins or their ties in two orders have one
  key (the document sorts them);
- the flow state is a new state of the engine of the problem (`state_from_host`) with the
  bits of the state that was kept.

A trim of another simulator with the same ids (`made_by`) is adopted (`adopted`):
the simulator makes it again on its own problem, with the flow state moved through
`host_state` and `state_from_host`.

The linear model of a trim (`sim.linear_model`) is kept, kind `LINEAR_KIND`, under the key of
its trim: the arrays `a`, `b` and `eigenvalues`, and a record of the texts of the
states and of the inputs and of the documents of the health lines (`health_lines`). A model read
back (`linear_from`) has the handles of the craft that asks and the `made_by` of its trim.

A kept trim and a kept linear model read their health lines with `HealthLine.from_document`: a
kept record of before the records has no key `health_lines` and counts as not kept
(`_read_back`).

The result of a prescribed case (`sim.prescribed`) is kept, kind `CASE_KIND`, under
`case_key(made_by, document)`: the ids of the result and the document of the case at full
precision. The arrays and the record are those of `case.result.result_arrays`; a
result read back (`result_from`) has the parts of the craft that asks. The record holds the
health lines of the result as records (`HealthLine.document()` of each line, design 19.46, D6),
and the read makes them again (`HealthLine.from_document`): a kept record of before the records
has no key `health_lines` and counts as not kept (`_read_back`). A captive result is not
kept.

A kept file of the right form that does not give a whole result (a field or an array that is
missing, a text that names no handle) counts as not kept, as a broken file does in the store
(`_read_back`): the result is made again and kept in its place. Only a fault of this code can
make such a file, because the code id is in each key.

This module does no physics: a kept result is the result of the code of today, read back.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Callable, Mapping
from typing import TYPE_CHECKING, Any, Final, cast

import numpy as np
from numpy.typing import NDArray

from hydrosandbox.case.result import Result, result_arrays, result_from
from hydrosandbox.definition.craft import Craft, command_map_of
from hydrosandbox.definition.parts import Propeller
from hydrosandbox.flight import FlightQuantities
from hydrosandbox.handles import Control, Handle, Quantity, Signal
from hydrosandbox.health import HealthLine
from hydrosandbox.sim.linear import LinearModel
from hydrosandbox.sim.trim import (
    ROLE_DERIVED,
    ROLE_SOLVED,
    Trim,
    TrimCase,
    TrimProblem,
    context_of,
    flow_state_of,
    private_fields_of,
    problem_of,
)
from hydrosandbox.store import Store, key_of

if TYPE_CHECKING:
    from hydrosandbox.sim.trim import Role

TRIM_KIND: Final = "trim"
"""The kind of a kept trim in a store (`hs.store.ON_DISK`, `hs.store.NEW_KINDS`)."""

FLOW: Final = "flow_"
"""The start of the name of each array of the flow state in the arrays of a kept trim."""

_FLIGHT: Final = tuple(q for q in vars(FlightQuantities).values() if isinstance(q, Quantity))


def trim_key(made_by: Mapping[str, str], case: TrimCase) -> str:
    """The key of a kept trim: `key_of(TRIM_KIND, made_by, case.document())`.

    `made_by` holds each id that a trim reads (`simulator.TRIM_IDS`): the layers of the craft
    but the actuation and the sensors (design 6.7), the mesh, flow and viscous ids of the solve,
    the engine, the platform and the code id. The case document holds the motion, the pins,
    the ties and the guess at full precision.

    Stated limits of the key:

    - The layer and solve ids hold 9 significant digits: an edit below the 9th digit gives the
      key of before.
    - The platform of the reference engine is `"numpy <version>"`. It does not hold the count of
      OpenBLAS threads, the build of BLAS and LAPACK or the SIMD path of the CPU. The last bits
      of a reference trim change with the thread count (measured: 153 to 158 flight values of
      one craft differ between 1 and 24 threads). So a kept reference trim, linear model or
      case result that is read at another thread count, or on another machine with one numpy
      version, has other last bits than a cold run, and `hs.status` says "current".
    - The platform of Warp is the GPU name, the driver and the Warp version. With no
      `nvidia-smi` the driver is `"unknown"`: two drivers then give one key. The device name
      (`"cuda:0"`) is not in it: two GPUs of one model give one key.
    """
    return key_of(TRIM_KIND, dict(made_by), case.document())


def _text(handle: Handle) -> str:
    """The text of a handle with its kind: `"quantity:pitch"`, `"control:rake_cmd"`,
    `"signal:rake.angle"`. The unit is not in it."""
    if isinstance(handle, Quantity):
        return f"quantity:{handle.name}"
    if isinstance(handle, Control):
        return f"control:{handle.name}"
    return f"signal:{handle}"


def _floats(values: Any) -> NDArray[np.float64]:
    return np.array([float(v) for v in values], dtype=np.float64)


def _one(value: float) -> NDArray[np.float64]:
    return np.array(value, dtype=np.float64)


def trim_arrays(trim: Trim) -> tuple[dict[str, NDArray[Any]], dict[str, Any]]:
    """The arrays and the record of `trim` (module docstring). The flow state is read with
    `host_state` of the engine of the problem of the trim."""
    engine = context_of(problem_of(trim)).engine
    flow_arrays, flow_record = engine.host_state(flow_state_of(trim))
    rows_left, tolerance, buoyancy_of = private_fields_of(trim)
    buoyancy = dict(buoyancy_of)
    arrays: dict[str, NDArray[Any]] = {
        "values": _floats(trim.values.values()),
        "straight_wake": _floats(trim.straight_wake.values()),
        "angles": _floats(trim.angles.values()),
        "speeds": _floats(trim.speeds.values()),
        "buoyancy_of": _floats(buoyancy.values()),
        "thrust_needed_n": _one(trim.thrust_needed_n),
        "weight_n": _one(trim.weight_n),
        "weight_at_m": trim.weight_at_m,
        "buoyancy_n": _one(trim.buoyancy_n),
        "conditioning": _one(trim.conditioning),
        "nu": trim.nu,
        "rows_left": rows_left,
        "tolerance": tolerance,
    }
    if trim.buoyancy_at_m is not None:
        arrays["buoyancy_at_m"] = trim.buoyancy_at_m
    arrays.update({FLOW + name: array for name, array in flow_arrays.items()})
    record: dict[str, Any] = {
        "values": [[_text(h), trim.roles[h]] for h in trim.values],
        "straight_wake": [_text(h) for h in trim.straight_wake],
        "angles": [_text(h) for h in trim.angles],
        "speeds": [_text(h) for h in trim.speeds],
        "weakest": _text(trim.weakest),
        "steps": int(trim.steps),
        "corrections": int(trim.corrections),
        "fall_back": bool(trim.fall_back),
        "health_lines": [line.document() for line in trim.health_lines],
        "buoyancy_of": list(buoyancy),
        "buoyancy_at": trim.buoyancy_at_m is not None,
        "flow": flow_record,
    }
    return arrays, record


def _handles(problem: TrimProblem, case: TrimCase) -> dict[str, Handle]:
    """The handle object of each text that a trim of `problem` for `case` holds (module
    docstring): the pins of the case, the tied commands of the problem, its candidates, the
    flight quantities, then the joint, flap and propeller signals of the command map."""
    found: dict[str, Handle] = {}
    for handle in (*case.pins, *problem.ties, *problem.candidates, *_FLIGHT):
        found.setdefault(_text(handle), handle)
    for entry in command_map_of(context_of(problem).craft):
        for thing in entry.things:
            signal: Signal = thing.speed if isinstance(thing, Propeller) else thing.angle
            found.setdefault(_text(signal), signal)
    return found


def _signal(handle: Handle) -> Signal:
    """`handle` as a `Signal` (a kept angle or speed names a signal)."""
    if not isinstance(handle, Signal):
        raise TypeError(f"a kept trim: {handle!r} is not a signal")
    return handle


def _ordered(first: list[Handle], rest: list[Handle], whole: int) -> list[Handle]:
    """The handles of `first`, then those of `rest`, each one time. A count that is not `whole`
    raises `ValueError`: the kept file does not give a whole trim (`_read_back` makes it a
    miss)."""
    out = list(dict.fromkeys((*first, *rest)))
    if len(out) != whole:
        raise ValueError(f"a kept trim: the handles {out} are not the {whole} handles kept")
    return out


def trim_from(arrays: Mapping[str, NDArray[Any]], record: Mapping[str, Any],
              problem: TrimProblem, case: TrimCase) -> Trim:
    """The trim of `problem` for `case` from the arrays and the record of a kept trim (module
    docstring). The caller read them under the key of the ids of `problem` and of `case`."""
    context = context_of(problem)
    handles = _handles(problem, case)
    texts = [str(text) for text, _ in record["values"]]
    value_of = dict(zip(texts, (float(v) for v in arrays["values"]), strict=True))
    role_of: dict[str, Role] = {str(text): role for text, role in record["values"]}
    kept = [handles[text] for text in texts]
    order = _ordered(
        [*case.pins, *(h for h in kept if role_of[_text(h)] == ROLE_SOLVED), *problem.ties],
        [h for h in kept if role_of[_text(h)] == ROLE_DERIVED], len(kept))
    wake_texts = [str(text) for text in record["straight_wake"]]
    wake_of = dict(zip(wake_texts, (float(v) for v in arrays["straight_wake"]), strict=True))
    wake = _ordered(list(case.pins), [handles[text] for text in wake_texts], len(wake_texts))

    def signals(name: str) -> dict[Signal, float]:
        return {_signal(handles[str(text)]): float(value)
                for text, value in zip(record[name], arrays[name], strict=True)}

    buoyancy_at = arrays["buoyancy_at_m"] if record["buoyancy_at"] else None
    flow = {name.removeprefix(FLOW): array for name, array in arrays.items()
            if name.startswith(FLOW)}
    return Trim(
        values={h: value_of[_text(h)] for h in order},
        roles={h: role_of[_text(h)] for h in order},
        thrust_needed_n=float(arrays["thrust_needed_n"]),
        weight_n=float(arrays["weight_n"]),
        weight_at_m=arrays["weight_at_m"],
        buoyancy_n=float(arrays["buoyancy_n"]),
        buoyancy_at_m=buoyancy_at,
        conditioning=float(arrays["conditioning"]),
        weakest=handles[str(record["weakest"])],
        steps=int(record["steps"]),
        corrections=int(record["corrections"]),
        fall_back=bool(record["fall_back"]),
        straight_wake={h: wake_of[_text(h)] for h in wake},
        health_lines=tuple(HealthLine.from_document(line) for line in record["health_lines"]),
        made_by=dict(context.made_by),
        nu=arrays["nu"],
        angles=signals("angles"),
        speeds=signals("speeds"),
        case=case,
        _rows_left=arrays["rows_left"],
        _tolerance=arrays["tolerance"],
        _buoyancy_of={str(name): float(value) for name, value in zip(
            record["buoyancy_of"], arrays["buoyancy_of"], strict=True)},
        _flow_state=context.engine.state_from_host(flow, record["flow"]),
        _problem=problem,
    )


def _read_back[T](read: Callable[[], T]) -> T | None:
    """`read()`, or None when the kept arrays and record do not give a whole result (module
    docstring): a missing name (`KeyError`), a value of a wrong type or form (`TypeError`,
    `ValueError`, `IndexError`)."""
    try:
        return read()
    except (KeyError, TypeError, ValueError, IndexError):
        return None


def kept_trim(problem: TrimProblem, case: TrimCase) -> Trim | None:
    """The kept trim of `problem` for `case` in the store of its simulator, read back
    (`trim_from`), or None: no store, no kept trim of this key, or a kept file that
    does not give a whole trim (module docstring)."""
    context = context_of(problem)
    if context.store is None:
        return None
    kept = context.store.get(TRIM_KIND, trim_key(context.made_by, case))
    if kept is None:
        return None
    return _read_back(lambda: trim_from(kept.arrays, kept.record, problem, case))


def keep_trim(trim: Trim) -> None:
    """Keep `trim` in the store of the simulator of its problem (nothing with no store), with
    its entry: the craft name, the label of its case and its `made_by`. The store keeps nothing
    for the code id `"no-source"`."""
    context = context_of(problem_of(trim))
    if context.store is None:
        return
    arrays, record = trim_arrays(trim)
    context.store.put(TRIM_KIND, trim_key(trim.made_by, trim.case), arrays, record,
                      craft=context.craft.name, label=trim.case.label,
                      made_by=dict(trim.made_by))


def adopted(trim: Trim, problem: TrimProblem) -> Trim:
    """`trim` made again on `problem`, a problem of another simulator with the same ids (the
    caller checked the ids): the same fields, and a new flow state of the engine of
    `problem` with the bits of the state of `trim` (`host_state` of the engine of `trim`, then
    `state_from_host`). The trim of before does not change.

    The new trim keeps the handle objects of `trim` (its values, roles, angles, speeds, weakest
    unknown and case): they are equal to those of `problem`, because the ids are equal. A trim
    read back from a store has the handles of the call that asks. Each call makes a new trim and
    moves a copy of the flow state through the host (about 1 ms on the MiniPOC); nothing is
    cached."""
    other = context_of(problem_of(trim)).engine
    state = context_of(problem).engine.state_from_host(*other.host_state(flow_state_of(trim)))
    return dataclasses.replace(trim, _problem=problem, _flow_state=state)


# The kept linear model and the kept result of a prescribed case.


LINEAR_KIND: Final = "linear_model"
"""The kind of a kept linear model in a store. Its key is the key of its trim (`trim_key`):
a linear model reads the trim and no law of an actuator, so a simulator with
another time constant of an actuator gets the kept model (one model for each trim)."""

CASE_KIND: Final = "case_result"
"""The kind of a kept result of a prescribed case in a store (`sim.prescribed`).
The result of a captive case is not kept (it takes a few ms)."""


def _input_text(item: Signal | tuple[Signal, ...]) -> str | list[str]:
    """The record of one input of a linear model: the text of its signal, or the list of the
    texts of the signals of a command of several things."""
    if isinstance(item, tuple):
        return [_text(signal) for signal in item]
    return _text(item)


def linear_arrays(model: LinearModel) -> tuple[dict[str, NDArray[Any]], dict[str, Any]]:
    """The arrays and the record of `model`: the arrays `a`, `b` and `eigenvalues` (complex) at
    full precision; the record holds the texts of the states and of the inputs (a list of texts
    for a command of several things) and the document of each health line (`health_lines`).
    `made_by` is the `made_by` of the trim that asks (the key holds it)."""
    arrays: dict[str, NDArray[Any]] = {"a": model.a, "b": model.b,
                                       "eigenvalues": model.eigenvalues}
    record: dict[str, Any] = {
        "states": [_text(state) for state in model.states],
        "inputs": [_input_text(item) for item in model.inputs],
        "health_lines": [line.document() for line in model.health_lines],
    }
    return arrays, record


def linear_from(arrays: Mapping[str, NDArray[Any]], record: Mapping[str, Any],
                trim: Trim) -> LinearModel:
    """The linear model of `trim` from the arrays and the record of a kept model. Each state is
    the quantity of `hs.flight`, each input the signal (or the tuple of signals) of the command
    map of the craft of the problem of `trim`: the handles of the simulator that asks."""
    flight = {_text(quantity): quantity for quantity in _FLIGHT}
    signals: dict[str, Signal] = {}
    for entry in command_map_of(context_of(problem_of(trim)).craft):
        for thing in entry.things:
            signal: Signal = thing.speed if isinstance(thing, Propeller) else thing.angle
            signals[_text(signal)] = signal

    def item(text: Any) -> Signal | tuple[Signal, ...]:
        if isinstance(text, list):
            return tuple(signals[str(one)] for one in cast(list[Any], text))
        return signals[str(text)]

    return LinearModel(
        states=tuple(flight[str(text)] for text in record["states"]),
        inputs=tuple(item(text) for text in record["inputs"]),
        a=arrays["a"],
        b=arrays["b"],
        eigenvalues=arrays["eigenvalues"],
        made_by=dict(trim.made_by),
        health_lines=tuple(HealthLine.from_document(line) for line in record["health_lines"]),
    )


def kept_linear(store: Store | None, trim: Trim) -> LinearModel | None:
    """The kept linear model of `trim` in `store`, read back (`linear_from`), or None: no store,
    no kept model of the key of `trim`, or a kept file that does not give a
    whole model (module docstring)."""
    if store is None:
        return None
    kept = store.get(LINEAR_KIND, trim_key(trim.made_by, trim.case))
    if kept is None:
        return None
    return _read_back(lambda: linear_from(kept.arrays, kept.record, trim))


def keep_linear(store: Store | None, trim: Trim, model: LinearModel) -> None:
    """Keep `model`, the linear model of `trim`, in `store` (nothing with no store) under the
    key of `trim`, with its entry: the craft name, the label `"linear model of <label of the
    case of the trim>"` and the `made_by` of the trim. Nothing is kept for the code id
    `"no-source"` (the store)."""
    if store is None:
        return
    arrays, record = linear_arrays(model)
    store.put(LINEAR_KIND, trim_key(trim.made_by, trim.case), arrays, record,
              craft=context_of(problem_of(trim)).craft.name,
              label=f"linear model of {trim.case.label}", made_by=dict(trim.made_by))


def _without_site(value: Any) -> Any:
    """`value` (plain data) with no `declared_at` at any depth: the site of a declaration is not
    an input of a result (`hs.identity` leaves it out too)."""
    if isinstance(value, Mapping):
        return {str(k): _without_site(v) for k, v in cast(Mapping[str, Any], value).items()
                if k != "declared_at"}
    if isinstance(value, list | tuple):
        return [_without_site(v) for v in cast(list[Any], value)]
    return value


def case_key(made_by: Mapping[str, str], document: Mapping[str, Any]) -> str:
    """The key of a kept result of a prescribed case: `key_of(CASE_KIND, made_by, document)`.

    `made_by` holds the ids of the result (`simulator.RESULT_IDS`): the layers of the craft that
    a case reads, the three ids of the solve, the identity of the case, the engine, the platform
    and the code id. `document` is the document of the case (`to_document`; the
    simulator gives it), taken with no `declared_at` at any depth: each float at full
    precision. So two cases that differ below the 9th digit (one `made_by["case"]`) have two
    keys, and one case declared at two lines has one key.

    Give the document of the case (`project.document.to_document(case)`), not the case: this
    module may not import `project.document` (the layer rule), and `key_of` refuses a case
    object.
    `trim_key` takes the `TrimCase` itself.

    Stated limits: the limits of `trim_key` (the 9 digits of the layer and solve ids; the
    platform texts, with no count of OpenBLAS threads). The constructors of a case make each
    number a float, so 6 and 6.0 give one key."""
    return key_of(CASE_KIND, dict(made_by), _without_site(document))


def kept_case(store: Store | None, made_by: Mapping[str, str], document: Mapping[str, Any],
              craft: Craft) -> Result | None:
    """The kept result of the case of `document` with the ids `made_by` in `store`, read back
    for `craft` (the craft of the simulator that asks: `result_from`), or None: no store, no kept
    result of this key, or a kept file that does not give a whole result (module
    docstring)."""
    if store is None:
        return None
    kept = store.get(CASE_KIND, case_key(made_by, document))
    if kept is None:
        return None
    return _read_back(lambda: result_from(kept.arrays, kept.record, craft))


def keep_case(store: Store | None, result: Result, document: Mapping[str, Any],
              craft: Craft) -> None:
    """Keep `result`, the result of the case of `document`, in `store` (nothing with no store)
    with its entry: the craft name, the label `"prescribed <duration_s> s, case <first 8 hex
    digits of the identity of the case>"` (a case has no name) and `result.made_by`. The centre
    of gravity is made here if it was not read (`result_arrays`). Nothing is kept for the code
    id `"no-source"` (the store)."""
    if store is None:
        return
    arrays, record = result_arrays(result)
    label = f"prescribed {float(document['duration_s']):g} s, case {result.made_by['case'][:8]}"
    store.put(CASE_KIND, case_key(result.made_by, document), arrays, record, craft=craft.name,
              label=label, made_by=dict(result.made_by))
