# The POC hydraulics in the plant Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The POC plant moves its flaps, rakes and yaw joints with the Hopsan FMU in place of six lags, and flies with the FS2 strategy `lqi` at 25 kt and 1.0 m in lockstep and in real time.

**Architecture:** A `Drive` moves things of a craft from outside `advance`. `Run` names it; `Plant` steps it before `advance` and gives its angles as the commands of things that have no actuator. `FmuDrive` is the drive that holds the FMU (FMPy). `advance`, `poc.py` and FS2 do not change.

**Tech Stack:** Python 3.14, numpy, FMPy, hydrosandbox (Warp/GPU), ROS 2 lyrical with rmw_zenoh, colcon, pixi, pytest. The model: Hopsan 2.24.4, FMI 2.0 co-simulation.

**Spec:** docs/superpowers/specs/2026-12-22-poc-hydraulics-design.md (approved by Denis 2026-12-22)

## Global Constraints

- `$W` = `~/claude-scratch/2026-12-22/poc-hydraulics`. Worktree `$W/worktree`, branch `poc-hydraulics`, from `main` at the commit that holds this plan. HS only. FS2 (`~/claude-scratch/2026-12-17/controller/fcs-sandbox2`, `8b984281`) gets no change and no build: its `build-ros` fails now on a stale cache folder that Denis removes. Its present install flies.
- No push and no merge. Do not touch `~/chGit/*`, pycontrol, fcs-webgui, `~/claude-scratch/2026-12-15/` (read only), the uncommitted `CLAUDE.md` and `.gitignore` of the main checkout, or `.trail/learnings/`.
- Commit messages: ONE line with facts and numbers. No body, no co-author line, no session line.
- A refactor deletes the old surface and moves its callers in the same commit. No shims.
- Comments, docstrings and documents: ASD-STE100 Simplified Technical English.
- No invented physics or numbers. A value with no origin has the words "no source". A placeholder of the sheets is never reported as a property of the boat. No tolerance is made wider to pass.
- The FS2 controller, the loop gains of the sheets and the valve gains are not tuned.
- Internal step of the FMU 50 us; settling 2 s; supply pressure 250 bar (the value in the FMU).
- `/tmp` is RAM: large files under `$W`. One heavy job at a time, under `systemd-run --user --scope -q -p MemoryMax=16G -p MemorySwapMax=0`. Keep 1 GB of GPU memory free. A job above 10 minutes runs in the background.
- Environment: `FCS_SANDBOX2=~/claude-scratch/2026-12-17/controller/fcs-sandbox2`; `HS_STORE_POC=~/claude-scratch/stores/xfoil/poc` for the tests; the flights use the copy `$W/store`; SiFly store `~/claude-scratch/2026-12-16/sifly/store`; MiniPOC store `~/claude-scratch/2026-12-15/ros-node/store`.
- Focused tests in each task. The whole tiers run ONE time, in Task 7.
- **Stop and report to Denis, with no ruling:** `lqi` does not hold the boat with the hydraulics; a lag flight is not bit equal to its "before" flight; the FMU is outside the limits of `validate_fmu.py`.
- Each ruling goes to the ledger, one line: `Ruling: <what> — <why> — <cost if wrong>`.

## Review Focus

1. **A wrong sign of a load** still flies, because the position loop hides it. Tests: `test_a_load_toward_plus_angle_pushes_the_rod_that_way` (Task 3), and the settled chamber pressures of the trim (Task 4).
2. **A drive that survives a reset or a failed start**: old pressures in the new epoch, or a leaked instance. Tests: `test_a_reset_closes_the_drive_and_makes_a_new_one`, `test_the_flight_after_a_reset_is_bit_equal` (Tasks 2, 4).
3. **A command outside the travel or an angle that is not finite** (rod past its stop, `asin` outside its range). Tests: `test_a_reference_is_limited_with_a_line`, `test_an_angle_that_is_not_finite_stops_the_plant` (Task 2), `test_a_rod_outside_the_lever_gives_nan` (Task 3).
4. **The plant waits a long time at step 0**: the FMU must not run on. Test: `test_the_drive_does_not_step_while_the_plant_waits` (Task 2).
5. **An edited sheet with the old FMU.** Test: `test_the_fmu_is_that_of_the_sheets` (Task 1).

