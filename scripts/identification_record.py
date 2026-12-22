"""The identification record of a plant run file (MiniPOC loop design 5.3,
`docs/superpowers/specs/2026-12-20-minipoc-poc-loop-design.md`).

    HS_STORE=<store> pixi run python scripts/identification_record.py \\
        --run vessels/minipoc/plant.py --speeds 4.5 6 8 --out <file.json>

The option `--heights H [H ...]` (m, heights of the body origin) replaces the height pin of the
trim case. With it the script writes one file for each height, beside `--out`, named
`<stem of --out>_h<height in mm, 4 digits>.json` (0.6 m: `rec_h0600.json`), and does not write
`--out`. The run file is loaded one time. The POC at 20, 25 and 30 kt (0.514444 m/s each knot)
and five heights:

    HS_STORE=<store> pixi run python scripts/identification_record.py \\
        --run vessels/poc/plant.py --speeds 10.28888 12.8611 15.43332 \\
        --heights 0.6 0.8 1.0 1.2 1.4 --out <dir>/poc_hs_record.json

A height that stops (exit 3) or has a fault (exit 4) ends the script with that code and a
message that names the height. The files of the heights before it are already written and stay.
With no `--heights`, the file and the exit codes are those of a run with the pins of the case.

For each speed, the script solves the trim of the run file (the pins and the ties of
`run.trim.case`, with only `flight.speed` changed), linearizes it (`sim.linearize`), and writes,
at the point of the controller (`Run.controller_point_m`), in body axes and SI units: the trim,
the Jacobian less the rotating-axes term of the rigid body, its spread, the rigid-body and the
added-mass matrices, the derivative of the rotating-axes term, and the wet volume of each loft at
three heights of the point. The file has a definition block: the controller repository reads the
file and no HS code.

The script adds no physics. It moves the force system of HS from the body origin to the point
(rigid-body kinematics, see `lever`, `moved_mass`, `moved_jacobian`).

The script refuses:
- a tree with changes in `src/`, `vessels/` or `scripts/` (the record names the HS commit);
- a trim or a linearization with a stop (`hs.plant.findings_of`): the lines that the rule
  accepts go under `"notes"` and `"jacobian_notes"`; `"health"` and `"jacobian_health"` are
  empty in a written record;
- a Jacobian with no height column (a solve with `free_surface` `"none"`), a trim with a roll
  that is not 0, or a pin of a flight quantity other than the speed, the height and the pitch;
- a document that does not have the stated shapes or that has a number that is not finite.
"""

from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import math
import subprocess
import sys
import time
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, Final

import numpy as np
from numpy.typing import ArrayLike, NDArray

from hydrosandbox.definition.craft import command_map_of
from hydrosandbox.flight import flight
from hydrosandbox.handles import Control, Handle
from hydrosandbox.health import HealthLine
from hydrosandbox.plant import Run, findings_of, load_run
from hydrosandbox.sim import body, statics
from hydrosandbox.sim.advance import make_state
from hydrosandbox.sim.linear import rotating_axes_derivative
from hydrosandbox.sim.linearize import (
    ATTITUDES,
    HEIGHT_STEP_M,
    SPREAD_FLAG,
    VELOCITIES,
    velocity_steps,
)
from hydrosandbox.sim.simulator import default_wake_length_m, largest_span_m
from hydrosandbox.sim.trim import ROW_ORDER, STEP_DEG, Trim
from hydrosandbox.solver.device.step import WAKE_BUFFER_FULL_KIND
from hydrosandbox.solver.device.wake import wake_capacity
from hydrosandbox.solver.reference.step import FlowSettings
from hydrosandbox.solver.surface import depth, pose_of

ROOT: Final = Path(__file__).resolve().parents[1]
SCHEMA: Final = "hs-identification-record/1"
ROW_NAMES: Final = ("X", "Y", "Z", "K", "M", "N")
STATE_NAMES: Final = ("u", "v", "w", "p", "q", "r", "roll", "pitch", "height")
STATE_COLUMNS: Final[tuple[Handle, ...]] = (*VELOCITIES, *ATTITUDES, flight.height)
"""The handles of the state columns of the record, in the order of `STATE_NAMES`."""
CLEAN_FOLDERS: Final = ("src", "vessels", "scripts")

