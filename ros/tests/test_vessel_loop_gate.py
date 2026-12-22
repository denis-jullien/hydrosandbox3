"""The analysis helpers of the gate scripts on plain data (no flight, no FS2): the start of
epoch 1 by content, a window of the plant steps with no timing message, the raw-file round trip,
the in-flight rule, the command line of the vessels, the height of the controller point, the
parameter sets and `compare` of a new result against an old one, of
`ros/scripts/vessel_loop_gate.py` (MiniPOC loop plan, Task 9)."""

import argparse
import copy
import json
import math
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import loop_gate
import vessel_loop_gate as gate

DATA = Path(__file__).resolve().parent / "data"


def _items(*t_ns: int) -> list[tuple[float, SimpleNamespace]]:
    return [(float(i), SimpleNamespace(t_ns=t)) for i, t in enumerate(t_ns)]


def test_epoch_1_starts_at_the_first_t_ns_0_after_a_later_one():
    # Epoch 0 (0, a copy of 0, 50 ms, 100 ms), then epoch 1 (0, 50 ms).
    assert gate._epoch1_start(_items(0, 0, 50, 100, 0, 50)) == 4


def test_epoch_1_needs_a_message_of_epoch_0_after_t_ns_0():
    with pytest.raises(RuntimeError, match="t_ns 0 after"):
        gate._epoch1_start(_items(0, 0, 0))


def _timing(stamp_s: float, steps: int, late: int) -> SimpleNamespace:
    values = {"steps": steps, "late_steps": late, "step_total_s": steps * 0.002,
              "publish_total_s": steps * 0.0002, "worst_step_ms": "2.0",
              "worst_publish_ms": "0.2"}
    status = SimpleNamespace(name="hs_plant: timing", message="", level=0,
                             values=[SimpleNamespace(key=k, value=str(v))
                                     for k, v in values.items()])
    sec = int(stamp_s)
    header = SimpleNamespace(stamp=SimpleNamespace(sec=sec, nanosec=round((stamp_s - sec) * 1e9)))
    return SimpleNamespace(header=header, status=[status])


def _realtime(windows: dict[str, tuple[float, float]]) -> dict:
    probe = loop_gate.Probe.__new__(loop_gate.Probe)  # no ROS node: the analysis reads `got`
    probe.got = {"/diagnostics": [(0.0, _timing(0.0, 0, 0)), (1.0, _timing(1.0, 200, 1)),
                                  (2.0, _timing(2.0, 400, 3))],
                 "/fcs/mpc/state": [(0.0, SimpleNamespace(t_ns=0, x=[0.0, 0.0, -0.2]))]}
    a = argparse.Namespace(label="t", period=0.05, sea=None, change_at=None)
    return loop_gate._realtime_result(a, probe, 0, 0, 0.0, 2.0, "", trim_down_m=-0.2,
                                      windows=windows)


def test_a_window_with_a_timing_message_counts_its_steps():
    out = _realtime({"part": (0.0, 1.5)})
    assert (out["part"]["steps"], out["part"]["late_steps"]) == (200, 1)
    assert (out["whole"]["steps"], out["whole"]["late_steps"]) == (400, 3)


def test_a_window_with_no_timing_message_has_no_step():
    out = _realtime({"early": (0.0, 0.5)})
    assert out["early"]["steps"] == 0 and math.isnan(out["early"]["mean_step_ms"])


def test_a_message_goes_to_plain_data_and_back():
    from diagnostic_msgs.msg import DiagnosticStatus, KeyValue

    status = DiagnosticStatus(level=DiagnosticStatus.WARN, name="n", message="m",
                              values=[KeyValue(key="k", value="v")])
    back = gate._object(gate._plain(status))
    assert (gate._level(back), back.name, gate._values(back)) == (1, "n", {"k": "v"})


def test_the_parser_takes_the_direct_loop_and_a_strategy():
    a = gate.parse(["first-loop", "--vessel", "sifly", "--folder", "/x", "--loop", "direct",
                    "--strategy", "lqi"])
    assert (a.loop, a.strategy) == ("direct", "lqi")
    a = gate.parse(["first-loop", "--vessel", "sifly", "--folder", "/x"])
    assert (a.loop, a.strategy, a.raise_at_step) == ("contract", "tracking", None)