---

### Task 0: the worktree and the "before" flights

**Files:** outside the repository: `$W/store/`, `$W/before/`.

- [ ] `git -C ~/myGit/hydrosandbox3 worktree add $W/worktree -b poc-hydraulics main`; `cp -r ~/claude-scratch/stores/xfoil/poc $W/store`; `pixi run -e ros build-ros` in the worktree. Expected: 4 packages, exit 0.
- [ ] Fly three lockstep flights, one at a time: `pixi run -e ros python ros/scripts/vessel_loop_gate.py first-loop --vessel <sifly|minipoc|poc> --strategy lqi --settle 5 --seconds 60 --folder $W/before/<vessel> --label <vessel>`, each with its store in `HS_STORE`. Expected: `holds True` for each. Keep the digests in the ledger.

### Task 1: the model moves into the repository

**Files:**
- Create: `vessels/poc/hydraulics/` with `models/` (6 `.hmf`, `icons/`), `tools/` (all `.py`, `hcli`, `reference_short_sea.json`, `fmu/` with `cc/`, `drive_fmu.py`, `validate_fmu.py`, `export_fmu.cpp`), `inputs/replay/` (6 CSV), `README.md`, `poc_fmu.fmu`, `SOURCES.md`
- Modify: `.gitattributes` (`*.fmu binary`; `vessels/poc/hydraulics/** -text` for the byte copies), `pyproject.toml` (ruff and basedpyright leave out `vessels/poc/hydraulics/tools`)
- Test: `tests/vessels/test_poc_hydraulics_files.py`

**Interfaces:**
- Produces: `vessels/poc/hydraulics/poc_fmu.fmu`; `SOURCES.md` with one table row `| <path> | <sha256> |` for the FMU and for each `.hmf`, and the Hopsan version.

- [ ] **Step 1: the failing tests.**

```python
def test_the_fmu_is_that_of_the_sheets():
    # SOURCES.md is written by export_fmu.py with the FMU: an edited sheet or FMU differs from it
    rows = sources(HYDRAULICS / "SOURCES.md")          # {relative path: sha256}
    assert set(rows) == {"poc_fmu.fmu", *(f"models/{n}.hmf" for n in SHEETS)}
    for name, sha in rows.items():
        assert hashlib.sha256((HYDRAULICS / name).read_bytes()).hexdigest() == sha, name

def test_no_tool_names_a_scratch_folder():
    for path in (HYDRAULICS / "tools").rglob("*"):
        if path.is_file():
            assert b"claude-scratch" not in path.read_bytes(), path
```

  `SHEETS` = `flap_actuator, rake_actuator, yaw_actuator, supply, poc_fmu, poc_replay`.
- [ ] **Step 2:** run them. Expected: FAIL (no such folder).
- [ ] **Step 3:** copy the files byte for byte from `~/claude-scratch/2026-12-15/poc_hydraulics`. Do not copy: `backup_*`, `preview`, `runs`, `build/export.log`, `hopsan_logfile.txt`, `__pycache__`, the binary `tools/fmu/export_fmu`, `tools/convert_inputs_rev2.py` (one-off). The rate table of `runs/margins/margins.md` goes into the README.
- [ ] **Step 4:** in `export_fmu.py`: the flatpak `--filesystem` is the hydraulics folder; the output of a run is `poc_fmu.fmu` in the hydraulics folder (build files in a temporary folder); it writes the table of `SOURCES.md`. `validate_fmu.py`, `drive_fmu.py` and `variant.py` follow these paths and write to a temporary folder. The README says that this copy is the reference.
- [ ] **Step 5:** run `python3 vessels/poc/hydraulics/tools/fmu/validate_fmu.py` on the committed FMU. Expected: `FMU matches the sheets`, exit 0. Keep the output for the record.
- [ ] **Step 6:** run the tests, `pixi run lint`, `pixi run typecheck`. Expected: PASS. If the flatpak lets the export run, export one time to a scratch folder and run `validate_fmu.py` on that file too (the bytes can differ: the FMU holds a date); the committed FMU stays the copy.
- [ ] **Step 7:** commit.