DEFINITION: Final = {
    "axes": (
        "The axes are the body axes of HS: x forward, y starboard, z down. The units are SI: "
        "rad, m, m/s, rad/s, N, N m, kg, kg m2, m3, rev/s. The point is point_m: the origin of "
        "the model of the controller (Run.controller_point_m of the run file), in body axes from "
        "the HS body origin, in m. Each moment is about the point. Each velocity is the velocity "
        "of the point."),
    "rows": (
        "X, Y, Z: the force on the craft. K, M, N: the moment on the craft about the point. A "
        "drag gives a negative X at a forward speed."),
    "nu": (
        "The body velocities of the point: (u, v, w) = v_o + omega x r, with v_o the velocity "
        "of the HS body origin, omega = (p, q, r) the body rates and r = point_m. In matrix "
        "form nu = H nu_o, H = [[I, -S(r)], [0, I]], S(r) x = r x x."),
    "E": (
        "E = (M_RB + M_A) nu_dot = tau - C_RB(nu) nu (fossen2011 Eq. 3.1 and Eq. 3.46). tau is "
        "the wrench of HS on the craft: the flow (lattice and section drag), the junction, pod "
        "and propeller terms, the weight, and the buoyancy of the lofts below the calm plane. "
        "C_RB(nu) nu is the term of the rotating axes of the rigid body (HS "
        "body.rotating_axes_term). E has no Coriolis term of the added mass, because HS has no "
        "such term."),
    "columns": (
        "u, v, w, p, q, r: the components of nu. roll, pitch: the Euler angles (zyx), in rad. "
        "height: the height of the point above calm water (positive up), in m. Then each command "
        "of an angle of the craft, in the order of craft.controls(): the angle of the thing or "
        "things of that command, settled (the model has no actuator dynamics), with the sign "
        "of the HS craft (the yaw axis is up), in rad. Each derivative keeps the other columns "
        "at their trim values. So the roll and the pitch columns keep the height of the point, "
        "not the height of the HS origin."),
    "left_out_columns": (
        "The Jacobian of HS also has a column for each command of a propeller speed (rev/s). The "
        "record leaves these columns out: the model of the controller has no column of a "
        "propeller speed. The value of each propeller speed at the trim is in commands."),
    "jacobian": (
        "dE/d(column) at the trim, at the point. HS gives J at the body origin (sim.linearize, "
        "central differences, design 19.32). The record moves it: velocity columns "
        "T (J_nu - D_o) H^-1; roll: T (J_roll + J_h cos(pitch) r_y); pitch: "
        "T (J_pitch + J_h (-cos(pitch) r_x - sin(pitch) r_z)); height: T J_h; each command "
        "column: T J_cmd. T = H^-T = [[I, 0], [-S(r), I]] moves a wrench from the origin to the "
        "point. D_o is the derivative of C_RB(nu_o) nu_o at the origin. The roll and the pitch "
        "terms are those of roll 0 (the trim is straight)."),
    "jacobian_spread": (
        "HS takes each column two times, at the step h (steps) and at 2 h. The spread is the "
        "matrix at h less the matrix at 2 h. HS makes a jacobian_spread line for an entry when "
        f"the size of its spread is more than {SPREAD_FLAG:g} times the largest size of an "
        "entry of its row "
        "(sim/linearize.py, SPREAD_FLAG). The record moves the spread to the point with the map "
        "of the jacobian, with D_o = 0. The map is linear, so the moved spread is the moved "
        "matrix at h less the moved matrix at 2 h (D_o is the same in the two and cancels). "
        "Use the spread as an estimate of the error of each entry. If the error of the central "
        "difference is of order h^2, the error at h is one third of the size of the spread, "
        "so the spread is an upper estimate. If the error is noise of the march, the spread "
        "has the same size as the error, but it is not a bound."),
    "rigid_mass": (
        "M_RB at the point: T M_o T^T, with M_o the mass matrix of HS about the body origin at "
        "the joint and flap angles of the trim (body.mass_matrix; fossen2011 Eq. 3.44)."),
    "added_mass": (
        "M_A at the point: T M_A,o T^T, with M_A,o the added mass that HS measures at the "
        "settled state of the trim, at its pose (make_state(trim).mass_added). It is a measured "
        "matrix and it is not symmetric; the record does not make it symmetric."),
    "rotating_axes_derivative": (
        "D at the point: T D_o H^-1. D_o is the derivative of C_RB(nu_o) nu_o over nu_o at the "
        "trim (sim.linear.rotating_axes_derivative). D at the point is also the derivative of "
        "the same term made with rigid_mass and nu."),
    "residual": (
        "E at the trim, at the point: T (tau - C_RB(nu_o) nu_o). The rows that the straight "
        "trim does not solve (Y, K, N) are not 0: see notes."),
    "row_tolerance": "The tolerance of each row of the trim at the body origin (N, N m).",
    "conditioning": "The conditioning of the Jacobian of stage 1 of the trim (Trim.conditioning).",
    "buoyancy": (
        "For each part with a loft: the volume below the calm plane (volume_m3) and its "
        "centroid (centroid_m, body axes, from the point), at the roll and the pitch of the "
        "trim and at the height of the point plus each value of point_height_offsets_m "
        "(statics.volumes; free-surface design 5.4). The buoyancy force is rho g V up, at the "
        "centroid."),
    "commands": "The value of each HS control at the trim (rad, or rev/s for a propeller speed).",
    "pins": (
        "The pins of the trim (from run.trim.case) other than the speed: the pitch, the height "
        "of the point, and each pinned control."),
    "ties": ("The ties of the trim: the command of the key takes the value of the command of "
             "the value."),
    "notes": (
        "The health lines of the trim that are accepted (hs.plant.findings_of): the viscous "
        "build notes of the section tables, the not-symmetric lines of the lateral rows "
        "(force_y, moment_x, moment_z), wake_buffer_full, wake_on_plane. Each has kind, subject, "
        "number and text. The text, the subject and the number of a line are those of HS: at "
        "the HS body origin, with the HS names of the rows (force_x, force_y, force_z, "
        "moment_x, moment_y, moment_z) and of the columns (surge, sway, heave, roll_rate, "
        "pitch_rate, yaw_rate, roll, pitch, height, the commands). The number is what HS gives "
        "for that kind: trim_not_symmetric: the size of the row at the HS body origin less its "
        "tolerance; wake_on_plane: the count of the wake nodes that were put on the plane; "
        "wake_buffer_full and the viscous build notes: no number (null). The values at the "
        "point are in residual, jacobian and jacobian_spread, not in these lines."),
    "health": "The lines of the trim that stop a record. A written record has none.",
    "jacobian_notes": (
        "The health lines of the linearization that are accepted: the kinds of notes and "
        "jacobian_spread. The text, the subject and the number of a line are those of HS: at "
        "the HS body origin, with the HS names of the rows and the columns (see notes), before "
        "the move to the point. The number is what HS gives for that kind: jacobian_spread: the "
        "size of the spread of the entry at the HS body origin less "
        f"{SPREAD_FLAG:g} times the largest size of an entry of its row; the other kinds: see "
        "notes. The values at the point are in residual, jacobian and jacobian_spread, not in "
        "these lines."),
    "jacobian_health": ("The lines of the linearization that stop a record. A written record "
                        "has none."),
    "steps": (
        "The step h of each column of the linearization, at the body origin: for a velocity, "
        "the norm of the first three components of nu_o (the speed of the HS body origin) "
        f"times tan({STEP_DEG:g} deg); for a rate, that value over the largest span of the "
        f"craft; for an angle or an angle command, {STEP_DEG:g} deg in rad; for the height, "
        "height_step_m. The linearization moves each column by +h, -h, +2 h and -2 h. note: the "
        "speeds of the four marches of the surge column against speed_range_ms of the solve, "
        "and whether the linearization of this trim has a wake_buffer_full line."),
    "solve": (
        "dt_s: the time step. speed_range_ms: the speed range of the solve; its low end sizes "
        "the wake buffer. wake_rows: the count of rows of the wake buffer, "
        "ceil(wake_length_m / (speed_range_ms[0] dt_s)) + 1 (solver/device/wake.py), with no "
        "margin. A march at or below the low end can fill the buffer (wake_buffer_full: the "
        "oldest row is dropped)."),
    "left_out": (
        "No Coriolis term of the added mass. No actuator dynamics. No memory of the wake: each "
        "derivative is quasi-steady. No derivative over a propeller speed. M_A is that of the "
        "pose of the trim only. The file adds no physics: it moves the terms of HS to the "
        "point."),
}