def test_the_launch_of_the_direct_loop_starts_the_plant_only():
    run = Path("/r/plant.py")
    assert gate.launch_arguments("direct", run, "lockstep") == [
        "run:=/r/plant.py", "mode:=lockstep", "controller:=direct"]
    assert gate.launch_arguments("contract", run, "realtime", "realtime_factor:=1.0") == [
        "run:=/r/plant.py", "mode:=realtime", "realtime_factor:=1.0", "controller:=none"]


def test_the_direct_node_gets_the_strategy_and_the_setpoint_of_the_trim():
    a = argparse.Namespace(vessel="sifly", loop="direct", strategy="lqi", raise_at_step=None,
                           cache_dir=None, set=[])
    command = gate.node_command(a, {"height_m": 0.2, "surge_ms": 5.99})
    assert command[:4] == ["ros2", "run", "fcs_controller_node", "sifly"]
    assert command[4:] == ["--ros-args", "-p", "strategy:=lqi", "-p", "height:=0.2",
                           "-p", "speed:=5.99", "-p", "turn_rate:=0.0"]


def test_the_contract_node_gets_its_cache_dir_only():
    a = argparse.Namespace(vessel="sifly", loop="contract", strategy="tracking",
                           raise_at_step=None, cache_dir=None, set=[])
    assert gate.node_command(a, {}) == ["ros2", "run", "fcs_controller_node", "sifly_contract"]
    a.cache_dir = Path("/c")
    assert gate.node_command(a, {})[4:] == ["--ros-args", "-p", "cache_dir:=/c"]


def test_a_raise_runs_the_test_entry_point_of_fs2():
    a = argparse.Namespace(vessel="sifly", loop="direct", strategy="tracking", raise_at_step=400,
                           cache_dir=None, set=[])
    command = gate.node_command(a, {"height_m": 0.2, "surge_ms": 5.99})
    assert command[:3] == ["python", str(gate.RAISE_ENTRY), "400"]
    assert "strategy:=tracking" in command


@pytest.mark.parametrize(("ended_by", "touch", "missing", "faults", "expected"), [
    ("sim time", None, [], [], True),
    ("sim time", 3.0, [], [], False),
    ("plant fault: hs_plant: x", None, [], [], "unknown"),
    ("sim time", None, [7], [], "unknown"),
    ("sim time", None, [], ["x"], "unknown"),
])
def test_in_flight_is_true_only_for_a_whole_epoch(ended_by, touch, missing, faults, expected):
    assert gate.in_flight_of(ended_by, touch, missing, faults) == expected


# --- the vessels, the controller point, the sets (MiniPOC loop plan, Task 9) ------------------


def _q(pitch_rad: float) -> tuple[float, float, float, float]:
    """The body-to-NED quaternion (w, x, y, z) of a pitch with no roll and no yaw."""
    return (math.cos(pitch_rad / 2), 0.0, math.sin(pitch_rad / 2), 0.0)


def test_the_minipoc_direct_node_gets_the_height_of_the_controller_point():
    a = argparse.Namespace(vessel="minipoc", loop="direct", strategy="lqi", raise_at_step=None,
                           cache_dir=None, set=[])
    command = gate.node_command(a, {"height_m": 0.2, "surge_ms": 6.0})
    assert command[:4] == ["ros2", "run", "fcs_controller_node", "minipoc"]
    assert "height:=0.2" in command and "speed:=6.0" in command


def test_the_point_height_of_the_sifly_is_its_origin_height():
    assert gate.point_height_m((0, 0, -0.2), (1, 0, 0, 0), (0, 0, 0)) == 0.2


def test_the_point_height_at_the_origin_has_the_bits_of_the_down_position():
    # No arithmetic on the SiFly heights: the bits of -down, also at a pitch.
    down = -0.19999999552610662
    assert gate.point_height_m((1.0, 2.0, down), _q(0.3), (0.0, 0.0, 0.0)).hex() == (-down).hex()


