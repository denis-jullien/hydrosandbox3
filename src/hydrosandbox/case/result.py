"""The result of a case: loads of each part, settled or in time, with what made them.

A result is a computed value: it compares and hashes by identity. Its arrays are read-only.
Forces in N, moments in N m about the body origin, body axes.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any

import numpy as np
from numpy.typing import ArrayLike, NDArray

from hydrosandbox._site import caller_site
from hydrosandbox.definition.parts import Foil, LiftingPart, Strut
from hydrosandbox.errors import UnknownKeys, nearest


def _read_only(values: ArrayLike, dtype: type) -> NDArray[Any]:
    array = np.array(values, dtype=dtype)
    array.setflags(write=False)
    return array


@dataclass(frozen=True, eq=False)
class Fields:
    """The lattice and the wake of the last step, body axes. R rings, W wake rings.

    - `corners` (R, 4, 3), `gamma` (R,) in m^2/s, `ring_part` (R,): the index of the part of
      each ring in `part_names`.
    - `wake_corners` (W, 4, 3), `wake_gamma` (W,).

    For a settled result: the steady `gamma` and the straight wake rings (a captive case keeps a
    straight wake for each `Lattice.free_wake_m`). For a march: the wake rows of the state after
    the last step. With the free wake (`Lattice.free_wake_m` not None, design 19.31) these rows
    are after the free move of the last step, not the rows that the solve of that step used.
    """

    corners: NDArray[np.float64]
    gamma: NDArray[np.float64]
    ring_part: NDArray[np.int64]
    part_names: tuple[str, ...]
    wake_corners: NDArray[np.float64]
    wake_gamma: NDArray[np.float64]

    def __post_init__(self) -> None:
        for name in ("corners", "gamma", "wake_corners", "wake_gamma"):
            object.__setattr__(self, name, _read_only(getattr(self, name), np.float64))
        object.__setattr__(self, "ring_part", _read_only(self.ring_part, np.int64))


@dataclass(frozen=True, eq=False)
class PartLoads:
    """The loads of one part: `part`, the lifting part of the vessel of the simulator;
    `wrench_body` (6,) settled or (K, 6) in time; `strip_force_n` (strips, 3) or (K, strips, 3),
    the strips of the part in the order of the lattice."""

    part: LiftingPart = field(repr=False)
    wrench_body: NDArray[np.float64]
    strip_force_n: NDArray[np.float64]

    def __post_init__(self) -> None:
        for name in ("wrench_body", "strip_force_n"):
            object.__setattr__(self, name, _read_only(getattr(self, name), np.float64))


class LoadsView:
    """The loads of the parts of a result, by part."""

    def __init__(self, parts: Mapping[str, PartLoads]) -> None:
        self._parts = MappingProxyType(dict(parts))

    def of(self, part: LiftingPart) -> PartLoads:
        """The loads of `part`, a lifting part object of the vessel of the simulator (for
        example `vessel.parts.front_foil`). A part equal to it is the same key.

        Raise `UnknownKeys` for another key: a text, a part that is not a lifting part, a part
        with an unknown name, or a part with the name of a lifting part and another definition.
        The error gives the nearest name, the names of the lifting parts and the site of the
        call."""
        known = list(self._parts)
        lifting = isinstance(part, Foil | Strut)
        found = self._parts.get(part.name) if lifting else None
        if found is not None and found.part == part:
            return found
        site = caller_site()
        name = part if isinstance(part, str) else getattr(part, "name", None)
        key = name if isinstance(name, str) else repr(part)
        hint = nearest(key, known)
        if found is not None:
            reason = (
                f"the given part is not the part {key!r} of the vessel of the simulator (same "
                "name, other definition)"
            )
        elif isinstance(part, str):
            handle = f"vessel.parts.{hint}" if hint is not None else "a part of vessel.parts"
            reason = f"give the part object ({handle}), not the text {key!r}"
        elif lifting:
            shown = f"; did you mean {hint}?" if hint is not None else ""
            reason = f"no loads of the part {key!r}{shown}"
        else:
            reason = f"{key!r} is a {type(part).__name__}, not a lifting part"
        raise UnknownKeys(
            f"result: loads.of: {reason}. The lifting parts of the vessel of the simulator are "
            f"{', '.join(known)}; called at {site}",
            data={"keys": [key], "nearest": [hint], "known": known, "site": site},
        )


@dataclass(frozen=True, eq=False)
class Result:
    """The result of a case.

    - `time_s` (K,), or None for a settled result.
    - `total_wrench_body` (6,) or (K, 6): the sum over the parts.
    - `_part_loads`: `PartLoads` by part name, in the order of the lifting parts. Private: read
      them with `loads.of(part)`, the part object is the key.
    - `health`: one line for each event of the run.
    - `step_time_s`: the mean wall time of one flow step (on the GPU engine with a device
      synchronisation after each step).
    - `made_by`: the identities of the vessel, the mesh plan, the configuration and the case,
      the engine (`"warp-fp32"` or `"reference-numpy"`) and the hydrosandbox version.
    - `fields`: the lattice and the wake of the last step.
    """

    time_s: NDArray[np.float64] | None
    total_wrench_body: NDArray[np.float64]
    _part_loads: Mapping[str, PartLoads] = field(repr=False)
    health: tuple[str, ...]
    step_time_s: float
    made_by: Mapping[str, str]
    fields: Fields

    def __post_init__(self) -> None:
        if self.time_s is not None:
            object.__setattr__(self, "time_s", _read_only(self.time_s, np.float64))
        object.__setattr__(
            self, "total_wrench_body", _read_only(self.total_wrench_body, np.float64)
        )
        object.__setattr__(self, "_part_loads", MappingProxyType(dict(self._part_loads)))
        object.__setattr__(self, "health", tuple(self.health))
        object.__setattr__(self, "made_by", MappingProxyType(dict(self.made_by)))

    @property
    def loads(self) -> LoadsView:
        """The loads by part: `result.loads.of(part)`."""
        return LoadsView(self._part_loads)

    def document(self) -> dict[str, Any]:
        """The result as plain data: `type`, `made_by`, `time_s` (a list or None),
        `total_wrench_body`, `parts` (one record for each part: `name`, `wrench_body`,
        `strip_force_n`), `health` and `step_time_s`. The fields are not in the document.

        `step_time_s` is a wall time, and the identity of a document has no field outside it
        (`hs.identity` reads all fields but `declared_at` and the top-level `format`). So the
        identity of a result document is not reproducible: two runs of one case give two
        identities. Compare the loads, or `made_by`, in its place."""
        return {
            "type": "Result",
            "made_by": dict(self.made_by),
            "time_s": None if self.time_s is None else self.time_s.tolist(),
            "total_wrench_body": self.total_wrench_body.tolist(),
            "parts": [
                {
                    "name": name,
                    "wrench_body": loads.wrench_body.tolist(),
                    "strip_force_n": loads.strip_force_n.tolist(),
                }
                for name, loads in self._part_loads.items()
            ],
            "health": list(self.health),
            "step_time_s": self.step_time_s,
        }
