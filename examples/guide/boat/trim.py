"""Trim the boat of the guide `docs/write-a-craft.md` at 6 m/s, and keep the trim in a store.

Run it from the root of the repository, with the store folder as its one argument:

    pixi run python examples/guide/boat/trim.py build/guide/kept

It loads `boat.py` with the set in use of `boat.params.json`, meshes and builds the boat, and
trims it straight ahead at 6 m/s with the yaw and the flap at 0, the body origin 0.45 m above
calm water (the foils 0.15 m deep). The trim solves the pitch and the rake. The propeller has no
open-water record, so the trim gives the thrust that it needs. A second run reads the trim from
the store. Last, it prints the state of the kept trim for the set `light`. It needs a CUDA
device (the default engine).

The axes are the body axes. The script prints only words and rounded numbers.
"""

import math
import sys
from pathlib import Path

import hydrosandbox as hs

BOAT = Path(__file__).with_name("boat.py")


def trim_line(craft: hs.Craft, solve: hs.Solve, store: hs.Store) -> hs.StatusLine | None:
    """The status line of the kept trim of `craft` in `store`, or None."""
    lines = hs.status(craft, solve, store=store).lines
    return next((line for line in lines if line.kind == "trim"), None)


def main(folder: str) -> None:
    store = hs.Store(Path(folder))
    loaded = hs.load(BOAT)  # the set in use of boat.params.json
    craft, solve = loaded.craft, loaded.solve
    if solve is None:
        raise SystemExit(f"{BOAT} has no solve(p)")
    before = trim_line(craft, solve, store)
    kept = before is not None and before.state == "current"
    print(f"the set {loaded.set_name!r}: "
          + ("the store holds its trim: read it" if kept else "no trim in the store: make it"))

    sim = hs.build(craft, hs.mesh(craft, solve, store=store), solve, store=store)
    case = hs.TrimCase({hs.flight.speed: 6.0, craft.thing("yaw").command: 0.0,
                        craft.thing("flap").command: 0.0, hs.flight.height: 0.45})
    trim = sim.trim_problem(motion=case.motion, ties=case.ties).solve(case.pins)
    print(f"pitch {math.degrees(trim[hs.flight.pitch]):.1f} deg")
    print(f"rake_cmd {math.degrees(trim[craft.thing('rake').command]):.1f} deg")
    print(f"thrust needed {trim.thrust_needed_n:.1f} N")

    light = hs.load(BOAT, params="light")
    if light.solve is None:
        raise SystemExit(f"{BOAT} has no solve(p)")
    other = trim_line(light.craft, light.solve, store)
    if other is not None:
        changed = ", ".join(other.changed)
        print(f"the set 'light': {other.state}" + (f" ({changed})" if changed else ""))


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("give the store folder: trim.py <folder>")
    main(sys.argv[1])
