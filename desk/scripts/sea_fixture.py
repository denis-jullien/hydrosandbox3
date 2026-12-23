"""Write the sea fixture of the desk page: heights of the core that the page must give.

    pixi run python desk/scripts/sea_fixture.py

It writes `desk/web/src/lib/waves/fixtures/plant_sea.json`: for each case the tables of
`/fcs/plant/sea` (before, after, start and length of the fade) and `Sea.height_m` of
`Fade.at(t)` at fixed points (NED, m) and times (s). `sea.test.ts` reads it. Run it again only
when the rule of the sea changes in the core."""

import json
from pathlib import Path

import numpy as np

import hydrosandbox as hs
from hydrosandbox.plant.fade import Fade

OUT = Path(__file__).resolve().parents[1] / "web/src/lib/waves/fixtures/plant_sea.json"
POINTS = [(0.0, 0.0), (3.0, -4.0), (-20.0, 7.5), (41.0, 12.0), (1500.0, -800.0)]


def table(sea: hs.Sea | None) -> dict[str, list[float]]:
    names = ("amplitude_m", "omega_rads", "toward_rad", "phase_rad")
    return {name: [] if sea is None else getattr(sea, name).tolist() for name in names}


def case(name: str, fade: Fade, times: list[float]) -> dict[str, object]:
    heights = []
    for t in times:
        sea = fade.at(t)
        heights.append([0.0] * len(POINTS) if sea is None
                       else sea.height_m(np.array(POINTS), t).tolist())
    return {"name": name, "before": table(fade.old), "after": table(fade.new),
            "fade_start_s": fade.start_s, "fade_length_s": fade.length_s, "times_s": times,
            "height_m": heights,
            "significant_height_m": None if fade.new is None else fade.new.significant_height_m}


def main() -> None:
    regular = hs.Sea.regular(height_m=0.4, period_s=3.0, from_deg=30.0)
    wind = hs.Sea.jonswap(significant_height_m=0.3, peak_period_s=3.0, from_deg=0.0, seed=1)
    swell = hs.Sea.jonswap(significant_height_m=0.2, peak_period_s=4.0, from_deg=70.0, seed=2)
    big = Fade(wind, swell, 0.0, 4.0).at(2.0)
    cases = [
        case("regular", Fade(None, regular, -5.0, 5.0), [0.0, 7.3, 600.0]),
        case("jonswap225", Fade(None, wind, -5.0, 5.0), [0.0, 7.3, 600.0]),
        case("components450", Fade(None, big, -5.0, 5.0), [0.0, 7.3]),
        case("fade", Fade(regular, wind, 10.0, 5.0), [9.0, 10.0, 11.5, 14.0, 15.0, 20.0]),
        case("to_calm", Fade(regular, None, 10.0, 5.0), [11.0, 16.0]),
    ]
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({"points_ne_m": POINTS, "cases": cases}) + "\n")


if __name__ == "__main__":
    main()
