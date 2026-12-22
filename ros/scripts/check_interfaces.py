"""The check that `pixi run -e ros build-ros` runs first: the package `fcs_interfaces` of
fcs-sandbox2 is at `FCS_APPS_INTERFACES_SRC`. colcon says nothing on a base path that does not
exist and gives the exit code 0, so with no check the build is not complete and no message says so.

It gives the exit code 0, or 1 with the reason. It uses the standard library only.
"""

import os
import sys
from pathlib import Path

VARIABLE = "FCS_APPS_INTERFACES_SRC"


def problem(value: str) -> str | None:
    """The reason to stop for the value of `FCS_APPS_INTERFACES_SRC`, or None."""
    if value and (Path(value) / "package.xml").is_file():
        return None
    why = "has no package.xml" if value and Path(value).is_dir() else "does not exist"
    return (f"build-ros stops: the folder of the ROS package fcs_interfaces {why}: {value!r}\n"
            f"The variable {VARIABLE} gives this folder. The package is in the repository "
            "fcs-sandbox2, branch hs3-contract.\n"
            "Set FCS_SANDBOX2 to a checkout of that branch, or "
            f"{VARIABLE} to its folder packages/fcs-apps/ros/src/fcs_interfaces.")


if __name__ == "__main__":
    reason = problem(os.environ.get(VARIABLE, ""))
    if reason is not None:
        sys.exit(reason)
