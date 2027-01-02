"""The highest lift of the made section tables against wind-tunnel and water-tunnel tests: it writes
`docs/validation/highest_lift.md` (design
`docs/superpowers/specs/2027-01-02-highest-lift-low-re-design.md`, sections 2 and 8). It runs in
the pixi environment `tables`, in about a minute:

    pixi run -e tables python -m scripts.highest_lift_record

For each test it makes the sweep of the table maker (`make_tables.aero`, flap 0) at the Reynolds
number of the test and corrects it (`section_stall.corrected_sweeps`). "Before" is the rule before
2027-01-02: the scale of each Reynolds number, with the chart of eq. 8.3 held below 3 million, and
all of it in the angle (`shifted`). The measured lift curves are in `scripts/lift_curves.py`.

The measured values were read by eye from plots: about 0.01 on the lift of `loftin1949`, 0.02 on
the others, 1 deg on the angle."""

import functools
from pathlib import Path

import aerosandbox
import numpy as np

import hydrosandbox as hs
from hydrosandbox.definition.section_stall import (
    HOLD_RE,
    corrected_sweeps,
    highest_lift,
    stall_shape,
)
from hydrosandbox.definition.section_table import (
    TABLE_ALPHA_DEG,
    TABLE_FREE_XTR,
    TABLE_N_CRIT,
    TABLE_TRIP,
)
from scripts.lift_curves import CURVES
from scripts.make_tables import aero

PAGE = Path(__file__).resolve().parents[1] / "docs" / "validation" / "highest_lift.md"

LOFTIN_RE = (0.7, 1.0, 1.5, 2.0, 3.0, 6.0, 9.0)
LOFTIN = {
    "642-415": (1.20, 1.24, 1.31, 1.375, 1.48, 1.615, 1.645),
    "643-418": (1.225, 1.255, 1.29, 1.31, 1.355, 1.485, 1.575),
    "641-012": (0.86, 0.935, 1.135, 1.195, 1.435, 1.43, 1.445),
    "632-415": (1.265, 1.305, 1.36, 1.415, 1.54, 1.63, 1.67),
    "652-415": (1.17, 1.24, 1.30, 1.345, 1.445, 1.59, 1.62),
    "662-415": (1.15, 1.165, 1.235, 1.335, 1.47, 1.605, 1.61),
    "0012": (1.06, 1.16, 1.24, 1.335, 1.525, 1.595, 1.59),
    "4412": (1.375, 1.39, 1.44, 1.48, 1.505, 1.63, 1.665),
    "4415": (1.415, 1.39, 1.41, 1.465, 1.425, 1.575, 1.635),
    "23012": (1.175, 1.30, 1.43, 1.505, 1.615, 1.745, 1.80),
    "23015": (1.31, 1.345, 1.395, 1.48, 1.485, 1.70, 1.72),
}
"""`loftin1949` Fig. 19 to 22, smooth, no flap: the highest lift at `LOFTIN_RE` (million). The 23015
was tested at 2.6 million, not 3."""