def test_the_point_height_of_the_minipoc_at_pitch():
    th = 0.05
    assert gate.point_height_m((0, 0, -0.065), _q(th), (0.85, 0, -0.135)) == pytest.approx(
        0.065 + math.sin(th) * 0.85 - math.cos(th) * -0.135, abs=1e-15)


def test_the_point_height_at_roll_moves_with_the_starboard_arm():
    # A roll phi to starboard puts a starboard point (y > 0) lower: down + sin(phi) y.
    phi = 0.1
    q = (math.cos(phi / 2), math.sin(phi / 2), 0.0, 0.0)
    assert gate.point_height_m((0, 0, -0.5), q, (0.0, 0.3, 0.0)) == pytest.approx(
        0.5 - math.sin(phi) * 0.3, abs=1e-15)


def test_the_trim_height_is_the_height_of_the_controller_point():
    facts = gate._trim_heights({"origin_height_m": 0.065, "roll_rad": 0.0, "pitch_rad": 0.0,
                                "controller_point_m": [0.85, 0.0, -0.135]})
    assert facts["height_m"] == pytest.approx(0.2, abs=1e-15)
    assert facts["origin_height_m"] == 0.065
    sifly = gate._trim_heights({"origin_height_m": 0.2, "roll_rad": 0.0, "pitch_rad": 0.0236,
                                "controller_point_m": [0.0, 0.0, 0.0]})
    assert sifly["height_m"] == 0.2


def test_the_vessel_is_necessary():
    with pytest.raises(SystemExit):
        gate.parse(["first-loop", "--folder", "/x"])


def test_the_run_is_the_run_of_the_vessel_by_default():
    a = gate.parse(["first-loop", "--vessel", "minipoc", "--loop", "direct", "--folder", "/x"])
    assert a.run == gate.VESSELS["minipoc"].run
    a = gate.parse(["first-loop", "--vessel", "sifly", "--folder", "/x", "--run", "/r/p.py"])
    assert a.run == Path("/r/p.py")


def test_the_parser_refuses_the_contract_loop_for_the_minipoc():
    for flown in ("first-loop", "realtime", "start"):
        with pytest.raises(SystemExit):
            gate.parse([flown, "--vessel", "minipoc", "--folder", "/x"])
    # A gate with no flight takes the vessel with no contract node.
    a = gate.parse(["compare", "a.json", "b.json", "--vessel", "minipoc", "--folder", "/x"])
    assert a.vessel == "minipoc"


def test_the_parser_refuses_a_raise_for_the_minipoc():
    with pytest.raises(SystemExit):
        gate.parse(["first-loop", "--vessel", "minipoc", "--loop", "direct", "--folder", "/x",
                    "--raise-at-step", "400"])
    a = gate.parse(["first-loop", "--vessel", "sifly", "--loop", "direct", "--folder", "/x",
                    "--raise-at-step", "400"])
    assert a.raise_at_step == 400


def test_a_set_is_parsed_to_name_value_and_time():
    assert gate.parse_set("height=0.25@20") == ("height", 0.25, 20.0)
    assert gate.parse_set("tuning.weight.height=200@7.5") == ("tuning.weight.height", 200.0, 7.5)
    for bad in ("height=0.25", "height@20", "=0.25@20", "height=x@20", "height=0.25@-1",
                "height=nan@20"):
        with pytest.raises(ValueError):
            gate.parse_set(bad)


def test_the_parser_takes_sets_for_the_direct_loop_only():
    a = gate.parse(["realtime", "--vessel", "minipoc", "--loop", "direct", "--folder", "/x",
                    "--set", "height=0.25@20", "--set", "speed=7@30"])
    assert a.set == [("height", 0.25, 20.0), ("speed", 7.0, 30.0)]
    assert gate.parse(["realtime", "--vessel", "minipoc", "--loop", "direct",
                       "--folder", "/x"]).set == []
    with pytest.raises(SystemExit):
        gate.parse(["realtime", "--vessel", "sifly", "--folder", "/x", "--set", "height=0.25@20"])
    with pytest.raises(SystemExit):
        gate.parse(["first-loop", "--vessel", "sifly", "--loop", "direct", "--folder", "/x",
                    "--set", "height=bad@20"])


