"""The class `Tap` (design 6.2, 6.3, 8.2, 8.3 and 12.4 of the live desk): plain records in the
shape of `message_to_ordereddict` in, protocol messages out. Each message that the tap makes
goes through the check of the server (`protocol.TapFrames`), so the two sides cannot drift."""

from __future__ import annotations

import json
import math
import subprocess
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from hydrosandbox_studio.live import Live
from hydrosandbox_studio.protocol import TapFrames
from hydrosandbox_studio.tap.core import FLIGHT, PlantSource, Tap
from hydrosandbox_studio.tap.state import ANSWER, FAULTED, FIRST_COMMAND

import hydrosandbox as hs

SMALL = Path(__file__).parent / "data" / "small" / "small.py"
DT = 0.005
LIMIT_S = 60.0


@pytest.fixture(scope="module")
def craft() -> hs.Craft:
    return hs.load(SMALL).craft


def stamp(time_s: float) -> dict[str, int]:
    nanoseconds = round(time_s * 1e9)
    return {"sec": nanoseconds // 10**9, "nanosec": nanoseconds % 10**9}


def truth(epoch: int, step: int, **change: Any) -> dict[str, Any]:
    record = {"stamp": stamp(step * DT), "epoch": epoch, "step": step, "command_active": True,
              "position_ned_m": [0.03 * step, 0.0, -0.15], "quaternion_wxyz": [1.0, 0.0, 0.0, 0.0],
              "velocity_body_ms": [6.0, 0.0, 0.01], "rate_body_rads": [0.0, 0.0, 0.0],
              "command_names": ["rake"], "command_values": [0.01]}
    return {**record, **change}


def actuators(epoch: int, step: int, angles: dict[str, float] | None = None) -> dict[str, Any]:
    values = {"rake.angle": 0.05, "flap.angle": -0.02, "prop.speed": 30.0} \
        if angles is None else angles
    return {"stamp": stamp(step * DT), "epoch": epoch, "names": list(values),
            "values": list(values.values())}


def plant_run(craft: hs.Craft | None, epoch: int = 0, *, paused: bool = False,
              run_file: str = "/runs/small_run.py", mode: str = "realtime",
              shape: str | None = None) -> dict[str, Any]:
    return {"run_file": run_file, "craft_name": "small",
            "shape_id": shape or (craft.ids.shape if craft else "0" * 16),
            "mechanism_id": craft.ids.mechanism if craft else "0" * 16, "mode": mode,
            "realtime_factor": 1.0, "dt_s": DT, "controller_period_s": 0.02, "epoch": epoch,
            "paused": paused, "sensor_names": ["imu"], "sensor_periods_s": [0.0025],
            "control_names": ["rake"]}


def status(name: str, level: int | bytes | str, message: str, values=()) -> dict[str, Any]:
    return {"level": level, "name": name, "message": message, "hardware_id": "hs_plant",
            "values": [{"key": k, "value": v} for k, v in values]}


def diagnostics(time_s: float, *statuses: dict[str, Any]) -> dict[str, Any]:
    return {"header": {"stamp": stamp(time_s), "frame_id": ""}, "status": list(statuses)}


def plant_diagnostics(time_s: float, notes: str = "no note", *faults: dict, steps: int = 0):
    return diagnostics(time_s, *faults, status("hs_plant: notes", 1 if notes != "no note" else 0,
                                               notes),
                       status("hs_plant: timing", 0, "in time", [("steps", str(steps))]))


ALL_SERVICES = {service.name: True for service in PlantSource.SERVICES}


class Out:
    """The messages that a tap sent, each checked by the server's own check."""

    def __init__(self, live: Live | None = None) -> None:
        self.messages: list[dict[str, Any]] = []
        self.frames: list[list[bytes]] = []
        self.loads: list[Path] = []
        self.live = live  # the hold of the server, when a test gives one

    def send(self, message: dict[str, Any], frames: list[bytes]) -> None:
        join = TapFrames()
        found = join.take(json.dumps(message, allow_nan=False))
        for frame in frames:
            assert found is None, f"a frame after a whole message: {message['type']}"
            found = join.take(None, frame)
        assert found is not None, f"the server refuses {message}"
        checked, joined = found
        assert joined == frames
        assert "t_s" not in message and "since_s" not in message and "dropped" not in message
        assert checked == message, "the server reads another message than the tap made"
        self.messages.append(message)
        self.frames.append(frames)
        if self.live is not None:
            self.live.take(checked, joined)

    def of(self, kind: str) -> list[dict[str, Any]]:
        return [m for m in self.messages if m["type"] == kind]

    def last(self, kind: str) -> dict[str, Any]:
        return self.of(kind)[-1]

    def frames_of(self, kind: str) -> list[list[bytes]]:
        return [f for m, f in zip(self.messages, self.frames, strict=True) if m["type"] == kind]

    def links(self) -> list[tuple[str, str | None]]:
        return [(m["state"], m["note"]) for m in self.of("live_link")]


def made(craft: hs.Craft | None, *, error: bool = False,
         live: Live | None = None) -> tuple[Tap, Out]:
    out = Out(live)

    def load(path: Path) -> hs.Craft:
        out.loads.append(path)
        if error or craft is None:
            raise hs.InvalidDefinition("a fault of the craft file")
        return craft

    return Tap(out.send, load), out


def linked(tap: Tap, *, code: str = "c1", digest: str | None = "p1", now_s: float = 0.0) -> None:
    tap.on_server({"type": "session", "protocol": 6, "file": "small.py",
                   "folder": str(SMALL.parent), "params_file": None})
    tap.on_server({"type": "picture", "picture": 1, "state": "loading"})
    tap.on_server({"type": "craft", "picture": 1, "name": "small", "code": code})
    tap.on_server({"type": "params", "picture": 1, "digest": digest})
    tap.on_graph(1, ALL_SERVICES, now_s)
    tap.tick(now_s)


def flown(tap: Tap, steps: range, *, now_s: float = 0.0, epoch: int = 0,
          wall_per_step: float = DT, tick: bool = True) -> float:
    """Records of `steps` at one each `wall_per_step` of wall time; a tick after each."""
    for step in steps:
        tap.on_truth(truth(epoch, step), now_s)
        tap.on_actuators(actuators(epoch, step), now_s)
        if tick:
            tap.tick(now_s)
        now_s += wall_per_step
    return now_s


def arrays(frames: list[bytes], entries: list[dict]) -> dict[str, np.ndarray]:
    found = {}
    for frame, entry in zip(frames, entries, strict=True):
        dtype = {"f4": "<f4", "f8": "<f8", "u4": "<u4"}[entry["dtype"]]
        found[entry["name"]] = np.frombuffer(frame, dtype=dtype).reshape(entry["shape"])
    return found


# The craft and the match


def test_the_tap_loads_the_craft_only_after_the_first_craft_message(craft):
    tap, out = made(craft)
    tap.on_server({"type": "session", "protocol": 6, "file": "small.py",
                   "folder": str(SMALL.parent), "params_file": None})
    tap.on_server({"type": "params", "picture": 1, "digest": "p1"})
    tap.tick(0.0)
    assert out.loads == []
    tap.on_server({"type": "craft", "picture": 1, "name": "small", "code": "c1"})
    tap.tick(0.0)
    assert out.loads == [SMALL]


def test_the_tap_loads_again_when_the_code_or_the_params_digest_changes(craft):
    tap, out = made(craft)
    linked(tap)
    tap.on_server({"type": "craft", "picture": 2, "name": "small", "code": "c1"})
    tap.on_server({"type": "params", "picture": 2, "digest": "p1"})
    tap.tick(0.1)
    assert len(out.loads) == 1
    tap.on_server({"type": "params", "picture": 3, "digest": "p2"})
    tap.tick(0.2)
    tap.on_server({"type": "craft", "picture": 4, "name": "small", "code": "c2"})
    tap.on_server({"type": "params", "picture": 4, "digest": "p2"})
    tap.tick(0.3)
    assert len(out.loads) == 3


def test_the_same_craft_moves_the_frames(craft):
    tap, out = made(craft)
    linked(tap)
    tap.on_run(plant_run(craft), 0.0)
    run = out.last("live_run")
    assert (run["match"], run["match_reason"]) == ("same", None)
    flown(tap, range(8))
    pose = out.last("live_pose")
    assert pose["frames"] == ["body", "rake"]
    found = arrays(out.frames_of("live_pose")[-1], pose["arrays"])
    np.testing.assert_allclose(found["frame_rotations"][1][0, 2], math.sin(0.05), atol=1e-6)
    np.testing.assert_allclose(found["body_rotation"], np.eye(3), atol=0)
    assert pose["angles"] == {"rake.angle": 0.05, "flap.angle": -0.02}
    assert pose["speeds"] == {"prop.speed": 30.0}
    assert pose["outside"] == []


@pytest.mark.parametrize(("change", "reason"), [
    ({"shape_id": "0" * 16}, "the shape differs"),
    ({"mechanism_id": "0" * 16}, "the mechanism differs"),
])
def test_another_craft_moves_no_frame_and_the_rest_still_goes(craft, change, reason):
    tap, out = made(craft)
    linked(tap)
    tap.on_run({**plant_run(craft), **change}, 0.0)
    assert (out.last("live_run")["match"], out.last("live_run")["match_reason"]) == (
        "other", reason)
    flown(tap, range(30))
    pose = out.last("live_pose")
    assert pose["frames"] == [] and [e["shape"][0] for e in pose["arrays"][:2]] == [0, 0]
    assert pose["water"]["normal"] == [0.0, 0.0, 1.0]
    assert pose["truth"]["position_ned_m"][0] > 0
    assert out.of("live_samples")
    assert out.links()[-1][0] == "running"


def test_a_craft_file_with_an_error_is_unknown_and_the_samples_go_on(craft):
    """Review Focus 4: no pose array moves, the samples and the state go on."""
    tap, out = made(craft, error=True)
    linked(tap)
    tap.on_run(plant_run(craft), 0.0)
    run = out.last("live_run")
    assert (run["match"], run["match_reason"]) == (
        "unknown", "the tap could not load the craft file")
    end = flown(tap, range(30))
    assert all(pose["frames"] == [] for pose in out.of("live_pose"))
    assert all(len(f[0]) == 0 and len(f[1]) == 0 for f in out.frames_of("live_pose"))
    assert sum(c["count"] for m in out.of("live_samples") for c in m["channels"]) > 0
    assert out.links()[-1][0] == "running"
    assert any(row["text"].startswith("unknown") for row in out.last("live_run")["rows"])
    tap.tick(end + 1.0)


def test_with_no_craft_message_yet_the_match_is_unknown(craft):
    tap, out = made(craft)
    tap.on_graph(1, ALL_SERVICES, 0.0)
    tap.on_run(plant_run(craft), 0.0)
    assert (out.last("live_run")["match"], out.last("live_run")["match_reason"]) == (
        "unknown", "the tap has no craft loaded yet")


def test_a_load_that_ends_after_the_run_poses_the_held_record_again(craft):
    tap, out = made(craft)
    tap.on_graph(1, ALL_SERVICES, 0.0)
    tap.on_run(plant_run(craft, paused=True), 0.0)
    flown(tap, range(3))
    assert out.last("live_pose")["frames"] == []
    linked(tap, now_s=0.5)
    pose = out.last("live_pose")
    assert pose["frames"] == ["body", "rake"] and pose["step"] == 2
    assert out.last("live_run")["match"] == "same"


def test_a_new_code_that_loads_poses_the_held_record_again(craft):
    out = Out()
    fails = [True]

    def load(path: Path) -> hs.Craft:
        if fails.pop(0) if fails else False:
            raise hs.InvalidDefinition("a fault of the craft file")
        return craft

    tap = Tap(out.send, load)
    linked(tap)
    tap.on_run(plant_run(craft, paused=True), 0.0)
    flown(tap, range(3))
    tap.tick(0.5)  # the last record of the pause goes, with no frame
    assert out.last("live_run")["match"] == "unknown"
    assert (out.last("live_pose")["frames"], out.last("live_pose")["step"]) == ([], 2)
    tap.on_server({"type": "craft", "picture": 2, "name": "small", "code": "c2"})
    tap.on_server({"type": "params", "picture": 2, "digest": "p1"})
    tap.tick(1.0)
    assert out.last("live_run")["match"] == "same"
    pose = out.last("live_pose")
    assert pose["frames"] == ["body", "rake"] and pose["step"] == 2


# Thinning, losses, epochs


def test_a_lockstep_burst_gives_the_newest_pose_and_counts_no_loss(craft):
    """Review Focus 3: 10 records with one arrival time are thinned, not lost."""
    tap, out = made(craft)
    linked(tap)
    tap.on_run(plant_run(craft, mode="lockstep"), 0.0)
    flown(tap, range(1), now_s=1.0)
    flown(tap, range(1, 11), now_s=2.0, wall_per_step=0.0)
    tap.tick(2.025)
    poses = out.of("live_pose")
    # step 0 alone; then the first record 20 ms of sim time later (step 4); then the newest at
    # the next wall period
    assert [p["step"] for p in poses] == [0, 4, 10]
    assert [p["lost"] for p in poses] == [0, 0, 0]
    assert all(c["lost"] == 0 for m in out.of("live_samples") for c in m["channels"])


def test_a_gap_of_steps_is_lost_in_the_pose_and_in_the_channels(craft):
    tap, out = made(craft)
    linked(tap)
    tap.on_run(plant_run(craft), 0.0)
    now = flown(tap, range(5))
    now = flown(tap, range(8, 9), now_s=now + 0.1)  # steps 5, 6, 7 lost
    tap.tick(now + 0.2)
    assert sum(p["lost"] for p in out.of("live_pose")) == 3
    assert sum(m["channels"][0]["lost"] for m in out.of("live_samples")) == 3
    assert {"label": "lost records", "text": "3"} in out.last("live_run")["rows"]


def test_poses_are_thinned_to_20_ms_of_sim_time_and_of_wall_time(craft):
    tap, out = made(craft)
    linked(tap)
    tap.on_run(plant_run(craft), 0.0)
    flown(tap, range(400))  # 2 s at real time, a tick at each step
    steps = [p["step"] for p in out.of("live_pose")]
    assert 95 <= len(steps) <= 101
    assert min(np.diff(steps)) >= 4


def test_the_four_flight_channels_with_their_units_and_each_step_once(craft):
    assert [(name, unit) for name, unit, _ in FLIGHT] == [
        ("/fcs/plant/truth:position_ned_m[2]", "m"),
        ("/fcs/plant/truth:velocity_body_ms[0]", "m/s"),
        ("/fcs/plant/truth:roll_rad", "rad"),
        ("/fcs/plant/truth:pitch_rad", "rad")]
    tap, out = made(craft)
    linked(tap)
    tap.on_run(plant_run(craft), 0.0)
    q = [math.cos(0.05), math.sin(0.05), 0.0, 0.0]  # roll 0.1 rad
    for k in range(40):
        record = truth(0, 0) if k < 20 else truth(0, k - 19, quaternion_wxyz=q)
        tap.on_truth(record, 0.005 * k)  # 20 repeats of step 0, then steps 1 to 20
        tap.tick(0.005 * k)
    tap.tick(1.0)
    rows: dict[str, list[float]] = {}
    times: dict[str, list[float]] = {}
    for message, frames in zip(out.of("live_samples"), out.frames_of("live_samples"),
                               strict=True):
        found = arrays(frames, message["arrays"])
        for channel in message["channels"]:
            cut = slice(channel["first"], channel["first"] + channel["count"])
            assert channel["unit"] == {n: u for n, u, _ in FLIGHT}[channel["name"]]
            assert channel["thinned_by"] == 1
            rows.setdefault(channel["name"], []).extend(found["value"][cut].tolist())
            times.setdefault(channel["name"], []).extend(found["time_s"][cut].tolist())
    assert list(rows) == [name for name, _, _ in FLIGHT]
    assert times[FLIGHT[0][0]] == pytest.approx([DT * k for k in range(21)])
    assert rows["/fcs/plant/truth:position_ned_m[2]"][0] == pytest.approx(-0.15)
    assert rows["/fcs/plant/truth:velocity_body_ms[0]"][0] == pytest.approx(6.0)
    assert rows["/fcs/plant/truth:roll_rad"][-1] == pytest.approx(0.1, abs=1e-6)
    assert rows["/fcs/plant/truth:pitch_rad"][-1] == pytest.approx(0.0, abs=1e-6)


def test_a_reset_starts_the_channels_again_with_the_truth_before_the_run(craft):
    tap, out = made(craft)
    linked(tap)
    tap.on_run(plant_run(craft), 0.0)
    now = flown(tap, range(50), tick=False)  # the samples of epoch 0 wait
    # the plant publishes the truth of the new epoch before its run message (Task 3)
    tap.on_truth(truth(1, 0), now)
    tap.on_actuators(actuators(1, 0), now)
    tap.tick(now + 0.2)
    assert {m["epoch"] for m in out.of("live_samples")} == {1}
    assert out.last("live_pose")["epoch"] == 1 and out.last("live_pose")["step"] == 0
    # the run that the tap sends says the epoch of the tap, also with the old run record
    assert out.last("live_run")["epoch"] == 1
    tap.on_run(plant_run(craft, epoch=1), now + 0.3)
    assert out.last("live_run")["epoch"] == 1
    # a late record of the old epoch is dropped
    tap.on_truth(truth(0, 51), now + 0.31)
    tap.tick(now + 0.5)
    tap.tick(now + 1.0)
    assert all(p["step"] != 51 for p in out.of("live_pose"))
    assert all(m["epoch"] == 1 for m in out.of("live_samples"))
    assert out.last("live_pose")["epoch"] == 1


def test_a_new_plant_process_in_the_same_epoch_starts_the_channels_again(craft):
    tap, out = made(craft)
    linked(tap)
    tap.on_run(plant_run(craft), 0.0)
    now = flown(tap, range(100, 140))
    n_poses = len(out.of("live_pose"))
    now = flown(tap, range(10), now_s=now + 1.0)
    poses = out.of("live_pose")[n_poses:]
    assert poses[0]["step"] == 0 and poses[0]["lost"] == 0
    assert "lost records" in {r["label"] for r in out.last("live_run")["rows"]}
    tap.tick(now + 1.0)
    # the samples of the old process that waited are dropped and counted as lost
    sent_old = sum(1 for message, frames in zip(out.of("live_samples"),
                                                out.frames_of("live_samples"), strict=True)
                   for t in arrays(frames, message["arrays"])["time_s"][
                       :message["channels"][0]["count"]] if t >= 100 * DT)
    dropped = 40 - sent_old
    assert dropped > 0
    assert {"label": "lost records", "text": str(dropped)} in out.last("live_run")["rows"]
    assert sum(m["channels"][0]["lost"] for m in out.of("live_samples")) == dropped


def test_the_measured_real_time_is_null_before_1_s_of_data(craft):
    tap, out = made(craft)
    linked(tap)
    tap.on_run(plant_run(craft), 0.0)
    flown(tap, range(150), now_s=10.0, wall_per_step=DT)  # 0.75 s
    assert all(p["realtime_measured"] is None for p in out.of("live_pose"))
    flown(tap, range(150, 400), now_s=10.75, wall_per_step=2 * DT)  # half of real time
    assert out.last("live_pose")["realtime_measured"] == pytest.approx(0.5, abs=0.02)


def test_the_measured_real_time_after_a_pause_is_of_the_last_1_s_only(craft):
    tap, out = made(craft)
    linked(tap)
    tap.on_run(plant_run(craft), 0.0)
    now = flown(tap, range(300), now_s=10.0)  # 1.5 s at real time
    now = flown(tap, range(300, 400), now_s=now + 10.0)  # 10 s with no step, then 0.5 s
    assert out.last("live_pose")["realtime_measured"] == pytest.approx(0.5, abs=0.02)


def test_a_run_that_comes_after_the_truth_poses_the_waiting_plant_with_its_frames(craft):
    tap, out = made(craft)
    linked(tap)
    tap.on_diagnostics(plant_diagnostics(0.0, "waits for the first command"), 0.0)
    for k in range(5):  # the plant repeats step 0 while it waits
        tap.on_truth(truth(0, 0), 0.05 * k)
        tap.on_actuators(actuators(0, 0), 0.05 * k)
        tap.tick(0.05 * k)
    assert out.last("live_pose")["frames"] == []
    tap.on_run(plant_run(craft), 0.3)
    pose = out.last("live_pose")
    assert pose["frames"] == ["body", "rake"] and pose["step"] == 0
    assert out.links()[-1] == ("waiting", "waits for the first command")


def test_the_status_of_another_node_does_not_keep_a_silent_plant_from_stale(craft):
    tap, out = made(craft)
    linked(tap)
    tap.on_run(plant_run(craft), 0.0)
    flown(tap, range(10))
    for second in range(1, 5):
        tap.on_diagnostics(diagnostics(0.05, status("hs_m7_standin: mode", 0, "hold")),
                           float(second))
        tap.tick(float(second) + 0.01)
    assert out.links()[-1] == ("stale", "no message for 3 s")  # the last truth at 0.045 s


def test_one_step_of_a_paused_plant_gives_its_pose(craft):
    tap, out = made(craft)
    linked(tap)
    tap.on_run(plant_run(craft), 0.0)
    now = flown(tap, range(40))
    tap.on_run(plant_run(craft, paused=True), now)
    tap.tick(now + 0.1)
    assert out.last("live_pose")["step"] == 39
    tap.on_truth(truth(0, 40), now + 1.0)
    tap.on_actuators(actuators(0, 40), now + 1.0)
    tap.tick(now + 1.03)
    assert out.last("live_pose")["step"] == 40


def test_a_record_with_a_number_that_is_not_finite_kills_no_message(craft):
    tap, out = made(craft)
    linked(tap)
    tap.on_run(plant_run(craft), 0.0)
    now = flown(tap, range(10))
    nan = [math.nan, 0.0, 0.0]
    tap.on_truth(truth(0, 10, position_ned_m=nan, velocity_body_ms=nan), now)
    tap.on_actuators(actuators(0, 10, {"rake.angle": math.nan, "flap.angle": 2.0,
                                       "prop.speed": math.inf}), now)
    tap.tick(now + 0.1)
    tap.on_truth(truth(0, 11), now + 0.2)
    tap.on_actuators(actuators(0, 11, {"rake.angle": 0.05, "flap.angle": 2.0}), now + 0.2)
    tap.tick(now + 0.3)  # 15 ms of sim time after the last pose: it waits
    tap.tick(now + 0.71)  # no record for 0.5 s: the last record goes
    pose = out.last("live_pose")
    assert pose["step"] == 11 and pose["angles"] == {"rake.angle": 0.05, "flap.angle": 2.0}
    rows = {r["label"]: r["text"] for r in out.last("live_run")["rows"]}
    assert "flap.angle" in rows["not posed"]


# The states, the diagnostics, the rows


def test_the_link_states_and_their_notes(craft):
    tap, out = made(craft)
    tap.on_graph(0, {}, 0.0)
    tap.on_graph(1, ALL_SERVICES, 0.5)
    tap.on_run(plant_run(craft), 0.5)
    tap.on_truth(truth(0, 0), 0.6)
    tap.on_diagnostics(plant_diagnostics(0.0, "waits for the first command"), 0.6)
    flown(tap, range(1, 10), now_s=1.0)
    tap.on_run(plant_run(craft, paused=True), 2.0)
    tap.tick(5.5)
    tap.tick(6.0)
    tap.on_diagnostics(plant_diagnostics(0.05, "faulted", status("hs_plant: WaterLeft", 2,
                                                                 "the foil left the water")),
                       6.1)
    assert out.links() == [
        ("no plant", None), ("waiting", "waits for the first truth"), ("waiting", None),
        ("waiting", "waits for the first command"),
        ("running", None), ("paused", None), ("stale", "no message for 3 s"),
        ("stale", "no message for 4 s"), ("faulted", "the foil left the water")]
    assert all(m["source"] == "plant" for m in out.of("live_link"))


def test_each_change_of_a_status_goes_once_and_a_new_run_file_sends_each_again(craft):
    tap, out = made(craft)
    linked(tap)
    tap.on_run(plant_run(craft), 0.0)
    tap.on_diagnostics(plant_diagnostics(1.0, steps=200), 1.0)
    assert [s["name"] for s in out.last("live_diagnostics")["statuses"]] == [
        "hs_plant: notes", "hs_plant: timing"]
    first = out.last("live_diagnostics")["statuses"][1]
    assert first == {"name": "hs_plant: timing", "hardware_id": "hs_plant", "level": "ok",
                     "message": "in time", "values": [{"key": "steps", "value": "200"}],
                     "stamp_s": 1.0}
    count = len(out.of("live_diagnostics"))
    tap.on_diagnostics(plant_diagnostics(2.0, steps=200), 2.0)  # only the stamp is new
    assert len(out.of("live_diagnostics")) == count
    tap.on_diagnostics(plant_diagnostics(3.0, steps=400), 3.0)
    assert [s["name"] for s in out.last("live_diagnostics")["statuses"]] == ["hs_plant: timing"]
    tap.on_diagnostics(diagnostics(3.5, status("hs_m7_standin: mode", b"\x01", "hold")), 3.5)
    assert out.last("live_diagnostics")["statuses"][0]["level"] == "warn"
    # the level as `message_to_ordereddict` gives a byte field: a text of one character
    tap.on_diagnostics(diagnostics(3.6, status("hs_m7_standin: mode", "\x02", "lost")), 3.6)
    assert out.last("live_diagnostics")["statuses"][0]["level"] == "error"
    count = len(out.of("live_diagnostics"))
    for wrong in ("\x07", "", "12", b"", 9):  # outside 0 to 3, or not one character
        tap.on_diagnostics(diagnostics(3.7, status("hs_m7_standin: mode", wrong, "x")), 3.7)
    assert len(out.of("live_diagnostics")) == count
    # a new plant process: the server drops the statuses, so each goes again
    tap.on_run(plant_run(craft, run_file="/runs/other.py"), 4.0)
    tap.on_diagnostics(plant_diagnostics(4.0, steps=400), 4.0)
    assert [s["name"] for s in out.last("live_diagnostics")["statuses"]] == [
        "hs_plant: notes", "hs_plant: timing"]


def test_a_new_session_sends_the_link_the_run_and_each_status_again(craft):
    tap, out = made(craft)
    linked(tap)
    tap.on_run(plant_run(craft), 0.0)
    tap.on_diagnostics(plant_diagnostics(0.0), 0.0)
    flown(tap, range(5))
    tap.tick(0.5)
    count = len(out.messages)
    tap.on_server({"type": "session", "protocol": 6, "file": "small.py",
                   "folder": str(SMALL.parent), "params_file": None})
    assert [m["type"] for m in out.messages[count:]] == [
        "live_link", "live_run", "live_diagnostics"]
    assert [s["name"] for s in out.last("live_diagnostics")["statuses"]] == [
        "hs_plant: notes", "hs_plant: timing"]
    tap.tick(0.51)  # the pose goes again at the next tick
    assert out.messages[-1]["type"] == "live_pose" and out.messages[-1]["step"] == 4


def test_the_rows_of_the_plant_panel_have_units(craft):
    tap, out = made(craft)
    linked(tap)
    tap.on_run(plant_run(craft), 0.0)
    flown(tap, range(30))
    tap.tick(1.0)
    rows = {r["label"]: r["text"] for r in out.last("live_run")["rows"]}
    units = {"step": " ms", "controller period": " ms", "sim time": " s",
             "position NED": " m", "body velocity": " m/s", "body rates": " rad/s",
             "roll": " rad", "pitch": " rad", "rake.angle": " rad", "flap.angle": " rad",
             "prop.speed": " rev/s"}
    for label, unit in units.items():
        assert rows[label].endswith(unit), (label, rows[label])
    assert rows["run file"] == "/runs/small_run.py"
    assert rows["mode"] == "realtime x 1"
    assert rows["epoch"] == "0" and rows["step count"] == "29"
    assert rows["craft"] == "same shape and mechanism"


def test_the_run_has_the_sensors_the_controls_and_the_services_on_the_graph(craft):
    tap, out = made(craft)
    linked(tap)
    tap.on_run(plant_run(craft), 0.0)
    run = out.last("live_run")
    assert run["sensors"] == [{"name": "imu", "period_s": 0.0025}]
    assert run["controls"] == ["rake"]
    assert run["services"] == {"reset": True, "pause": True, "step": True}
    tap.on_graph(1, {"/fcs/plant/reset": True}, 0.1)
    assert out.last("live_run")["services"] == {"reset": True, "pause": False, "step": False}


# Commands


def test_a_command_calls_the_service_and_the_reply_goes_with_the_id(craft):
    tap, out = made(craft)
    linked(tap)
    calls = []
    tap.call = lambda action, steps, reply: calls.append((action, steps, reply))
    tap.on_server({"type": "live_command", "id": 7, "action": "step", "steps": 4})
    assert [(a, s) for a, s, _ in calls] == [("step", 4)]
    calls[0][2](True, "4 steps")
    assert out.last("live_reply") == {"type": "live_reply", "id": 7, "action": "step",
                                      "success": True, "message": "4 steps"}
    tap.on_graph(1, {}, 1.0)
    tap.on_server({"type": "live_command", "id": 8, "action": "reset", "steps": None})
    assert len(calls) == 1
    assert out.last("live_reply")["success"] is False
    assert out.last("live_reply")["message"] == "the plant has no service /fcs/plant/reset"


def test_a_call_that_raises_gives_a_reply_that_failed(craft):
    tap, out = made(craft)
    linked(tap)

    def call(action, steps, reply):
        raise RuntimeError("no executor")

    tap.call = call
    tap.on_server({"type": "live_command", "id": 3, "action": "pause", "steps": None})
    assert out.last("live_reply")["success"] is False
    assert "no executor" in out.last("live_reply")["message"]


@pytest.mark.parametrize(("action", "steps", "wanted"), [
    ("reset", None, ("/fcs/plant/reset", {})),
    ("pause", None, ("/fcs/plant/pause", {"data": True})),
    ("resume", None, ("/fcs/plant/pause", {"data": False})),
    ("step", 200, ("/fcs/plant/step", {"steps": 200})),
])
def test_the_request_of_each_action(action, steps, wanted):
    assert PlantSource.request(action, steps) == wanted


def test_the_plant_source_names_the_topics_their_types_and_their_qos():
    topics = {t.name: (t.type, t.reliability, t.durability, t.depth, t.record)
              for t in PlantSource.TOPICS}
    assert topics == {
        "/fcs/plant/truth": ("hs_interfaces/msg/PlantTruth", "best_effort", "volatile", 100,
                             "on_truth"),
        "/fcs/actuators/state": ("hs_interfaces/msg/ActuatorState", "best_effort", "volatile",
                                 100, "on_actuators"),
        "/fcs/plant/run": ("hs_interfaces/msg/PlantRun", "reliable", "transient_local", 1,
                           "on_run"),
        "/diagnostics": ("diagnostic_msgs/msg/DiagnosticArray", "reliable", "volatile", 10,
                         "on_diagnostics")}
    assert [(s.action, s.name, s.type) for s in PlantSource.SERVICES] == [
        ("reset", "/fcs/plant/reset", "std_srvs/srv/Trigger"),
        ("pause", "/fcs/plant/pause", "std_srvs/srv/SetBool"),
        ("step", "/fcs/plant/step", "hs_interfaces/srv/Step")]
    assert PlantSource.PLANT_TOPIC == "/fcs/plant/truth"


async def _no_send(message, frames):
    return None


def a_live() -> Live:
    live = Live(lambda: 0.0)
    live.open_tap(_no_send, limit_s=1.0, failed=lambda error: None)
    return live


def held_statuses(live: Live) -> list[str]:
    found = [header for header, _ in live.held() if header["type"] == "live_diagnostics"]
    return [] if not found else [status["name"] for status in found[0]["statuses"]]


def test_after_a_reset_each_status_that_repeats_shows_again_on_a_page(craft):
    live = a_live()
    tap, out = made(craft, live=live)
    linked(tap)
    tap.on_run(plant_run(craft), 0.0)
    now = flown(tap, range(10))
    standin = diagnostics(0.05, status("hs_m7_standin: mode", 0, "hold"))
    tap.on_diagnostics(plant_diagnostics(0.05, steps=10), now)
    tap.on_diagnostics(standin, now)
    assert held_statuses(live) == ["hs_plant: notes", "hs_plant: timing", "hs_m7_standin: mode"]
    # a reset: the truth of epoch 1 first; the same statuses repeat before and after the
    # first message of epoch 1 goes
    before = len(out.messages)
    tap.on_truth(truth(1, 0), now + 0.1)
    tap.on_diagnostics(plant_diagnostics(0.0, "waits for the first command", steps=10),
                       now + 0.1)
    tap.on_diagnostics(standin, now + 0.1)
    tap.on_actuators(actuators(1, 0), now + 0.1)  # the pose of epoch 1 goes
    tap.on_run(plant_run(craft, epoch=1), now + 0.2)
    tap.tick(now + 0.3)
    assert held_statuses(live) == ["hs_plant: notes", "hs_plant: timing", "hs_m7_standin: mode"]
    first = next(k for k, m in enumerate(out.messages)
                 if m["type"] in ("live_run", "live_pose", "live_samples") and m["epoch"] == 1)
    assert before < first
    assert all(m["type"] != "live_diagnostics" for m in out.messages[before:first])
    assert out.messages[first + 1]["type"] == "live_diagnostics"  # the statuses that waited
    # no repeat of a status of epoch 0 at a new session: the tap forgot them
    tap.on_diagnostics(standin, now + 0.4)
    count = len(out.messages)
    tap.on_server({"type": "session", "protocol": 6, "file": "small.py",
                   "folder": str(SMALL.parent), "params_file": None})
    resent = [m for m in out.messages[count:] if m["type"] == "live_diagnostics"]
    assert [s["name"] for s in resent[0]["statuses"]] == [
        "hs_plant: notes", "hs_plant: timing", "hs_m7_standin: mode"]
    assert resent[0]["statuses"][0]["message"] == "waits for the first command"


def test_a_failed_picture_is_unknown_until_a_good_one_then_the_tap_loads_again(craft):
    tap, out = made(craft)
    linked(tap)
    tap.on_run(plant_run(craft, paused=True), 0.0)
    flown(tap, range(3))
    tap.tick(0.5)
    assert out.last("live_pose")["frames"] == ["body", "rake"]
    assert len(out.loads) == 1
    # the craft file gets an error: the same params digest, no craft message
    tap.on_server({"type": "picture", "picture": 2, "state": "loading"})
    tap.on_server({"type": "params", "picture": 2, "digest": "p1"})
    tap.on_server({"type": "picture", "picture": 2, "state": "failed"})
    run = out.last("live_run")
    assert (run["match"], run["match_reason"]) == (
        "unknown", "the last picture of the craft failed")
    tap.tick(1.0)
    assert out.last("live_pose")["frames"] == [] and out.last("live_pose")["step"] == 2
    assert len(out.loads) == 1
    # a good picture: the same code again (the person undid the change)
    tap.on_server({"type": "picture", "picture": 3, "state": "loading"})
    tap.on_server({"type": "craft", "picture": 3, "name": "small", "code": "c1"})
    tap.on_server({"type": "params", "picture": 3, "digest": "p1"})
    tap.on_server({"type": "picture", "picture": 3, "state": "shape"})
    tap.tick(1.5)
    assert len(out.loads) == 2
    assert out.last("live_run")["match"] == "same"
    assert out.last("live_pose")["frames"] == ["body", "rake"]


def test_a_load_that_is_due_does_not_run_after_a_failed_picture(craft):
    tap, out = made(craft)
    linked(tap)
    tap.on_server({"type": "craft", "picture": 2, "name": "small", "code": "c2"})
    tap.on_server({"type": "picture", "picture": 3, "state": "failed"})  # before the tick
    tap.tick(1.0)
    assert len(out.loads) == 1


def test_a_new_session_with_a_failed_picture_held_is_unknown(craft):
    tap, out = made(craft)
    tap.on_server({"type": "session", "protocol": 6, "file": "small.py",
                   "folder": str(SMALL.parent), "params_file": None})
    tap.on_server({"type": "picture", "picture": 4, "state": "failed"})
    tap.on_server({"type": "craft", "picture": 3, "name": "small", "code": "c1"})
    tap.on_server({"type": "params", "picture": 4, "digest": "p1"})
    tap.on_graph(1, ALL_SERVICES, 0.0)
    tap.tick(0.0)
    tap.on_run(plant_run(craft), 0.0)
    assert out.last("live_run")["match_reason"] == "the last picture of the craft failed"


def test_the_pose_has_the_angles_outside_their_travel(craft):
    tap, out = made(craft)
    linked(tap)
    tap.on_run(plant_run(craft), 0.0)
    tap.on_truth(truth(0, 0), 0.0)
    tap.on_actuators(actuators(0, 0, {"rake.angle": 0.1, "flap.angle": 0.0}), 0.0)
    assert out.last("live_pose")["outside"] == ["rake.angle"]


def test_an_actuator_state_of_the_old_epoch_is_not_used(craft):
    tap, out = made(craft)
    linked(tap)
    tap.on_run(plant_run(craft), 0.0)
    flown(tap, range(5))
    tap.on_truth(truth(1, 0), 1.0)
    tap.on_actuators(actuators(0, 5, {"rake.angle": 0.07}), 1.0)  # late, of epoch 0
    tap.tick(1.1)
    pose = out.last("live_pose")
    assert (pose["epoch"], pose["angles"]) == (1, {})


def test_an_unknown_action_gets_a_reply_that_failed_and_raises_nothing(craft):
    sent = []
    tap = Tap(lambda message, frames: sent.append(message), lambda path: craft)
    tap.on_server({"type": "live_command", "id": 9, "action": "jump", "steps": None})
    # the server checks the action first (`protocol.ACTIONS`); this reply would not pass it
    assert sent == [{"type": "live_reply", "id": 9, "action": "jump", "success": False,
                     "message": "the action 'jump' is not known"}]


def test_the_texts_of_the_plant_that_the_tap_reads_are_those_of_the_plant():
    import inspect

    from hydrosandbox.plant import core as plant

    assert (plant._WAITS, plant._FAULTED) == (FIRST_COMMAND, FAULTED)
    assert f'f"{ANSWER}{{waits}}"' in inspect.getsource(plant)
    # the node module imports ROS messages: its text is read
    convert = (Path(__file__).parents[3] / "ros" / "src" / "hs_plant" / "hs_plant"
               / "convert.py").read_text()
    from hydrosandbox_studio.tap import core

    for text in (f'name="{core.NOTES}"', f'"; ".join(record.notes) or "{core.NO_NOTE}"',
                 f'name="{core.TIMING}"', 'name=f"hs_plant: {lines[0].kind.name}"',
                 '_HARDWARE_ID = "hs_plant"'):
        assert text in convert, text
    assert core.PLANT == "hs_plant: "


def test_the_tap_imports_no_warp_no_rclpy_and_no_device_module():
    code = ("import sys, hydrosandbox_studio.tap.core; "
            "print(sorted(n for n in ('warp', 'rclpy', 'hydrosandbox.solver.device') "
            "if n in sys.modules))")
    found = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                           check=True, timeout=LIMIT_S)
    assert found.stdout.strip() == "[]"