def _cross(r: NDArray[np.float64]) -> NDArray[np.float64]:
    """`S(r)`, with `S(r) x = r x x`."""
    return np.array([[0.0, -r[2], r[1]], [r[2], 0.0, -r[0]], [-r[1], r[0], 0.0]])


def lever(point_m: ArrayLike) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    """`(H, T)` (6, 6) of the point `point_m` (body axes, from the body origin).

    Derivation (rigid-body kinematics; the same force system reduced at another point). The
    velocity of a body point at `r` is `v + w x r = v - S(r) w`, so `nu' = H nu` with
    `H = [[I, -S(r)], [0, I]]`. A wrench `(F, M_o)` about the origin is `(F, M_o - r x F)` about
    the point, so `tau' = T tau` with `T = [[I, 0], [-S(r), I]]`. `T = H^-T`: the power
    `tau'^T nu' = tau^T T^T H nu = tau^T nu` does not change. `H^-1 = T^T`."""
    s = _cross(np.asarray(point_m, dtype=np.float64).reshape(3))
    h = np.eye(6)
    h[:3, 3:] = -s
    t = np.eye(6)
    t[3:, :3] = -s
    return h, t


def moved_mass(mass: ArrayLike, point_m: ArrayLike) -> NDArray[np.float64]:
    """The mass matrix `mass` (6, 6) about the origin, moved to the point: `T M T^T`.

    Derivation: `M nu_dot = tau` at the origin. With `nu = H^-1 nu'` and `tau' = T tau`:
    `T M H^-1 nu'_dot = tau'`, and `H^-1 = T^T`. The momentum `M nu` moves as a wrench too
    (`T M nu = (T M T^T) nu'`). The congruence keeps a matrix that is not symmetric as it is
    (its transpose moves to the transpose)."""
    _, t = lever(point_m)
    return t @ np.asarray(mass, dtype=np.float64) @ t.T