def test_a_set_request_holds_one_double_parameter():
    from rcl_interfaces.msg import ParameterType

    request = gate.set_request("height", 0.25)
    (parameter,) = request.parameters
    assert parameter.name == "height"
    assert parameter.value.type == ParameterType.PARAMETER_DOUBLE
    assert parameter.value.double_value == 0.25


def test_the_set_service_is_that_of_the_direct_node():
    assert gate.set_service("minipoc") == "/fcs_minipoc_controller/set_parameters"
    assert gate.set_service("sifly") == "/fcs_sifly_controller/set_parameters"


class _Future:
    def __init__(self) -> None:
        self.result_value: object = None

    def done(self) -> bool:
        return self.result_value is not None

    def result(self) -> object:
        return self.result_value


class _Client:
    def __init__(self) -> None:
        self.sent: list[Any] = []

    def call_async(self, request: object) -> _Future:
        self.sent.append(request)
        return _Future()


def test_the_sets_are_sent_at_their_sim_time_and_keep_their_answers():
    client = _Client()
    sets = gate.Sets([("height", 0.25, 20.0), ("speed", 7.0, 30.0)], client)
    sets.poll(19.95, 1.0)
    assert client.sent == []
    sets.poll(20.0, 2.0)
    sets.poll(20.05, 2.1)  # the set of 20 s goes one time only
    assert [r.parameters[0].name for r in client.sent] == ["height"]
    sets._futures[0].result_value = SimpleNamespace(
        results=[SimpleNamespace(successful=True, reason="")])
    out = sets.records()
    assert out[0] == {"name": "height", "value": 0.25, "at_s": 20.0, "sent_sim_s": 20.0,
                      "sent_wall_after_reset_s": 2.0, "answered": True, "successful": True,
                      "reason": ""}
    assert out[1]["sent_sim_s"] is None and out[1]["answered"] is False


