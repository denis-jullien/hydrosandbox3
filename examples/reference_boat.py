"""Build the reference boat and its solve, and print their description.

Run: `pixi run python examples/reference_boat.py`
"""

import hydrosandbox as hs


def main() -> None:
    """Build the reference boat and its solve, and print `hs.describe(vessel, solve).text()`."""
    vessel = hs.reference_boat()
    solve = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0))
    print(hs.describe(vessel, solve).text())


if __name__ == "__main__":
    main()