def moved_jacobian(
    matrix: ArrayLike, columns: Sequence[Handle], d_matrix: ArrayLike, point_m: ArrayLike,
    pitch_rad: float,
) -> NDArray[np.float64]:
    """The Jacobian `matrix` (6, n) of the wrench `tau` about the origin, over `columns` (the
    handles of `Jacobian.columns`; they must have the velocities, the roll, the pitch and the
    height), less the derivative `d_matrix` (6, 6) of the rotating-axes term over the
    velocities, moved to the point. The columns keep their order.

    Derivation. At the point, `E' = T E(nu, roll, pitch, h, cmd)` with `nu = H^-1 nu'` and the
    origin height `h = h' + (R r)_down` of the height `h'` of the point, where
    `(R r)_down = -sin(p) r_x + cos(p) sin(roll) r_y + cos(p) cos(roll) r_z` (the down row of
    `R_b^n`, `fossen2011` Eq. 2.18). The chain rule at roll 0 gives:
    - velocity columns: `T (J_nu - D) H^-1`;
    - roll: `T (J_roll + J_h cos(p) r_y)` (`d(R r)_down/d(roll) = cos(p) r_y` at roll 0);
    - pitch: `T (J_pitch + J_h (-cos(p) r_x - sin(p) r_z))`;
    - height: `T J_h` (`dh/dh' = 1`); each other column: `T J_col`.
    The roll is 0 at a straight trim, so the terms of a roll are not needed."""
    _, t = lever(point_m)
    r = np.asarray(point_m, dtype=np.float64).reshape(3)
    j = np.asarray(matrix, dtype=np.float64)
    index = {column: k for k, column in enumerate(columns)}
    missing = [str(column) for column in STATE_COLUMNS if column not in index]
    if missing:
        raise ValueError(f"moved_jacobian: the columns have no {', '.join(missing)}")
    out = t @ j
    velocity = [index[column] for column in VELOCITIES]
    out[:, velocity] = t @ (j[:, velocity] - np.asarray(d_matrix, dtype=np.float64)) @ t.T
    j_h = j[:, index[flight.height]]
    cp, sp = math.cos(pitch_rad), math.sin(pitch_rad)
    out[:, index[flight.roll]] = t @ (j[:, index[flight.roll]] + j_h * cp * r[1])
    out[:, index[flight.pitch]] = t @ (j[:, index[flight.pitch]] + j_h * (-cp * r[0] - sp * r[2]))
    return out


