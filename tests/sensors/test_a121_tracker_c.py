"""The Python tracker against the C code of the A121 firmware, built with gcc (sensors design 7).

Marker `radar_c`: the test runs only when `HS_RADAR_C_SRC` names the folder `drivers/a121` of the
firmware repository (branch `a121-ethernet`, commit a6ea2a5) and `gcc` is in the path. It builds
`a121_distance.c` into a shared library and calls it with `ctypes`. (`cffi` is not in the
environment.) Run:
`HS_RADAR_C_SRC=<folder> pixi run pytest -m radar_c tests/sensors/test_a121_tracker_c.py`.
"""

import ctypes as C
import os
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest
from a121_golden import PEAK_WIDTH_POINTS, STEP_LENGTH_POINTS, amplitude_of, load_golden

from hydrosandbox.sensors.a121_tracker import (
    A121_TRACKER_REF_PERIOD_S,
    TrackerConfig,
    TrackerState,
    a121_distance_process,
    tracker_at_period,
    tracker_rescale,
)

pytestmark = pytest.mark.radar_c

SRC = os.environ.get("HS_RADAR_C_SRC")
MAX_ACQ, MAX_POINTS, MAX_FILTER = 64, 512, 63
TRACK = 2


class _TrackerCfg(C.Structure):
    _fields_ = [
        ("gate", C.c_float),
        ("level", C.c_float),
        ("alpha", C.c_float),
        ("beta", C.c_float),
        ("max_coast", C.c_uint16),
        ("n_acq", C.c_uint16),
    ]


class _Tracker(C.Structure):
    _fields_ = [
        ("x", C.c_float),
        ("v", C.c_float),
        ("coast", C.c_uint16),
        ("n", C.c_uint16),
        ("locked", C.c_bool),
        ("acq", C.c_float * MAX_ACQ),
    ]


class _DistanceCfg(C.Structure):
    _fields_ = [
        ("start_m", C.c_float),
        ("step_m", C.c_float),
        ("num_points", C.c_uint32),
        ("step_length_points", C.c_uint32),
        ("peak_width_points", C.c_uint32),
        ("mode", C.c_int),
        ("level", C.c_float),
        ("tracker", _TrackerCfg),
    ]


class _DistanceState(C.Structure):
    _fields_ = [
        ("filter", C.c_float * MAX_FILTER),
        ("filter_len", C.c_uint32),
        ("amp", C.c_float * MAX_POINTS),
        ("tracker", _Tracker),
    ]


@pytest.fixture(scope="module")
def lib(tmp_path_factory):
    if not SRC:
        pytest.skip("HS_RADAR_C_SRC is not set: it must name drivers/a121 of the A121 firmware")
    src = Path(SRC)
    if not (src / "a121_distance.c").is_file():
        pytest.skip(f"HS_RADAR_C_SRC={SRC} has no a121_distance.c")
    gcc = shutil.which("gcc")
    if gcc is None:
        pytest.skip("gcc is not in the path")
    so = tmp_path_factory.mktemp("radar_c") / "a121.so"
    subprocess.run(
        [
            gcc,
            "-shared",
            "-fPIC",
            "-O2",
            "-std=c99",
            "-ffp-contract=off",
            f"-I{src}",
            "-o",
            str(so),
            str(src / "a121_distance.c"),
            "-lm",
        ],
        check=True,
    )
    lib = C.CDLL(str(so))
    lib.a121_distance_init.argtypes = [C.POINTER(_DistanceState), C.POINTER(_DistanceCfg)]
    lib.a121_distance_process.argtypes = [
        C.POINTER(_DistanceState),
        C.POINTER(_DistanceCfg),
        C.POINTER(C.c_float),
        C.POINTER(C.c_float),
        C.POINTER(C.c_float),
    ]
    lib.a121_tracker_at_period.argtypes = [
        C.POINTER(_TrackerCfg),
        C.POINTER(_TrackerCfg),
        C.c_float,
        C.c_float,
    ]
    lib.a121_tracker_rescale.argtypes = [
        C.POINTER(_Tracker),
        C.POINTER(_TrackerCfg),
        C.c_float,
        C.c_float,
    ]
    return lib


def _c_cfg(start_m: float, step_m: float, points: int, cfg: TrackerConfig) -> _DistanceCfg:
    return _DistanceCfg(
        start_m,
        step_m,
        points,
        STEP_LENGTH_POINTS,
        PEAK_WIDTH_POINTS,
        TRACK,
        cfg.level,
        _TrackerCfg(cfg.gate_m, cfg.level, cfg.alpha, cfg.beta, cfg.max_coast, cfg.n_acq),
    )


def _run_c(lib, iq: np.ndarray, start_m: float, step_m: float, cfg: TrackerConfig):
    c = _c_cfg(start_m, step_m, iq.shape[1], cfg)
    s = _DistanceState()
    assert lib.a121_distance_init(C.byref(s), C.byref(c)) == 0
    d, a = C.c_float(), C.c_float()
    out = []
    for sweep in np.ascontiguousarray(iq, dtype=np.float32):
        st = lib.a121_distance_process(
            C.byref(s),
            C.byref(c),
            sweep.ctypes.data_as(C.POINTER(C.c_float)),
            C.byref(d),
            C.byref(a),
        )
        out.append((d.value, a.value, st))
    return out


