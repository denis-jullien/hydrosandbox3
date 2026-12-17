"""The analysis helpers of the gate scripts on plain data (no flight, no FS2): the start of
epoch 1 by content, a window of the plant steps with no timing message, the raw-file round trip
and the in-flight rule of `ros/scripts/sifly_loop_gate.py` (plan Task 10, review fix round 1)."""

import argparse
import math
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import loop_gate
import sifly_loop_gate as gate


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


@pytest.mark.parametrize(("ended_by", "touch", "missing", "faults", "expected"), [
    ("sim time", None, [], [], True),
    ("sim time", 3.0, [], [], False),
    ("plant fault: hs_plant: x", None, [], [], "unknown"),
    ("sim time", None, [7], [], "unknown"),
    ("sim time", None, [], ["x"], "unknown"),
])
def test_in_flight_is_true_only_for_a_whole_epoch(ended_by, touch, missing, faults, expected):
    assert gate.in_flight_of(ended_by, touch, missing, faults) == expected
