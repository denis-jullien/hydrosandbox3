"""`hs pose`: move the servos of a craft and print the frames."""

from __future__ import annotations

import argparse
import math
import re
from collections.abc import Sequence
from typing import Any, cast

from hydrosandbox.cli.output import SUCCESS, emit, vec
from hydrosandbox.cli.project import is_top
from hydrosandbox.craft.build import Craft, load
from hydrosandbox.craft.build import points as craft_points
from hydrosandbox.definition.parts import Servo
from hydrosandbox.errors import InvalidDefinition, UnknownKeys, nearest
from hydrosandbox.export.scene import (
    DISPLAY_DT_S,
    DISPLAY_REFERENCE_SPEED_MS,
    DISPLAY_SPEED_RANGE_MS,
    display_plan,
    pose,
    scene,
)
from hydrosandbox.handles import Frame
from hydrosandbox.mesh.mesh import mesh_unchecked

DISPLAY_PLAN_NOTE = (
    f"display plan: the file has no mesh key (step {DISPLAY_DT_S * 1000.0:g} ms, reference "
    f"speed {DISPLAY_REFERENCE_SPEED_MS:g} m/s, range {DISPLAY_SPEED_RANGE_MS[0]:g} to "
    f"{DISPLAY_SPEED_RANGE_MS[1]:g} m/s)")
"""The plan line of `hs pose` for a craft with no `mesh` key."""
_SET = re.compile(r"(?P<name>[^=\s]+)=(?P<number>[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)"
                  r"(?P<unit>deg|rad)?")
"""`--set <name>=<number><deg|rad>` of `hs pose`."""


def run_pose(args: argparse.Namespace) -> int:
    if not is_top(args.top):
        raise InvalidDefinition(f"{args.top}: hs pose takes a top file (a .yaml file)",
                                data={"file": str(args.top)})
    craft = load(args.top)
    vessel = craft.vessel
    display = craft.plan is None
    plan = display_plan(vessel) if display else craft.plan
    assert plan is not None
    # One build: the mesh of `mesh_unchecked` is the mesh of `hs.mesh`, and its report says
    # which gate fails. A craft that fails a gate is shown all the same.
    made = mesh_unchecked(vessel, plan, import_report=craft.import_report)
    angles = pose_angles(craft, args.set)
    picture = scene(vessel, made, plan_is_display=display)
    moved = pose(picture, angles)
    signals = [str(part.angle) for part in vessel.parts if isinstance(part, Servo)]
    frames: dict[str, Any] = {}
    for item in picture.frames:
        rotation, position = moved.frames[item.name]
        axes = rotation @ vessel.frames.pose(Frame(item.name)).rotation
        frames[item.name] = {"position_m": _fixed(rotation @ item.pivot + position),
                             "axes": {name: _fixed(axes[:, k]) for k, name in enumerate("xyz")}}
    named = craft_points(craft)
    points: dict[str, list[float]] = {}
    flaps: dict[str, Any] = {}
    for part in picture.parts:
        if part.kind == "pod":
            continue
        rotation, position = moved.frames[part.frame]
        for key in (f"{part.name}.{w}.{e}" for w in ("first", "last") for e in ("le", "te")):
            points[key] = _fixed(rotation @ named[key] + position)
        for k, flap in enumerate(part.flaps):
            value = angles.get(flap.signal, 0.0)
            if value == 0.0:
                continue
            # The mean of the lattice nodes on the trailing edge of the flap, at zero and turned;
            # the frame turns the move. Geometry for the person: the simulator moves no panel.
            turned = moved.flaps[f"{part.name}.flaps[{k}]"].trailing_edge
            shift = rotation @ (turned.mean(axis=0) - flap.trailing_edge.mean(axis=0))
            flaps[f"{part.name}.flaps[{k}]"] = {
                "part": part.name, "signal": flap.signal, "angle_rad": round(value, 6) + 0.0,
                "trailing_edge_moved_m": _fixed(shift)}
    failed = [f"{result.name} on {result.part}" for result in made.report.failed()]
    document: dict[str, Any] = {
        "vessel": {"name": vessel.name, "id": vessel.id},
        "plan": {"display": display, "dt_s": plan.dt_s,
                 "reference_speed_ms": plan.reference_speed_ms,
                 "speed_range_ms": list(plan.speed_range_ms)},
        "gates": {"passed": not failed, "failed": failed},
        "angles": {name: round(angles.get(name, 0.0), 6) + 0.0 for name in signals},
        "outside": list(moved.outside),
        "frames": frames,
        "points": points,
        "flaps": flaps,
    }
    if args.json:
        emit(document)
        return SUCCESS
    print(f"vessel {vessel.name} ({vessel.id})")
    print(f"plan: {DISPLAY_PLAN_NOTE if display else 'the mesh key of the file'}")
    print("gates: all passed" if not failed else "\n".join(f"gate failed: {f}" for f in failed))
    print("angles:")
    width = max((len(name) for name in signals), default=0)
    for name, value in document["angles"].items():
        print(f"  {name:<{width}}  {value:>9.6f} rad {math.degrees(value):>8.3f} deg")
    if moved.outside:
        print(f"outside the servo limits (shown all the same): {', '.join(moved.outside)}")
    print("frames after the motion (body axes; position in m, the axes are unit vectors):")
    width = max(len(name) for name in frames)
    print(f"  {'frame':<{width}}  {'position (m)':<26}  {'x axis':<26}  {'y axis':<26}  z axis")
    for name, item in frames.items():
        cells = [item["position_m"], *(item["axes"][axis] for axis in "xyz")]
        print(f"  {name:<{width}}  " + "  ".join(f"{vec(cell):<26}" for cell in cells).rstrip())
    if points:
        print("points after the motion (body axes, m):")
        width = max(len(name) for name in points)
        for name, value in points.items():
            print(f"  {name:<{width}}  {vec(value)}")
    for name, item in flaps.items():
        print(f"flap {name} ({item['signal']} {math.degrees(item['angle_rad']):.3f} deg): the "
              f"mean of its trailing-edge nodes moved {vec(item['trailing_edge_moved_m'])} m "
              "(body axes)")
    return SUCCESS