### Task 2: the drive in the plant

**Files:**
- Create: `src/hydrosandbox/plant/drive.py`
- Modify: `src/hydrosandbox/plant/run.py`, `src/hydrosandbox/plant/core.py`, `src/hydrosandbox/plant/__init__.py`, `src/hydrosandbox/definition/craft.py`, `docs/interface.md`
- Test: `tests/plant/test_drive.py`, `tests/definition/` file of the craft tests

**Interfaces:**
- Produces:

```python
class Drive(Protocol):
    @property
    def things(self) -> tuple[str, ...]: ...
    def start(self, angles: Mapping[str, float], loads: Mapping[str, float]) -> DriveStep: ...
    def step(self, references: Mapping[str, float], loads: Mapping[str, float],
             dt_s: float) -> DriveStep: ...
    def close(self) -> None: ...

@dataclass(frozen=True)
class DriveStep:
    angles: Mapping[str, float]      # rad, by thing name
    signals: Mapping[str, float]
    health_lines: tuple[HealthLine, ...] = ()

class DriveFault(HsError): ...       # a drive raises it; the plant makes a fault of it
DRIVE_FAULT_KIND = Kind("drive_fault", fault=True)
def loads_of(craft: Craft, things: Sequence[str], out: Outputs) -> dict[str, float]
```

  `Run(..., drive: Callable[[], Drive] | None = None)`; `StepRecord.drive: Mapping[str, float]`; `Craft.without_actuators(*things: str) -> Craft`; `Plant.close()`.

- [ ] **Step 1: the failing tests**, with a drive in the test file that follows its reference with a lag of 0.1 s, writes down its calls and adds the constant signal `"p": 1.0`:
  - `test_a_drive_with_the_lag_law_flies_the_bits_of_the_lag`: the typed MiniPOC of `test_core.py` with its lags, against the same craft without the six actuators and with the test drive (same time constants, the same expression as `first_order`): 50 steps with a flap step of 2 deg; each `Truth` and `actuators` value bit equal. The two trims are made with the same pins; assert that their angles are bit equal first.
  - `test_the_command_of_the_record_is_that_of_the_controller`: `record.command` has the offered values, `record.actuators` the drive angles.
  - `test_the_loads_are_those_of_the_step_before`: the loads of call `n + 1` equal `loads_of` of step `n`; those of the first step equal the loads of `start`.
  - `test_the_drive_does_not_step_while_the_plant_waits`: 10 calls of `step()` with no command: 0 drive steps.
  - `test_warm_does_not_step_the_drive`.
  - `test_a_reset_closes_the_drive_and_makes_a_new_one`: `closed == 1`, 2 instances, 2 calls of `start`.
  - `test_a_reference_is_limited_with_a_line`: a command of 1 rad on a flap gives the drive its travel limit and one line of `COMMAND_LIMITED_KIND` with the offered value in its text.
  - `test_an_angle_that_is_not_finite_stops_the_plant` and `test_a_drive_fault_stops_the_plant`: `ready()` False, the note `faulted`, one line of `DRIVE_FAULT_KIND`, the state not stepped; a `reset` flies again.
  - `test_the_run_refuses` (parametrized): a thing with an actuator, a thing that is not in the craft, a propeller, a flap when the solve has no section tables (its hinge load is None). Each is `InvalidDefinition` with field `drive`.
  - `test_a_run_with_no_drive_has_no_drive_signals`: `record.drive == {}`.
  - `test_without_actuators`: the named things have no law; the others keep theirs; axes, display and references stay; a name with no actuator is `InvalidDefinition`; an actuator that drives a named thing and another one is `InvalidDefinition`.
