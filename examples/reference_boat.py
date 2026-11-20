"""Build the reference boat and its mesh plan, and print their description.

Run: `pixi run python examples/reference_boat.py`
"""

import hydrosandbox as hs


def main() -> None:
    """Build the reference boat and its mesh plan, and print `hs.describe(vessel, plan).text()`."""
    vessel = hs.reference_boat()
    plan = hs.MeshPlan.for_vessel(
        vessel, dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0)
    )
    print(hs.describe(vessel, plan).text())


if __name__ == "__main__":
    main()
