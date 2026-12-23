"""Run the lifting line (LL) of fcs-sandbox2 on the cases of `scripts/compare_cases.py`.

LL needs JAX and aerosandbox, so it runs with the Python of the `ros` environment of
fcs-sandbox2, from the root of hydrosandbox3:

    <fcs-sandbox2>/.pixi/envs/ros/bin/python -B scripts/compare_ll.py <fcs-sandbox2> <case> ...

The cases: the names of `compare_cases.CASES`, `morch1992` and `wilson1983_waves`; no name: all.
Each case writes `docs/validation/compare/results/<case>_ll.json`. The first run on a machine
also makes the wave table of LL (251 MB in `<fcs-sandbox2>/.cache/fcs/green`, about 9 minutes).

The LL model: `LLCore` with the steady Green free surface (`fs_treatment="green"`; None for a
condition with no free surface) on the foils of the craft. The struts and the pods are left out:
at zero sideslip they give no lift in LL. One section polar (NeuralFoil) for each airfoil at the
Reynolds number of the speed. The settings:
- `n_crit 0`: the default of LL (early transition);
- `n_crit 9`: natural transition, the setting of the free tables of HS;
- `n_crit 9 fine`: two times the panels (`FINE`), at the middle speed only: the mesh check.
"""

import datetime
import json
import math
import re
import subprocess
import sys
import time
from collections.abc import Sequence
from dataclasses import asdict
from pathlib import Path
from typing import Any

import aerosandbox as asb  # pyright: ignore[reportMissingImports]
import jax  # pyright: ignore[reportMissingImports]
import jax.numpy as jnp  # pyright: ignore[reportMissingImports]
import numpy as np
from fcs_sim.api import Env, OperatingPoint  # pyright: ignore[reportMissingImports]
from fcs_sim.ll_core.core import LLCore  # pyright: ignore[reportMissingImports]
from fcs_sim.ll_core.state import (  # pyright: ignore[reportMissingImports]
    LLState,
    SearsState,
    WagnerState,
)
from fcs_sim.polars.polar import make_polars_for_wings  # pyright: ignore[reportMissingImports]

sys.path.insert(0, str(Path(__file__).resolve().parent))
import compare_cases as cases
from compare_cases import Case, Condition

RESULTS = cases.COMPARE / "results"
RESOLUTION, FINE = 16, 32
SETTINGS = (("n_crit 0", 0.0, RESOLUTION), ("n_crit 9", 9.0, RESOLUTION),
            ("n_crit 9 fine", 9.0, FINE))
BATCH = 4
"""The conditions solved at one time: more do not fit in 8 GB for the two foils of the kitefoil."""
RAMP_FROM_DEG, RAMP_DEG = 5.0, 0.5
"""A group with an incidence above `RAMP_FROM_DEG` goes up to it in steps of `RAMP_DEG` or less,
each solve from the circulation of the step before. From zero circulation the solve of the
kitefoil at 10 deg ends on different stalled solutions (lift coefficient 0.30 to 1.10 for depths
where the ramp gives 0.95 to 1.15)."""
MORCH_REYNOLDS = 4.3e5
"""The middle of the two speeds of `morch1992`: one polar, so that one core has all conditions."""
WAVE_STEPS, WAVE_PERIODS = 160, 4