def point_height_m(origin_height_m: float, roll_rad: float, pitch_rad: float,
                   point_m: ArrayLike) -> float:
    """The height above calm water of the body point `point_m`, for the height `origin_height_m`
    of the body origin and the attitude: `h - (R r)_down` (`solver.surface.depth`)."""
    return -float(depth(pose_of(origin_height_m, roll_rad, pitch_rad),
                        np.asarray(point_m, dtype=np.float64)))


def _line(line: HealthLine) -> dict[str, Any]:
    return {"kind": line.kind.name, "subject": list(line.subject), "number": line.number,
            "text": line.text}


def _list(array: ArrayLike) -> list[Any]:
    return np.asarray(array, dtype=np.float64).tolist()


class RecordStop(Exception):
    """A trim or a linearization of the record has a line that stops it, or a form that the
    record cannot take."""


def _angle_commands(run: Run, columns: Sequence[Handle]) -> list[Handle]:
    craft = run.simulator.craft
    angle = {entry.command for entry in command_map_of(craft) if entry.unit == "rad"}
    return [control for control in craft.controls() if control in angle and control in columns]


def _steps_note(speed_ms: float, h: float, low: float, high: float,
                jacobian_notes: Sequence[HealthLine]) -> str:
    marches = (speed_ms - 2 * h, speed_ms - h, speed_ms + h, speed_ms + 2 * h)
    text = ("The surge column marches at " + ", ".join(f"{v:.4f}" for v in marches)
            + f" m/s (speed_range_ms {low:g} to {high:g} m/s).")
    below = [v for v in marches if v < low]
    above = [v for v in marches if v > high]
    if below:
        text += (" The marches at " + " and ".join(f"{v:.4f}" for v in below)
                 + f" m/s are below the low end {low:g} m/s of speed_range_ms.")
    if above:
        text += (" The marches at " + " and ".join(f"{v:.4f}" for v in above)
                 + f" m/s are above the high end {high:g} m/s of speed_range_ms.")
    full = any(line.kind == WAKE_BUFFER_FULL_KIND for line in jacobian_notes)
    text += (" The linearization of this trim has " + ("a" if full else "no")
             + " wake_buffer_full line.")
    return text


