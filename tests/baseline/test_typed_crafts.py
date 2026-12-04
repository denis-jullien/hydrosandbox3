"""Each typed craft gives the values of the baseline, digest for digest (stage 1 of the craft in
Python; the simulator keys: stage 2, Task 1). The baseline is `typed_crafts.json`. A key that
differs is a fault of the change, not of the baseline.

The file changes only through the update tool (`tests/baseline/update.py`): `pixi run python -m
tests.baseline.record --add` writes new keys only, and `--update PREFIX ...` writes again only
the keys below the prefixes that the plan of the task names; the tool fails when another key
differs, is new or is gone. Do not write the file in another way.

The keys of stage 1 were written by the recorder on commit e12ed36 (the code of stage 0); the
keys of `defined_kitefoil` were added later by the same recorder on the code of stage 0 (commit
89da688). The `sim/...` keys were added by the code of commit 9c4d034, before stage 2 changed an
object.

The test of a craft of `CAD_CRAFTS` opens a STEP file: it has the mark `cad_slow`. The tests of
the flight keys (`record.FLIGHT_PREFIXES`: a trim and a time march on the reference engine) and
of the viscous flight keys (`record.VISCOUS_PREFIXES`: the same with section tables) have the
mark `reference_slow`. The default tier and `pixi run test-all` leave these two out;
`pixi run test-reference` runs them. The test of the Warp keys (`record.WARP_PREFIXES`: trims,
linear models and a time march on the GPU) has the mark `gpu` only: it is in the default tier
and fails with no device.

The digests of the Warp keys (`sim/warp/*`) depend on the GPU, the driver and the Warp version
of the record (`WARP_RECORD`: NVIDIA GeForce RTX 5060 Ti, driver 595.99.02, Warp 1.19.0), not
only on the code. When only `sim/warp/*` keys differ, check these three first: the failure text
gives those of the record and those of the run. The tool refuses to record `sim/warp` again
(`sim` is a frozen family); how to record these keys on a new GPU, driver or Warp version is a
decision of the owner."""

import json
import subprocess
from collections.abc import Callable

import pytest

from tests.baseline.crafts import CAD_CRAFTS, TRIMS, VISCOUS_TRIMS, WARP_TRIMS, crafts
from tests.baseline.record import (
    FLIGHT_PREFIXES,
    JSON_PATH,
    SLOW_PREFIXES,
    VISCOUS_PREFIXES,
    WARP_PREFIXES,
    arrays,
    flight_arrays,
    stored,
    viscous_arrays,
    warp_arrays,
)
from tests.baseline.update import under

# The digests were recorded at 24 OpenBLAS threads (tests/conftest.py, RECORD_BLAS_THREADS).
pytestmark = pytest.mark.record_blas_threads

BASELINE: dict[str, dict[str, object]] = json.loads(JSON_PATH.read_text())

SHOWN = 10
"""The most keys that a failure text gives."""

WARP_RECORD = "NVIDIA GeForce RTX 5060 Ti, driver 595.99.02, Warp 1.19.0"
"""The GPU, the driver and the Warp version of the record of the `sim/warp/*` keys
(`adapter.WARP`)."""


def _warp_run() -> str:
    """The GPU, the driver and the Warp version of this run, as `WARP_RECORD` gives them."""
    import warp as wp

    try:
        found = subprocess.run(
            ["nvidia-smi", "--query-gpu=driver_version", "--format=csv,noheader", "--id=0"],
            capture_output=True, text=True, check=True, timeout=10)
        driver = found.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        driver = "unknown"
    return f"{wp.get_device('cuda:0').name}, driver {driver}, Warp {wp.__version__}"


def _warp_hint() -> str:
    """The text that a failure of the Warp keys adds: the GPU, the driver and the Warp version
    of the record and of this run."""
    return (f"\nThe sim/warp digests depend on the GPU, the driver and the Warp version. Record: "
            f"{WARP_RECORD}. This run: {_warp_run()}. When only sim/warp keys differ, check these "
            "first; the tool refuses to record sim/warp again (a decision of the owner).")


def _compare(name: str, found: dict[str, object], want: dict[str, object],
             hint: Callable[[], str] | None = None) -> None:
    """Fail with the keys that are more, less or changed. `hint` gives more text for a failure:
    it is called only when there is a fault (the Warp hint runs `nvidia-smi`)."""
    more = sorted(set(found) - set(want))
    less = sorted(set(want) - set(found))
    # The type is part of the value: in Python `True == 1`, so an int in the place of a bool
    # fails too.
    changed = sorted(key for key in set(found) & set(want)
                     if (type(found[key]), found[key]) != (type(want[key]), want[key]))
    faults = ([f"key more: {key}" for key in more] + [f"key less: {key}" for key in less]
              + [f"value changed: {key}" for key in changed])
    # The message (and `hint`) is made only when the assertion fails.
    assert not faults, (f"{name}: {len(more)} keys more, {len(less)} keys less, "
                        f"{len(changed)} values changed:\n  " + "\n  ".join(faults[:SHOWN])
                        + ("" if hint is None else hint()))


def test_the_baseline_has_each_craft():
    assert sorted(BASELINE) == sorted(crafts())


@pytest.mark.parametrize("name", [
    pytest.param(name, marks=pytest.mark.cad_slow) if name in CAD_CRAFTS else name
    for name in crafts()
])
def test_the_craft_gives_the_values_of_the_baseline(name):
    if name in CAD_CRAFTS:
        pytest.importorskip("OCP")
    found = {key: stored(value) for key, value in arrays(name).items()}
    want = {key: value for key, value in BASELINE[name].items()
            if not under(key, SLOW_PREFIXES)}
    _compare(name, found, want)


@pytest.mark.reference_slow
@pytest.mark.parametrize("name", list(TRIMS))
def test_the_flight_of_the_craft_gives_the_values_of_the_baseline(name):
    found = {key: stored(value) for key, value in flight_arrays(name).items()}
    want = {key: value for key, value in BASELINE[name].items() if under(key, FLIGHT_PREFIXES)}
    _compare(name, found, want)


@pytest.mark.reference_slow
@pytest.mark.parametrize("name", list(VISCOUS_TRIMS))
def test_the_viscous_flight_of_the_craft_gives_the_values_of_the_baseline(name):
    found = {key: stored(value) for key, value in viscous_arrays(name).items()}
    want = {key: value for key, value in BASELINE[name].items() if under(key, VISCOUS_PREFIXES)}
    _compare(name, found, want)


@pytest.mark.gpu
@pytest.mark.parametrize("name", list(WARP_TRIMS))
def test_the_warp_flight_of_the_craft_gives_the_values_of_the_baseline(gpu, name):
    found = {key: stored(value) for key, value in warp_arrays(name).items()}
    want = {key: value for key, value in BASELINE[name].items() if under(key, WARP_PREFIXES)}
    _compare(name, found, want, _warp_hint)


def test_only_a_craft_with_a_trim_has_flight_keys():
    with_flight = sorted(name for name, values in BASELINE.items()
                         if any(under(key, FLIGHT_PREFIXES) for key in values))
    assert with_flight == sorted(TRIMS)
    with_viscous = sorted(name for name, values in BASELINE.items()
                          if any(under(key, VISCOUS_PREFIXES) for key in values))
    assert with_viscous == sorted(VISCOUS_TRIMS)
    with_warp = sorted(name for name, values in BASELINE.items()
                       if any(under(key, WARP_PREFIXES) for key in values))
    assert with_warp == sorted(WARP_TRIMS)