def wings(case: Case) -> list[asb.Wing]:
    """The foils of the craft as wings. LL reads `xyz_le` in body axes (x forward, z down), as
    HS does, not in the axes of aerosandbox (`fcs_sim/panels.py`).
    LL takes one airfoil for an element of the planform: that of the middle section of the foil.
    Only the kitefoil has more than one; its zero-lift angles (thin-airfoil theory) are within
    0.04 deg along each foil."""
    found = []
    for part in case.craft.parts:
        if not isinstance(part, cases.hs.Foil):
            continue
        middle = part.sections[len(part.sections) // 2].airfoil
        airfoil = asb.Airfoil(
            name=re.sub("[^0-9A-Za-z]+", "_", f"a {part.name} {middle.name}").strip("_"),
            coordinates=np.asarray([*reversed(middle.upper), *middle.lower[1:]], float))
        flaps = [asb.ControlSurface(name=f.name, symmetric=True, hinge_point=f.hinge_x_over_c)
                 for f in part.flaps]
        found.append(asb.Wing(name=part.name, symmetric=False, xsecs=[asb.WingXSec(
            xyz_le=list(s.le_m), chord=s.chord_m,
            twist=math.degrees(s.twist_rad), airfoil=airfoil,
            control_surfaces=flaps) for s in part.sections]))
    return found


def core(case: Case, group: Sequence[Condition], n_crit: float, resolution: int,
         reynolds: float | None = None, **unsteady: bool) -> LLCore:
    """The core for the conditions `group` (all with a free surface, or all with none)."""
    lifting = wings(case)
    speeds = [c.speed_ms for c in group]
    re = reynolds or max(speeds) * case.chord_m / case.viscosity_m2s
    settings: dict[str, Any] = {"fs_treatment": None}
    depths = [c.depth_m for c in group if c.depth_m is not None]
    if depths:
        settings = {"fs_treatment": "green",
                    "green_offset_range": (-1.001 * max(depths), -0.999 * min(depths)),
                    "green_speed_range": (0.95 * min(speeds), 1.05 * max(speeds))}
    return LLCore(wings=lifting, spanwise_resolution=resolution,
                  polars=make_polars_for_wings(lifting, Re=re, n_crit=n_crit),
                  **settings, **unsteady).enable_jax(n_crit=n_crit)


def rotation(pitch: jax.Array, roll: jax.Array) -> tuple[jax.Array, jax.Array]:
    """The body attitude (yaw 0) as a quaternion, and the body axes of the earth x axis."""
    cp, sp, cr, sr = (jnp.cos(0.5 * pitch), jnp.sin(0.5 * pitch), jnp.cos(0.5 * roll),
                      jnp.sin(0.5 * roll))
    q = jnp.array([cr * cp, sr * cp, cr * sp, -sr * sp])
    ahead = jnp.array([jnp.cos(pitch), jnp.sin(roll) * jnp.sin(pitch),
                       jnp.cos(roll) * jnp.sin(pitch)])
    return q, ahead


def solve(case: Case, group: Sequence[Condition], n_crit: float, resolution: int,
          reynolds: float | None = None) -> tuple[list[dict[str, Any]], int]:
    """The coefficients of each condition of `group`: `cl` (the force normal to the motion,
    its size with the sign of the upward part), `cd`, and `cl_wings` (the upward force of each
    foil, with no junction and no wave part)."""
    ll = core(case, group, n_crit, resolution, reynolds)
    flapped = bool(ll.spec._n_flaps)

    highest = max(abs(c.alpha_deg) for c in group)
    steps = math.ceil(highest / RAMP_DEG) if highest > RAMP_FROM_DEG else 1

    def forces(gamma: Any, speed: Any, alpha: Any, roll: Any, depth: Any,
               flap: Any) -> tuple[Any, Any]:
        q, ahead = rotation(alpha, roll)
        condition = OperatingPoint(U_freestream=speed * ahead, omega=jnp.zeros(3), q=q,
                                   rho=case.density_kgm3, nu=case.viscosity_m2s)
        env = Env(wave_eta=None, wave_velocity=None, mirror_offset=-depth, g=cases.G)
        control = {"beta_flap": jnp.full(ll.spec._n_flaps, flap)} if flapped else None
        out, _ = ll.evaluate(condition, env, LLState(gamma=gamma), control=control)
        return out.gamma, (out.F_body, out.F_per_panel, out.solve_stalled)

    def ramped(row: Any) -> tuple[Any, Any, Any]:
        speed, alpha, *rest = row
        _, found = jax.lax.scan(lambda gamma, part: forces(gamma, speed, part * alpha, *rest),
                                jnp.zeros(ll.spec.n), jnp.arange(1, steps + 1) / steps)
        return jax.tree.map(lambda v: v[-1], found)

    rows = jnp.asarray([[c.speed_ms, math.radians(c.alpha_deg), math.radians(c.roll_deg),
                         c.depth_m or 0.0, math.radians(c.flap_deg)] for c in group])
    total, panels, stalled = jax.jit(lambda r: jax.lax.map(
        ramped, r, batch_size=BATCH))(rows)
    found = []
    for k, c in enumerate(group):
        ahead = np.asarray(rotation(rows[k, 1], rows[k, 2])[1], float)
        a, r = math.radians(c.alpha_deg), math.radians(c.roll_deg)
        up = -np.array([-math.sin(a), math.sin(r) * math.cos(a), math.cos(r) * math.cos(a)])
        pressure = 0.5 * case.density_kgm3 * c.speed_ms**2 * case.area_m2
        force = np.asarray(total[k], float)
        side = force - (force @ ahead) * ahead
        lift = math.copysign(float(np.linalg.norm(side)), float(side @ up))
        by_wing = [float(np.asarray(panels[k], float)[slice(*span)].sum(axis=0) @ up) / pressure
                   for span in ll.spec.wing_ranges]
        if not math.isfinite(lift):
            raise FloatingPointError(f"LL gives a value that is not finite at {c}")
        found.append({**asdict(c), "cl": lift / pressure, "cd": -float(force @ ahead) / pressure,
                      "cl_wings": by_wing, "stalled": bool(np.any(np.asarray(stalled[k])))})
    return found, int(ll.spec.n)


def steady(name: str, case: Case) -> dict[str, Any]:
    """Each setting on each speed; the conditions with no free surface are a group of their own."""
    speeds = cases.speeds(case)
    runs: dict[str, Any] = {}
    panels: dict[str, int] = {}
    for setting, n_crit, resolution in SETTINGS:
        rows: list[dict[str, Any]] = []
        for speed in speeds if resolution == RESOLUTION else speeds[len(speeds) // 2:][:1]:
            for surface in (True, False):
                group = [c for c in case.conditions
                         if c.speed_ms == speed and (c.depth_m is not None) == surface]
                if group:
                    start = time.perf_counter()
                    more, panels[setting] = solve(case, group, n_crit, resolution)
                    rows += more
                    print(f"{name} {setting} {speed:.3f} m/s: {len(group)} conditions, cl "
                          f"{more[0]['cl']:.4f} to {more[-1]['cl']:.4f}, "
                          f"{time.perf_counter() - start:.0f} s", flush=True)
        runs[setting] = rows
    return {"runs": runs, "panels": panels}


def morch() -> dict[str, Any]:
    """The aft foil alone and behind the forward foil: `cl_wings` has the aft foil first."""
    d = cases.data("morch1992_tandem")
    runs: dict[str, Any] = {}
    count = 0
    keys: list[tuple[str, float | None, float]] = [("alone", None, 0.0)]
    keys += [(f"front {front:g} spacing {spacing:g}", spacing, front)
             for front in (0.0, 4.0) for spacing in d["spacings_m"]]
    for key, spacing, front in keys:
        case = cases.morch1992(spacing, front)
        runs[key], count = solve(case, case.conditions, 0.0, RESOLUTION, MORCH_REYNOLDS)
        print(f"morch1992 {key}: aft cl " + ", ".join(
            f"{r['cl_wings'][0]:.4f}" for r in runs[key]), flush=True)
    return {"runs": runs, "panels": {"n_crit 0, two foils": count}}


def waves() -> dict[str, Any]:
    """The foil of Wilson (1983) half a chord deep in regular head waves (`walree1999` Fig.
    5.33), with the chord 0.2 m and the wave of `scripts/validate_sea.py` part p2. `steady`: the
    solve of each instant (the default of LL); `unsteady`: with the two lags of LL (Wagner on the
    circulation, Sears on the gust). The first harmonic of the lift on the last period."""
    d = cases.data("walree1999_fig533")
    chord, amplitude = 0.2, 0.2 * d["wave_amplitude_over_chord"]
    depth = d["submergence_over_chord"] * chord
    section = cases._section("NACA 64A010", cases.data("wilson1983_calm"))
    half = 0.5 * d["aspect_ratio"] * chord
    craft = cases._wing("wilson1983_waves", [
        cases.hs.Section((0.25 * chord, y, 0.0), chord, section) for y in (-half, half)])
    area, density = d["aspect_ratio"] * chord**2, 1025.0
    runs: dict[str, Any] = {"steady": [], "unsteady": []}
    for froude in d["chord_froude"]:
        speed = froude * math.sqrt(cases.G * chord)
        case = Case(craft, area, chord, 1.19e-6, (Condition(speed, 0.0, depth),), density)
        for name in runs:
            lags = {"unsteady": True, "enable_sears_gust": True} if name == "unsteady" else {}
            ll = core(case, case.conditions, 9.0, RESOLUTION, **lags)
            x = jnp.asarray(ll.cp)[:, 0]
            n = ll.spec.n
            condition = OperatingPoint(
                U_freestream=jnp.array([speed, 0.0, 0.0]), omega=jnp.zeros(3),
                q=jnp.array([1.0, 0.0, 0.0, 0.0]), rho=density, nu=case.viscosity_m2s)

            def march(omega_e: jax.Array, omega: jax.Array, ll: LLCore = ll, n: int = n,
                      x: jax.Array = x, condition: Any = condition,
                      lagged: bool = bool(lags)) -> jax.Array:
                k = omega**2 / cases.G
                orbital = omega * amplitude * jnp.exp(-k * depth)
                dt = 2.0 * jnp.pi / omega_e / WAVE_STEPS

                def at(t: jax.Array, y: jax.Array) -> tuple[jax.Array, jax.Array]:
                    # head sea: the crest moves aft over the foil; eta = a cos(k x + omega_e t)
                    phase = k * x + omega_e * t
                    # orbital velocity: with the crest motion (aft) under a crest; up when
                    # the surface rises (body axes: x forward, z down)
                    velocity = orbital * jnp.stack(
                        [-jnp.cos(phase), jnp.zeros(n), jnp.sin(phase)], axis=1)
                    env = Env(wave_eta=amplitude * jnp.cos(phase), wave_velocity=velocity,
                              mirror_offset=-depth, g=cases.G)
                    state = LLState(gamma=jnp.zeros(n)) if not lagged else LLState(
                        gamma=jnp.zeros(n), wagner=WagnerState(y1=y[0], y2=y[1]),
                        sears=SearsState(y_S1=y[2], y_S2=y[3]))
                    out, _ = ll.evaluate(condition, env, state)
                    rate = jnp.zeros_like(y) if not lagged else jnp.stack([
                        out.wagner_dot.y1, out.wagner_dot.y2,
                        out.sears_dot.y_S1, out.sears_dot.y_S2])
                    return -out.F_body[2], rate

                def step(y: jax.Array, i: jax.Array) -> tuple[jax.Array, jax.Array]:
                    lift, first = at(i * dt, y)
                    _, middle = at((i + 0.5) * dt, y + 0.5 * dt * first)
                    return y + dt * middle, lift

                steps = jnp.arange(WAVE_STEPS * (WAVE_PERIODS if lagged else 1))
                lift = jax.lax.scan(step, jnp.zeros((4, n)), steps)[1][-WAVE_STEPS:]
                turn = jnp.exp(-2j * jnp.pi * jnp.arange(WAVE_STEPS) / WAVE_STEPS)
                return 2.0 * jnp.mean(lift * turn)

            k_es = np.asarray(d["k_e"][f"{froude:g}"])
            omega_e = 2.0 * k_es * speed / chord
            omega = (-1.0 + np.sqrt(1.0 + 4.0 * speed / cases.G * omega_e)) / (2.0 * speed
                                                                              / cases.G)
            fit = np.asarray(jax.jit(jax.vmap(march))(jnp.asarray(omega_e), jnp.asarray(omega)))
            scale = 0.5 * density * speed**2 * area * 2.0 * amplitude / chord
            runs[name] += [{"chord_froude": froude, "k_e": float(k), "lift": float(abs(f)) / scale,
                            "phase_deg": math.degrees(float(np.angle(f)))}
                           for k, f in zip(k_es, fit, strict=True)]
            print(f"wilson1983_waves {name} Fn {froude}: " + ", ".join(
                f"{r['lift']:.4f}" for r in runs[name][-len(k_es):]), flush=True)
    return {"runs": runs}


def commit(folder: Path) -> str:
    return subprocess.run(["git", "-C", str(folder), "describe", "--always", "--dirty"],
                          capture_output=True, text=True, check=True).stdout.strip()


def main() -> None:
    fs2, names = Path(sys.argv[1]).resolve(), sys.argv[2:]
    special = {"morch1992": morch, "wilson1983_waves": waves}
    RESULTS.mkdir(exist_ok=True)
    for name in names or [*cases.CASES, *special]:
        found = special[name]() if name in special else steady(name, cases.CASES[name]())
        found["version"] = {"fcs_sandbox2": commit(fs2), "hydrosandbox3": commit(cases.ROOT),
                            "date": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
                            "device": str(jax.devices()[0]), "jax": jax.__version__}
        path = RESULTS / f"{name}_ll.json"
        path.write_text(json.dumps(found, indent=1, sort_keys=True) + "\n")
        print(f"wrote {path}", flush=True)


if __name__ == "__main__":
    main()