def _trim_entry(run: Run, trim: Trim) -> dict[str, Any]:
    sim = run.simulator
    craft = sim.craft
    point = np.asarray(run.controller_point_m, dtype=np.float64)
    roll = trim[flight.roll] if flight.roll in trim.values else 0.0
    if roll != 0.0:
        raise RecordStop(f"the trim has the roll {roll!r}: the record takes a straight trim")
    pitch = trim[flight.pitch]
    origin_height = trim[flight.height]
    speed = trim[flight.speed]
    found = findings_of(trim)  # before the linearization: a stop costs no march
    if found.stops:
        raise RecordStop(f"speed {speed:g} m/s: lines of the trim that stop the record: "
                         f"{list(found.stops)}")
    jacobian = sim.linearize(trim)
    jacobian_found = findings_of(jacobian)
    if jacobian_found.stops:
        raise RecordStop(f"speed {speed:g} m/s: lines of the linearization that stop the "
                         f"record: {list(jacobian_found.stops)}")
    columns = jacobian.columns
    if flight.height not in columns:
        raise RecordStop("the Jacobian has no height column (free_surface 'none'): not the form "
                         "of the record")
    h, t = lever(point)
    mass = body.mass_matrix(craft, trim.angles)
    added = np.asarray(make_state(trim, ()).mass_added.matrix, dtype=np.float64)
    nu = np.asarray(trim.nu, dtype=np.float64)
    d_origin = rotating_axes_derivative(mass, nu)
    wrench = np.array([trim.row_left(row) for row in ROW_ORDER])
    residual = t @ (wrench - body.rotating_axes_term(mass @ nu, nu))
    moved = moved_jacobian(jacobian.matrix, columns, d_origin, point, pitch)
    spread = moved_jacobian(jacobian.spread, columns, np.zeros((6, 6)), point, pitch)
    commands = _angle_commands(run, columns)
    kept = [columns.index(column) for column in (*STATE_COLUMNS, *commands)]
    offsets = (-HEIGHT_STEP_M, 0.0, HEIGHT_STEP_M)
    parts: dict[str, dict[str, list[Any]]] = {}
    for offset in offsets:
        pose = pose_of(origin_height + offset, roll, pitch)
        for load in statics.volumes(craft, sim.mesh, trim.angles, pose):
            entry = parts.setdefault(load.name, {"volume_m3": [], "centroid_m": []})
            entry["volume_m3"].append(float(load.value))
            entry["centroid_m"].append(_list(np.asarray(load.at_m) - point))
    velocity_h = velocity_steps(nu, largest_span_m(sim.layout))
    angle_h = math.radians(STEP_DEG)
    steps = {name: float(value) for name, value in zip(STATE_NAMES[:6], velocity_h, strict=True)}
    steps.update(roll=angle_h, pitch=angle_h, height=HEIGHT_STEP_M)
    steps.update({str(command): angle_h for command in commands})
    low, high = sim.solve.speed_range_ms
    return {
        "speed_ms": speed,
        "nu": _list(h @ nu),
        "roll_rad": roll,
        "pitch_rad": pitch,
        "origin_height_m": origin_height,
        "point_height_m": point_height_m(origin_height, roll, pitch, point),
        "commands": {str(control): trim[control] for control in craft.controls()},
        "conditioning": trim.conditioning,
        "row_tolerance": [trim.tolerance_of(row) for row in ROW_ORDER],
        "health": [],
        "notes": [_line(line) for line in found.notes],
        "residual": _list(residual),
        "jacobian": _list(moved[:, kept]),
        "jacobian_spread": _list(spread[:, kept]),
        "jacobian_health": [],
        "jacobian_notes": [_line(line) for line in jacobian_found.notes],
        "rigid_mass": _list(moved_mass(mass, point)),
        "added_mass": _list(moved_mass(added, point)),
        "rotating_axes_derivative": _list(t @ d_origin @ t.T),
        "buoyancy": {"parts": parts, "point_height_offsets_m": list(offsets)},
        "steps": {"h": steps, "note": _steps_note(speed, float(velocity_h[0]), low, high,
                                                  jacobian_found.notes)},
    }


def trim_pins(case_pins: Mapping[Handle, float], speed: float,
              height_m: float | None) -> dict[Handle, float]:
    """The pins of one trim: those of the case with `flight.speed` set to `speed` and, with a
    `height_m`, `flight.height` set to it. The order of the pins does not change."""
    pins = {**case_pins, flight.speed: speed}
    if height_m is not None:
        pins[flight.height] = height_m
    return pins


def height_file(out: Path, height_m: float) -> Path:
    """The file of a height, beside `out`: `<stem>_h<height in mm, 4 digits><suffix>`."""
    return out.with_name(f"{out.stem}_h{round(height_m * 1000):04d}{out.suffix}")


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _shown(path: Path) -> str:
    return str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else str(path)


def _git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, check=True, capture_output=True,
                          text=True).stdout


