"""Run the lifting line (LL) of fcs-sandbox2 on the `wadlin1955` cases of this repository.

The page `docs/validation/compare/wadlin1955.qmd` compares three columns: the measurement, HS and
LL. The HS values exist (`scripts/validate_free_surface.py --parts m1`, `scripts/validate_lift.py
--parts c10`). This script makes the LL values for the same input. LL needs JAX and aerosandbox,
so it runs with the Python of the `ros` environment of fcs-sandbox2, from the root of
hydrosandbox3:

    <fcs-sandbox2>/.pixi/envs/ros/bin/python -B scripts/compare_ll_wadlin1955.py <fcs-sandbox2>

It writes `docs/validation/compare/wadlin1955_ll.json`. The first run on a machine also makes the
wave table of LL (251 MB in `<fcs-sandbox2>/.cache/fcs/green`, some minutes).

The same input as HS:
- The geometry, the water and the section come from the data files of `tests/validation/data`: the
  section is Table I of the report with the point (0, 0), as `tests/data/crafts/wadlin_ar10.py`.
  No number comes from `fcs_sim.validation` (its points are not used).
- The speed, the depth and the incidences are those of the two HS checks. The incidence is a
  pitch about the quarter-chord point, which stays at its depth, and the motion is level.
- The lift coefficient is the force normal to the motion over `q S`. The slope and the zero-lift
  angle are the least-squares line over -3 to 4 deg.

The LL model: `LLCore` with the steady Green free surface (`fs_treatment="green"`) and one section
polar (NeuralFoil) at the Reynolds number of each speed. Two settings of the polar:
- `n_crit 0`: the default of LL (early transition);
- `n_crit 9`: the natural transition, the setting of the free tables of HS.
The panel count (`spanwise_resolution`) is `RESOLUTION`; `resolution` in the file gives the slope
with other counts.
"""

import datetime
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import aerosandbox as asb  # pyright: ignore[reportMissingImports]
import jax  # pyright: ignore[reportMissingImports]
import jax.numpy as jnp  # pyright: ignore[reportMissingImports]
import numpy as np
from fcs_sim.api import Env, OperatingPoint  # pyright: ignore[reportMissingImports]
from fcs_sim.ll_core.core import LLCore  # pyright: ignore[reportMissingImports]
from fcs_sim.ll_core.state import LLState  # pyright: ignore[reportMissingImports]
from fcs_sim.polars.polar import make_polars_for_wings  # pyright: ignore[reportMissingImports]

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "tests" / "validation" / "data"
OUTPUT = ROOT / "docs" / "validation" / "compare" / "wadlin1955_ll.json"
FPS = 0.3048
ALPHA_DEG = (-3.0, -2.0, -1.0, 0.0, 1.0, 2.0, 3.0, 4.0)
AR4_SPEEDS_FPS = (15.0, 20.0, 25.0, 30.0, 35.0)
AR10_SPEEDS_FPS = (7.0, 9.0, 11.0, 13.0, 15.0, 17.0, 20.0, 22.0, 25.0, 30.0, 35.0, 40.0)
"""From 7 fps: at 5 fps this span is outside the wave table of LL (`DEFAULT_GRID`, b_max 5.7)."""
AR10_DEPTHS_C = (0.84, 3.84)
N_CRITS = (0.0, 9.0)
RESOLUTION = 16
RESOLUTIONS = (8, 16, 32)
RESOLUTION_FPS = 25.0
AR4_NU_M2S = 1.15e-5 * FPS**2
"""Tank no. 2 at 70 F (`model.water` of the data file), as in `wadlin_ar4.py` of the HS check."""


def section(table: dict[str, Any]) -> asb.Airfoil:
    """NACA 64A412 of Table I: the Selig loop of `wadlin_ar10.airfoil`, over the chord of 8 in."""
    loop = [*reversed(table["upper"]), (0.0, 0.0), *table["lower"]]
    return asb.Airfoil(name="NACA64A412_table_i", coordinates=np.asarray(loop, float) / 8.0)


def foil(airfoil: asb.Airfoil, chord: float, span: float) -> asb.Wing:
    """The rectangular foil (x aft, z up) with its quarter-chord line through the origin."""
    return asb.Wing(name="hydrofoil", symmetric=False, xsecs=[
        asb.WingXSec(xyz_le=[-0.25 * chord, y, 0.0], chord=chord, airfoil=airfoil)
        for y in (-0.5 * span, 0.5 * span)])