def pose_angles(craft: Craft, items: Sequence[str]) -> dict[str, float]:
    """The angle of each servo that `--set` names, in rad, by the name of its angle signal."""
    servos = {name: made for name, made in craft.names.items() if made.kind == "servo"}
    pairs: dict[str, list[list[str]]] = {}
    groups: dict[tuple[object, ...], list[str]] = {}
    for name, made in servos.items():
        if made.copy is not None:
            groups.setdefault((made.key, made.piece), []).append(name)
    for (key, _), names in groups.items():
        pairs.setdefault(str(cast(tuple[str, ...], key)[-1]), []).append(names)
    angles: dict[str, float] = {}
    for item in items:
        found = _SET.fullmatch(item.strip())
        if found is None:
            raise InvalidDefinition(f"--set {item}: give <name>=<number><deg|rad>, as rake=2deg",
                                    data={"field": "--set", "value": item})
        name, number, unit = found["name"], float(found["number"]), found["unit"]
        name = name.removesuffix(".angle")
        if unit is None:
            raise InvalidDefinition(f"--set {item}: the number has no unit; write deg or rad, as "
                                    f"{name}={found['number']}deg",
                                    data={"field": "--set", "value": item})
        value = math.radians(number) if unit == "deg" else number
        if name in servos:
            finals = [name]
        elif len(pairs.get(name, ())) == 1:
            finals = pairs[name][0]
        elif name in pairs:
            listed = ", ".join(n for names in pairs[name] for n in names)
            raise InvalidDefinition(f"--set {item}: two or more mirrored pieces have a servo "
                                    f"{name} ({listed}); give the final name of each",
                                    data={"field": "--set", "value": item})
        else:
            known = [*servos, *pairs]
            near = nearest(name, known)
            hint = f"; did you mean {near}?" if near is not None else ""
            raise UnknownKeys(f"--set {item}: {name} is not a servo of the craft{hint}",
                              data={"field": "--set", "unknown": [name], "nearest": near,
                                    "known": known})
        for final in finals:
            servo = craft.vessel.part(final)
            assert isinstance(servo, Servo)
            angles[str(servo.angle)] = value
    return angles


def _fixed(values: Any) -> list[float]:
    """The 3 numbers with 4 decimals (0.1 mm, or 1e-4 of a unit vector), with no -0.0."""
    return [round(float(value), 4) + 0.0 for value in values]

