"""A flight with a controller of FS2 and no ROS: the two sides of the link that
`scripts/boat_take_off.py` and `scripts/sifly_take_off.py` share.

HS and FS2 have environments of their own, so the controller is a second process: the script that
flies, started again with the argument `controller` in the FS2 environment `ros` (`FCS_SANDBOX2`
gives the checkout). The two processes send one JSON line each way at each controller instant
(`PERIOD_S`), in lockstep, through the `PlantLink` of FS2. The first line gives the facts of the
plant (`dt_s`, `controls`, and what the script adds); the controller answers `ready`.

HS side: `Controller`. FS2 side: `serve`. This file imports neither HS nor FS2 at its top.
"""

import json
import os
import shutil
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any, Self

PERIOD_S = 0.05


class Controller:
    """The FS2 process of `script`, ready for its first instant. Use it in a `with` block."""

    def __init__(self, script: Path, arguments: list[str], cache: Path, log: Path, sim: Any,
                 **facts: Any) -> None:
        """`cache`: the folder of the controller, for the files that it keeps. `facts`: what the
        controller of `script` needs beside the step and the controls of `sim`."""
        import hydrosandbox as hs

        fcs, pixi = Path(os.environ["FCS_SANDBOX2"]).expanduser(), shutil.which("pixi")
        if pixi is None:
            raise SystemExit("no pixi on the PATH")
        cache.mkdir(parents=True, exist_ok=True)
        self._log, self._dt_s = log, sim.solve.dt_s
        self._states = [thing.speed if isinstance(thing, hs.Propeller) else thing.angle
                        for thing in sim.craft.things()]
        # The environment is that of a user with no pixi activation.
        env = {"HOME": os.environ["HOME"], "USER": os.environ.get("USER", ""),
               "PATH": f"{Path(pixi).parent}:/usr/local/bin:/usr/bin:/bin",
               "JAX_PLATFORMS": "cpu", "OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1"}
        with log.open("a") as errors:
            self._process = subprocess.Popen(
                [pixi, "run", "--manifest-path", str(fcs / "pixi.toml"), "--locked", "-e", "ros",
                 "python", str(script.resolve()), "controller", *arguments, "--folder", str(cache)],
                cwd=cache, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
                bufsize=1, stderr=errors)
        controls = [control.name for control in sim.craft.controls()]
        if self._ask({"dt_s": self._dt_s, "controls": controls, **facts}) != "ready\n":
            raise SystemExit(f"the controller did not start: see {log}")

    def _ask(self, message: dict[str, Any]) -> str:
        assert self._process.stdin is not None and self._process.stdout is not None
        self._process.stdin.write(json.dumps(message) + "\n")
        return self._process.stdout.readline()

    def answer(self, state: Any, step: int, values: dict[str, float], **more: Any) -> Any:
        """The answer of the controller to the true `state` before the step number `step`, with
        `values`, the command of the instant before, and `more`, the words of the script."""
        import hydrosandbox as hs

        flight = hs.flight
        text = self._ask({
            **more, "actuators": {str(handle): state[handle] for handle in self._states},
            "truth": {
                "step": step, "stamp_ns": round(step * self._dt_s * 1e9),
                "position_ned_m": state.position_m.tolist(),
                "quaternion_wxyz": state.attitude.tolist(),
                "velocity_body_ms": [state[flight.surge], state[flight.sway], state[flight.heave]],
                "rate_body_rads": [state[flight.roll_rate], state[flight.pitch_rate],
                                   state[flight.yaw_rate]],
                "command": values}})
        if not text:
            raise SystemExit(f"the controller stopped: see {self._log}")
        return json.loads(text)

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        assert self._process.stdin is not None
        self._process.stdin.close()
        self._process.wait(timeout=60)


def serve(composition: Any, make: Callable[[dict[str, Any]], Callable[[Any, dict[str, Any]], Any]],
          lines: Any) -> None:
    """The FS2 side: `make(facts)` gives the function that answers one instant. It gets the tick of
    the `PlantLink` and the message, and gives the strategy output and the words to add to the
    answer, or None for no command. `lines`: from `answers`."""
    from fcs_apps.compositions.plant_link import (  # type: ignore[import-not-found]
        Actuators,
        Facts,
        PlantLink,
        Truth,
    )

    facts = json.loads(sys.stdin.readline())
    link = PlantLink(composition.hs, Facts(facts["dt_s"], PERIOD_S, tuple(facts["controls"])),
                     1.0 / composition.rate_hz)
    step = make(facts)
    lines.write("ready\n")
    for text in sys.stdin:
        got = json.loads(text)
        link.actuators(Actuators(0, got["truth"]["stamp_ns"], got["actuators"]))
        tick = link.truth(Truth(epoch=0, **got["truth"]))
        found = step(tick, got)
        if found is None:
            lines.write("null\n")
            continue
        out, more = found
        command = link.command(tick, out)
        lines.write(json.dumps({
            "values": dict(zip(command.names, command.values, strict=True)), **more}) + "\n")


def answers() -> Any:
    """The file of the answers. Call it first in the controller: the solvers of FS2 print on
    stdout, so the answers go to a copy of it and stdout itself goes to stderr."""
    lines = os.fdopen(os.dup(1), "w", buffering=1)
    os.dup2(2, 1)
    return lines
