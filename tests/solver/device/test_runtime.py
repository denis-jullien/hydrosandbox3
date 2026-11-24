# tests/solver/device/test_runtime.py
import os
import subprocess
import sys

import pytest

import hydrosandbox as hs
from hydrosandbox.solver.device import runtime


@pytest.mark.gpu
def test_start_gives_a_cuda_device(gpu):
    assert gpu.is_cuda
    assert str(gpu) == "cuda:0"


@pytest.mark.gpu
def test_a_second_start_gives_the_same_device(gpu):
    assert runtime.start("cuda:0") is gpu


def test_a_name_that_is_not_a_cuda_device_is_refused():
    with pytest.raises(hs.NoDevice, match='engine="reference"') as error:
        runtime.start("cpu")
    assert error.value.data["device"] == "cpu"


def test_a_name_that_warp_does_not_know_is_refused():
    with pytest.raises(hs.NoDevice, match='engine="reference"') as error:
        runtime.start("cuda:99")
    assert error.value.data["device"] == "cuda:99"


def test_no_cuda_device_is_refused():
    # The device is hidden from the process: `start` raises `NoDevice`, not a Warp error.
    code = ("import hydrosandbox as hs\n"
            "from hydrosandbox.solver.device import runtime\n"
            "try:\n"
            "    runtime.start(None)\n"
            "except hs.NoDevice as error:\n"
            "    assert 'engine=\"reference\"' in error.message, error.message\n"
            "    assert error.data['cuda_devices'] == [], error.data\n"
            "else:\n"
            "    raise AssertionError('no error')\n")
    env = {**os.environ, "CUDA_VISIBLE_DEVICES": ""}
    done = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True,
                          check=False)
    assert done.returncode == 0, done.stderr
    assert done.stdout == ""