- [ ] **Step 2:** run them. Expected: FAIL.
- [ ] **Step 3:** implement. `loads_of`: `flap_load_of(flap).section_nm`, `joint_load_of(joint).total_nm`. `Run` makes one drive for its check of `things` and closes it, so a wrong path of an FMU is refused when the run is made. `Plant._start` closes the old drive, makes a new one, gets the loads from `advance` of a copy of the state with the trim command (the calm or the sea of time 0, as `warm`) and calls `start`. `Plant.step` follows spec 5.4. The plant adds `load.<thing>` (N m, of the loads it gave) to the signals. The drive angle is the value at the END of the step, as with a lag.
- [ ] **Step 4:** run `tests/plant` and the craft tests. Expected: PASS.
- [ ] **Step 5:** commit.

### Task 3: the FMU drive

**Files:**
- Create: `src/hydrosandbox/plant/fmu_drive.py`
- Modify: `pixi.toml`, `pixi.lock` (PyPI `fmpy >=0.3.32`), `pyproject.toml` (the dependency list of the package, as for `rhino3dm`), `tests/test_import_boundary.py`
- Test: `tests/plant/test_fmu_drive.py`

**Interfaces:**
- Consumes: `Drive`, `DriveStep`, `DriveFault` (Task 2); `vessels/poc/hydraulics/poc_fmu.fmu` (Task 1).
- Produces:

```python
@dataclass(frozen=True)
class RodLink:
    thing: str          # "flap_port"
    prefix: str         # "flap_P": <prefix>_ref_in, <prefix>_force_in, out_<prefix>_x
    lever_m: float
    end_rad: float
    retract_is_plus: bool
    def rod_m(self, angle_rad: float) -> float
    def angle_rad(self, rod_m: float) -> float      # nan when |sin| > 1
    def force_n(self, angle_rad: float, load_nm: float) -> float   # + retracts

class FmuDrive:   # a Drive
    def __init__(self, fmu: str | os.PathLike[str], links: Sequence[RodLink], *,
                 internal_step_s: float, settle_s: float) -> None
```

- [ ] **Step 1: the failing tests** (no GPU, no store):
  - `test_rod_and_angle_are_inverse`: both senses, 101 angles over the travel, within 1e-12 rad; flap rod 0 at +15 deg, rake rod 0 at -4 deg, yaw rod 0 at -35 deg.
  - `test_a_load_toward_plus_angle_pushes_the_rod_that_way`: for each sense, `force_n(a, M) * dx == -M * da` with `dx` the central difference of `rod_m` over `da = 1e-6`, relative 1e-6; `force_n(0, +1000) > 0` for the flap and `< 0` for the rake.
  - `test_a_rod_outside_the_lever_gives_nan`.
  - `test_the_drive_starts_at_its_reference`: `start` at flap 1.216, rake 0.434, yaw 0 deg with -6239, -4310, 0 N m: each angle within 0.02 deg.
  - `test_the_flap_holds_the_load_on_the_rod_side`: after that start `out_flap_P_pB > out_flap_P_pA` or the opposite, as the sheet names the chambers; read the chamber names in `flap_actuator.hmf`, write them in the test, and check `|p_A A_A - p_B A_B - F| < 5 %` of `F` with the areas of the sheet (bore 0.074 m, rod 0.0254 m).
  - `test_a_step_moves_only_its_side`: flap_port +5 deg for 0.5 s: port within 0.02 deg of its reference, starboard within 0.1 deg of its old value.
  - `test_two_drives_are_bit_equal` and `test_a_drive_after_close_raises`.
  - `test_refused` (parametrized): a path that is not a file; a prefix that the FMU does not have (the text names the missing variable); two links of one thing; `internal_step_s` or `settle_s` not above 0.
  - `tests/test_import_boundary.py`: `import hydrosandbox` imports no `fmpy`.