# The final fix wave


def test_while_a_load_of_a_changed_craft_file_is_due_the_match_is_unknown_with_no_frame(craft):
    """B5 of the final review: from a `craft` message with a new code to the end of the load of
    the tap, the tap does not pose the old craft as `same`."""
    tap, out = made(craft)
    linked(tap)
    tap.on_run(plant_run(craft), 0.0)
    now = flown(tap, range(10))
    assert out.last("live_run")["match"] == "same"
    assert out.last("live_pose")["frames"] == ["body", "rake"]
    count = len(out.messages)
    tap.on_server({"type": "craft", "picture": 2, "name": "small", "code": "c2"})
    run = out.last("live_run")
    assert (run["match"], run["match_reason"]) == (
        "unknown", "the tap loads the changed craft file")
    # records come before the tick that loads: each pose has no frame
    flown(tap, range(10, 20), now_s=now + 0.1, tick=False)
    poses = [m for m in out.messages[count:] if m["type"] == "live_pose"]
    assert poses and all(pose["frames"] == [] for pose in poses)
    tap.tick(now + 1.0)  # the load runs
    assert len(out.loads) == 2
    assert out.last("live_run")["match"] == "same"
    assert out.last("live_pose")["frames"] == ["body", "rake"]


def test_a_status_with_no_name_is_not_sent(craft):
    """B6 of the final review: the server refuses a status with no name (its row id would be
    `live/diagnostics/`), so the tap does not send it and the other statuses still go."""
    tap, out = made(craft)
    linked(tap)
    tap.on_run(plant_run(craft), 0.0)
    flown(tap, range(2))
    tap.on_diagnostics(diagnostics(0.01, status("", 0, "x"),
                                   status("hs_plant: timing", 0, "in time")), 0.01)
    assert [s["name"] for s in out.last("live_diagnostics")["statuses"]] == ["hs_plant: timing"]