def _run_py(amp: np.ndarray, start_m: float, step_m: float, cfg: TrackerConfig):
    state = TrackerState()
    return [a121_distance_process(state, cfg, start_m, step_m, row) for row in amp]


def test_c_function_equal_on_golden(lib) -> None:
    g = load_golden()
    start, step = float(g["start_m"]), float(g["step_m"])
    cfg = TrackerConfig()
    c = _run_c(lib, g["iq"], start, step, cfg)
    p = _run_py(amplitude_of(g["iq"]), start, step, cfg)
    assert [r.status.value for r in p] == [x[2] for x in c]
    assert np.abs(np.array([r.distance_m for r in p]) - [x[0] for x in c]).max() < 1e-5
    assert np.abs(np.array([r.amplitude for r in p]) - [x[1] for x in c]).max() < 1e-5


def test_c_function_equal(lib) -> None:
    """200 random sweeps: a few random echoes in noise, one tracker over the sequence."""
    rng = np.random.default_rng(7)
    start, step, n = 0.2, 0.0025, 120
    x = start + step * np.arange(n)
    iq = np.empty((200, n, 2), dtype=np.float32)
    for k in range(200):
        amp = rng.normal(0.0, 0.03, n)
        for _ in range(rng.integers(1, 4)):
            r0, h = rng.uniform(0.25, 0.45), rng.uniform(0.2, 1.0)
            amp = amp + h * np.exp(-0.5 * ((x - r0) / 0.008) ** 2)
        phase = rng.uniform(0.0, 2.0 * np.pi, n)
        iq[k, :, 0], iq[k, :, 1] = amp * np.cos(phase), amp * np.sin(phase)
    cfg = TrackerConfig(n_acq=9, max_coast=5)
    c = _run_c(lib, iq, start, step, cfg)
    p = _run_py(amplitude_of(iq), start, step, cfg)
    assert [r.status.value for r in p] == [x[2] for x in c]
    assert np.abs(np.array([r.distance_m for r in p]) - [x[0] for x in c]).max() < 1e-5


@pytest.mark.parametrize("ratio", [0.5, 2.0, 3.0, 3.5, 329 / 50, 0.1, 100.0])
def test_c_at_period_equal(lib, ratio) -> None:
    ref = TrackerConfig()
    c = _TrackerCfg(ref.gate_m, ref.level, ref.alpha, ref.beta, ref.max_coast, ref.n_acq)
    out = _TrackerCfg()
    lib.a121_tracker_at_period(
        C.byref(out), C.byref(c), A121_TRACKER_REF_PERIOD_S, ratio * A121_TRACKER_REF_PERIOD_S
    )
    p = tracker_at_period(ref, A121_TRACKER_REF_PERIOD_S, ratio * A121_TRACKER_REF_PERIOD_S)
    assert (p.n_acq, p.max_coast) == (out.n_acq, out.max_coast)
    assert p.alpha == pytest.approx(out.alpha, abs=1e-6)
    assert p.beta == pytest.approx(out.beta, abs=1e-6)


@pytest.mark.parametrize(("from_k", "to_k", "coast"), [(1, 2, 6), (2, 1, 12), (1, 3, 5), (3, 1, 4)])
def test_c_rescale_equal(lib, from_k, to_k, coast) -> None:
    t0 = A121_TRACKER_REF_PERIOD_S
    cfg = TrackerConfig()
    cc = _TrackerCfg(cfg.gate_m, cfg.level, cfg.alpha, cfg.beta, cfg.max_coast, cfg.n_acq)
    ct = _Tracker(0.4, 0.004, coast, 0, True)
    lib.a121_tracker_rescale(C.byref(ct), C.byref(cc), from_k * t0, to_k * t0)
    s = TrackerState(x=0.4, v=0.004, coast=coast, locked=True)
    tracker_rescale(s, cfg, from_k * t0, to_k * t0)
    assert (s.coast, s.locked) == (ct.coast, bool(ct.locked))
    assert s.v == pytest.approx(ct.v, rel=1e-6)


def test_c_at_period_dense_ratios(lib) -> None:
    """3239 ratios from 0.5 to 2.0 (step 0.00046, with 1.1 and 0.55 added): every constant."""
    t0 = A121_TRACKER_REF_PERIOD_S
    ref = TrackerConfig()
    c = _TrackerCfg(ref.gate_m, ref.level, ref.alpha, ref.beta, ref.max_coast, ref.n_acq)
    ratios = [*np.linspace(0.5, 2.0, 3237), 1.1, 0.55]
    for ratio in ratios:
        out = _TrackerCfg()
        lib.a121_tracker_at_period(C.byref(out), C.byref(c), t0, float(ratio) * t0)
        p = tracker_at_period(ref, t0, float(ratio) * t0)
        assert (p.n_acq, p.max_coast) == (out.n_acq, out.max_coast), ratio
        assert abs(p.alpha - out.alpha) < 2e-6 and abs(p.beta - out.beta) < 2e-6, ratio
        assert (p.gate_m, p.level) == pytest.approx((out.gate, out.level), abs=1e-7)