def _truth(row: list) -> SimpleNamespace:
    """A `PlantTruth` again from a row of `series["truth"]` (`_truth_row`)."""
    step, position, q, v, w, command, stamp_ns, epoch, active, names = row
    return SimpleNamespace(
        step=step, position_ned_m=position, quaternion_wxyz=q, velocity_body_ms=v,
        rate_body_rads=w, command_values=command,
        stamp=SimpleNamespace(sec=stamp_ns // 10**9, nanosec=stamp_ns % 10**9), epoch=epoch,
        command_active=active, command_names=names)


def test_the_rows_and_digests_of_a_sifly_flight_are_those_of_the_old_gate():
    old = json.loads((DATA / "sifly_lock_lqi_before_cut.json").read_text())
    rows = [gate._truth_row(row[0], _truth(row)) for row in old["series"]["truth"]]
    assert rows == old["series"]["truth"]
    assert [gate._digest(row) for row in rows] == old["digests"]["truth"]
    assert [gate._digest(row) for row in old["series"]["command"]] == old["digests"]["command"]


def test_compare_ignores_added_keys_finds_bit_equality_and_a_one_bit_change(tmp_path):
    old = json.loads((DATA / "sifly_lock_lqi_before_cut.json").read_text())
    new = copy.deepcopy(old)
    new.update({"vessel": "sifly", "controller_point_m": [0.0, 0.0, 0.0],
                "origin_height_m": 0.2, "sets": []})
    paths = [tmp_path / "old.json", tmp_path / "new.json"]
    for path, data in zip(paths, (old, new), strict=True):
        path.write_text(json.dumps(data))
    out = gate.gate_compare(argparse.Namespace(results=paths))
    assert out["truth"]["bit_equal"] and out["command"]["bit_equal"]
    assert out["truth"]["messages"] == [21, 21] and out["command"]["messages"] == [3, 3]
    # One bit of one height: the compare sees it.
    row = new["series"]["truth"][7]
    row[1][2] = math.nextafter(row[1][2], 0.0)
    new["digests"]["truth"][7] = gate._digest(row)
    paths[1].write_text(json.dumps(new))
    out = gate.gate_compare(argparse.Namespace(results=paths))
    assert not out["truth"]["bit_equal"] and out["truth"]["first_differ_key"] == 7
    assert out["command"]["bit_equal"]


def test_the_flight_band_of_the_minipoc_is_at_the_controller_point():
    facts = {"pitch_rad": 0.0, "height_m": 0.2, "origin_height_m": 0.065,
             "controller_point_m": [0.85, 0.0, -0.135]}
    truths = {s: SimpleNamespace(position_ned_m=[0.0, 0.0, -0.065], quaternion_wxyz=_q(0.0),
                                 stamp=SimpleNamespace(sec=0, nanosec=s * 5_000_000))
              for s in range(0, 21, 10)}
    out = gate._flight(truths, facts, 0, 20, 10)
    assert out["verdict"] == "pass"
    assert out["height_m"][2] == pytest.approx(0.2, abs=1e-15)
    assert out["origin_height_m"][2] == 0.065
    assert out["trim_origin_height_m"] == 0.065


def _set(sent: bool = True, answered: bool = True, successful: bool | None = True,
         reason: str | None = "") -> dict[str, Any]:
    return {"name": "height", "value": 0.25, "at_s": 20.0,
            "sent_sim_s": 20.0 if sent else None, "sent_wall_after_reset_s": 2.0 if sent else None,
            "answered": answered, "successful": successful, "reason": reason}


def test_the_sets_are_done_only_if_each_was_sent_answered_and_successful():
    assert gate.sets_done([]) == (True, [])
    assert gate.sets_done([_set()]) == (True, [])
    done, lines = gate.sets_done([
        _set(successful=False, reason="parameter 'hieght' does not exist"),
        _set(answered=False, successful=None, reason=None),
        _set(sent=False, answered=False, successful=None, reason=None)])
    assert not done
    assert lines == [
        "set height=0.25@20: refused: parameter 'hieght' does not exist",
        "set height=0.25@20: no answer",
        "set height=0.25@20: not sent (T after the end of the run)"]


def test_the_verdict_states_the_band_and_the_sets_and_a_failed_set_is_not_code_0():
    lines, code = gate.verdict({"holds": True, "sets": [_set()], "sets_done": True})
    assert (lines, code) == (["verdict: holds True; sets_done True"], 0)
    lines, code = gate.verdict({"holds": True, "sets": [_set(answered=False, successful=None,
                                                              reason=None)],
                                "sets_done": False})
    assert code != 0
    assert lines == ["set height=0.25@20: no answer", "verdict: holds True; sets_done False"]
    # The realtime gate: in flight in place of holds; a result with no set key: the band only.
    assert gate.verdict({"in_flight": "unknown", "sets": [], "sets_done": True})[0] == [
        "verdict: in_flight unknown; sets_done True"]
    assert gate.verdict({"holds": False}) == (["verdict: holds False"], 0)


def test_a_raw_file_of_another_vessel_is_refused():
    assert gate._vessel_of_raw({"args": {"vessel": "minipoc"}}, "minipoc") == "minipoc"
    # A raw file from before the vessels: the vessel of the command line.
    assert gate._vessel_of_raw({"args": {}}, "sifly") == "sifly"
    with pytest.raises(ValueError, match="minipoc.*sifly"):
        gate._vessel_of_raw({"args": {"vessel": "minipoc"}}, "sifly")


def test_the_true_state_of_step_0_of_epoch_1_that_comes_during_the_reset_is_kept():
    """The marks, the reset and the readers of the direct lockstep gate (`_mark_and_reset`,
    `_epoch1_messages`). The plant publishes step 0 of epoch 1 before the answer of the reset
    service, and `Probe.reset` spins: the row comes into `got` during `reset`. Messages of epoch
    0 also come after the marks. The test fails when the reset comes before the marks, and when
    a reader has no epoch filter."""
    def truth(epoch: int, step: int) -> SimpleNamespace:
        return SimpleNamespace(epoch=epoch, step=step)

    def command(epoch: int, answers_step: int) -> SimpleNamespace:
        return SimpleNamespace(epoch=epoch, answers_step=answers_step)

    got: dict[str, list] = {"/fcs/plant/truth": [(0.0, truth(0, 0)), (0.1, truth(0, 1))],
                            "/fcs/actuators/command": [(0.0, command(0, 0))],
                            gate.STEP_TOPIC: [(0.0, truth(0, 0))]}

    def reset() -> None:
        got["/fcs/plant/truth"] += [(0.2, truth(0, 2)), (0.3, truth(1, 0))]
        got["/fcs/actuators/command"].append((0.2, command(0, 1)))
        got[gate.STEP_TOPIC].append((0.2, truth(0, 1)))

    marks = gate._mark_and_reset(SimpleNamespace(got=got, reset=reset))
    # After the answer of the reset: the command and the tick of step 0 of epoch 1.
    got["/fcs/actuators/command"].append((0.4, command(1, 0)))
    got[gate.STEP_TOPIC].append((0.4, truth(1, 0)))
    truths, commands, ticks = gate._epoch1_messages(got, marks, steps=10)
    assert [(t, m.epoch, m.step) for t, m in truths] == [(0.3, 1, 0)]
    assert [(m.epoch, m.answers_step) for m in commands] == [(1, 0)]
    assert [(m.epoch, m.step) for m in ticks] == [(1, 0)]


def test_the_poc_direct_node_flies_lqi_by_default():
    a = gate.parse(["first-loop", "--vessel", "poc", "--loop", "direct", "--folder", "/x"])
    assert a.strategy == "lqi"
    facts = {"height_m": 2.72875, "surge_ms": 12.8611}
    command = gate.node_command(a, facts)
    assert command[:4] == ["ros2", "run", "fcs_controller_node", "poc"]
    assert "strategy:=lqi" in command
    assert "height:=2.72875" in command


def test_the_sifly_and_the_minipoc_keep_tracking_by_default():
    for vessel in ("sifly", "minipoc"):
        a = gate.parse(["first-loop", "--vessel", vessel, "--loop", "direct", "--folder", "/x"])
        assert a.strategy == "tracking"
        assert gate.VESSELS[vessel].strategies == ("tracking", "lqi")
    assert gate.VESSELS["poc"].strategies == ("lqi",)


def test_the_parser_refuses_a_strategy_that_the_vessel_does_not_name():
    for strategy in ("tracking", "mpc"):
        with pytest.raises(SystemExit):
            gate.parse(["first-loop", "--vessel", "poc", "--loop", "direct", "--folder", "/x",
                        "--strategy", strategy])
    with pytest.raises(SystemExit):
        gate.parse(["first-loop", "--vessel", "sifly", "--loop", "direct", "--folder", "/x",
                    "--strategy", "mpc"])
    a = gate.parse(["first-loop", "--vessel", "poc", "--loop", "direct", "--folder", "/x",
                    "--strategy", "lqi"])
    assert a.strategy == "lqi"


def test_the_parser_refuses_the_contract_loop_and_a_raise_for_the_poc():
    for flown in ("first-loop", "realtime", "start"):
        with pytest.raises(SystemExit):
            gate.parse([flown, "--vessel", "poc", "--folder", "/x"])
    with pytest.raises(SystemExit):
        gate.parse(["first-loop", "--vessel", "poc", "--loop", "direct", "--folder", "/x",
                    "--raise-at-step", "400"])


def test_a_given_strategy_is_refused_in_the_contract_loop_also_tracking():
    for strategy in ("tracking", "lqi"):
        with pytest.raises(SystemExit):
            gate.parse(["first-loop", "--vessel", "sifly", "--folder", "/x",
                        "--strategy", strategy])
    a = gate.parse(["first-loop", "--vessel", "sifly", "--folder", "/x"])
    assert a.strategy == "tracking"


def test_the_gates_with_no_flight_never_see_a_none_strategy():
    for vessel in ("sifly", "minipoc", "poc"):
        for loop in ("contract", "direct"):
            for gate_name in ("compare", "reevaluate", "realtime-again"):
                if loop == "direct" and gate_name == "reevaluate":
                    continue  # the parser refuses it (it reads a contract-loop result)
                a = gate.parse([gate_name, "a.json", "--vessel", vessel, "--loop", loop,
                                "--folder", "/x"])
                assert a.strategy is not None


def test_the_set_service_of_the_poc():
    assert gate.set_service("poc") == "/fcs_poc_controller/set_parameters"
