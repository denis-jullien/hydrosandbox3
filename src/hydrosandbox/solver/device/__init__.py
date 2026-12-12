"""The GPU engine of the flow step (design 19.27): a twin of `hydrosandbox.solver.reference.step`
in NVIDIA Warp, fp32, on a CUDA device.

Only the modules of this package import `warp`, and this file does not: `import hydrosandbox`
does not start Warp (`tests/test_import_boundary.py`). Import the modules by their full path.

- `runtime`: `start(device)` starts Warp one time and gives the CUDA device.
- `arrays`: `DeviceLayout`, the constant arrays of a `Layout` on the device.
- `compare`: the bands of the twins and `band_error`.
- `geometry`: the inputs of a step (with the gust) and phase 1 (the geometry and the aft
  corners).
- `velocity`: the matrix of the bound rings and the velocity of rings at points.
- `junction`: the junction patch (its form at build, its values at each step).
- `wake`: the wake buffer, the wake phase and the right side.
- `solve`: Bi-CGSTAB with the group inverse (a march) or the steady inverse (a captive case) as
  the preconditioner.
- `loads`: the loads of a step.
- `free`: the free wake (design 19.31): `FreeWake`, the node arrays, and the phase `wake_free`
  after the loads.
- `drag`: the section drag of the strips (design 19.36) from the section tables, after the
  loads; only when the settings have tables.
- `lift`: part A of the lift corrections (lift-corrections design 6.2): the factors of the
  strips and the kinematic normals of the right side; only when the settings have tables and a
  lift record.
- `step`: `DeviceEngine`, one captured graph for a march step, the device state and the march;
  `DeviceEngine.captive`, a captive case.
- `captive`: the launches of a captive case (the steady solve with a straight wake).
- `surface`: the negative image of the calm-water plane (free-surface design 5.2 and 7): the
  mirror points, the image in each sum, the wake-node rule of design 5.7; only with
  `FlowSettings.free_surface` not `"none"`.
- `sea`: the sea (sea design 6.4 and 7): `SeaArrays`, the table of the harmonic rows on the
  device (`write_rows`), the sum of the sea velocity at points (`launch_sea_points`) and the
  one launch of a step with a sea (`launch_sea_step`).

Each phase has its kernels in a module of its own (`_geometry_kernels`): a Warp kernel has
annotations that are calls, and the type check turns off one rule in these files only.
"""
