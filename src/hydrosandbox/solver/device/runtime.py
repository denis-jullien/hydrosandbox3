"""Start Warp and give the CUDA device of the GPU engine (design 19.27, decision 2).

`warp` is imported inside `start`, so `import hydrosandbox` does not import it. Warp starts one
time in a process, with no banner and no compile messages (`warp.config.log_level` at warnings).
The engine needs a CUDA device: there is no Warp CPU device in the product.

`platform(device)` gives the text of the platform of the GPU engine (a part of the key of a kept
result): the name of the GPU, the release of the NVIDIA driver and the Warp version. The bits of
the GPU engine depend on these three.
"""

from __future__ import annotations

import functools
import subprocess
import warnings
from types import ModuleType
from typing import Any

from hydrosandbox.errors import NoDevice

DEFAULT_DEVICE = "cuda:0"


@functools.cache
def _warp() -> ModuleType:
    """The `warp` module, started one time (no banner)."""
    import warp

    warp.config.log_level = warp.LOG_WARNING
    with warnings.catch_warnings():
        # Warp 1.19 on Python 3.14: its `ctypes` records with `_pack_` give a DeprecationWarning
        # at start (the layout of a record with no `_layout_`). The records are Warp's own.
        warnings.filterwarnings("ignore", message="Due to '_pack_'", category=DeprecationWarning)
        warp.init()
    return warp


def start(device: str | None = None) -> Any:
    """Start Warp (one time) and give the CUDA device `device` of Warp (None: `"cuda:0"`).

    No CUDA device, or a name that is not that of a CUDA device (`"cpu"` too): `NoDevice`, with
    a message that names a solve with `engine="reference"` (a field of `hs.Solve`) and the data
    `device` (the name) and `cuda_devices` (the names of the CUDA devices that Warp found)."""
    wp = _warp()
    name = DEFAULT_DEVICE if device is None else device
    found = [str(item) for item in wp.get_cuda_devices()]
    try:
        chosen = wp.get_device(name)
    except ValueError:
        chosen = None
    if chosen is None or not chosen.is_cuda:
        listed = ", ".join(found) if found else "none"
        raise NoDevice(
            f'the GPU engine needs a CUDA device and "{name}" is not one (CUDA devices: '
            f'{listed}); to run on the host with no GPU, give hs.build a solve with '
            'engine="reference" (`hs.Solve(..., engine="reference")` or '
            '`solve.with_(engine="reference")`)',
            data={"device": name, "cuda_devices": found},
        )
    return chosen


@functools.cache
def _driver() -> str:
    """The release of the NVIDIA driver as `nvidia-smi --query-gpu=driver_version` gives it (the
    first GPU: one driver serves all the GPUs of a machine), or `"unknown"` when `nvidia-smi`
    is missing or fails. Read one time in a process (about 30 ms)."""
    try:
        found = subprocess.run(
            ["nvidia-smi", "--query-gpu=driver_version", "--format=csv,noheader"],
            capture_output=True, text=True, check=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return "unknown"
    lines = [line.strip() for line in found.stdout.splitlines() if line.strip()]
    return lines[0] if lines else "unknown"


def platform(device: str | None = None) -> str:
    """The platform of the GPU engine on the CUDA device `device` (None: `"cuda:0"`): `"<GPU
    name>, driver <release>, Warp <version>"` (the form of `WARP_RECORD` of the baseline). With
    no `nvidia-smi`: `"driver unknown"` (a stated limit: two drivers then give one text).
    `device` as `start`: a name that is not a CUDA device gives `NoDevice`."""
    cuda = start(device)
    return f"{cuda.name}, driver {_driver()}, Warp {_warp().__version__}"
