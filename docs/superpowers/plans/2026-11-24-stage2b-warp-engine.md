# Warp Engine of the Lattice Step: Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development
> (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use
> checkbox (`- [ ]`) syntax for tracking.

**Goal:** The flow step of the reference solver gets a twin on the GPU (Warp, fp32), and
`hs.build` runs `captive` and `prescribed` on it by default.

**Architecture:** A new package `hydrosandbox.solver.device` holds the Warp kernels, one for each
phase of `reference.step.step`, the device arrays of the layout and of the state, and one
captured graph for a march step. Each kernel is tested against its reference function on real
craft. `sim.simulator` gets an engine argument; the reference stays as the oracle.

**Tech Stack:** Python 3.14, NumPy fp64 (host, build), `warp-lang` 1.19 or later (CUDA, fp32),
pixi. One GPU (RTX 5060 Ti 16 GB), shared.

**Spec:** `docs/superpowers/specs/2026-11-19-simulator-design.md`, section 19.27 (decisions 1 to
15, bands, record). The reference that the engine must match: sections 19.25 and 19.26, and the
code of `src/hydrosandbox/solver/reference/` (`step.py`, `wake.py`, `junction.py`, `kernels.py`,
`loads.py`, `march.py`) and `src/hydrosandbox/solver/layout.py`.

## Global Constraints

- **The reference does not change.** No file of `src/hydrosandbox/solver/reference/` and no value
  of `docs/validation/stage2a.json` or `tests/validation/data/stage2a_reference.json` changes,
  except what Task 10 adds as record item 14. The proof probe of 19.25
  (`~/claude-scratch/2026-11-24/stage2b-step-sdd/proof/proof.py`, base `base.pkl`, 8 threads)
  must print `24 cases, 334 fields, 0 different` when the cases run with `engine="reference"`;
  Task 9 gives the probe that argument through a copy of the script in this plan's scratch
  folder (the original file and `base.pkl` are never changed).
- **Bands (hard: a band that fails is reported with its numbers; the code is not tuned to it and
  the band is not changed).**
  - A kernel twin against its reference function: the largest difference of each output is not
    more than `2e-5` of the largest absolute value of that output (`KERNEL_BAND`).
  - The solve: the relative residual `|b - A x| / |b|` (2-norm) after the 5 iterations is not
    more than `1e-5` (`RESIDUAL_BAND`) on each step of the band cases.
  - A march or a captive case on the two engines: each force component of each part within
    `1e-4` of the largest force magnitude of a part in that run, each moment component within
    `1e-4` of the largest moment magnitude (`RUN_BAND`).
- **The GPU is mandatory** for the device engine and its tests. No Warp CPU device in the product
  or in a test (a developer may use it by hand to find a fault; nothing committed uses it). The
  tests of the device engine have the pytest marker `gpu`, are part of `pixi run test`, and fail
  (not skip) with no CUDA device.
- **GPU budget (a shared GPU):** read `nvidia-smi --query-gpu=memory.free --format=csv` before a
  long run and leave 1 GB free; no process may hold device memory while it is idle; never run two
  GPU test sessions at the same time.
- **Warp API:** do not write Warp calls from memory. The working examples of this Warp version
  are `~/claude-scratch/2026-11-24/warp-recon/gpu_solve.py` and `gpu_candidates.py` (kernels,
  `wp.launch`, `wp.ScopedCapture`, `wp.capture_launch`, timing with `wp.synchronize_device`);
  the documentation of each function is in the installed package
  (`.pixi/envs/default/lib/python3.14/site-packages/warp/__init__.pyi`). Kernel rules of the
  design, section 12: no kernel factory, no closure constant, no tile function; a sum is made in
  a fixed order (the same bits on each run).
- **Precision:** device arrays are `wp.float32`, `wp.vec3` (fp32) and `wp.int32`. Everything that
  the build computes (the layout, the stored inverses, the patch form, the poses of the frame
  tree) is fp64 NumPy on the host and is cast last. Positions are in body axes.
- **Only `hydrosandbox.solver.device` imports `warp`**, and `import hydrosandbox` must not import
  it (`tests/test_import_boundary.py`). `hs.describe`, `hs.mesh` and the engine `"reference"`
  need no GPU.
- No new physics: each kernel is the twin of a reference function. A numerical guard that fp32
  needs (decision 8) is listed in the report of its task with its value and the measurement
  that set it.
- A refactor deletes the old surface and moves each caller in the same commit. No shim.
- Body axes: +x forward, +y starboard, +z down.
- Comments, docstrings and documents: at least 80 % ASD-STE100 Simplified Technical English;
  lines of 100 characters at most.
- Commits: one line, a short subject and the load-bearing facts and numbers, no co-author line.
  Stage by path. Never stage `.trail/`. Never run `trail note`. No push, no merge.
- Scratch: `~/claude-scratch/2026-11-24/stage2b-warp-sdd/` (not `/tmp`, not the repository). A
  long command runs in the foreground until it ends.
- The design sections up to 19.27 stay byte-equal; Task 10 adds 19.28 only.

## Review Focus

1. A point on the line of a segment (a segment middle on its own segment; a welded strut foot on
   the node line of the foil; a collapsed patch triangle): the device gives a finite velocity
   and the same value as the reference inside the kernel band. Tests in Tasks 2 and 4.
2. A step with `nu[0] <= 0` at the start of a run, in the middle, and for several steps: no row
   is shed, the patch has its largest form, the solve converges, the health text is that of the
   reference. Tests in Tasks 4, 5 and 7.
3. A value that is not finite in the inputs, in the circulation or in the loads: the device
   state is as before the step and the next valid step gives the values of a run that never had
   the faulted step. Test in Task 7.
4. A speed below the range of the mesh plan: the wake buffer is full, the oldest row goes, the
   step gives the health line, and nothing reads outside the buffer. Test in Task 3 and Task 7.
5. A machine or a process with no CUDA device: `hs.build` with the default engine raises an
   error that names `engine="reference"`; `import hydrosandbox`, `hs.describe` and `hs.mesh`
   work. Test in Task 9 (with the device hidden by the environment variable
   `CUDA_VISIBLE_DEVICES=""` in a subprocess).

## The device data model (shared by all tasks)

`src/hydrosandbox/solver/device/` has these modules. A later task may add a field to a record of
an earlier task; it then says so in its report.

- `runtime.py`: `start(device: str | None) -> Any` starts Warp one time (quiet) and returns the
  CUDA device (None: `"cuda:0"`). No CUDA device, or a name that is not a CUDA device:
  `hydrosandbox.errors.NoDevice` (a new `HsError`, Task 1, exported as `hs.NoDevice` as the
  other errors are) with a text that names `engine="reference"`.
- `arrays.py`: `DeviceLayout`, the constant arrays of a `Layout` on the device, and
  `device_layout(layout: Layout, device) -> DeviceLayout`. Fields (fp32 or int32, the shapes of
  `Layout`): `corners` (R, 4) vec3, `collocation`, `normals` (R) vec3, `area_m2` (R),
  `ring_part`, `ring_strip`, `ring_group`, `ring_flap` (R), `te_ring` (S), `te_nodes` (S, 2)
  vec3, `strip_part` (S), `hinge_point`, `hinge_axis` (F + 1) vec3 (one zero row at the end, as
  `Layout.geometry`), `seg_start`, `seg_end` (M) vec3, `seg_plus`, `seg_minus`, `seg_strip`,
  `seg_strip_other`, `seg_group`, `seg_chordwise` (M), and the counts `rings`, `strips`,
  `segments`, `groups`, `flaps`, `parts` as Python ints.
- `compare.py`: `KERNEL_BAND = 2e-5`, `RESIDUAL_BAND = 1e-5`, `RUN_BAND = 1e-4` and
  `band_error(device_array, reference: NDArray) -> float`: the largest absolute difference over
  the largest absolute value of `reference` (0 for two arrays of zeros). A device array is read
  with `.numpy()`; a vec3 array compares with the (.., 3) reference array.
- `tests/solver/device/conftest.py`: the fixture `gpu` (calls `runtime.start(None)`; no skip),
  and `tests/solver/device/cases.py`: `craft(name)` for `"boat"`, `"minipoc"`, `"t_equal"`,
  `"t_ahead_flat"`, `"t_ahead_4412"`, `"t_behind_flat"`, `"t_behind_4412"` (the craft of the
  proof probe: the reference boat with the default plan, the saved MiniPOC, the five T shapes of
  record item 13 at 32/16 x 4) giving `(vessel, mesh, layout, settings: FlowSettings)`, and
  `reference_states(name)`: the reference marched to two states and, for each, every
  intermediate array of the step that follows (a record `StepArrays` with `nu`, `angles`,
  `moved`, the `WakePhase` of `march_wake`, the matrix with the patch, the right side, `gamma`,
  the velocity at the segment middles, the `Loads`). State "manoeuvre": 40 steps of surge 6 m/s
  x (1 + 0.3 sin(2 pi 0.7 t)), sway 0.5 sin(2 pi 1.3 t), heave 0.3 sin(2 pi 2.1 t + 0.4), pitch
  rate 0.1 sin(2 pi 1.1 t), yaw rate 0.2 sin(2 pi 0.9 t), each joint 5 degrees sin(2 pi t + 0.7
  k), each flap 3 degrees sin(2 pi 2 t). State "stop": the same run with `nu[0] = 0` in the
  last 3 steps and in the step that follows. The results are cached for the test session.

---

### Task 1: Warp in the package, the device layout and the geometry phase

**Files:**
- Modify: `pyproject.toml` (dependency `warp-lang>=1.19`; marker `gpu`), `pixi.toml` (the same
  pypi dependency) and the lock file that `pixi install` makes, `src/hydrosandbox/errors.py`
  and `src/hydrosandbox/__init__.py` (`NoDevice`), `tests/test_import_boundary.py`
- Create: `src/hydrosandbox/solver/device/__init__.py`, `runtime.py`, `arrays.py`,
  `compare.py`, `geometry.py`
- Create: `tests/solver/device/__init__.py`, `conftest.py`, `cases.py`, `test_runtime.py`,
  `test_geometry.py`

**Interfaces:**
- Consumes: `Layout`, `Geometry` (`solver/layout.py`); `aft_corners`, `collocation_onset`,
  `onset_of_body`, `FlowSettings`, `march_wake` (`reference/step.py`).
- Produces: the data model above, and in `geometry.py`:

```python
class StepInputs:            # the small host-to-device arrays of one step (device arrays)
    nu: wp.array             # (6,) fp32
    rotation: wp.array       # (G,) mat33, the pose of each rigid group (host, frame tree, fp64)
    position: wp.array       # (G,) vec3
    flap: wp.array           # (F + 1,) fp32, the last value is 0
    flap_rate: wp.array      # (F + 1,) fp32
    gust: wp.array           # (8,) fp32: amplitude (3), wave vector 2 pi along / wavelength (3),
                             #   phase, on/off; Task 7 fills it, 0 until then
    shift: wp.array          # (1,) vec3, the body origin in the water axes (the gust)
    scalars: wp.array        # (4,) fp32: dt_s, te_fraction, time_s, first step (1.0 or 0.0)

class StepGeometry:          # device arrays, the twin of `Geometry` + the aft corners of rule D
    corners: wp.array        # (R, 4) vec3, with the aft corners of the step in corners 2 and 3
    collocation, normals, normals_kinematic: wp.array   # (R,) vec3
    flap_arm_m: wp.array     # (R,) fp32
    te_nodes: wp.array       # (S, 2) vec3
    aft: wp.array            # (S, 2) vec3, the aft corners [side 0, side 1]
    seg_start, seg_end, seg_middle: wp.array            # (M,) vec3
    onset: wp.array          # (R,) vec3, the twin of `collocation_onset`
    middle_onset: wp.array   # (M,) vec3, the onset at the segment middles
    point_velocity: wp.array # (R,) vec3;  middle_velocity: (M,) vec3

def write_inputs(inputs: StepInputs, layout: Layout, nu, angles, last_flap, settings, time_s,
                 first: bool) -> None        # host: frame tree poses in fp64, then cast
def launch_geometry(dl: DeviceLayout, inputs: StepInputs, last: StepGeometry, out: StepGeometry,
                    device) -> None          # the kernels of phase 1 and of `aft_corners`
```

Rules:
- `launch_geometry` is the twin of `Layout.geometry(angles)` (the pose of each group, the flap
  rotation of the normals by Rodrigues, the flap arm), of the point and middle velocities of
  `step.step` (`(moved - last) / dt_s`, zero at the first step), of `collocation_onset`, of the
  onset at the segment middles (`onset_of_body` plus the gust; the gust is zero until Task 7)
  and of `aft_corners` (a step with `nu[0] <= 0`: the aft corners are the trailing-edge nodes).
- `import hydrosandbox` must not import `warp`: `runtime.py` imports it inside `start`, and the
  kernel modules are imported only by code that needs the device.
- Type check: a Warp kernel has annotations that are calls (`wp.array(dtype=wp.vec3)`), which
  basedpyright refuses. Put the kernels and the `wp.func` functions of a module in a file of
  their own (`_geometry_kernels.py` beside `geometry.py`, and the same for the later tasks)
  with one comment at its top that turns off only the rule that these annotations need, and
  keep the launch functions and the records fully typed. `pixi run typecheck` stays at 0
  errors with no other exclusion; the report names the rule.
- The reference states of `tests/solver/device/cases.py` cost reference time (about 43 steps
  for each craft): make them one time for a test session, and give the added time of
  `pixi run test` in the report.
- `tests/test_import_boundary.py`: `warp` leaves `FORBIDDEN` for the modules under
  `hydrosandbox.solver.device` only; a new test asserts that after `import hydrosandbox` the
  name `warp` is not in `sys.modules` (run in a subprocess).

- [ ] **Step 1: Write the failing tests**

```python
# tests/solver/device/test_runtime.py
def test_start_gives_a_cuda_device(gpu):
    assert gpu.is_cuda

def test_a_name_that_is_not_a_cuda_device_is_refused():
    with pytest.raises(hs.NoDevice, match='engine="reference"'):
        runtime.start("cpu")

def test_import_hydrosandbox_does_not_import_warp():
    code = "import sys, hydrosandbox; assert 'warp' not in sys.modules"
    assert subprocess.run([sys.executable, "-c", code]).returncode == 0

# tests/solver/device/test_geometry.py
@pytest.mark.gpu
@pytest.mark.parametrize("name", CRAFT)
@pytest.mark.parametrize("state", ["manoeuvre", "stop"])
def test_the_geometry_phase_is_the_twin_of_the_reference(gpu, name, state):
    case = reference_states(name)[state]
    geometry = run_geometry(gpu, name, case)          # write_inputs + launch_geometry
    for field in ("collocation", "normals", "normals_kinematic", "flap_arm_m", "te_nodes",
                  "seg_start", "seg_end"):
        assert band_error(getattr(geometry, field), getattr(case.moved, field)) <= KERNEL_BAND
    assert band_error(geometry.corners, case.phase.geometry.corners) <= KERNEL_BAND
    assert band_error(geometry.aft, case.aft) <= KERNEL_BAND
    assert band_error(geometry.onset, case.onset) <= KERNEL_BAND
    assert band_error(geometry.point_velocity, case.point_velocity) <= KERNEL_BAND

@pytest.mark.gpu
def test_no_forward_motion_puts_the_aft_corners_on_the_trailing_edge_nodes(gpu):
    case = reference_states("boat")["stop"]
    geometry = run_geometry(gpu, "boat", case)
    assert np.array_equal(geometry.aft.numpy(), geometry.te_nodes.numpy())

def test_the_device_layout_holds_the_layout(gpu):
    _, _, lay, _ = craft("minipoc")
    dl = device_layout(lay, gpu)
    assert (dl.rings, dl.strips, dl.segments) == (len(lay.ring_part), len(lay.te_ring), len(lay.seg_plus))
    assert band_error(dl.corners, lay.corners) <= 1e-7 and np.array_equal(dl.te_ring.numpy(), lay.te_ring)
```

- [ ] **Step 2: Run them to make sure they fail**

Run: `pixi install` then `pixi run pytest tests/solver/device -q`
Expected: FAIL, `ModuleNotFoundError: hydrosandbox.solver.device`.

- [ ] **Step 3: Implement** the dependency, `NoDevice`, `runtime.py`, `arrays.py`, `compare.py`,
  `geometry.py`, the test cases module and the fixture.

- [ ] **Step 4: Run the tests**

Run: `pixi run test`, `pixi run lint`, `pixi run typecheck`. Expected: all pass, output clean
(the first run compiles the kernels; say the compile time in the report).

- [ ] **Step 5: Commit**

```bash
git add pyproject.toml pixi.toml pixi.lock src/hydrosandbox/errors.py src/hydrosandbox/solver/device tests/solver/device tests/test_import_boundary.py
git commit -m "Device engine, task 1: warp-lang in the package (device package only), NoDevice, DeviceLayout, geometry phase twins (pose, flap normals, onset, aft corners) within 2e-5 of the reference on 7 craft and 2 states"
```

---

### Task 2: The velocity kernels and the matrix

**Files:**
- Create: `src/hydrosandbox/solver/device/velocity.py`, `tests/solver/device/test_velocity.py`

**Interfaces:**
- Consumes: `DeviceLayout`, `StepGeometry`, `band_error`; `kernels.segment_velocity`,
  `ring_velocity`, `induced_velocity`, `assemble`, `kernels.CUTOFF` (reference).
- Produces:

```python
CUTOFF_SINE: float     # the fp32 guard of decision 8, set in this task from a measurement

@wp.func
def segment(p: wp.vec3, a: wp.vec3, b: wp.vec3, core_m: float) -> wp.vec3
    # Biot-Savart of a unit segment a -> b at p (katz1991 Eq. 10.115) with the solid-body core of
    # `kernels._core_factor` when core_m > 0 and the distance to the line is below it

@wp.func
def ring(p: wp.vec3, c0: wp.vec3, c1: wp.vec3, c2: wp.vec3, c3: wp.vec3, core: wp.vec4) -> wp.vec3

def launch_matrix(dl, geometry: StepGeometry, matrix: wp.array2d, device) -> None
    # the twin of `kernels.assemble`: matrix[i, j] = ring j at collocation i, along normals[i]
def launch_induced(points, point_part, point_core, corners, gamma, core, ring_part, count,
                   out, device) -> None
    # the twin of `kernels.induced_velocity`: the velocity (P,) vec3 at `points` of `count` rings
    # `corners` (Q, 4) with `gamma` (Q,); `core` (Q,) vec4 and `ring_part` (Q,) and
    # `point_part` (P,) give the core rule (a core only between two parts); `point_core` (P,)
    # is the junction core of the point, a very large value for "none"
```

Rules:
- The reference cut-off (`CUTOFF` = 1e-12 of the segment length) cannot be held in fp32. On the
  device a pair is on the line when `|r1 x r2| <= CUTOFF_SINE * |r1| * |r2|`. Measure on the
  seven craft and the two states, for the pairs (collocation, bound ring), (segment middle,
  bound ring) and (both kinds of point, wake ring): the largest sine of a pair that the
  reference cuts off, computed in fp32, and the smallest sine of a pair that it does not cut
  off. `CUTOFF_SINE` is the geometric mean of the two; the report gives the two numbers for
  each kind of pair. If the two sets are not separate, stop and report (BLOCKED).
- The core rule of `kernels._ring_core`: the radius of a segment at a point is its radius when
  the part of the point is not the part of the ring, else 0; with a point radius, the smaller
  of the two.
- The sum over the rings is made in one thread for each point, in the order of the rings.

- [ ] **Step 1: Write the failing tests** (each parametrized over the seven craft and the two
  states, marker `gpu`)

```python
def test_the_matrix_is_the_twin_of_assemble(gpu, name, state):
    case = reference_states(name)[state]
    reference = kernels.assemble(case.phase.geometry.collocation, case.phase.geometry.normals,
                                 case.phase.geometry.corners)
    assert band_error(run_matrix(gpu, name, case), reference) <= KERNEL_BAND

def test_the_velocity_of_the_bound_rings_at_the_segment_middles(gpu, name, state):
    # no core: `induced_velocity(middle, corners, gamma)`; the middles are on their own segments
    ...
    assert np.all(np.isfinite(device)) and band_error(device, reference) <= KERNEL_BAND

def test_the_velocity_with_the_wake_core_at_the_points_of_the_other_parts(gpu, name, state):
    # `induced_velocity(collocation, wake corners, wake gamma, core_m, point_part, ring_part)`
    # with the radii of `kernels.march_wake_core` of the reference state

def test_the_velocity_with_a_point_radius(gpu, name, state):
    # the junction core: `point_core_m` of `kernels.bound_core`

def test_a_ring_of_no_area_gives_no_velocity(gpu):
    # four equal corners, and a triangle with two equal corners at a point on its edge line
```

- [ ] **Step 2: Run them to make sure they fail** — `pixi run pytest tests/solver/device/test_velocity.py -q`: FAIL, no module `velocity`.

- [ ] **Step 3: Implement** `velocity.py`; make the measurement of `CUTOFF_SINE` with a script
  in the scratch folder and put its output in the report.

- [ ] **Step 4: Run the tests** — `pixi run test`, `pixi run lint`, `pixi run typecheck`: pass.

- [ ] **Step 5: Commit**

```bash
git add src/hydrosandbox/solver/device/velocity.py tests/solver/device/test_velocity.py
git commit -m "Device engine, task 2: segment and ring velocity with the solid-body core, matrix and induced velocity twins within 2e-5; CUTOFF_SINE <value> (cut pairs below <a>, kept pairs above <b>)"
```

---

### Task 3: The wake buffer and the right side

**Files:**
- Create: `src/hydrosandbox/solver/device/wake.py`, `tests/solver/device/test_wake.py`

**Interfaces:**
- Consumes: Tasks 1 and 2; `march_wake`, `wake_advance`, `right_side`,
  `kernels.march_wake_core`, `kernels.straight_wake`, `kernels.straight_wake_core`.
- Produces:

```python
def wake_capacity(settings: FlowSettings, speed_low_ms: float) -> int
    # ceil(wake_length_m / (speed_low_ms * dt_s)) + 1   (design 19.27, decision 6)

class WakeBuffer:            # device arrays of fixed size, K = capacity rows of S rings
    corners: wp.array        # (K * S, 4) vec3; row k, strip s is ring k * S + s; row 0 the newest
    gamma: wp.array          # (K * S,) fp32
    core: wp.array           # (K * S,) vec4, the radii of `march_wake_core`
    part: wp.array           # (K * S,) int32
    live: wp.array           # (1,) int32, the count of live rows
    flags: wp.array          # (2,) int32: [the buffer was full and a row went, no live row left
                             #              after a shed]
def launch_wake(dl, inputs, geometry, lead, last_lead, last_gamma, state_wake: WakeBuffer,
                out: WakeBuffer, wake_length_m: float, wake_core: float, device) -> None
    # the twin of the wake part of `march_wake`: move the rows with the onset of the body
    # motion, shed the newest row from `lead` and the moved `last_lead` (not when nu[0] <= 0 or
    # at the first step), cut by `wake_length_m`, make the core radii
def launch_right_side(dl, geometry, wake: WakeBuffer, out: wp.array, device) -> None
    # the twin of `right_side`: -(onset . normals_kinematic + wake velocity . normals)
def launch_straight_wake(dl, geometry, lead, nu, length_m: float, wake_core: float,
                         out: WakeBuffer, device) -> None
    # the twin of `kernels.straight_wake` and `straight_wake_core`: one row (Task 8 uses it)
```

Rules:
- Until Task 4, `lead` is the aft corners of the step (`[aft side 0, aft side 1]` of each
  strip); Task 4 gives the start corners of rule E. Test this task on craft and states where the
  reference has no patch (the T with equal chords, and the other craft with the reference `lead`
  given to the kernel from the host).
- Row order: the reference keeps the newest row first by a shift of all rows. The device may do
  the same shift into `out` (a copy of K * S rings for each step) or use a ring index; the
  arrays that leave the module (`corners`, `gamma`, `core`, `part` with `live`) must read
  "row 0 the newest" in both cases.
- The cut: a row is far when the smallest distance in x and y of its leading points to their
  trailing-edge nodes is above `wake_length_m`; it and the rows behind it are not live
  (`march_wake`). A kernel that runs over all K rows gives 0 for a ring that is not live.
- The buffer is full when K rows are live and a row is shed: the oldest row goes and
  `flags[0]` is 1.

- [ ] **Step 1: Write the failing tests** (marker `gpu`)

```python
def test_the_capacity_is_the_rows_of_the_lowest_speed_plus_one():
    settings = FlowSettings(dt_s=0.005, te_fraction=0.2, wake_length_m=2.25, density_kgm3=1025.0,
                            wake_core=1.0)
    assert wake_capacity(settings, 4.0) == 114          # ceil(2.25 / 0.02) + 1

@pytest.mark.parametrize("name", CRAFT)
@pytest.mark.parametrize("state", ["manoeuvre", "stop"])
def test_the_wake_rows_and_their_radii_are_the_twin_of_march_wake(gpu, name, state):
    case = reference_states(name)[state]
    wake = run_wake(gpu, name, case)                     # with the reference `lead`
    live = int(wake.live.numpy()[0])
    assert live == len(case.phase.rows)
    assert band_error(rows_of(wake, live), case.phase.rows) <= KERNEL_BAND
    assert band_error(gamma_of(wake, live), case.phase.row_gamma) <= KERNEL_BAND
    assert band_error(core_of(wake, live), case.phase.wake.core_m) <= KERNEL_BAND

def test_the_right_side_is_the_twin_of_the_reference(gpu, name, state): ...
def test_a_march_of_60_steps_keeps_the_rows_of_the_reference(gpu):
    # the boat, 60 device steps of the wake phase with the reference inputs of each step: the
    # live count and the rows equal the reference at steps 1, 2, 30 and 60 (band)
def test_a_full_buffer_drops_the_oldest_row_and_sets_the_flag(gpu):
    # capacity 5, 8 steps at a speed that keeps each row live: live == 5, flags[0] == 1, the
    # rows are the 5 newest rows of the reference
def test_a_wake_shorter_than_one_row_sets_the_no_wake_flag(gpu):
    # wake_length_m 0.001: live == 0 and flags[1] == 1 after the first shed
def test_the_straight_wake_is_the_twin_of_the_reference(gpu, name): ...
```

- [ ] **Step 2: Run them to make sure they fail** — FAIL, no module `wake`.
- [ ] **Step 3: Implement** `wake.py`.
- [ ] **Step 4: Run the tests** — `pixi run test`, `pixi run lint`, `pixi run typecheck`: pass.
- [ ] **Step 5: Commit**

```bash
git add src/hydrosandbox/solver/device/wake.py tests/solver/device/test_wake.py
git commit -m "Device engine, task 3: fixed wake buffer (capacity from the low speed of the plan), move, shed, cut, core radii, right side and straight wake twins within 2e-5; full buffer and no-wake flags"
```

---

### Task 4: The junction patch

**Files:**
- Create: `src/hydrosandbox/solver/device/junction.py`, `tests/solver/device/test_junction.py`

**Interfaces:**
- Consumes: Tasks 1 to 3; `junction.junction_wake`, `JunctionWake`, `kernels.add_patch`,
  `kernels.patch_core`, `loads._from_patch` (reference).
- Produces:

```python
class PatchForm:             # made at build on the host in fp64 (decision 7), then device arrays
    triangles: int           # P, the fixed count of triangles
    weights: int             # W, the fixed count of weighted segments
    # for each triangle: the patched strip and side, the strip whose trailing-edge ring gives
    # the circulation, the two path points (each: a fixed ring corner of the other part, or
    # "the aft corner of the patched strip", or "the common point"), the edge on the path
    # for each weighted segment: the bound segment, the patched strip, the sign
    # for each junction line: the two strip sides whose aft corners give the sign of the gap
def patch_form(layout: Layout, settings: FlowSettings, device) -> PatchForm

class StepPatch:             # device arrays of one step
    lead: wp.array           # (S, 2) vec3, the start corners of the wake (`JunctionWake.lead`)
    corners: wp.array        # (P, 4) vec3, the triangles (a collapsed one has two equal points)
    core: wp.array           # (P,) vec4, the radii of `kernels.patch_core`
    part: wp.array           # (P,) int32
    strip: wp.array          # (P,) int32
    seg_weight: wp.array     # (W,) fp32
    sign_flag: wp.array      # (1,) int32: 1 when a gap has not the sign of the build
def launch_patch(dl, form: PatchForm, geometry: StepGeometry, wake_core: float, out: StepPatch,
                 device) -> None
def launch_patch_columns(dl, form, geometry, patch: StepPatch, matrix: wp.array2d, device) -> None
    # the twin of `kernels.add_patch`
def launch_patch_velocity(dl, form, patch, points, point_part, gamma, out, device) -> None
    # the twin of `loads._from_patch`: adds the velocity of the triangles at `points`
```

Rules:
- The form is `junction_wake(layout, geometry)` with `geometry` at zero joint angles and the aft
  corners on the trailing-edge nodes (the form of `nu[0] <= 0`, the largest one: the builder
  check of 19.27 measured boat 2 triangles, MiniPOC 20, the T with the strut ahead 4).
- The values of a step: the common point of a junction line is the aft corner farthest aft
  along the line (of the two strip sides of the form); a path point that is a ring corner of
  the other part and that is not behind the aft corner of the patched strip (along the line, by
  more than 0) goes to that aft corner. Its triangle then has two equal corners and gives no
  velocity (Task 2 tests that). The weight of a covered segment is the expression of
  `junction_wake` (`1 - clip(ratio, 0, 1)` with its sign).
- The patch is compared with the reference by what it gives, not by its arrays (their lengths
  differ): the matrix with the patch, the velocity of the patch at the segment middles, the
  start corners `lead`, and the sum of the weights of each bound segment.
- A layout with no junction, and a junction with equal aft corners (the T with equal chords):
  P = 0 and W = 0, the kernels do nothing, `lead` is the aft corners.

- [ ] **Step 1: Write the failing tests** (marker `gpu`; craft and states as before)

```python
@pytest.mark.parametrize("name", CRAFT)
def test_the_form_holds_the_patch_of_no_forward_motion(gpu, name):
    lay, settings = layout_and_settings(name)
    rest = junction_wake(lay, lay.geometry())     # after the aft corners are put on te_nodes:
    # `dataclasses.replace(geometry, corners=...)` as `step.march_wake` does for nu[0] <= 0
    form = patch_form(lay, settings, gpu)
    assert form.triangles == len(rest.patch_strip) and form.weights == len(rest.seg_index)

def test_the_form_of_the_boat_and_of_the_minipoc(gpu):
    assert patch_form(*layout_and_settings("boat"), gpu).triangles == 2       # measured, 19.27
    assert patch_form(*layout_and_settings("minipoc"), gpu).triangles == 20
    assert patch_form(*layout_and_settings("t_equal"), gpu).triangles == 0

def test_the_start_corners_are_those_of_the_reference(gpu, name, state):
    assert band_error(run_patch(gpu, name, case).lead, case.phase.junction.lead) <= KERNEL_BAND

def test_the_matrix_with_the_patch_is_the_twin_of_add_patch(gpu, name, state):
    assert band_error(device_matrix, case.matrix) <= KERNEL_BAND     # assemble + add_patch

def test_the_velocity_of_the_patch_at_the_segment_middles(gpu, name, state):
    # against `loads._from_patch` with `kernels.patch_core`; and with wake_core 0

def test_the_weights_sum_to_those_of_the_reference_on_each_segment(gpu, name, state):
    # np.add.at over `seg_index` on the two sides

def test_a_triangle_that_a_speed_leaves_out_has_no_area(gpu):
    # the boat at 6 m/s: the reference has 1 triangle, the form has 2; one device triangle has
    # two equal corners, and the matrix test above passes

def test_the_sign_flag_is_zero_on_the_band_cases(gpu, name, state):
    assert int(run_patch(gpu, name, case).sign_flag.numpy()[0]) == 0
```

- [ ] **Step 2: Run them to make sure they fail** — FAIL, no module `junction`.
- [ ] **Step 3: Implement** `junction.py`. Give the report the count of triangles and weights
  of each craft, in the form and in the two states of the reference.
- [ ] **Step 4: Run the tests** — `pixi run test`, `pixi run lint`, `pixi run typecheck`: pass.
- [ ] **Step 5: Commit**

```bash
git add src/hydrosandbox/solver/device/junction.py tests/solver/device/test_junction.py
git commit -m "Device engine, task 4: junction patch with a fixed form made at zero aft offset (boat 2, MiniPOC 20 triangles), start corners, patch columns, patch velocity and weights within 2e-5 of the reference"
```

---

### Task 5: The solve

**Files:**
- Create: `src/hydrosandbox/solver/device/solve.py`, `tests/solver/device/test_solve.py`

**Interfaces:**
- Consumes: Tasks 1 to 4.
- Produces:

```python
ITERATIONS = 5               # design 19.27, decision 5

def group_inverse(layout: Layout, settings: FlowSettings, speed_ms: float) -> NDArray[np.float64]
    # host, fp64: (R, R), zero outside the own block of each rigid group; each block is the
    # inverse of that block of the matrix (with the patch) at zero joint angles for
    # nu = (speed_ms, 0, 0, 0, 0, 0)
class Solver:                # device arrays: preconditioner (R, R), work vectors, scalars
    x: wp.array              # (R,) fp32, the circulation
    residual: wp.array       # (1,) fp32, |b - A x| / |b| after the last iteration (0 when |b| = 0)
def make_solver(preconditioner: NDArray[np.float64], device) -> Solver
def launch_solve(solver: Solver, matrix: wp.array2d, right: wp.array, start: wp.array,
                 device) -> None
    # Bi-CGSTAB (kelley1995 section 3.6), right preconditioner, ITERATIONS iterations from `start`
```

Rules:
- The algorithm is Bi-CGSTAB of `kelley1995` §3.6 with the preconditioner applied on the right
  (`y = M p`, `v = A y`, `z = M s`, `t = A z`), the first shadow vector `r0 = b - A x0`. The
  working example of this exact form on this Warp version is `bicgstab` of
  `~/claude-scratch/2026-11-24/warp-recon/gpu_candidates.py`.
- Each scalar product is one sum in a fixed order (a kernel of one thread). A denominator of
  zero gives a scalar of zero (`rho` or `omega` of zero: `beta` is 0; `r0 . v` of zero: `alpha`
  is 0; `t . t` of zero: `omega` is 0): the iteration then adds nothing and nothing is not
  finite. No value goes to the host inside the solve.
- The residual is computed after the last iteration with one more product `A x`.

- [ ] **Step 1: Write the failing tests** (marker `gpu`)

```python
@pytest.mark.parametrize("name", CRAFT)
@pytest.mark.parametrize("state", ["manoeuvre", "stop"])
def test_the_solve_gives_the_circulation_of_the_reference(gpu, name, state):
    case = reference_states(name)[state]
    solver = solver_of(gpu, name)                         # group_inverse at the reference speed
    gamma = run_solve(gpu, solver, case.matrix, case.right, case.last_gamma)
    assert band_error(gamma, case.gamma) <= KERNEL_BAND
    assert float(solver.residual.numpy()[0]) <= RESIDUAL_BAND

def test_the_solve_holds_the_band_over_the_harsh_run(gpu):
    # ~/claude-scratch/2026-11-24/warp-recon/trajectory.py made 160 systems of the boat and of
    # the MiniPOC (rest, a ramp to 10 m/s in 0.2 s, a stop, a restart). Make the same systems
    # in the test from the reference (the function of that script, copied into
    # tests/solver/device/cases.py as `harsh_run(name)`), solve each one on the device with the
    # warm start of the step before: band_error <= KERNEL_BAND and residual <= RESIDUAL_BAND
    # on each step.

def test_two_runs_give_the_same_bits(gpu):
    # the same system solved two times: np.array_equal of the two circulations

def test_a_right_side_of_zero_gives_zero_and_no_nan(gpu):
    # b = 0, start = 0: x is zero, the residual is 0, all values finite

def test_the_group_inverse_is_block_diagonal_and_inverts_each_block():
    lay, settings = layout_and_settings("minipoc")
    m = group_inverse(lay, settings, 6.0)
    for g in range(len(lay.group_frames)):
        own = lay.ring_group == g
        assert np.all(m[np.ix_(own, ~own)] == 0.0)
        assert np.allclose(m[np.ix_(own, own)] @ reference_matrix[np.ix_(own, own)], np.eye(own.sum()), atol=1e-10)
```

- [ ] **Step 2: Run them to make sure they fail** — FAIL, no module `solve`.
- [ ] **Step 3: Implement** `solve.py`. Report the largest residual and the largest
  `band_error` of each test, and the time of `launch_solve` in a captured graph for the boat and
  the MiniPOC (p50 and p99 of 300 runs; the recon measured 0.34 ms on the MiniPOC).
- [ ] **Step 4: Run the tests** — `pixi run test`, `pixi run lint`, `pixi run typecheck`: pass.
- [ ] **Step 5: Commit**

```bash
git add src/hydrosandbox/solver/device/solve.py tests/solver/device/test_solve.py tests/solver/device/cases.py
git commit -m "Device engine, task 5: Bi-CGSTAB, 5 iterations, group inverse of the reference speed as right preconditioner; largest residual <r> and error <e> over the 7 craft and the harsh run; <t> ms on the MiniPOC"
```

---

### Task 6: The loads

**Files:**
- Create: `src/hydrosandbox/solver/device/loads.py`, `tests/solver/device/test_loads.py`

**Interfaces:**
- Consumes: Tasks 1 to 5; `loads.loads`, `loads._induced`, `kernels.bound_core` (reference).
- Produces:

```python
class StepLoads:             # device arrays
    velocity: wp.array       # (M,) vec3, the fluid velocity relative to each segment middle
    strip_force: wp.array    # (S,) vec3
    part_wrench: wp.array    # (parts, 6) fp32, force and moment about the body origin
def launch_loads(dl, form, geometry, wake: WakeBuffer, patch: StepPatch, gamma: wp.array,
                 gamma_rate: wp.array, density_kgm3: float, junction_core: float,
                 out: StepLoads, device) -> None
```

Rules:
- The twin of `loads.loads` as `step.step` calls it: the velocity at the segment middles is the
  onset at the middles, plus the bound rings (with the junction core of `kernels.bound_core`
  when `junction_core > 0` and the layout has more than one part: the radius of each ring
  segment and of each load point, the smaller of the two for a pair of two parts), plus the
  live wake rings with their core, plus the patch, minus the velocity of the middle. The net
  circulation of a segment is `gamma[seg_plus] - gamma[seg_minus]` plus the patch weights times
  the circulation of the trailing-edge ring of the patched strip. The force of a segment is
  `rho * velocity x (net * (end - start))`; the unsteady force of a ring is
  `rho * gamma_rate * area * normal`.
- `kernels.bound_core` picks, for each bound segment, the ring segment nearest to its middle:
  that index does not change with a rigid motion; make it at build on the host (fp64) and keep
  it as a device array (a field added to `DeviceLayout`).
- The sums over the strips and the parts use index lists made at build, in a fixed order
  (decision 12): a strip gets its segments (half of a segment shared by two strips) and its
  rings; a part gets its strips; the moment of a part is the sum of `middle x force` of its
  segments and `collocation x unsteady force` of its rings, as `loads.loads`.

- [ ] **Step 1: Write the failing tests** (marker `gpu`; the seven craft, the two states)

```python
def test_the_velocity_at_the_segment_middles_is_the_twin_of_the_reference(gpu, name, state):
    assert band_error(loads.velocity, case.middle_velocity_total) <= KERNEL_BAND
def test_the_strip_forces_and_the_part_wrenches(gpu, name, state):
    assert band_error(loads.strip_force, case.loads.strip_force_n) <= KERNEL_BAND
    assert band_error(loads.part_wrench, case.loads.part_wrench) <= KERNEL_BAND
def test_the_loads_with_no_core(gpu, name):
    # wake_core 0 and junction_core 0 on a craft with no junction patch ("t_equal") and on the
    # boat: finite, and within the band of the reference with the same settings
def test_the_unsteady_term(gpu):
    # gamma_rate that is not zero: the change of the part wrench from rate 0 equals the
    # reference change (band)
def test_two_runs_give_the_same_bits(gpu): ...
```

- [ ] **Step 2: Run them to make sure they fail** — FAIL, no module `loads`.
- [ ] **Step 3: Implement** `loads.py`.
- [ ] **Step 4: Run the tests** — `pixi run test`, `pixi run lint`, `pixi run typecheck`: pass.
- [ ] **Step 5: Commit**

```bash
git add src/hydrosandbox/solver/device/loads.py src/hydrosandbox/solver/device/arrays.py tests/solver/device/test_loads.py
git commit -m "Device engine, task 6: loads twin (velocity at the segment middles with the wake core and the junction core, patch weights, strip forces, part wrenches) within 2e-5 of the reference"
```

---

### Task 7: The step graph, the state and the march

**Files:**
- Create: `src/hydrosandbox/solver/device/step.py`, `tests/solver/device/test_step.py`
- Modify: `src/hydrosandbox/solver/device/geometry.py` (the gust in the onset),
  `src/hydrosandbox/solver/device/__init__.py`

**Interfaces:**
- Consumes: Tasks 1 to 6; `reference.march.march`, `MarchInput`, `MarchOutput`,
  `_stopped_ranges`, `NO_FORWARD_MOTION` (reference; read, not changed).
- Produces:

```python
class DeviceEngine:
    def __init__(self, layout: Layout, settings: FlowSettings, speed_low_ms: float,
                 reference_speed_ms: float, device) -> None
        # builds DeviceLayout, PatchForm, Solver (group inverse), the buffers, and captures the
        # graph of one march step
    def new_state(self) -> DeviceState
    def step(self, state: DeviceState, nu: NDArray[np.float64], angles: Mapping[Signal, float],
             gust: SineGust | None = None, shift_m: NDArray[np.float64] | None = None
             ) -> DeviceStepOutput | DeviceStepFault
    def march(self, nu: NDArray[np.float64], angles: Sequence[Mapping[Signal, float]],
              gust: SineGust | None = None, shift_m: NDArray[np.float64] | None = None, *,
              state: DeviceState | None = None) -> DeviceMarchOutput
    def fields(self, state: DeviceState) -> DeviceFields   # host arrays of the last step done

class DeviceState:           # steps_done (host int), no_wake_said (host bool), and the device
    def copy(self) -> DeviceState      # arrays: wake buffer, gamma, lead, last geometry, flap

@dataclass(frozen=True)
class DeviceStepOutput:      # host values of one step
    time_s: float
    part_wrench: NDArray[np.float64]    # (parts, 6)
    strip_force_n: NDArray[np.float64]  # (S, 3)
    residual: float
    health: tuple[str, ...]
@dataclass(frozen=True)
class DeviceStepFault:
    time_s: float
    health: tuple[str, ...]             # the fault text is the last
@dataclass(frozen=True)
class DeviceMarchOutput:     # time_s (K,), part_wrench (K, parts, 6), strip_force_n (K, S, 3),
    ...                      # residual (K,), health (tuple of lines), state, fields
@dataclass(frozen=True)
class DeviceFields:          # host fp64: corners (R, 4, 3), gamma (R,), wake_corners (W, 4, 3) and
    ...                      # wake_gamma (W,) of the live rows, patch_corners and patch_gamma of
                             # the triangles with an area (design 19.27, decision 15)
RESIDUAL_LINE = "solve residual {value:.1e} above 1e-05"
WAKE_FULL_LINE = "wake buffer full ({rows} rows), the oldest row is dropped"
PATCH_SIGN_LINE = "junction patch: an aft corner passed the other one"
```

Rules (design 19.27, decisions 4, 5, 6, 7, 9, 10):
- One captured graph holds the phases in the order of `reference.step.step`: geometry, wake,
  patch, matrix with the patch columns, right side, solve, loads, then the commit. The host
  writes `StepInputs` before the launch and reads one array after it: the part wrenches, the
  strip forces, the residual and the flags.
- The commit: a kernel copies the wake buffer, the circulation, the start corners, the geometry
  that the next step needs and the flap angles of the step into the state, only when the
  circulation and the loads of the step are all finite. Else the state arrays keep their
  values and the flag "fault" is set (section 6, rule 13).
- The host tests `nu` and the angles before the launch, as `step.step`: a value that is not
  finite gives `DeviceStepFault` with `"fault, not a number in nu"` or `"... in angles"` and no
  launch. The device flags give `"fault, not a number in gamma"` or `"... in the loads"`.
- The health texts of a step, in this order, with the texts of the reference where it has
  them: `NO_FORWARD_MOTION` (`nu[0] <= 0`); the "no wake" text of `march_wake` (said one time
  for a state); `WAKE_FULL_LINE`; `PATCH_SIGN_LINE`; `RESIDUAL_LINE` when the residual is above
  `RESIDUAL_BAND`; a fault text last. `march` adds the step numbers with the rule of
  `reference.march._stopped_ranges` and stops at a fault.
- The gust: `StepInputs.gust` and `shift` give the water velocity of `hs.SineGust` at a body
  point `p`: `amplitude * cos(wave . (p + shift) + phase)`, added to the onset at the
  collocation points and at the segment middles (the twin of `sim.simulator._gust_velocity`).
- `DeviceState.copy()` gives new device arrays. A state goes on only with the engine that made
  it (not checked).

- [ ] **Step 1: Write the failing tests** (marker `gpu`)

```python
RUNS = {  # name: (craft, steps, nu(n), angles(n), gust)  -- the marches of the proof probe
    "boat sway heave flap": ..., "boat rake held": ..., "boat gust": ..., "boat stop and go": ...,
    "boat short wake": ..., "boat no wake": ..., "minipoc": ..., "t_equal": ...,
    "t_ahead_flat": ..., "t_ahead_4412": ..., "t_behind_flat": ..., "t_behind_4412": ...,
}   # 200 steps where the probe case has fewer than 200, as the design asks; the probe values
    # for the motion, the angles and the gust (proof.py); wake_core as the probe case

@pytest.mark.parametrize("name", RUNS)
def test_a_march_on_the_device_is_in_the_run_band_of_the_reference(gpu, name):
    reference, device = run_both(gpu, name)
    assert len(device.time_s) == len(reference.time_s)
    assert np.abs(device.part_wrench[..., :3] - reference.part_wrench[..., :3]).max() <= RUN_BAND * force_magnitude(reference)
    assert np.abs(device.part_wrench[..., 3:] - reference.part_wrench[..., 3:]).max() <= RUN_BAND * moment_magnitude(reference)
    assert device.residual.max() <= RESIDUAL_BAND
    assert without_device_lines(device.health) == reference.health

def test_a_fault_leaves_the_device_state_as_it_was(gpu):
    # 5 steps, a copy, a step with nu[2] = nan: DeviceStepFault("fault, not a number in nu"),
    # each array of the state equals the copy; then a gust of 1e30 m/s (the loads are not
    # finite on the device): "fault, not a number in the loads" or "... in gamma", the state
    # equals the copy; the next valid step equals the step of a run with no fault (bit equal).

def test_a_march_in_two_parts_equals_one_march(gpu):
    # the boat, 40 steps cut at 1, 11 and 25, with 3 steps of no forward motion from step 10:
    # np.array_equal of the part wrenches, and of the fields at the end

def test_two_marches_give_the_same_bits(gpu): ...
def test_a_copy_keeps_its_values(gpu): ...
def test_a_speed_below_the_range_gives_the_wake_full_line(gpu):
    # the boat at 2 m/s with speed_low 4: the health has WAKE_FULL_LINE one time for each step
    # range, and each value is finite
def test_the_gust_kernel_is_the_twin_of_sine_gust(gpu): ...
def test_the_fields_hold_the_live_rows_and_the_triangles_with_an_area(gpu):
    # the boat at 6 m/s: len(patch_gamma) == 1 as the reference; wake rows as the reference
```

`force_magnitude(reference)`: the largest `|F|` (3-norm) of a part over the run;
`moment_magnitude` the same for the moment. `without_device_lines` removes the lines that
start with `"solve residual"`, `"wake buffer full"` or `"junction patch"` (after the step
number).

- [ ] **Step 2: Run them to make sure they fail** — FAIL, no module `step`.
- [ ] **Step 3: Implement** `step.py` and the gust in `geometry.py`. Report, for each run of
  `RUNS`, the largest force and moment difference over the band value, and the largest residual.
  A run that is outside a band is reported with its numbers and stays a failing test; do not
  change a band, a run or the solver settings to make it pass.
- [ ] **Step 4: Run the tests** — `pixi run test`, `pixi run lint`, `pixi run typecheck`.
- [ ] **Step 5: Commit**

```bash
git add src/hydrosandbox/solver/device tests/solver/device/test_step.py
git commit -m "Device engine, task 7: one captured graph for a march step, device state with commit on no fault, march; 12 runs against the reference: force within <a> of 1e-4, moment within <b>, residual <r>"
```

---

### Task 8: A captive case on the device

**Files:**
- Modify: `src/hydrosandbox/solver/device/step.py` (or a new `captive.py` if `step.py` is above
  about 500 lines), `src/hydrosandbox/solver/device/solve.py`
- Create: `tests/solver/device/test_captive.py`

**Interfaces:**
- Consumes: Tasks 1 to 7; `sim.simulator.captive_solve`, `STRAIGHT_WAKE_SPANS`,
  `largest_span_m`, `kernels.solve_steady` (reference).
- Produces:

```python
def steady_inverse(layout: Layout, settings: FlowSettings, span_m: float) -> NDArray[np.float64]
    # host, fp64: the inverse of the whole steady matrix (bound rings, straight-wake columns on
    # the trailing-edge rings, patch) at zero joint angles for nu = (1, 0, 0, 0, 0, 0)
class DeviceEngine:
    def captive(self, nu: NDArray[np.float64], angles: Mapping[Signal, float]) -> DeviceCaptive
@dataclass(frozen=True)
class DeviceCaptive:         # part_wrench (parts, 6), strip_force_n (S, 3), residual, health,
    ...                      # fields: DeviceFields (gamma, the straight wake rings, the patch)
```

Rules (decision 11):
- The twin of `captive_solve`: the geometry at `angles` with the aft corners of
  `Layout.geometry` (no rule D offset: the geometry kernels of Task 1 get a switch in
  `StepInputs.scalars` that keeps the aft corners of the layout), the patch of that geometry (a second `PatchForm` is not
  needed if the form of Task 4 holds it; if the patch of the captive geometry has points that
  the form does not have, stop and report), the straight wake of `STRAIGHT_WAKE_SPANS` times
  the largest span along `-nu[:3]`, its columns added to the columns of the trailing-edge rings
  (the twin of `kernels.solve_steady`), the right side `-onset . normals_kinematic`, the solver
  of Task 5 with `steady_inverse` as the preconditioner from a start of zero, the loads with
  `gamma_rate` zero and the wake circulation `gamma[te_ring]`.
- The health: the line of the reference for a rotation rate
  (`sim.simulator.ROTATION_WITH_STRAIGHT_WAKE`) is made by the simulator (Task 9), not here; the
  residual line as in Task 7.

- [ ] **Step 1: Write the failing tests** (marker `gpu`)

```python
CAPTIVE = {  # the captive cases of the proof probe, and the hard case of the design
    "boat sway flap": ("boat", [6.0, 0.5, 0.2, 0, 0, 0], {flap_port: 0.05, rake: 0.02}),
    "boat pitch rate": ("boat", [6.0, 0, 0, 0, 0.1, 0], {}),
    "boat leeway 10 deg joints 15 deg": ("boat", [6.0, 6.0 * tan(10 deg), 0, 0, 0, 0], each joint 15 deg),
    "minipoc": ..., "minipoc leeway 10 deg joints 15 deg": ...,
    "t_equal": ..., "t_ahead_flat": ..., "t_ahead_4412": ..., "t_behind_flat": ..., "t_behind_4412": ...,
}
@pytest.mark.parametrize("name", CAPTIVE)
def test_a_captive_case_is_in_the_run_band_of_the_reference(gpu, name):
    reference = captive_solve(lay, config, nu, angles, largest_span_m(lay))
    device = engine.captive(nu, angles)
    # forces within RUN_BAND of the largest part force magnitude, moments the same, residual
    # <= RESIDUAL_BAND, band_error(device.fields.gamma, reference.gamma) <= KERNEL_BAND
def test_the_steady_matrix_is_the_twin_of_solve_steady(gpu, name): ...
def test_two_captive_solves_give_the_same_bits(gpu): ...
```

- [ ] **Step 2: Run them to make sure they fail.**
- [ ] **Step 3: Implement.** Report the residual and the differences of each case.
- [ ] **Step 4: Run the tests** — `pixi run test`, `pixi run lint`, `pixi run typecheck`.
- [ ] **Step 5: Commit**

```bash
git add src/hydrosandbox/solver/device tests/solver/device/test_captive.py
git commit -m "Device engine, task 8: captive case on the device (straight wake in the matrix, stored steady inverse as preconditioner): 10 cases within 1e-4 of the reference, largest residual <r>"
```

---

### Task 9: The public engine argument, the default, the callers

**Files:**
- Modify: `src/hydrosandbox/sim/simulator.py` (`build`, `Simulator`), `src/hydrosandbox/sim/config.py`
  only if a text names the engine, `README.md`, `docs/interface.md` (by
  `pixi run python scripts/interface_summary.py`)
- Modify (callers that need the oracle): `scripts/validate_stage2a.py`, `scripts/crosscheck_ptera.py`
  and the other scripts that call `hs.build`, `tests/helpers.py`, each test file that calls
  `hs.build` and holds an fp64 value or a band of the reference (about 60 call sites:
  `grep -rn "build(" tests scripts examples`)
- Create: `tests/sim/test_engine.py`

**Interfaces:**
- Consumes: `DeviceEngine` (Tasks 7 and 8).
- Produces:

```python
def build(vessel: Vessel[Any], mesh: Mesh, config: Config, *, engine: str = "warp",
          device: str | None = None) -> Simulator
Simulator.engine: str                 # "warp" or "reference"
Simulator.fp32_difference: float | None
ENGINES = {"warp": "warp-fp32", "reference": "reference-numpy"}   # the name in documents
FP32_LINE = "fp32 test solve differs from fp64 by {value:.1e} (above 2e-05)"
```

Rules (decisions 1, 2, 14, 15):
- `engine` is `"warp"` or `"reference"`; another value is refused (`InvalidDefinition`, with the
  two names). `device` with `engine="reference"` is refused. With `"warp"` the build starts the
  runtime (`NoDevice` with no CUDA device) and makes one `DeviceEngine` with the low end of
  `mesh.plan.speed_range_ms` and `mesh.plan.reference_speed_ms`.
- `Simulator.captive` and `Simulator.prescribed` make the same `Result` on the two engines: the
  simulator code that makes a `Result` takes host arrays from one small engine-neutral record
  (time, part wrenches, strip forces, health, the fields); the reference path fills it from
  `captive_solve` and `march`, the device path from `DeviceEngine`. No `if engine` inside the
  code that builds the `Result`.
- `Simulator.document()["engine"]` and `Result.made_by["engine"]` are `ENGINES[engine]`; the
  device name is not in the document (two GPUs give the same identity).
- `step_time_s` of a result of the device engine is the mean wall time of one step with a
  device synchronisation after each step.
- The test solve of the build (decision 14): with `"warp"`, one captive case at the reference
  speed straight ahead, zero angles, on the two engines; `fp32_difference` is the `band_error`
  of the circulation; above `KERNEL_BAND` each result of the simulator gets `FP32_LINE` as its
  last health line. With `"reference"` it is None.
- Callers: a test, a script or an example that compares with an fp64 value, a band of stage 2a,
  or the record gives `engine="reference"`. The README code runs as a test with the default
  engine; a README number that changes with fp32 is given to the digits that the two engines
  share, or the example says `engine="reference"` (say which in the report). The proof probe
  of 19.25: copy `proof.py` to this plan's scratch folder, give each `hs.build` of the copy
  `engine="reference"`, and run it against `base.pkl`: `24 cases, 334 fields, 0 different`.
- The health line of a rotation rate in a captive case and the junction line of `wake_core` 0
  are made by the simulator for the two engines, as today.

- [ ] **Step 1: Write the failing tests**

```python
# tests/sim/test_engine.py
@pytest.mark.gpu
def test_the_default_engine_is_the_gpu(gpu):
    sim = hs.build(vessel, mesh, config)
    assert sim.engine == "warp" and sim.document()["engine"] == "warp-fp32"
    out = sim.captive({hs.flight.surge: 6.0, hs.flight.heave: 0.2})
    assert out.made_by["engine"] == "warp-fp32"

def test_the_reference_engine_is_the_oracle():
    sim = hs.build(vessel, mesh, config, engine="reference")
    assert sim.engine == "reference" and sim.fp32_difference is None
    assert sim.document()["engine"] == "reference-numpy"

def test_the_two_engines_have_two_identities(gpu): ...
def test_an_unknown_engine_is_refused():      # InvalidDefinition, names "warp" and "reference"
def test_a_device_with_the_reference_engine_is_refused(): ...

@pytest.mark.gpu
def test_a_result_has_the_same_form_on_the_two_engines(gpu):
    # prescribed, the boat, 40 steps: equal shapes of time_s, total_wrench_body, each part
    # wrench and strip force, fields.corners, fields.gamma, fields.wake_corners; equal health;
    # values within RUN_BAND
@pytest.mark.gpu
def test_the_build_reports_the_fp32_difference(gpu):
    assert 0.0 < hs.build(vessel, mesh, config).fp32_difference <= KERNEL_BAND

def test_with_no_cuda_device_the_default_build_names_the_reference_engine():
    code = ("import hydrosandbox as hs\n" + BUILD_BOAT + "\n"
            "try:\n    hs.build(vessel, mesh, config)\nexcept hs.NoDevice as error:\n"
            "    assert 'engine=\"reference\"' in str(error)\nelse:\n    raise SystemExit(1)\n"
            "hs.build(vessel, mesh, config, engine='reference')\nprint(hs.describe(vessel, plan)[:10])")
    env = dict(os.environ, CUDA_VISIBLE_DEVICES="")
    assert subprocess.run([sys.executable, "-c", code], env=env).returncode == 0
```

- [ ] **Step 2: Run them to make sure they fail.**
- [ ] **Step 3: Implement** the argument, the engine-neutral record and the device path; move
  the callers.
- [ ] **Step 4: Run the tests and the proofs**

Run: `pixi run test`, `pixi run lint`, `pixi run typecheck`, `pixi run test-validation` (about
7 minutes, foreground), `pixi run test-cad`. Expected: all pass.
Run the copy of the proof probe with `OMP_NUM_THREADS=8`. Expected: `24 cases, 334 fields,
0 different`. `git diff 7095212 -- docs/validation/stage2a.json tests/validation/data` prints
nothing.

- [ ] **Step 5: Commit**

```bash
git add src/hydrosandbox scripts tests README.md docs/interface.md examples
git commit -m "Public engine argument: hs.build(..., engine=\"warp\" default | \"reference\", device), Simulator.fp32_difference (boat <d>), NoDevice names the reference engine; <n> callers of the oracle give engine=\"reference\"; proof 24 cases 334 fields 0 different, record unchanged"
```

---

### Task 10: Record item 14, the step time, the results

**Files:**
- Modify: `scripts/validate_stage2a.py` (item 14 and its page section),
  `docs/validation/stage2a.json`, `docs/validation/stage2a.md` (by the script, item 14 only),
  `tests/validation/` (one test file for the bands of item 14, marker `validation_slow` and
  `gpu`), `docs/superpowers/specs/2026-11-19-simulator-design.md` (section 19.28 only),
  `README.md`

**Interfaces:**
- Consumes: Tasks 1 to 9.

Rules (design 19.27, "Record"):
- Item 14, "the two engines": for each march of `RUNS` (Task 7) and each captive case of
  `CAPTIVE` (Task 8) through the public interface (`hs.build` with each engine): the largest
  force difference over the largest part force magnitude, the same for the moment, the largest
  residual, `fp32_difference`, and the health lines that only the device has. Bands: `RUN_BAND`,
  `RESIDUAL_BAND`.
- The flow-step time on the GPU, for the MiniPOC and the reference boat at 4, 6 and 10 m/s
  (a `prescribed` case with a sway of 0.5 m/s and a heave of 0.2 m/s, 1,000 steps after 200
  steps of warm-up): p50 and p99 of the wall time of one step with a device synchronisation,
  and the time of each phase (each phase launched alone on the state of step 600, 300 times:
  geometry, wake, patch, matrix, right side, solve, loads, commit, and the two host
  transfers). The record says: "ring wake, no particle wake, no image"; there is no pass
  value.
- `pixi run validate-2a --record --items engines` makes item 14 only; no other item of the
  record changes (check with a diff of the JSON: only keys of item 14 are new).
- Section 19.28 "Results of 19.27": what was built (modules, records, kernels with their
  reference twins), the numerical guards with their values and measurements (decision 8), the
  bands with the measured values of each case, the step times, each difference from 19.27 with
  its reason, the limits, what is not done. State only what a log or the code shows, and name
  the log.

- [ ] **Step 1: Write the failing test** `tests/validation/test_engines.py`: it reads item 14 of
  the record and asserts each band (as `tests/validation/test_junction.py` does for item 13),
  and one live test runs one march and one captive case on the two engines and compares with
  the recorded differences (within a factor of 2).
- [ ] **Step 2: Run it to make sure it fails** (no item 14 in the record).
- [ ] **Step 3: Implement** item 14 and its page section; run
  `pixi run validate-2a --record --items engines`; write 19.28 and the README text.
- [ ] **Step 4: Run all suites one time each:** `pixi run test`, `pixi run lint`,
  `pixi run typecheck`, `pixi run test-validation`, `pixi run test-cad`. Expected: all pass.
  `git diff <base> -- docs/superpowers/specs/2026-11-19-simulator-design.md | grep '^@@'`, with
  `<base>` the commit that holds this plan (`git log --format=%h -1 --
  docs/superpowers/plans/2026-11-24-stage2b-warp-engine.md`): one hunk, after the end of 19.27.
- [ ] **Step 5: Commit**

```bash
git add scripts/validate_stage2a.py docs/validation tests/validation/test_engines.py docs/superpowers/specs/2026-11-19-simulator-design.md README.md
git commit -m "Record item 14 (the two engines): <n> runs within 1e-4, largest residual <r>; flow step on the GPU, ring wake: MiniPOC <a> ms p50 at 6 m/s, boat <b> ms; design 19.28, README"
```
