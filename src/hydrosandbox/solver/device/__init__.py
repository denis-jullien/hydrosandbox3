"""The GPU engine of the flow step (design 19.27): a twin of `hydrosandbox.solver.reference.step`
in NVIDIA Warp, fp32, on a CUDA device.

Only the modules of this package import `warp`, and this file does not: `import hydrosandbox`
does not start Warp (`tests/test_import_boundary.py`). Import the modules by their full path.

- `runtime`: `start(device)` starts Warp one time and gives the CUDA device.
- `arrays`: `DeviceLayout`, the constant arrays of a `Layout` on the device.
- `compare`: the bands of the twins and `band_error`.
- `geometry`: the inputs of a step and phase 1 (the geometry and the aft corners).

Each phase has its kernels in a module of its own (`_geometry_kernels`): a Warp kernel has
annotations that are calls, and the type check turns off one rule in these files only.
"""