- [ ] **Step 2:** run them. Expected: FAIL.
- [ ] **Step 3:** add FMPy and implement. The order of calls: instantiate, set `timestep`, `setupExperiment(0)`, set all inputs, enter and exit the initialisation, then `settle_s` in steps of 0.01 s. The inputs MUST be set before the initialisation (README of the sheets). The force uses the angle of the step before. An FMI status of error or worse, or an FMPy exception, becomes `DriveFault`. `close` ends and frees the instance and removes the unpacked folder; it can be called two times. Signals: each output of the FMU that is not a rod position, by its name without `out_`.
- [ ] **Step 4:** run the tests. Expected: PASS. Measure `step(…, 0.01)` over 1000 steps; write mean and max to the ledger (the spike: 1.0 and 1.1 ms).
- [ ] **Step 5:** FMPy brings the PyPI package `cmake`. Check that `build-ros` still uses the conda `cmake`: remove `$W/worktree/.cache/ros`, run `pixi run -e ros build-ros`, exit 0. If it does not, report which `cmake` it takes and fix the order in `pixi.toml`.
- [ ] **Step 6:** commit.

### Task 4: the run file

**Files:**
- Create: `vessels/poc/trimmed.py`, `vessels/poc/plant_hydraulic.py`
- Modify: `vessels/poc/plant.py`, `ros/scripts/vessel_loop_gate.py` (`VESSELS`, the module docstring), `README.md`, `ros/README.md`
- Test: `tests/vessels/test_poc_plant_hydraulic.py`; unchanged: `tests/vessels/test_poc_plant.py`