FREE, TRIP = TABLE_FREE_XTR, TABLE_TRIP
OTHERS = (
    ("0012", 0.36, 0.96, 11.5, FREE, "sheldahl1981"),
    ("0012", 0.70, 1.01, 11.5, FREE, "sheldahl1981"),
    ("0012", 0.86, 1.13, 13.0, FREE, "sheldahl1981"),
    ("0012", 1.76, 1.33, 14.2, FREE, "sheldahl1981"),
    ("0015", 0.36, 1.07, 13.5, FREE, "sheldahl1981"),
    ("0015", 0.49, 1.13, 14.0, FREE, "sheldahl1981"),
    ("0015", 0.69, 1.14, 14.5, FREE, "sheldahl1981"),
    ("0015", 1.95, 1.10, 12.8, FREE, "piziali1994"),
    ("0015", 1.95, 1.16, 12.8, TRIP, "piziali1994"),
    ("0020", 0.29, 1.05, None, FREE, "simonet2024a"),
    ("4409", 0.25, 1.28, 16.0, FREE, "ostowari1985"),
    ("4409", 0.50, 1.30, 15.5, FREE, "ostowari1985"),
    ("4412", 0.25, 1.35, 17.0, FREE, "ostowari1985"),
    ("4412", 0.50, 1.345, 17.0, FREE, "ostowari1985"),
    ("4412", 1.00, 1.33, 17.0, FREE, "ostowari1985"),
    ("4412", 0.55, 1.40, 15.0, FREE, "kermeen1956"),
    ("4412", 0.80, 1.38, 15.0, FREE, "kermeen1956"),
    ("4415", 0.25, 1.43, 19.0, FREE, "ostowari1985"),
    ("4415", 0.50, 1.42, 17.0, FREE, "ostowari1985"),
    ("4415", 0.75, 1.40, 18.0, FREE, "ostowari1985"),
    ("4415", 1.00, 1.33, 13.5, FREE, "ostowari1985"),
    ("4418", 0.25, 1.50, 18.0, FREE, "ostowari1985"),
    ("4418", 0.50, 1.46, 19.0, FREE, "ostowari1985"),
    ("4418", 1.00, 1.40, 20.0, FREE, "ostowari1985"),
    ("S809", 1.00, 1.04, 15.0, FREE, "ramsay1996"),
    ("66-012", 0.89, 0.75, None, FREE, "kermeen1956a"),
    ("66-012", 1.19, 0.75, None, FREE, "kermeen1956a"),
)
"""The other laboratories: section, Reynolds number (million), highest lift, its incidence (deg),
transition, source."""

NACA_66_012 = np.array([
    (0, 0), (0.5, 0.906), (0.75, 1.087), (1.25, 1.358), (2.5, 1.808), (5, 2.496), (7.5, 3.037),
    (10, 3.496), (15, 4.234), (20, 4.801), (25, 5.238), (30, 5.568), (35, 5.803), (40, 5.947),
    (45, 6.0), (50, 5.965), (55, 5.836), (60, 5.588), (65, 5.139), (70, 4.515), (75, 3.767),
    (80, 2.944), (85, 2.083), (90, 1.234), (95, 0.474), (100, 0)]) / 100.0
"""The upper side of the 66-012, x/c and y/c (`kermeen1956a`)."""

S809 = np.array([
    (18, .023), (16.857, .25), (14.999, .59), (13.385, .887), (12.688, 1.021), (11.992, 1.154),
    (11.293, 1.291), (10.249, 1.498), (9.201, 1.636), (8.516, 1.769), (7.828, 1.813),
    (7.128, 1.822), (6.419, 1.804), (5.71, 1.762), (5, 1.699), (4.307, 1.613), (3.701, 1.505),
    (2.939, 1.37), (2.27, 1.208), (1.62, 1.015), (1.028, .79), (.509, .529), (.256, .355),
    (.146, .254), (.047, .14), (0, 0), (.067, -.151), (.202, -.256), (.344, -.347), (.715, -.545),
    (1.271, -.796), (1.867, -1.028), (2.491, -1.24), (3.134, -1.431), (3.784, -1.559),
    (4.45, -1.735), (5.119, -1.849), (5.805, -1.924), (6.494, -1.96), (7.184, -1.949),
    (7.871, -1.892), (8.563, -1.78), (9.246, -1.633), (10.249, -1.375), (11.296, -1.096),
    (12.001, -.878), (12.683, -.74), (13.372, -.578), (14.999, -.252), (16.76, -.022),
    (18, 0)]) / 18.0
"""The measured model of `ramsay1996`, chord 18 in."""


@functools.lru_cache(None)
def airfoil(name: str) -> hs.Airfoil:
    """The section `name` of the two lists."""
    if name == "S809":
        points = S809
    elif name == "66-012":
        points = np.vstack([NACA_66_012[::-1], NACA_66_012[1:] * (1.0, -1.0)])
    else:
        # The file of a 6-series section can have no number of the drag bucket: 641-012, n64012.
        short = name[:2] + name.split("-")[-1]
        for word in (f"naca{name}", *(head + tail for tail in (name.replace("-", ""), short)
                                      for head in ("naca", "n"))):
            points = aerosandbox.Airfoil(word).coordinates
            if points is not None:
                break
        else:
            raise SystemExit(f"aerosandbox has no section {name}")
    smooth = aerosandbox.Airfoil(name, coordinates=points).repanel(120)
    return hs.Airfoil.from_points(name, np.asarray(smooth.coordinates, float))