def lift(wing: asb.Wing, chord: float, span: float, speed: float, density: float,
         viscosity: float, depths_c: tuple[float, ...], n_crit: float,
         resolution: int = RESOLUTION) -> tuple[np.ndarray, int]:
    """The lift coefficient at each depth and incidence, (depths, incidences), and the number of
    panels."""
    reynolds = speed * chord / viscosity
    core = LLCore(
        wings=[wing], spanwise_resolution=resolution,
        polars=make_polars_for_wings([wing], Re=reynolds, n_crit=n_crit), fs_treatment="green",
        green_offset_range=(-max(depths_c) * chord, -min(depths_c) * chord),
        green_speed_range=(0.9 * speed, 1.1 * speed)).enable_jax(n_crit=n_crit)

    def coefficient(alpha: jax.Array, depth: jax.Array) -> jax.Array:
        c, s, half = jnp.cos(alpha), jnp.sin(alpha), 0.5 * alpha
        condition = OperatingPoint(
            U_freestream=speed * jnp.array([c, 0.0, s]), omega=jnp.zeros(3),
            q=jnp.array([jnp.cos(half), 0.0, jnp.sin(half), 0.0]), rho=density, nu=viscosity)
        surface = Env(wave_eta=None, wave_velocity=None, mirror_offset=-depth, g=9.81)
        result, _ = core.evaluate(condition, surface, LLState(gamma=jnp.zeros(core.spec.n)))
        force = result.F_body
        return (-force[2] * c + force[0] * s) / (0.5 * density * speed**2 * chord * span)

    alphas = jnp.deg2rad(jnp.asarray(ALPHA_DEG))
    over = jax.jit(jax.vmap(jax.vmap(coefficient, (0, None)), (None, 0)))
    found = np.asarray(over(alphas, jnp.asarray(depths_c) * chord), dtype=float)
    if not np.isfinite(found).all():
        raise FloatingPointError(f"LL gives a value that is not finite at {speed} m/s")
    return found, int(core.spec.n)


def line(cl: np.ndarray) -> dict[str, Any]:
    """The least-squares line `cl = a (alpha - alpha0)` and the values it comes from."""
    slope, at_zero = np.polyfit(ALPHA_DEG, cl, 1)
    return {"slope_per_deg": float(slope), "alpha0_deg": float(-at_zero / slope),
            "cl": [float(v) for v in cl]}


def commit(folder: Path) -> str:
    return subprocess.run(["git", "-C", str(folder), "describe", "--always", "--dirty"],
                          capture_output=True, text=True, check=True).stdout.strip()


def main() -> None:
    fs2 = Path(sys.argv[1]).resolve()
    ar4 = json.loads((DATA / "wadlin1955_ar4.json").read_text())
    ar10 = json.loads((DATA / "wadlin1955_ar10.json").read_text())
    airfoil = section(ar10["table_i"])
    density = ar10["model"]["density_kgm3"]
    cases = {
        "ar4": (ar4["model"], AR4_NU_M2S, AR4_SPEEDS_FPS, tuple(ar4["depths_c"])),
        "ar10": (ar10["model"], ar10["model"]["viscosity_m2s"]["tank_1_44F"], AR10_SPEEDS_FPS,
                 AR10_DEPTHS_C)}
    found: dict[str, Any] = {"runs": {}, "resolution": {}}
    for name, (model, viscosity, speeds, depths) in cases.items():
        chord, span = model["chord_m"], model["span_m"]
        wing = foil(airfoil, chord, span)
        for n_crit in N_CRITS:
            rows = []
            for fps in speeds:
                cl, _ = lift(wing, chord, span, fps * FPS, density, viscosity, depths, n_crit)
                rows += [{"speed_fps": fps, "re": fps * FPS * chord / viscosity, "depth_c": d,
                          **line(cl[k])} for k, d in enumerate(depths)]
                print(f"{name} n_crit {n_crit:g} {fps:g} fps: " + ", ".join(
                    f"{r['depth_c']:g} c {r['slope_per_deg']:.5f}"
                    for r in rows[-len(depths):]), flush=True)
            found["runs"][f"{name} n_crit {n_crit:g}"] = rows
        for count in RESOLUTIONS:
            cl, panels = lift(wing, chord, span, RESOLUTION_FPS * FPS, density, viscosity, depths,
                              N_CRITS[-1], count)
            found["resolution"][f"{name} {count}"] = {
                "panels": panels, "slope_per_deg": {
                    f"{d:g}": line(cl[k])["slope_per_deg"] for k, d in enumerate(depths)}}
    found["alpha_deg"] = list(ALPHA_DEG)
    found["settings"] = {"spanwise_resolution": RESOLUTION, "fs_treatment": "green",
                         "resolution_fps": RESOLUTION_FPS, "resolution_n_crit": N_CRITS[-1]}
    found["version"] = {"fcs_sandbox2": commit(fs2), "hydrosandbox3": commit(ROOT),
                        "date": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
                        "device": str(jax.devices()[0]), "jax": jax.__version__}
    OUTPUT.write_text(json.dumps(found, indent=1, sort_keys=True) + "\n")
    print(f"wrote {OUTPUT}")


if __name__ == "__main__":
    main()