**Interfaces:**
- Consumes: `Craft.without_actuators`, `Run.drive`, `FmuDrive`, `RodLink`.
- Produces: `trimmed(lagged: bool = True) -> Run` in `trimmed.py` (the text and the values of today's `plant.py`; with `lagged=False` the craft without the six actuators). A run file gets it with `runpy.run_path(str(HERE / "trimmed.py"))["trimmed"]` (`load_run` does not change `sys.path`). Vessel `"poc_hydraulic"` of the gate: script `poc`, node `fcs_poc_controller`, strategies `("lqi",)`.

- [ ] **Step 1: the failing tests** (`plant_run` mark, `needs_poc_store`):
  - `test_the_trim_is_that_of_the_lag_run`: each angle and shaft speed within the solver tolerance of `trim_problem`; write the largest difference to the ledger.
  - `test_the_six_links`: the levers 0.14, 0.98, 0.25 m, the ends 15, 4, 35 deg, the senses of spec 5.3; port is `_P`, starboard `_S`.
  - `test_the_first_step_does_not_move_the_surfaces`: with the trim command, each driven angle within 0.02 deg of the trim after 1 step and after 100.
  - `test_a_flap_step_reaches_its_reference`: both flaps +5 deg at 0.2 s, 1.0 s of flight: the end error is below 0.02 deg and the largest rate is between 20 and 60 deg/s (the spike: 34 deg/s). The spike held the body velocities and `Plant` cannot, so this test takes the place of the check "Held steps" of spec section 6.
  - `test_the_flight_after_a_reset_is_bit_equal`: 100 steps with a flap step, `reset`, the same again: `Truth`, `actuators` and `drive` bit equal.
- [ ] **Step 2:** run them. Expected: FAIL.
- [ ] **Step 3:** implement. Run the new tests and `tests/vessels/test_poc_plant.py tests/plant ros/tests/test_vessel_loop_gate.py`. Expected: PASS.
- [ ] **Step 4:** commit.

### Task 5: the topic `/fcs/plant/drive`

**Files:**
- Create: `ros/src/hs_interfaces/msg/DriveState.msg`
- Modify: `ros/src/hs_interfaces/CMakeLists.txt`, `ros/src/hs_plant/hs_plant/convert.py`, `ros/src/hs_plant/hs_plant/plant_node.py`, `ros/README.md`
- Test: `ros/tests/test_messages.py`, `ros/tests/test_convert.py`, `ros/tests/test_plant_node.py`

**Interfaces:**
- Consumes: `StepRecord.drive`, `Run.drive`, `Plant.close`.
- Produces: `DriveState` with `builtin_interfaces/Time stamp`, `uint32 epoch`, `string[] names`, `float64[] values` (SI units: Pa, m3/s, m3, m, W, N m); `drive_state_msg(record) -> DriveState`.

- [ ] **Step 1: the failing tests:** the fields of the message; `drive_state_msg` keeps order and bits; the node with no drive has no publisher on `/fcs/plant/drive`; the node with the test drive publishes one message for each step, with the `epoch` and `stamp` of its `PlantTruth`; `destroy_node` closes the drive; after a drive fault `/diagnostics` is at ERROR and names the drive.
- [ ] **Step 2:** `pixi run -e ros build-ros`, run them. Expected: FAIL.
- [ ] **Step 3:** implement (publication with `RELIABLE_QOS`, in `_publish` beside the actuator state). Run the three files. Expected: PASS. Commit.

### Task 6: the flights and the record

**Files:**
- Create: `scripts/poc_hydraulics_record.py`, `docs/validation/poc_hydraulics.md`
- Test: `tests/plant/test_poc_hydraulics_record.py`

**Interfaces:**
- Consumes: the JSON of the gate `first-loop` (its key `series` has each command and true state of epoch 1).
- Produces: `python scripts/poc_hydraulics_record.py <gate.json> --run vessels/poc/plant_hydraulic.py --out <folder>`: it flies the commands of the JSON again through `Plant` in lockstep, with no ROS. It stops with exit 1 when a true state is not bit equal to that of the JSON. It writes `table.json`: for each driven thing the largest rate in each direction, the load at that time, the load range, the largest difference to its reference; for the supply the lowest pressure and the largest flow. With `--load-hold` it also runs `FmuDrive` on the loads of the flight at 1 ms, linear between two steps, and gives the largest angle difference to the 10 ms hold.

- [ ] **Step 1:** the failing test: on a made series of 20 commands from a `Plant` with the test drive of Task 2, the table has the largest rate that the test computes from `record.actuators`; a changed bit of one true state gives exit 1. Then implement. Expected: PASS. Commit.
- [ ] **Step 2:** lockstep, two times: `vessel_loop_gate.py first-loop --vessel poc_hydraulic --strategy lqi --settle 5 --seconds 60` with the labels `a` and `b`, then `compare`. Pass: `holds True` (band 0.05 m, pitch 1 deg), bit equal. If `holds` is False: write the height, pitch and angle series to `$W/STOP.md`, stop, report.
- [ ] **Step 3:** height step `--set height=2.92875@20` and speed step `--set speed=13.889988@20` in lockstep, for `poc_hydraulic` and for `poc`. Reported beside each other, no pass rule.
- [ ] **Step 4:** real time, 60 s, with no other program on the GPU (read `nvidia-smi` before and after, and write its list to the record): `vessel_loop_gate.py realtime --vessel poc_hydraulic ...`. Pass: 0 late steps. If another program uses the GPU, wait; do not stop it.
- [ ] **Step 5:** the script of this task on the flights of steps 2 and 3, with `--load-hold` on one.
- [ ] **Step 6:** fly the three flights of Task 0 again. Pass: bit equal to `$W/before`.
- [ ] **Step 7:** write `docs/validation/poc_hydraulics.md`: commits, commands, FMU digest, `validate_fmu.py` output, the flights, the table of the rates and loads, the load hold, the rake ripple, the step times, the limits of spec section 7 beside the results, and one paragraph "What a controller limit can use" with numbers only from the table. Commit.

### Task 7: the final review and the whole tiers

- [ ] The final whole-branch review with the Review Focus above. One fix pass.
- [ ] On the final tree, one time each: `pixi run test-all`, `pixi run -e ros test-ros`, `pixi run lint`, `pixi run typecheck`, `pixi run -e ros typecheck-ros`. Expected: no failure (the base: `test-all` 4716 passed, 1 skipped, 24 xfailed; `test-ros` 170 passed).
- [ ] Write the counts to the record. Commit. Report the result, the rulings and the open points to Denis. No merge.
