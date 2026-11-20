"""Build the reference boat and print its name, parts, controls and frame tree.

Run: `pixi run python examples/reference_boat.py`
"""

import hydrosandbox as hs


def describe(vessel: hs.Vessel[hs.ReferenceParts]) -> str:
    """The vessel name, the part names, the controls and the frame tree, as text."""
    lines = [
        f"vessel: {vessel.name}",
        f"parts ({len(vessel.part_names())}): {', '.join(vessel.part_names())}",
        f"controls ({len(vessel.controls())}): {', '.join(str(c) for c in vessel.controls())}",
        "frames:",
        str(vessel.frames),
    ]
    return "\n".join(lines)


def main() -> None:
    """Build the reference boat and print it."""
    print(describe(hs.reference_boat()))


if __name__ == "__main__":
    main()