@functools.lru_cache(None)
def sweep(name: str, re: float, xtr: float) -> np.ndarray:
    return aero(airfoil(name), None, 0.0, re, xtr, TABLE_N_CRIT)["CL"]


def zero_lift(alpha: np.ndarray, cl: np.ndarray) -> float:
    """The zero-lift angle of a curve: of the line through its points of a lift below 0.5."""
    small = np.abs(cl) < 0.5
    slope, offset = np.polyfit(alpha[small], cl[small], 1)
    return float(-offset / slope)


def shifted(cl: np.ndarray, scale: float) -> np.ndarray:
    """The positive lift with all of the scale in the angle: `cl(a0 + m x) / m`."""
    zero = zero_lift(TABLE_ALPHA_DEG, cl)
    x = TABLE_ALPHA_DEG - zero
    return np.where(x > 0.0, np.interp(zero + scale * x, TABLE_ALPHA_DEG, cl) / scale, cl)


def now(name: str, re: float, xtr: float) -> np.ndarray:
    """The sweep as the simulator corrects it."""
    cl = sweep(name, re, xtr)
    ends = np.array([[row.max(), row.min()] for row in (cl, sweep(name, HOLD_RE, xtr))])
    return corrected_sweeps(
        cl[None, None], np.zeros((1, 1, cl.size)), np.radians(TABLE_ALPHA_DEG), np.array([re]),
        np.zeros(1), stall_shape(airfoil(name)), ends)[0][0, 0]


def three_peaks(name: str, re: float, xtr: float) -> np.ndarray:
    """`(3, 2)`: the highest lift and its incidence (deg) of the table, before and now."""
    cl = sweep(name, re, xtr)
    before = shifted(cl, max(1.0, cl.max() / highest_lift(stall_shape(airfoil(name)), re)))
    return np.array([[row.max(), TABLE_ALPHA_DEG[row.argmax()]]
                     for row in (cl, before, now(name, re, xtr))])


def curve_errors(name: str, re: float, points: tuple[tuple[float, float], ...]) -> np.ndarray:
    """`(N, 3)`: the error of the lift of the table, of the scale of `HOLD_RE` with all of it in the
    angle, and of the rule now, at each measured point from 30 % of the stall angle to the stall.
    The angles are from zero lift, so an offset of the measured angle does not count."""
    alpha, lift = np.array(points).T
    x = alpha - zero_lift(alpha, lift)
    top = int(lift.argmax())
    use = (x > 0.3 * x[top]) & (np.arange(x.size) <= top)
    cl, at = sweep(name, re * 1e6, FREE), max(re * 1e6, HOLD_RE)
    scale = max(1.0, sweep(name, at, FREE).max() / highest_lift(stall_shape(airfoil(name)), at))
    own = TABLE_ALPHA_DEG - zero_lift(TABLE_ALPHA_DEG, cl)
    return np.stack([np.interp(x[use], own, row) - lift[use]
                     for row in (cl, shifted(cl, scale), now(name, re * 1e6, FREE))], axis=1)


def curve_row(name: str, errors: list[np.ndarray]) -> str:
    """One row: the count of the curves, then rms and mean of the error of each of the three."""
    cells = (f"{np.sqrt((e**2).mean()):.3f} / {e.mean():+.3f}" for e in np.concatenate(errors).T)
    return f"| {name} | {len(errors)} | " + " | ".join(cells) + " |"


def summary(name: str, ratio: np.ndarray) -> str:
    """One row: the count, then mean and rms of the error of each of the three."""
    cells = (f"{r.mean():.2f} / {np.sqrt(((r - 1.0) ** 2).mean()):.3f}" for r in ratio.T)
    return f"| {name} | {len(ratio)} | " + " | ".join(cells) + " |"