def record(run: Run, speeds: Sequence[float], run_file: Path | None = None,
           height_m: float | None = None) -> dict[str, Any]:
    """The identification record (module docstring) of `run` at `speeds` (m/s), as JSON data.
    `run_file`: the path of the run file, for `made_by` (None: no path and no digest).
    `height_m`: the height of the body origin (None: the height pin of the trim case). The guess
    of the solve is that of the case at each height."""
    sim = run.simulator
    craft = sim.craft
    case = run.trim.case
    point = np.asarray(run.controller_point_m, dtype=np.float64)
    flights = [pin for pin in case.pins if not isinstance(pin, Control)]
    others = [str(pin) for pin in flights if pin not in (flight.speed, flight.height, flight.pitch)]
    if others or flight.height not in case.pins or flight.pitch not in case.pins:
        raise RecordStop(f"the trim case must pin the height and the pitch and no other flight "
                         f"quantity than the speed; it pins {[str(p) for p in case.pins]}")
    pitch_pin = case.pins[flight.pitch]
    pins: dict[str, float] = {
        "pitch_rad": pitch_pin,
        "point_height_m": point_height_m(
            case.pins[flight.height] if height_m is None else height_m, 0.0, pitch_pin, point),
    }
    pins.update({str(pin): value for pin, value in case.pins.items() if pin not in flights})
    trims = []
    for speed in speeds:
        trim = sim.trim_problem(motion=case.motion, ties=case.ties).solve(
            trim_pins(case.pins, float(speed), height_m), guess=dict(case.guess) or None)
        trims.append(_trim_entry(run, trim))
    columns = list(STATE_NAMES) + [str(c) for c in _angle_commands(run, (*craft.controls(),))]
    angle = {entry.command for entry in command_map_of(craft) if entry.unit == "rad"}
    solve = sim.solve
    wake_length = (solve.wake_length_m if solve.wake_length_m is not None
                   else default_wake_length_m(sim.layout))
    settings = FlowSettings(dt_s=solve.dt_s, te_fraction=solve.te_fraction,
                            wake_length_m=wake_length, wake_core=solve.wake_core,
                            density_kgm3=solve.density_kgm3,
                            free_wake_m=solve.free_wake_m)
    craft_file = Path(craft.declared_at.rsplit(":", 1)[0])
    made_by: dict[str, Any] = {
        "hs_commit": _git("rev-parse", "HEAD").strip(),
        "run_file": None if run_file is None else _shown(run_file),
        "run_file_sha256": None if run_file is None else _sha256(run_file),
        "craft_file": _shown(craft_file) if craft_file.is_file() else None,
        "craft_file_sha256": _sha256(craft_file) if craft_file.is_file() else None,
        "made": datetime.datetime.now(datetime.UTC).isoformat(timespec="seconds"),
    }
    return {
        "schema": SCHEMA,
        "definition": DEFINITION,
        "made_by": made_by,
        "point_m": _list(point),
        "environment": {"density_kgm3": solve.density_kgm3, "gravity_ms2": statics.G_MS2},
        "solve": {"dt_s": solve.dt_s, "speed_range_ms": list(solve.speed_range_ms),
                  "wake_length_m": wake_length,
                  "wake_rows": wake_capacity(settings, solve.speed_range_ms[0])},
        "rows": list(ROW_NAMES),
        "columns": columns,
        "left_out_columns": [str(c) for c in craft.controls() if c not in angle],
        "ties": {str(a): str(b) for a, b in case.ties.items()},
        "pins": pins,
        "height_step_m": HEIGHT_STEP_M,
        "trims": trims,
    }


