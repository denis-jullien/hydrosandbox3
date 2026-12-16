"""`hs pose <path> [--set NAME=VALUE ...]`: move the joints, the flaps and the moving panels of a
craft and print the frames, the named points and the move of each flap and panel
(`hs.export.pose`). A moving panel is a flap piece of the scene (`hs.export.PartScene.flaps`: the
flaps of a foil, then its panels), so its move has the key `<part>.flaps[<k>]`.

`NAME` of `--set` is one of:

- a command of the command map (`rake_cmd`, or the command of an actuator that drives several
  things, as `flaps_cmd`): each joint, flap and moving panel that it drives gets the value;
- a joint, a flap or a moving panel by its name (`rake`) or by its angle signal (`rake.angle`).

`VALUE` is `<number>deg` or `<number>rad`. A later `--set` of a thing replaces an earlier one. A
thing that no `--set` names is at 0. A propeller (its name or its command) is refused: a pose
moves joints, flaps and moving panels only. A name that is not one of these is refused with the
names that exist.
"""

from __future__ import annotations

import argparse
import math
import re
from collections.abc import Sequence
from typing import Any

from hydrosandbox.cli.output import SUCCESS, emit, vec
from hydrosandbox.cli.project import store_of
from hydrosandbox.cli.target import (
    head_line,
    load_target,
    shown_solve,
    solve_document,
    solve_line,
)
from hydrosandbox.definition.craft import Craft, command_map_of, frame_tree_of
from hydrosandbox.definition.parts import Flap, Joint, MovingPanel, Propeller
from hydrosandbox.errors import InvalidDefinition, UnknownKeys, nearest
from hydrosandbox.export.points import points as craft_points
from hydrosandbox.export.scene import pose, scene
from hydrosandbox.handles import Frame
from hydrosandbox.mesh.mesh import mesh_unchecked

POSE_HELP = (
    "Move the joints, the flaps and the moving panels and print, in body axes, the position and "
    "the axes of each frame, the leading and trailing edges of the first and the last section of "
    "each foil and strut (hs.export.points), and the move of the trailing edge of each flap and "
    "moving panel that is not at 0. "
    "A thing that no --set names is at 0. A craft file with no solve(p) is meshed with the "
    "display solve, and a line says so. A craft that fails a gate is shown all the same and the "
    "exit code is 0: a pose is a picture of the craft, `hs check` is the gate.")
"""The description of `hs pose`."""

SET_HELP = (
    "an angle, as rake=2deg or yaw=-0.05rad. NAME is a command (rake_cmd, or flaps_cmd of an "
    "actuator that drives two flaps: each thing that it drives) or a joint, a flap or a "
    "moving panel by its name (rake) or its angle signal (flap_stbd.angle). VALUE is "
    "<number>deg or <number>rad. A propeller is refused. A later --set of a thing replaces an "
    "earlier one")
"""The help text of `--set` of `hs pose`."""

_SET = re.compile(r"(?P<name>[^=\s]+)=(?P<number>[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)"
                  r"(?P<unit>deg|rad)?")
"""`--set <name>=<number><deg|rad>` of `hs pose`."""


def run_pose(args: argparse.Namespace) -> int:
    target = load_target(args.path)
    craft = target.craft
    angles = pose_angles(craft, args.set)
    solve, display = shown_solve(target)
    # One build: the mesh of `mesh_unchecked` is the mesh of `hs.mesh`, and its report says
    # which gate fails. A craft that fails a gate is shown all the same.
    made = mesh_unchecked(craft, solve, store=store_of(args))
    picture = scene(craft, made, solve_is_display=display)
    moved = pose(picture, angles)
    tree = frame_tree_of(craft)
    signals = [str(thing.angle) for thing in craft.things()
               if isinstance(thing, Joint | Flap | MovingPanel)]
    frames: dict[str, Any] = {}
    for item in picture.frames:
        rotation, position = moved.frames[item.name]
        axes = rotation @ tree.pose(Frame(item.name)).rotation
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
        "craft": {"name": craft.name, "id": craft.id},
        "set": target.set_name,
        "solve": solve_document(solve, display),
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
    print(head_line(target))
    print(f"craft {craft.name} ({craft.id})")
    print(solve_line(target, display))
    print("gates: all passed" if not failed else "\n".join(f"gate failed: {f}" for f in failed))
    print("angles:")
    width = max((len(name) for name in signals), default=0)
    for name, value in document["angles"].items():
        print(f"  {name:<{width}}  {value:>9.6f} rad {math.degrees(value):>8.3f} deg")
    if moved.outside:
        print(f"outside the travel (shown all the same): {', '.join(moved.outside)}")
    print("frames after the motion (body axes; position in m, the axes are unit vectors):")
    width = max(len("frame"), *(len(name) for name in frames))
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
    """The angle of each joint, flap and moving panel that `--set` names, in rad, by the name of
    its angle signal (module docstring). A later item of a thing replaces an earlier one."""
    commands = {str(entry.command): entry.things for entry in command_map_of(craft)}
    turned = {thing.name: thing for thing in craft.things()
              if isinstance(thing, Joint | Flap | MovingPanel)}
    spun = {thing.name for thing in craft.things() if isinstance(thing, Propeller)}
    angles: dict[str, float] = {}
    for item in items:
        found = _SET.fullmatch(item.strip())
        if found is None:
            raise InvalidDefinition(f"--set {item}: give NAME=<number>deg or NAME=<number>rad, "
                                    "as rake=2deg", data={"field": "--set", "value": item})
        name, number, unit = found["name"], float(found["number"]), found["unit"]
        if not math.isfinite(number):
            raise InvalidDefinition(f"--set {item}: the number is not finite; give "
                                    "NAME=<number>deg or NAME=<number>rad with a finite number, "
                                    "as rake=2deg", data={"field": "--set", "value": item})
        if unit is None:
            raise InvalidDefinition(f"--set {item}: the number has no unit; give "
                                    f"{name}={found['number']}deg or {name}={found['number']}rad",
                                    data={"field": "--set", "value": item})
        value = math.radians(number) if unit == "deg" else number
        thing_name = name.removesuffix(".angle")
        if name in commands:
            things = commands[name]
            if any(isinstance(thing, Propeller) for thing in things):
                raise InvalidDefinition(
                    f"--set {item}: {name} is the command of a propeller (a speed in rev/s); a "
                    "pose moves the joints, the flaps and the moving panels only",
                    data={"field": "--set", "value": item, "command": name})
        elif thing_name in turned:
            things = (turned[thing_name],)
        elif thing_name in spun:
            raise InvalidDefinition(
                f"--set {item}: {thing_name} is a propeller; a pose moves the joints, the "
                "flaps and the moving panels only",
                data={"field": "--set", "value": item, "thing": thing_name})
        else:
            known = [*(command for command, things in commands.items()
                       if not any(isinstance(thing, Propeller) for thing in things)), *turned]
            near = nearest(name, known)
            hint = f"; did you mean {near}?" if near is not None else ""
            raise UnknownKeys(
                f"--set {item}: {name} is not a command, a joint, a flap or a moving panel "
                f"of the craft {craft.name!r}{hint} (the names: {', '.join(known)})",
                data={"field": "--set", "unknown": [name], "nearest": near, "known": known})
        for thing in things:
            assert isinstance(thing, Joint | Flap | MovingPanel)
            angles[str(thing.angle)] = value
    return angles


def _fixed(values: Any) -> list[float]:
    """The 3 numbers with 4 decimals (0.1 mm, or 1e-4 of a unit vector), with no -0.0."""
    return [round(float(value), 4) + 0.0 for value in values]