def page() -> str:
    """The text of the page."""
    tests = [(name, 2.6 if (name, re) == ("23015", 3.0) else re, top)
             for name, tops in LOFTIN.items() for re, top in zip(LOFTIN_RE, tops, strict=True)]
    ratio = np.array([three_peaks(name, re * 1e6, FREE)[:, 0] / top for name, re, top in tests])
    at = np.array([re for _, re, _ in tests])
    peaks = np.array([three_peaks(name, re * 1e6, xtr) for name, re, _, _, xtr, _ in OTHERS])
    other = peaks[:, :, 0] / np.array([top for _, _, top, *_ in OTHERS])[:, None]
    angle = np.array([np.nan if a is None else a for _, _, _, a, *_ in OTHERS])
    late = peaks[:, :, 1] - angle[:, None]
    curves = [(name, re, curve_errors(name, re, points)) for name, re, _, points in CURVES]
    groups = (("Re 0.5 to 1 million", lambda n, re: re <= 1.0 and n != "S809"),
              ("Re 3 million", lambda n, re: re == 3.0),
              ("Re 6 and 9 million", lambda n, re: re > 5.0),
              ("S809, Re 1 million", lambda n, re: n == "S809"), ("All", lambda n, re: True))
    bands = (("0.7 to 1", 0.6, 1.1), ("1.5 to 2", 1.4, 2.1), ("3", 2.5, 3.1), ("6 to 9", 5.0, 10.0))
    return "\n".join([
        "# The highest lift of the section tables against tests", "",
        "Made by `scripts/highest_lift_record.py`; do not edit by hand. The rule and its limits:",
        "`docs/superpowers/specs/2027-01-02-highest-lift-low-re-design.md`.", "",
        "- Table: the sweep of the table maker (NeuralFoil), as made.",
        "- Before: corrected at each Reynolds number, with the chart held below 3 million.",
        "- Now: below 9 million, the scale of 9 million; half of it in the angle, half in a",
        "  bend.", "",
        "The measured values were read by eye from plots. The point 9 million was selected with",
        "these same tests, so they are not fully independent.", "",
        "## Highest lift, computed / measured (mean / rms of the error)", "",
        "| Test | Points | Table | Before | Now |", "|---|---|---|---|---|",
        *(summary(f"`loftin1949`, Re {word} million", ratio[(at > low) & (at < high)])
          for word, low, high in bands),
        summary("Other laboratories, Re 0.25 to 1.95 million", other), "",
        "## Stall angle, computed less measured, other laboratories", "",
        "| | Table | Before | Now |", "|---|---|---|---|",
        "| Mean, deg | " + " | ".join(f"{v:+.1f}" for v in np.nanmean(late, axis=0)) + " |",
        "| Rms, deg | " + " | ".join(f"{v:.1f}" for v in np.sqrt(np.nanmean(late**2, axis=0)))
        + " |", "",
        "## The lift up to the stall, computed less measured (rms / mean of the error)", "",
        "Measured curves of `scripts/lift_curves.py`; the angles are from zero lift. \"All in the",
        "angle\": the same scale as now, with no bend. The two halves were selected with these",
        "curves.",
        "", "| Curves | Count | Table | All in the angle | Now |", "|---|---|---|---|---|",
        *(curve_row(word, [e for n, re, e in curves if keep(n, re)]) for word, keep in groups), "",
        "## Other laboratories, each test", "",
        "| Section | Re, million | Source | Measured | Table | Before | Now |",
        "|---|---|---|---|---|---|---|",
        *(f"| {name} | {re:g} | `{source}`{', tripped' if xtr == TRIP else ''} | {top:.2f}"
          + (f" at {a:g} deg" if a is not None else "") + " | "
          + " | ".join(f"{cl:.2f} at {deg:g} deg" for cl, deg in peak) + " |"
          for (name, re, top, a, xtr, source), peak in zip(OTHERS, peaks, strict=True)), "",
    ])


if __name__ == "__main__":
    PAGE.write_text(page(), encoding="utf-8")
    print(f"wrote {PAGE}")
