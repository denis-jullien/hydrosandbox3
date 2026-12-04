"""The kept trim (design 6.7; rulings Y3, Y16, Y17, Y18 and Y19 of stage 4).

A simulator that has a store (`hs.build(..., store=)`, ruling Y18) keeps each trim that it makes
in the store, kind `TRIM_KIND`, under the key `trim_key(made_by, case)`: the ids of what the trim
reads (`Trim.made_by`: the layers of the craft that a trim reads, the three ids of the solve,
the engine, the platform and the code id) and the document of its case (`TrimCase.document()`).
A solve of the same case reads it back and makes no step (`TrimProblem.solve`). A simulator with
no store keeps nothing and reads nothing.

What is kept (ruling Y3): the solution, the loads and the settled state of the flow.

- The arrays hold each float of the trim at full precision: the values, the straight-wake
  values, the joint and flap angles, the propeller speeds, the buoyancy of each part, the
  thrust, the weight and the buoyancy with their points, the conditioning, `nu`, the rows left,
  the tolerances, and the flow state of the engine (`host_state` of the engine; the names start
  with `FLOW`).
- The record holds the plain fields: the text of each handle with its kind
  (`"quantity:pitch"`, `"control:rake_cmd"`, `"signal:rake.angle"`) and its role, the weakest
  unknown, the count of steps and corrections, the fall back, the health texts, the names of the
  parts with a buoyancy, a flag for a buoyancy point of None, and the record of the flow state.
  It has no float and no field that changes from run to run (no time, no step time, no device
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

A trim of another simulator with the same ids (`made_by`) is adopted (ruling Y19, `adopted`):
the simulator makes it again on its own problem, with the flow state moved through
`host_state` and `state_from_host`. This module does no physics: a kept trim is the trim of the
code of today, read back.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, Final

import numpy as np
from numpy.typing import NDArray

from hydrosandbox.definition.craft import command_map_of
from hydrosandbox.definition.parts import Propeller
from hydrosandbox.flight import FlightQuantities
from hydrosandbox.handles import Control, Handle, Quantity, Signal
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
from hydrosandbox.store import key_of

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
    the engine, the platform (ruling Y17) and the code id. The case document holds the motion,
    the pins, the ties and the guess at full precision.

    Stated limits of the key:

    - The layer and solve ids hold 9 significant digits (ruling Y4): an edit below the 9th digit
      gives the key of before.
    - The platform of the reference engine is `"numpy <version>"`. It does not hold the build of
      BLAS and LAPACK or the SIMD path of the CPU: two machines with one numpy version can give
      other last bits, and one key.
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
        "health": list(trim.health),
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
    out = list(dict.fromkeys((*first, *rest)))
    if len(out) != whole:
        raise AssertionError(f"a kept trim: the handles {out} are not the {whole} handles kept")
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
        health=tuple(str(line) for line in record["health"]),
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


def kept_trim(problem: TrimProblem, case: TrimCase) -> Trim | None:
    """The kept trim of `problem` for `case` in the store of its simulator, read back
    (`trim_from`), or None: no store (ruling Y18) or no kept trim of this key."""
    context = context_of(problem)
    if context.store is None:
        return None
    kept = context.store.get(TRIM_KIND, trim_key(context.made_by, case))
    if kept is None:
        return None
    return trim_from(kept.arrays, kept.record, problem, case)


def keep_trim(trim: Trim) -> None:
    """Keep `trim` in the store of the simulator of its problem (nothing with no store), with
    its entry: the craft name, the label of its case and its `made_by`. The store keeps nothing
    for the code id `"no-source"` (ruling Y16)."""
    context = context_of(problem_of(trim))
    if context.store is None:
        return
    arrays, record = trim_arrays(trim)
    context.store.put(TRIM_KIND, trim_key(trim.made_by, trim.case), arrays, record,
                      craft=context.craft.name, label=trim.case.label,
                      made_by=dict(trim.made_by))


def adopted(trim: Trim, problem: TrimProblem) -> Trim:
    """`trim` made again on `problem`, a problem of another simulator with the same ids (ruling
    Y19; the caller checked the ids): the same fields, and a new flow state of the engine of
    `problem` with the bits of the state of `trim` (`host_state` of the engine of `trim`, then
    `state_from_host`). The trim of before does not change."""
    other = context_of(problem_of(trim)).engine
    state = context_of(problem).engine.state_from_host(*other.host_state(flow_state_of(trim)))
    return dataclasses.replace(trim, _problem=problem, _flow_state=state)