def shape_errors(doc: dict[str, Any]) -> list[str]:
    """The faults of the shapes of a record: each matrix of a trim must have the stated shape and
    finite numbers; `health` and `jacobian_health` must be empty. An empty list: no fault."""
    n = len(doc["columns"])
    errors: list[str] = []
    shapes = {"nu": (6,), "residual": (6,), "row_tolerance": (6,), "jacobian": (6, n),
              "jacobian_spread": (6, n), "rigid_mass": (6, 6), "added_mass": (6, 6),
              "rotating_axes_derivative": (6, 6)}
    if np.asarray(doc["point_m"]).shape != (3,):
        errors.append("point_m is not 3 numbers")
    for k, trim in enumerate(doc["trims"]):
        for key, shape in shapes.items():
            array = np.asarray(trim[key], dtype=np.float64)
            if array.shape != shape or not np.all(np.isfinite(array)):
                errors.append(f"trim {k}: {key} has the shape {array.shape} (not {shape}) or a "
                              "number that is not finite")
        for key in ("speed_ms", "roll_rad", "pitch_rad", "origin_height_m", "point_height_m",
                    "conditioning", *trim["commands"]):
            value = trim[key] if key in trim else trim["commands"][key]
            if not math.isfinite(value):
                errors.append(f"trim {k}: {key} is not finite")
        for name, part in trim["buoyancy"]["parts"].items():
            volume = np.asarray(part["volume_m3"], dtype=np.float64)
            centroid = np.asarray(part["centroid_m"], dtype=np.float64)
            if volume.shape != (3,) or centroid.shape != (3, 3) or not (
                    np.all(np.isfinite(volume)) and np.all(np.isfinite(centroid))):
                errors.append(f"trim {k}: buoyancy of {name} is not 3 volumes and 3 centroids")
        if trim["health"] or trim["jacobian_health"]:
            errors.append(f"trim {k}: health or jacobian_health is not empty")
        if set(trim["steps"]["h"]) != set(doc["columns"]):
            errors.append(f"trim {k}: steps has not one step for each column")
    return errors


def _write(doc: dict[str, Any], out: Path, start: float, label: str) -> int:
    """Check the shapes of `doc`, write it to `out`, read it back, print the facts. `label`
    names the height in a message ("" with no heights). The code of `main`."""
    errors = shape_errors(doc)
    if errors:
        print(f"identification_record: the record{label} has faults:\n" + "\n".join(errors),
              file=sys.stderr)
        return 4
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(doc, indent=1, allow_nan=False) + "\n")
    back = json.loads(out.read_text())
    if shape_errors(back):
        print(f"identification_record: the file read back{label} has faults", file=sys.stderr)
        return 4
    print(f"identification_record: wrote {out} ({len(doc['trims'])} trims, "
          f"{time.monotonic() - start:.1f} s)")
    for trim in doc["trims"]:
        print(f"  {trim['speed_ms']:g} m/s: {len(trim['notes'])} notes, "
              f"{len(trim['jacobian_notes'])} jacobian notes, largest spread "
              f"{np.max(np.abs(trim['jacobian_spread'])):.4g}, conditioning "
              f"{trim['conditioning']:.4g}")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="The identification record of a plant run file (MiniPOC loop design 5.3).")
    parser.add_argument("--run", type=Path, required=True, help="the plant run file")
    parser.add_argument("--speeds", type=float, nargs="+", required=True, help="m/s")
    parser.add_argument("--heights", type=float, nargs="+", default=None,
                        help="heights of the body origin, m: one file for each, "
                             "<stem of --out>_h<mm>.json (--out is then not written)")
    parser.add_argument("--out", type=Path, required=True, help="the JSON file to write")
    args = parser.parse_args(argv)
    heights: list[float | None] = [None] if args.heights is None else list(args.heights)
    if args.heights is not None:
        if not all(math.isfinite(h) and h > 0.0 for h in args.heights):
            parser.error("--heights: each height must be a finite number above 0")
        names = [height_file(args.out, h) for h in args.heights]
        if len(set(names)) != len(names):
            parser.error("--heights: two heights give the same file name (equal in whole mm)")
    changed = _git("status", "--porcelain", "--", *CLEAN_FOLDERS)
    if changed.strip():
        print(f"identification_record: the tree has changes in {', '.join(CLEAN_FOLDERS)}; "
              f"commit them first:\n{changed}", file=sys.stderr)
        return 2
    start = time.monotonic()
    run_file = args.run.resolve()
    run = load_run(run_file)
    for height in heights:
        label = "" if height is None else f" at the height {height:g} m"
        try:
            doc = record(run, args.speeds, run_file, height)
        except RecordStop as stop:
            print(f"identification_record: STOP{label}: {stop}", file=sys.stderr)
            return 3
        out = args.out if height is None else height_file(args.out, height)
        code = _write(doc, out, start, label)
        if code:
            return code
    return 0


if __name__ == "__main__":
    sys.exit(main())
