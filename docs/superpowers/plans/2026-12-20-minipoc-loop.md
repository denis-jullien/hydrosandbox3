# MiniPOC in the direct loop Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The FS2 controller node flies the HS MiniPOC plant with `lqi`, then `tracking`, in lockstep and in real time, in calm water. It uses an FS2 model of the HS craft, fitted to an HS record. The plant link has no SiFly shape and no branch for a vessel.

**Architecture:** In FS2, `PlantLink` finds its states through the model (`model.index`, `model.settles`). It moves the truth to the model origin (`HsPlant.origin_m`) and signs each control (`HsPlant.scale`). The MiniPOC gets a second build of `rom.craft` on the HS values (`fcs_vessels.minipoc.hs`). Its HS strategies are separate plans (`Plan.hs`), so the in-process fcs-sim flights keep their model. In HS, `Run.controller_point_m` holds the point of the controller one time. A record script writes the trims and the linearization at that point. FS2 compares its model with this record, then fits to it. The SiFly gate becomes a gate for a named vessel.

**Tech Stack:** Python 3.14, numpy, casadi and pycontrol (FS2 controller side), scipy `least_squares` (FS2 fit), hydrosandbox (Warp/GPU), ROS 2 lyrical with rmw_zenoh, colcon, pixi, pytest.

**Spec:** docs/superpowers/specs/2026-12-20-minipoc-poc-loop-design.md

## Global Constraints

- **HS:** worktree `~/claude-scratch/2026-12-20/minipoc-loop/worktree`, branch `minipoc-loop`, from `main` at 9fd4399c. **FS2:** `~/claude-scratch/2026-12-17/controller/fcs-sandbox2`, branch `hs3-contract` (head a075c099). Commits go directly on that branch, locally. Each task names its repository.
- No push and no merge. Do not touch `~/chGit/fcs-sandbox2` (read only), pycontrol (a read-only path dependency), fcs-webgui, `fcs_interfaces`, the uncommitted `CLAUDE.md` and `.gitignore` of the HS main checkout, or `.trail/learnings/`.
- Commit messages: ONE line with facts and numbers. No body, no co-author line.
- A refactor deletes the old surface and moves its callers in the same commit. No back-compat shims, no aliases.
- Comments, docstrings and documents are in ASD-STE100 Simplified Technical English.
- No invented physics or numbers. A value with no origin has the words "no source". Do not use a value of the fcs-sandbox2 validation as a reference.
- The HS core uses body FSD axes (forward, starboard, down) and NED. ROS axes are used at the edge only.
- `/tmp` is RAM. Put large files (records, run folders, logs) under `~/claude-scratch/2026-12-20/minipoc-loop/`. Run one heavy job at a time (a flight, a table build, a record run, a fit) under `systemd-run --user --scope -q -p MemoryMax=16G -p MemorySwapMax=0`. Keep 1 GB of GPU memory free.
- Environment: `FCS_SANDBOX2=~/claude-scratch/2026-12-17/controller/fcs-sandbox2`, `HS_STORE=~/claude-scratch/2026-12-15/ros-node/store` (MiniPOC tables), `HS_STORE_SIFLY=~/claude-scratch/2026-12-16/sifly/store`. FS2 focused tests: `pixi run -e ros test <apps|vessels|sim> <pytest args>`, run from the FS2 root. HS focused tests: `pixi run pytest <paths>`. HS ROS tests: `pixi run -e ros pytest ros/tests/<file>`.
- In each task, run focused tests only. The whole tiers (HS `test-all` and `test-ros`; FS2 `apps`, `vessels` and `sim`) run ONE time, in Task 10.
- Stop-and-report conditions (spec 5.3, 5.5). The builder stops, writes what it found to `~/claude-scratch/2026-12-20/minipoc-loop/STOP.md` and reports to Denis with no ruling in these cases:
  - an HS trim at 4.5, 6 or 8 m/s with the identification pins does not solve, or it shows a health line;
  - the run-file trim does not solve, or it shows a health line;
  - the terms of HS and of the model cannot be put in the same form.
- Each ruling that this plan or the builder makes goes to the ledger `~/claude-scratch/2026-12-20/minipoc-loop/ledger.md`, one line for each ruling.
- Each process that a task starts (router, plant, node) ends before the task ends.

**Changes to the expected order, and why:**
- The HS run file (expected 8) is now Task 5, before the record (Task 6). The record script reads the reference point (`Run.controller_point_m`) and the identification pins (`run.trim.case`) from the run file, and its stamp names the digest of the run file. If the run file changes after the record, the stamp names an old file.
- The node rule `plan.applied or plan.build` (Task 3) also takes `plan.hs or plan`. The reason: a second model (spec 5.2) cannot share one `Plan.subject` with the fcs-sim model (see "Points I could not settle", 1).

## Review Focus

1. **The SiFly bits through the link refactor.** With `origin_m` (0, 0, 0) and every scale 1, the link must copy the values with no arithmetic. If it adds `+0.0`, a `-0.0` becomes `+0.0`. Tests: `test_the_sifly_tick_keeps_its_bits` (Task 1, written before the refactor), and the before and after `compare` flights (Task 10).
2. **A sign or lever-arm error at the reference point**: the height and velocity of the FS2 origin under pitch and rates, the moment rows, the pitch-height coupling, and the congruence of the mass matrices. Tests: `test_the_model_origin_moves_with_pitch_and_rate` (Task 2), and `test_a_damper_at_a_point_moves_exactly`, `test_the_pitch_column_holds_the_point_height` and `test_the_mass_matrix_moves_by_congruence` (Task 6).
3. **The yaw sign in one place.** Each command that goes out is multiplied by the scale. The applied command and the actuator state that come in are divided by it. This includes the trim fallback and the record's yaw columns. Tests: `test_the_scale_signs_yaw_both_ways`, `test_the_trim_fallback_goes_out_scaled` (Task 2), `test_the_record_columns_map_through_the_names_and_the_scale` (Task 7).
4. **An fcs-sim value in the HS build**: ±30° yaw, 120 rev/s, the shaft ramp, the LQI grid trims of the default craft, and the committed buoyancy through `identify._buoyancy`. Tests: `test_the_hs_build_has_the_hs_bounds`, `test_the_lqi_grid_trims_the_hs_craft` (Task 4), `test_the_hs_fit_uses_the_record_buoyancy` (Task 7).
5. **The fcs-sim MiniPOC changed by mistake**: the default `rom.craft()`, the result stamps and the in-process strategies. Tests: `test_results_are_fresh[minipoc]` (Task 4, unchanged), `test_the_in_process_plans_keep_the_fcs_sim_model` (Task 8).

---

### Task 0 (HS): the "before" set of the SiFly direct-loop gates

**Files:**
- Create: `docs/validation/minipoc_loop.md` (section 1 "The before set")
- Results outside the repository: `~/claude-scratch/2026-12-20/minipoc-loop/before/`

**Interfaces:**
- Consumes: `ros/scripts/sifly_loop_gate.py first-loop --loop direct` (main 9fd4399c), FS2 at a075c099.
- Produces: `before/lock_tracking/first_loop_lock_tracking.json`, `before/lock_lqi/first_loop_lock_lqi.json` (the true states and the commands of epoch 1, with digests), and the numbers in the doc.

- [ ] Make the worktree: `git -C ~/myGit/hydrosandbox3 worktree add ~/claude-scratch/2026-12-20/minipoc-loop/worktree -b minipoc-loop 9fd4399c`. Create `ledger.md` beside it.
- [ ] In the worktree: `pixi run -e ros build-ros`. In FS2: `pixi run -e ros build-ros`. Both must exit 0.
- [ ] Fly one time each, with the commands of `docs/validation/live_desk.md` 7, `HS_STORE=$HS_STORE_SIFLY`, under the memory scope: `first-loop --loop direct --strategy tracking --settle 5 --seconds 60 --folder .../before/lock_tracking --label lock_tracking`, then the same with `--strategy lqi`, label `lock_lqi`.
- [ ] Check each run: `holds` is true, 1301 ticks and 1301 commands, and the heights and pitches match the numbers of `live_desk.md` 7.1. If one does not match, stop and report, because the base has moved.
- [ ] In `minipoc_loop.md` 1, write: the commits (HS 9fd4399c, FS2 a075c099), the commands, the table of `live_desk.md` 7.1 for the two runs, the paths of the JSON files, and the FS2 tier record that is on file (a075c099: "test apps 440 passed 11 skipped").
- [ ] Commit (HS): `validation minipoc_loop.md: before set, SiFly direct lockstep tracking and lqi on 9fd4399c/a075c099, <n> ticks each, height <min>-<max> m`

### Task 1 (FS2): the link finds the states through the model

**Files:**
- Modify: `packages/fcs-apps/src/fcs_apps/compositions/plant_link.py`
- Test: `packages/fcs-apps/tests/test_plant_link.py`

**Interfaces:**
- Consumes:
  - `model.index(handle) -> slice` (`UnknownKeys` if the handle is missing);
  - `model.settles: Mapping[Signal, Control]` (pycontrol `core/composer.py:176`: each servo angle and shaft speed to its command);
  - `strategies.rom_to_plant(model) -> dict[Control, str]`.
- Produces: the same `PlantLink(plant, facts, period_s)`, with no import of `contract.LAYOUT` or `STATES`.
  - `Tick.x` has `model.x.numel()` values, in the order of the model.
  - The link holds `self._position`, `self._q`, `self._nu` (slices from `model.index(flight.position | flight.q | flight.nu)`).
  - The link holds `self._x_names: list[tuple[slice, str, str]]` (the slice of the state, the HS actuator state name, the FS2 control name). For each model control `c`, the actuator state is the one key `s` of `model.settles` with `settles[s] == c`. A control with no settling state has no feedback. A control with two or more settling states is refused.
- Refusals keep their words: "the plant expects a controller period of ...", "is not a whole count of the plant step", "the control {name!r} of the plant has no entry in the controls of the plant link", "the model control {name!r} has no entry in the controls of the plant link", "the state {handle} has no entry in the feedback of the plant link".
- New refusal: `ValueError("the model has no {handle} states: the plant link needs the position, the quaternion and the velocity of the model")`.
- Deleted: the refusal "the model does not have the layout of the contract state" and the check of the state count.

- [ ] Write the pin first, on the code of a075c099. Run `feed(link, 0)` one time and get `tick.x.tobytes().hex()` and `tick.u.tobytes().hex()`. Then write:
```python
GOLDEN_X = "<hex of a075c099>"   # tick.x of feed(link, 0), written before the refactor
GOLDEN_U = "<hex of a075c099>"
def test_the_sifly_tick_keeps_its_bits(link):
    tick = feed(link, 0)
    assert tick.x.tobytes().hex() == GOLDEN_X and tick.u.tobytes().hex() == GOLDEN_U
```
  Run it. It must pass on the old code.
- [ ] Write the failing tests. Use the fixture `minipoc_model` (`fcs_vessels.minipoc.rom.trim().craft.model`) and the 8 names of spec 5.4 (`flap_P`→`flap_port_cmd` … `shaft_S`→`prop_stbd_cmd`; feedback `.angle`, and `.speed` for the propellers):
```python
def test_the_link_takes_a_model_of_21_states(minipoc_model):
    tick = ...  # feed of a truth and actuators {flap_port.angle: 0.01, prop_stbd.speed: 55.0, ...}
    assert tick.x.shape == (21,) and tick.u.shape == (8,)
    assert tick.x[minipoc_model.index(Signal("flap_P", "angle"))][0] == 0.01
    assert tick.x[minipoc_model.index(Signal("shaft_S", "speed"))][0] == 55.0
def test_a_model_with_no_quaternion_refuses_the_start():   # a stub model: index raises for flight.q
    with pytest.raises(ValueError, match="the model has no .* states"): PlantLink(...)
def test_a_settled_state_with_no_feedback_entry_refuses_the_start(minipoc_model):
    with pytest.raises(ValueError, match="flap_P.angle has no entry in the feedback"): ...
```
- [ ] Run `pixi run -e ros test apps tests/test_plant_link.py`. Expected: the 3 new tests fail (21 states: "the model does not have the layout of the contract state"). The pin passes.
- [ ] Implement in `PlantLink.__init__` and `_build`. In `_build`, `x = np.zeros(self._n_x)`. The SiFly order of the writes stays.
- [ ] Run `test_plant_link.py`, `tests/compositions/test_sifly_hs.py` and `tests/ros/test_controller_plant.py`. All pass, and the pin is unchanged.
- [ ] Commit (FS2): `PlantLink finds position, q, nu by model.index and each actuator state by model.settles: no contract.LAYOUT import, the MiniPOC model of 21 states gives ticks, new refusal for a model with no flight states; SiFly tick bytes pinned; <n> passed`

### Task 2 (FS2): the reference point and the scale of the link

**Files:**
- Modify: `packages/fcs-apps/src/fcs_apps/compositions/plant_link.py`
- Test: `packages/fcs-apps/tests/test_plant_link.py`

**Interfaces:**
- Produces:
```python
@dataclass(frozen=True)
class HsPlant:
    model: Any; controls: Mapping[str, str]; feedback: Mapping[str, str]
    strategies: tuple[str, ...]; trim: Mapping[str, float]
    origin_m: tuple[float, float, float] = (0.0, 0.0, 0.0)  # the FS2 model origin, HS body axes (fwd, stbd, down), m
    scale: Mapping[str, float] = field(default_factory=dict) # FS2 plant control name -> factor; a missing name: 1
```
- The kinematics (spec 5.1). `r = origin_m`. `R` is the rotation body to NED of the unit quaternion of the truth (Fossen 2011 Eq. 2.58).
  - down of the model = down of the truth + `(R r)[2]`;
  - `nu[0:3]` = v + w × r;
  - the rates and the quaternion do not change;
  - north and east stay 0.
  - With r == (0, 0, 0), `_build` writes the truth values with no arithmetic (Review Focus 1).
- The scale:
  - `PlantLink.command` sends `value * scale[name]`;
  - `u[slot] = truth.command[hs] / scale[name]`;
  - `x[state] = actuators.values[hs] / scale[name]`;
  - with every scale 1, no multiplication or division is done.
- New refusals (`ValueError`, at start):
  - `origin_m` is not 3 finite values;
  - a scale is 0 or is not finite;
  - "the scale of {name!r} names no control of the plant link".

- [ ] Write the failing tests. Use `ORIGIN = (0.85, 0.0, -0.135)` and `scale={"yaw_P": -1.0, "yaw_S": -1.0}`:
```python
def test_the_level_trim_puts_the_model_origin_at_0_20(minipoc_link):   # truth down -0.065, q (1,0,0,0)
    assert tick.x[pos][2] == pytest.approx(-0.20, abs=1e-15)
def test_the_model_origin_moves_with_pitch_and_rate(minipoc_link):
    th = 0.05   # q = (cos th/2, 0, sin th/2, 0), v (6, 0, 0), w (0, 0.1, 0), down -0.065
    assert tick.x[pos][2] == pytest.approx(-0.065 - math.sin(th) * 0.85 + math.cos(th) * -0.135, abs=1e-15)
    assert tick.x[nu][0:3] == pytest.approx((6.0 - 0.0135, 0.0, -0.085), abs=1e-15)
    assert np.array_equal(tick.x[nu][3:6], (0.0, 0.1, 0.0)) and np.allclose(tick.x[q], q_given)
def test_the_scale_signs_yaw_both_ways(minipoc_link):  # truth yaw_port_cmd 0.1, actuator yaw_port.angle 0.1
    assert tick.u[slot("yaw_P_cmd")] == -0.1 and tick.x[index(Signal("yaw_P", "angle"))][0] == -0.1
    assert link.command(tick, {**zeros, "yaw_P": 0.2}).values[names.index("yaw_port_cmd")] == -0.2
def test_the_trim_fallback_goes_out_scaled(minipoc_link): ...   # link.command(tick, plant.trim)
@pytest.mark.parametrize("scale", [{"yaw_P": 0.0}, {"yaw_P": math.nan}, {"rudder": -1.0}])
def test_a_wrong_scale_refuses_the_start(...)
def test_an_origin_of_2_values_refuses_the_start(...)
```
- [ ] Run them. Expected: fail (`HsPlant` has no `origin_m`).
- [ ] Implement in `HsPlant`, `PlantLink.__init__`, `_build` and `command`.
- [ ] Run `test_plant_link.py` and `test_sifly_hs.py`. All pass, and `test_the_sifly_tick_keeps_its_bits` is unchanged.
- [ ] Commit (FS2): `HsPlant.origin_m and scale: model down = truth down + (R r)_z, velocity v + w x r, command x scale, applied and actuator / scale; no arithmetic at origin 0 and scale 1 (SiFly bytes unchanged); <n> passed`

### Task 3 (FS2): the node takes `plan.hs or plan`, then `plan.applied or plan.build`

**Files:**
- Modify: `packages/fcs-apps/src/fcs_apps/compositions/base.py` (`Plan`), `packages/fcs-apps/src/fcs_apps/ros/controller.py:105-139`
- Test: `packages/fcs-apps/tests/ros/test_controller_plant.py`, `packages/fcs-apps/tests/compositions/test_base.py`

**Interfaces:**
- Produces: `Plan.hs: "Plan | None" = None`. This is the same strategy on `HsPlant.model` when the model of the composition is not that model. None means that this plan serves the HS plant.
- Node:
  - `name not in hs.strategies` → `StartRefused(f"the strategy {name!r} of {vessel} is not flown on the HS plant; the HS plant flies: {', '.join(hs.strategies)}")`;
  - `plan = plan.hs or plan`;
  - `subject = plan.subject(...)`;
  - `self.strategy = (plan.applied or plan.build)(subject, Path(cache_dir))`;
  - the document is made from that subject.
- The SiFly plans are unchanged (two `applied`, no `hs`).

- [ ] Write the failing tests.
  - Replace `test_a_strategy_that_hs_names_with_no_applied_form_refuses_the_start` with `test_a_strategy_that_hs_names_with_no_applied_form_flies_its_build`: `takeoff` with `applied=None`, `build` gives a `FakeStrategy`; assert that the node starts and `built == ["subject", "build"]`.
  - Add `test_the_node_takes_the_hs_plan_of_a_strategy`: `plan.hs = Plan(subject_hs, build_hs)`; assert that only `subject_hs` and `build_hs` are called.
  - Update `composition_with`: give its `SimpleNamespace` plan `hs=None` and `build`.
  - Update the parametrized case `("sifly", "takeoff", ...)` and `test_a_strategy_with_no_applied_form_refuses_the_start` to the new words "is not flown on the HS plant".
- [ ] Run `pixi run -e ros test apps tests/ros/test_controller_plant.py tests/ros/test_controller_parameters.py tests/compositions/test_base.py`. Expected: the new tests fail.
- [ ] Implement.
- [ ] Run them again. All pass.
- [ ] Commit (FS2): `Controller node: plan.hs or plan, then plan.applied or plan.build (a strategy of hs.strategies with no applied form flies its build); Plan.hs; refusal text for a strategy not flown on HS; <n> passed`

### Task 4 (FS2): the HS values of the MiniPOC and the second build of the model

**Files:**
- Modify: `packages/fcs-vessels/src/fcs_vessels/minipoc/physical.py`, `rom.py`, `control.py`, `tracking.py`
- Create: `packages/fcs-vessels/src/fcs_vessels/minipoc/hs.py`
- Test: create `packages/fcs-vessels/tests/test_minipoc_hs.py`; unchanged pins `packages/fcs-vessels/tests/test_refresh.py::test_results_are_fresh[minipoc]` and `test_minipoc_physical*.py`

**Interfaces:**
- `physical.py` produces:
```python
@dataclass(frozen=True)
class Values:          # what differs between the fcs-sim plant and the HS craft, FS2 body axes about the FS2 origin
    mass: float; cg: tuple[float, float, float]; inertia_diagonal: tuple[float, float, float]
    travel: Mapping[str, tuple[float, float]]   # "flap", "rake", "yaw", rad
    shaft_limits: tuple[float, float]; shaft_ramp: float | None; prop_wake_fraction: float
    leg_pivot: tuple[float, float, float]
FCS_SIM = Values(MASS, CG, INERTIA_DIAGONAL, TRAVEL, SHAFT_LIMITS, SHAFT_RAMP, PROP_WAKE_FRACTION, LEG_PIVOT)
```
  The module constants stay. They are the values of the fcs-sim plant, which reads them.
- `hs.py` (no fcs_sim, no jax) produces:
  - `HS_VALUES` (each value with its HS and Gomboc source):
    - mass 55.54 (HS `minipoc.py:105`, Parameters.bic:17);
    - cg `(0.794 - GOMBOC_ORIGIN[0], 0.0, GOMBOC_ORIGIN[1] - 0.185)` = (-0.056, 0, -0.050) (HS `minipoc.py:122`);
    - inertia `55.54 * r**2` with the gyradius factors of `physical.py`;
    - travel flap (-7°, 15°), rake (-4°, 10°), yaw (-15°, 15°) (HS `minipoc.py:31,55,59`);
    - shaft limits (0, 116.7) (Propeller01.bic:15);
    - shaft ramp None (pycontrol `shaft.py:38`);
    - wake fraction 0.09 (Propeller01.bic:84);
    - leg pivot from the HS point (0.084641, 0.381541, 0.066301) by the rule of `physical.py:22` = (-0.765359, 0.381541, 0.068699).
  - `HS_ORIGIN_M = (GOMBOC_ORIGIN[0], 0.0, -GOMBOC_ORIGIN[1])`.
  - `HS_CONTROLS`, `HS_FEEDBACK` (spec 5.4), and `HS_SCALE = {"yaw_P": -1.0, "yaw_S": -1.0}` (yaw axis up in HS `minipoc.py:50-53`, down in FS2).
  - `def craft() -> Craft[MiniPoc]`, `def trims() -> rom.Trims`.
  - Until Task 7, `craft()` uses the committed coefficients of 2026-11-22 and `hydrostatics=None` (the module docstring says so).
- `rom.py`:
  - `servos(values: Values = FCS_SIM)`;
  - `shafts(values: Values = FCS_SIM)`;
  - `leg_hinges(servos, values: Values = FCS_SIM)`;
  - `craft(values: Values = FCS_SIM, *, surface_polars=None, k_flap=K_FLAP, k_flap2=K_FLAP2, cm_flap=CM_FLAP, lateral=LATERAL, hydrostatics=HYDROSTATICS)`. The CG, the inertia, the ramp, the limits, the wake fraction and the pivot come from `values`;
  - `class Trims: def __init__(self, built: Craft[MiniPoc] | None = None)`.
- `control.py`:
  - `mpc_bounds(craft)` reads `servo.angle_limits` and `shaft.limits` of `craft.parts`, not the module `TRAVEL` or `SHAFT_LIMITS`;
  - `lqi_spec(craft)` uses `Trims(craft)`.
- `tracking.py`: `def vessel(craft) -> Vessel` (the `VESSEL` fields, with `travel` and `shaft_limits` read from the parts). `level`, `form` and `spec` use `vessel(craft)`. The module `VESSEL` is deleted, and its callers are moved.
- The default `craft()` stays bit-identical (the `behaviour._rom` fingerprint).

- [ ] Write the failing tests in `test_minipoc_hs.py`:
```python
def test_the_hs_values_are_those_of_the_hs_craft():
    assert HS_VALUES.mass == 55.54 and HS_VALUES.cg == pytest.approx((-0.056, 0.0, -0.050), abs=1e-12)
    assert HS_VALUES.travel["yaw"] == pytest.approx((-15 * DEG, 15 * DEG)) and HS_VALUES.shaft_ramp is None
    assert HS_VALUES.shaft_limits == (0.0, 116.7) and HS_VALUES.prop_wake_fraction == 0.09
    assert HS_ORIGIN_M == (0.85, 0.0, -0.135)
def test_the_hs_build_has_the_hs_bounds():
    b = mpc_bounds(hs.craft()); p = hs.craft().parts
    assert b[p.yaw_p.command] == pytest.approx((-15 * DEG, 15 * DEG)) and b[p.shaft_s.command] == (0.0, 116.7)
    assert p.shaft_p.ramp is None and p.prop_p.wake_fraction == 0.09 and p.body.mass == 55.54
def test_the_hs_craft_trims_level_at_6_ms():
    t = hs.trims().at(6.0); assert np.max(np.abs(t.residual)) < 1e-9   # each command inside HS travel
def test_the_lqi_grid_trims_the_hs_craft():   # lqi_spec(hs.craft()).grid trims are of the HS craft (mass 55.54)
def test_the_tracking_vessel_of_the_hs_craft_has_its_travel():
    assert tracking.vessel(hs.craft()).travel["yaw"] == pytest.approx((-15 * DEG, 15 * DEG))
```
- [ ] Run `pixi run -e ros test vessels tests/test_minipoc_hs.py`. Expected: fail (no `hs` module).
- [ ] Implement.
- [ ] Run `tests/test_minipoc_hs.py`, `tests/test_refresh.py -k "fresh and minipoc"`, `tests/test_minipoc_physical.py`, `tests/test_minipoc_physical_consistency.py`, `tests/test_minipoc_tracking.py`, `tests/test_lqi.py`, `tests/test_package_boundaries.py`, and in apps `tests/compositions/test_minipoc_controller.py`. All pass. The freshness pin of minipoc stays green with no regeneration.
- [ ] If `hs.trims().at(6.0)` does not converge, or a grid trim of the LQI needs a command outside the HS travel: write the speeds, the turn rates and the commands to the ledger. Report it with no change of a weight or a coefficient.
- [ ] Commit (FS2): `MiniPOC HS values (55.54 kg, CG -0.056/0/-0.050, yaw +-15 deg, 116.7 rev/s, no ramp, wake 0.09, pivot x -0.7654) as a second rom.craft build in minipoc/hs.py; bounds, LQI grid and tracking vessel read the craft; default ROM unchanged (minipoc results fresh); <n> passed`

### Task 5 (HS): the controller point of a run, and the MiniPOC run file

**Files:**
- Modify: `src/hydrosandbox/plant/run.py` (`Run`), `vessels/minipoc/plant.py`, `ros/scripts/loop_gate.py` (delete `TRIM_DOWN_M`)
- Test: `tests/plant/test_run.py`

**Interfaces:**
- Produces: `Run.controller_point_m: tuple[float, float, float] = (0.0, 0.0, 0.0)`. This is the origin of the controller model in body axes (forward, starboard, down) from the body origin, m. The gates and the identification record read it. The plant does not use it. It is refused (`InvalidDefinition`) if it is not 3 finite values.
- The run file:
  - `CONTROLLER_POINT_M = (0.85, 0.0, -0.135)`: the FS2 model origin, the Gomboc point (0.85, 0, 0.135) (FS2 `physical.py` `GOMBOC_ORIGIN`; spec 3);
  - `CONTROLLER_HEIGHT_M = 0.20` (FS2 `rom_definition.py` `TRIM_HEIGHT`, "chosen 2026-10-18");
  - `HEIGHT_M = CONTROLLER_HEIGHT_M + CONTROLLER_POINT_M[2]` (at pitch 0; 0.065 m);
  - the pins `{speed: 6.0, height: HEIGHT_M, pitch: 0.0, yaw_port_cmd: 0.0}`, with the 4 ties of today;
  - `controller_period_s=0.05` (10 steps of 0.005 s; FS2 `control.py:93` `SAMPLE`);
  - `controller_point_m=CONTROLLER_POINT_M`.
- `loop_gate._realtime_result(..., trim_down_m: float, ...)`: a required keyword. The MiniPOC realtime gate gets it from `_run_facts`.

- [ ] Write the failing tests:
```python
@pytest.mark.parametrize("point", [(0.0, 0.0), (0.0, math.nan, 0.0)])
def test_run_refuses_a_controller_point_that_is_not_3_finite_values(made, point): ...
def test_run_has_the_body_origin_as_controller_point_by_default(made): assert made_run.controller_point_m == (0.0, 0.0, 0.0)
# in test_the_minipoc_run_file_loads_and_its_trim_holds_100_steps (plant_run):
assert run.controller_period_s == 0.05 and run.controller_point_m == (0.85, 0.0, -0.135)
assert run.trim[hs.flight.pitch] == 0.0 and run.trim[hs.flight.height] == pytest.approx(0.065, abs=1e-15)
assert run.trim[flap_stbd.command] == run.trim[flap_port.command] and run.trim.health == ()
assert run.trim[hs.flight.height] - CONTROLLER_POINT_M[2] == pytest.approx(0.20, abs=1e-12)  # at pitch 0
assert expected == pytest.approx(0.2669, abs=1e-4)   # radar: 0.065 + 0.2019 at pitch 0 (was 0.2624)
```
- [ ] Run `pixi run pytest tests/plant/test_run.py`. Then run with `HS_STORE` set: `pixi run pytest -m plant_run tests/plant/test_run.py -k minipoc`. Expected: fail.
- [ ] Implement. Update the docstring of the run file (6 m/s, pitch 0, flaps free and tied, height 0.065 m, 0.05 s), and the docstring of `loop_gate.py`.
- [ ] Run the two commands again under the memory scope. If the trim does not solve, or `trim.health` is not empty: STOP (spec 5.5). If the build refuses the kept tables of `HS_STORE`: make them again with `scripts/make_tables.py` into `~/claude-scratch/2026-12-20/minipoc-loop/store-minipoc` (one heavy job), and write the path to the ledger.
- [ ] Run `pixi run -e ros pytest ros/tests/test_sifly_loop_gate.py`. It passes (`loop_gate` is imported there).
- [ ] Commit (HS): `Run.controller_point_m (default origin); MiniPOC run file: period 0.05 s, trim 6 m/s pitch 0 flaps free and tied yaw 0 at height 0.065 m (FS2 origin 0.20 m), flap <deg>, rake <deg>, prop <rev/s>; loop_gate TRIM_DOWN_M deleted; <n> passed`

### Task 6 (HS): the identification record

**Files:**
- Create: `scripts/identification_record.py`
- Modify: `src/hydrosandbox/sim/linear.py`. Take out `rotating_axes_derivative(mass, nu) -> NDArray (6, 6)` (the loop of `linear_model`, step `D_STEP`); `linear_model` calls it.
- Test: `tests/plant/test_identification_record.py` (it imports the script with `importlib.util`, as `tests/solver/test_make_tables.py` does)

**Interfaces:**
- CLI: `pixi run python scripts/identification_record.py --run vessels/minipoc/plant.py --speeds 4.5 6 8 --out <file.json>`. It needs `HS_STORE`.
  - The reference point is `run.controller_point_m`. There is no option to give it.
  - The pins and the ties are those of `run.trim.case`, with `flight.speed` set to each speed.
  - It refuses a dirty tree in `src/`, `vessels/` or `scripts/`.
- Pure functions (no GPU):
```python
def lever(point_m) -> tuple[NDArray, NDArray]   # H (nu' = H nu) = [[I, -S(r)], [0, I]];  T = H^-T = [[I, 0], [-S(r), I]]
def moved_mass(mass, point_m) -> NDArray        # T M T^T
def moved_jacobian(matrix, columns, d_matrix, point_m, pitch_rad) -> NDArray
#   velocity cols: T (J_nu - D) H^-1;  roll: T (J_roll + J_h cos(p) r_y);
#   pitch: T (J_pitch + J_h (-cos(p) r_x - sin(p) r_z));  height: T J_h;  command cols: T J_cmd
def point_height_m(origin_height_m, roll_rad, pitch_rad, point_m) -> float  # h - (R r)_down
def record(run, speeds) -> dict                 # the file below
```
- The JSON file (schema `"hs-identification-record/1"`). The units are SI (rad, m, m/s, rad/s, N, N m, kg, kg m², rev/s). The axes are body FSD about the point.
```
{"schema", "definition": {key: STE text: variable, sign, point, what is left out},
 "made_by": {"hs_commit", "run_file", "run_file_sha256", "craft_file", "craft_file_sha256", "made"},
 "point_m": [3] (HS body axes from the HS body origin), "environment": {"density_kgm3", "gravity_ms2"},
 "rows": ["X","Y","Z","K","M","N"],
 "columns": ["u","v","w","p","q","r","roll","pitch","height", <each angle command, craft.controls() order>],
 "ties": {stbd: port}, "pins": {"pitch_rad", "yaw_port_cmd", "point_height_m"}, "height_step_m",
 "trims": [{"speed_ms", "nu": [6] at the point, "roll_rad", "pitch_rad", "origin_height_m",
   "point_height_m", "commands": {each HS control: value}, "health": [str] (empty),
   "residual": [6] E at the trim, "jacobian": [6][n], "jacobian_spread": [6][n], "jacobian_health": [str],
   "rigid_mass": [6][6], "added_mass": [6][6], "rotating_axes_derivative": [6][6] (D at the point),
   "buoyancy": {"parts": {part: {"volume_m3": [3], "centroid_m": [3][3]}}, "point_height_offsets_m": [-dh, 0, dh]}}]}
```
- Definitions:
  - E = (M_RB + M_A) ν̇ = τ − C_RB(ν) ν (Fossen 2011 Eq. 3.1 and 3.46; `body.rotating_axes_term`). E has no added-mass Coriolis term, because HS has no such term.
  - M_RB is `body.mass_matrix(craft, trim.angles)`. M_A is `make_state(trim, ()).mass_added.matrix`.
  - A command column is the angle of the thing(s) of that command, settled, with the sign of the HS craft (yaw axis up).
  - The buoyancy is `statics.volumes(craft, mesh, angles, pose)` at the trim pose and at the point height ± `HEIGHT_STEP_M`.
  - The file adds no physics.

- [ ] Probe (not committed; one heavy job). Load the run, solve the 3 trims, and print these items:
  - the columns of `sim.linearize(trim)`; the height column must be there;
  - the rigid mass of `body.mass_matrix`; its `[0,0]` must be 55.54;
  - the wet volume of each loft at the trim pose (which parts cross the calm plane);
  - `trim.health`.
  
  A trim that fails or shows a health line: STOP (spec 5.3). A missing height column, or no mass that can be read: STOP ("not the same form"). Write the findings to the ledger.
- [ ] Write the failing tests (analytic, no GPU, `r = (0.85, 0.0, -0.135)`):
```python
def test_a_damper_at_a_point_moves_exactly():   # F = -k (v + w x p) at p; W = (F, p x F)
    assert np.allclose(moved_jacobian(J_origin, COLS, D, r, 0.0)[:, :6], J_at_point_by_hand, atol=1e-12)
def test_the_pitch_column_holds_the_point_height():  # F_z = -k depth(p), depth from h and pitch
    assert np.allclose(moved[:, pitch], analytic_d_dpitch_at_fixed_point_height, atol=1e-12)
def test_the_mass_matrix_moves_by_congruence():   # mass_matrix_of(I_cg, [PointLoad(m, c)])
    assert np.allclose(moved_mass(M_origin, r), mass_matrix_of(I_cg, [PointLoad("b", m, c - r)]), atol=1e-12)
def test_the_point_height_at_level_trim(): assert point_height_m(0.065, 0.0, 0.0, r) == pytest.approx(0.20, abs=1e-15)
def test_linear_model_bits_unchanged_by_the_extracted_d(): ...  # an existing linear test, unchanged
```
- [ ] Run `pixi run pytest tests/plant/test_identification_record.py tests/sim/test_linear*.py`. Expected: the new tests fail.
- [ ] Implement. Write the definition block in the file, in STE.
- [ ] Run the tests. All pass.
- [ ] Commit (HS): `scripts/identification_record.py: trims of the run-file case at given speeds, Jacobian less C_RB(nu)nu, M_RB, M_A and loft volumes moved to Run.controller_point_m, definition block; linear.rotating_axes_derivative taken out; <n> passed`
- [ ] Run the script (one heavy job): `--speeds 4.5 6 8 --out ~/claude-scratch/2026-12-20/minipoc-loop/record/minipoc_hs_record.json`. Write to the ledger: the HS commit, the time, the trims (flap, rake, prop), and the count of `jacobian_health` lines. A trim with a health line: STOP.

### Task 7 (FS2): the identification from the HS record

**Files:**
- Create:
  - `packages/fcs-vessels/src/fcs_vessels/minipoc/identify_hs.py`;
  - `packages/fcs-vessels/src/fcs_vessels/assets/minipoc/hs_identification_record.json` (the file of Task 6, as it is);
  - results `minipoc/results/hs_comparison.json`, `hs_coefficients.json`, `hs_lateral.json`, `hs_hydrostatics.json`, `hs_identify_record.json`.
- Modify:
  - `minipoc/identify.py`: `rom`, `rom_function`, `model`, `identify`, `stand_in_trims`, `stand_in` and `check_stand_in` take `values: Values = FCS_SIM`; `identify` also takes `hydrostatics`;
  - `minipoc/results_registry.py`: register the 5 HS results with `depends=()`;
  - `minipoc/hs.py`: `craft()` reads the HS results, `HS_KNOWN_GAPS`.
- Test: create `packages/fcs-vessels/tests/test_minipoc_identify_hs.py`

**Interfaces:**
- `python -m fcs_vessels.minipoc.identify_hs [--record PATH] [--out DIR]`
- Functions:
  - `def samples_of(record: dict) -> tuple[Samples, list[Trim]]`
  - `def comparison(samples, trims, coefficients, hydrostatics) -> dict`
  - `def run(record_path, out) -> identify.Run`
  - `def compute(name: str)`
- `samples_of`:
  - `labels=LABELS`;
  - `points[i] = identify.point(trim_i)` (trim order 4.5, 6, 8; `inertia = diag(mass[0])`);
  - `jacobian[i]` (6, 14): the record columns, mapped through `hs.HS_CONTROLS` and `HS_SCALE`. The mixes:
    - `flap = s_P J_flap_port + s_S J_flap_stbd`, `flap_d = s_P J_port - s_S J_stbd`;
    - rake the same way;
    - `yaw = s_P J_yaw_port + s_S J_yaw_stbd`;
    - u..r, roll, pitch and height as they are;
  - `mass = rigid_mass + added_mass`;
  - `wrench = residual` (it is not read by `fit`);
  - `held_out` all False;
  - `hydrostatics` = the constants from the buoyancy block:
    - `volume` = Σ volume at offset 0;
    - `centre` = the volume-weighted centroid;
    - `struts`: for each part whose volume changes, `area = (V(-dh) - V(+dh)) / (2 dh)` and the point = the centroid of the slice `(V c)(-dh) - (V c)(+dh)` over `V(-dh) - V(+dh)`, on the calm plane, `depth` 0;
    - a record with no part that crosses gives `struts=()`;
  - `fingerprint = None`;
  - `Trim(speed, flap_port/s, rake_port/s, prop_port/s)`.
- Refusals (`ValueError`, with the reason). The ones marked "stop" are "not the same form": STOP.
  - a schema that is not `"hs-identification-record/1"`;
  - `point_m != hs.HS_ORIGIN_M`;
  - `density_kgm3 != rom.ENVIRONMENT.rho`;
  - `pitch_rad != 0` or `|point_height_m - TRIM_HEIGHT| > 1e-9`;
  - a pair of tied commands that is not equal;
  - a trim with health lines;
  - a missing column (stop);
  - `rigid_mass` that is not the mass matrix of `RigidBody` of `HS_VALUES` within rtol 1e-9 (stop).
- The gravity of the record (9.80665) against `rom.ENVIRONMENT.g` (9.81) is written in the comparison as a stated difference (Points 2).
- The comparison:
  - the model of `hs.HS_VALUES`, the coefficients of 2026-11-22 and the record buoyancy;
  - for each trim, the normalised miss (`fit.normalised_miss`, `WEIGHTS`) of each (row, label) entry, the balance rows, the worst entries, and the sign of each control column in Z and M on both sides;
  - the stated differences: the joint order, the pods' added-mass Coriolis (pycontrol `slender_body.py:167`; HS has none), the gravity, and the terms the fit does not touch.
- The fit: `identify(samples, trims, start=Coefficients.committed(), values=HS_VALUES, hydrostatics=<record constants>)`. It uses `TARGETS`, `WEIGHTS`, `SCALE` and `BOUNDS` with no change. `check_stand_in(values=HS_VALUES)` comes first.
- The results are written with `Provenance(keys={"hs_record_sha256", "hs_commit", "hs_craft_file", "hs_run_file"}, command, generated, device)`. A result is never unstamped, because `refresh._status` calls an unstamped result stale.
- `HS_KNOWN_GAPS`: each entry beyond 1 tolerance after the fit, with the words "cause not measured", unless the comparison shows the cause.

- [ ] Write the failing tests:
```python
def test_a_stand_in_record_gives_the_rom_samples():   # a record made from hs.craft() itself (inverse mixes)
    s, _ = samples_of(stand_in_record()); assert np.allclose(s.jacobian, rom_jacobians, atol=1e-9)
def test_the_record_columns_map_through_the_names_and_the_scale():
    assert s.jacobian[0][:, COLUMN["yaw"]] == pytest.approx(-(J["yaw_port_cmd"] + J["yaw_stbd_cmd"]))
def test_the_hs_fit_uses_the_record_buoyancy(monkeypatch):   # identify._buoyancy is never called
def test_the_fit_recovers_the_stand_in(): ...   # start 1.05 x, STAND_IN_RTOL
@pytest.mark.parametrize("change, said", [(point, "point"), (rho, "density"), (untied, "tied"),
                                          (health, "health"), (mass, "rigid mass")])
def test_a_wrong_record_is_refused(change, said)
def test_the_hs_results_name_the_kept_record():
    assert results.provenance("minipoc", "hs_coefficients").keys["hs_record_sha256"] == sha256(asset)
```
- [ ] Run `pixi run -e ros test vessels tests/test_minipoc_identify_hs.py`. Expected: fail.
- [ ] Implement `identify_hs.py` and the `values` parameter of `identify.py`. Run the focused tests, plus `tests/test_minipoc_identify.py` and `tests/test_identify_record.py`. The default path of `identify` is unchanged.
- [ ] Copy the record of Task 6 to the asset. Run the identification one time (a heavy job, `JAX_PLATFORMS=cpu`). If `samples_of` stops ("not the same form"): STOP.
- [ ] Switch `hs.craft()` to `hs_coefficients`, `hs_lateral` and `hs_hydrostatics`. Write `HS_KNOWN_GAPS`.
- [ ] Run `tests/test_minipoc_identify_hs.py`, `tests/test_minipoc_hs.py` and `tests/test_refresh.py -k "minipoc"`. All pass.
- [ ] Commit (FS2): `MiniPOC model of the HS craft fitted to the HS record <sha8> (HS <commit8>) at 4.5, 6, 8 m/s: comparison cost <c0> -> fit cost <c1>, status <s>, <k> entries beyond tolerance as HS known gaps; results hs_* stamped by the record; <n> passed`

### Task 8 (FS2): the `hs=` part of the MiniPOC and the console script `minipoc`

**Files:**
- Modify:
  - `packages/fcs-apps/src/fcs_apps/compositions/minipoc.py`;
  - `packages/fcs-apps/ros/src/fcs_controller_node/setup.py:12-13`;
  - `packages/fcs-apps/ros/src/fcs_controller_node/fcs_controller_node/node.py`;
  - `packages/fcs-apps/ros/README.md`.
- Test:
  - create `packages/fcs-apps/tests/compositions/test_minipoc_hs.py`;
  - modify `packages/fcs-apps/tests/ros/test_controller_plant.py:477-509`: the vessel with no HS plant becomes `poc`.

**Interfaces:**
- `hs=HsPlant(...)`:
  - `model=hs.craft().model`;
  - `controls=HS_CONTROLS`, `feedback=HS_FEEDBACK`, `origin_m=HS_ORIGIN_M`, `scale=HS_SCALE`;
  - `strategies=("lqi", "tracking")`;
  - `trim` = the u of `hs.trims().at(DESIGN_VELOCITY)` by FS2 plant control name.
- `strategies["lqi"].hs = Plan(fixed(lambda: Subject(level_hs)), lambda s, d: LqiStrategy(Lqi(built_hs, schedule(lqi_spec(built_hs))), level_hs, rom_to_plant(model_hs), tracked=lqi_tracked, speed_slew=SPEED_SLEW))`.
- `strategies["tracking"].hs = Plan(tracking_hs, tracking_mpc_hs)`. The solver and the terminal set go under `Path(directory) / "tracking_hs"`. A separate folder is needed because acados regenerates the solver `tracking` in its folder (pycontrol `acados_qp.py:25`).
- The HS build is lazy: `controller()` builds the HS craft and its trim at the first use of `hs` (a `functools.cache` function). So an in-process user of the MiniPOC does not pay for it.
- `def minipoc(args=None)` → `main("minipoc", args)`. The console script: `"minipoc = fcs_controller_node.node:minipoc"`.

- [ ] Write the failing tests:
```python
def test_the_minipoc_names_of_the_hs_plant(minipoc):
    assert minipoc.hs.controls["yaw_P"] == "yaw_port_cmd" and minipoc.hs.scale == {"yaw_P": -1.0, "yaw_S": -1.0}
    assert minipoc.hs.origin_m == (0.85, 0.0, -0.135) and minipoc.hs.strategies == ("lqi", "tracking")
    assert minipoc.hs.model.x.numel() == 21
def test_the_in_process_plans_keep_the_fcs_sim_model(minipoc):   # lqi build: mass 71.1; lqi.hs build: 55.54
def test_the_hs_lqi_steps_from_the_hs_trim(minipoc):   # x, u of hs.trims().at(6); finite out, 8 names
def test_the_hs_trim_command_comes_back_as_the_u_of_the_hs_level_trim(minipoc):  # via PlantLink, scale
def test_the_console_script_minipoc_runs_the_full_node(): ...  # node.minipoc is main("minipoc")
```
- [ ] Run `pixi run -e ros test apps tests/compositions/test_minipoc_hs.py tests/ros/test_controller_plant.py`. Expected: fail.
- [ ] Implement. Move the two tests that use `minipoc` as "a vessel with no HS plant" to `poc`.
- [ ] Run `pixi run -e ros build-ros` (FS2). Check that `ros2 run fcs_controller_node minipoc --ros-args -p strategy:=mpc` ends with code 1 and the line "is not flown on the HS plant".
- [ ] Run the focused tests, plus `tests/compositions/test_minipoc_controller.py`, `tests/compositions/test_sifly_hs.py`, `tests/ros/test_controller_parameters.py` and `tests/ros/test_parameters.py`. All pass.
- [ ] Commit (FS2): `MiniPOC hs=HsPlant (8 controls, origin 0.85/0/-0.135, yaw scale -1, lqi and tracking as Plan.hs on the HS model, tracking under tracking_hs); console script minipoc; no-HS vessel of the node tests is poc; <n> passed`

### Task 9 (HS): the gate for a named vessel

**Files:**
- Rename and modify: `ros/scripts/sifly_loop_gate.py` → `ros/scripts/vessel_loop_gate.py`
- Rename and modify: `ros/tests/test_sifly_loop_gate.py` → `ros/tests/test_vessel_loop_gate.py`
- Modify: `ros/README.md` (the commands). The records in `docs/validation/` stay as they are.

**Interfaces:**
```python
@dataclass(frozen=True)
class Vessel:
    run: Path; direct_script: str; direct_name: str
    contract_script: str | None; status_name: str | None; raise_entry: bool
VESSELS = {"sifly": Vessel(ROOT / "vessels/sifly/plant.py", "sifly", "fcs_sifly_controller",
                           "sifly_contract", "fcs_sifly_contract: mpc", True),
           "minipoc": Vessel(ROOT / "vessels/minipoc/plant.py", "minipoc", "fcs_minipoc_controller",
                             None, None, False)}
def point_height_m(position_ned_m, quaternion_wxyz, point_m) -> float   # -(down + (R r)[2])
```
- `--vessel {sifly,minipoc}` is required. `--run` defaults to the run of the vessel.
- `_FACTS` adds:
  - `"controller_point_m": list(run.controller_point_m)`;
  - `"height_m"` = the height of the controller point at the trim;
  - `"origin_height_m"` = the trim height of the body origin.
- The node gets `height:=facts["height_m"]`.
- `_flight`, the realtime states (`x[2]`) and every band use `point_height_m`. They also report the origin height (for the MiniPOC, the hull bottom: the base line). The touch rule stays on the body origin.
- `--set NAME=VALUE@T` (repeatable, direct loop only): at sim time T the gate sets the parameter of the node through `/<direct_name>/set_parameters`. The result keeps each set, with its answer.
- Refused:
  - `--loop contract` for a vessel with no `contract_script`;
  - `--raise-at-step` for a vessel with `raise_entry` False.

- [ ] Move the tests with the file. Add the failing tests:
```python
def test_the_minipoc_direct_node_gets_the_height_of_the_controller_point():
    a = argparse.Namespace(vessel="minipoc", loop="direct", strategy="lqi", raise_at_step=None, cache_dir=None, set=[])
    assert gate.node_command(a, {"height_m": 0.2, "surge_ms": 6.0})[:4] == ["ros2", "run", "fcs_controller_node", "minipoc"]
def test_the_point_height_of_the_sifly_is_its_origin_height():
    assert gate.point_height_m((0, 0, -0.2), (1, 0, 0, 0), (0, 0, 0)) == 0.2
def test_the_point_height_of_the_minipoc_at_pitch():   # th 0.05, down -0.065
    assert gate.point_height_m((0, 0, -0.065), q(th), (0.85, 0, -0.135)) == pytest.approx(
        0.065 + math.sin(th) * 0.85 - math.cos(th) * -0.135, abs=1e-15)
def test_the_parser_refuses_the_contract_loop_for_the_minipoc(): ...
def test_a_set_is_parsed_to_name_value_and_time(): assert parse_set("height=0.25@20") == ("height", 0.25, 20.0)
```
- [ ] Run `pixi run -e ros pytest ros/tests/test_vessel_loop_gate.py`. Expected: the new tests fail.
- [ ] Implement. Write the docstring for a named vessel in STE. Then `grep -rn sifly_loop_gate ros/ scripts/ tests/`: no hit outside `docs/validation/`.
- [ ] Run the tests. All pass.
- [ ] Commit (HS): `vessel_loop_gate.py (was sifly_loop_gate.py): --vessel sifly|minipoc, height setpoint and band at Run.controller_point_m, origin height beside it, --set NAME=VALUE@T for the direct node; <n> passed`

### Task 10 (both): the flights of spec 5.6, the validation document, the whole tiers once

**Files:**
- Modify: `docs/validation/minipoc_loop.md` (HS)
- Runs outside the repository: `~/claude-scratch/2026-12-20/minipoc-loop/runs/`

**Interfaces:**
- Consumes: all the tasks above. `FCS_SANDBOX2` is set. `HS_STORE` is the store of the craft of each flight.

- [ ] Build both sides: `pixi run -e ros build-ros` in HS and in FS2.
- [ ] Item 1 (one heavy job at a time): `vessel_loop_gate.py first-loop --vessel minipoc --loop direct --strategy lqi --settle 5 --seconds 60 --label mp_lqi_A`, then the same with `--strategy tracking` (label `mp_tracking`). The first `tracking` start builds the terminal set and the solver (about a minute; `READY_LIMIT_S` 600 s). For each flight, write:
  - the heights of the FS2 origin and of the hull bottom (min, max, the largest offset from 0.20 m against `BAND_M` 0.05 m);
  - the pitch;
  - the ticks and commands;
  - the count of "command refused" lines in the launch log, with their reasons (Points 5);
  - for `tracking`, the start off its design point.
- [ ] Item 2: fly `mp_lqi_B` the same as `mp_lqi_A`. Then `compare mp_lqi_A mp_lqi_B`; write bit equal, or the first step that differs.
- [ ] Item 3: `realtime --vessel minipoc --loop direct --strategy lqi --seconds 60`. Write the band, the late steps of 12 000, and the step and publication times.
- [ ] Item 4: `realtime ... --strategy lqi --set height=0.25@20` and, in another flight, `--set speed=7.0@20`. The step sizes have no source (Points 7). Report the response in each 5 s window, with no pass limit.
- [ ] Item 5: `first-loop --vessel sifly --loop direct --strategy tracking` and `--strategy lqi` (with `HS_STORE=$HS_STORE_SIFLY`). Then `compare` each with its "before" JSON of Task 0. Expected: the true states and the commands are bit equal. If not: write the first step that differs and stop (Review Focus 1).
- [ ] Item 6: in the document, write the comparison table (`hs_comparison`) and the fit record (`hs_identify_record`): the cost before and after, the worst entries, and `HS_KNOWN_GAPS`. Give the result paths in FS2.
- [ ] Item 7, the whole tiers, one time each, under the memory scope:
  - HS: `pixi run test-all`; `HS_STORE=... HS_STORE_SIFLY=... pixi run -e ros test-ros`;
  - FS2: `pixi run -e ros test apps`, `test vessels`, `test sim`.
  
  If a test fails: run that one test on a worktree of FS2 a075c099 (or of HS 9fd4399c). If it also fails there, it was not green before: write it as such. Else find the cause in this work and repair it with a focused test.
- [ ] Write `minipoc_loop.md` sections 2 to 8 in STE: the setup (both commits, stores, commands), one table for each item with its numbers, the stated gaps (spec 5.2, 7), and the open points (spec 8).
- [ ] Commit (HS): `validation minipoc_loop.md: MiniPOC direct lockstep lqi band <..> m and tracking <..> m at FS2 origin 0.20 m (hull bottom <..> m), A/B bit equal <yes|no>, realtime lqi <k> late of <n>, steps reported, SiFly before/after bit equal, HS test-all <n> passed, test-ros <n>, FS2 apps <n> vessels <n> sim <n>`


## Rulings of the plan (open for Denis)

1. **Spec 5.2 and 5.4 conflict.** Section 5.4 says the MiniPOC needs no `Plan.applied` because its normal build serves. Section 5.2 then puts the HS model in a second build, and says the in-process flights stay as they are. A `Plan` has one `subject` (the tracking spec, the terminal set, the document, the stage weights), so one plan cannot serve the two models. The plan rules `Plan.hs`, a plan on `HsPlant.model`, and keeps `plan.applied or plan.build` of 5.4 inside it. Denis can prefer another form, for example a third `HsPlant` field. The spec says "two new fields".
2. **Gravity.** HS uses 9.80665 m/s² (`sim/statics.py:46`). pycontrol's `Environment` uses 9.81. The plan keeps 9.81 in the HS build and writes the difference (about 0.19 N of weight) in the comparison. Changing g in the HS build is also defensible (decision 1), but it is a change of `rom.ENVIRONMENT` for one build.
3. **The buoyancy form.** HS gives a wet volume and a centroid for each loft at a pose. It gives no waterplane area. The plan reduces the volumes at ±1 mm to pycontrol `StrutWaterline` terms in FS2. If the Task 6 probe shows a pod or a foil that crosses the plane at a trim, that is not a strut, and the linear waterplane form may not hold for it. Then the rule falls back to `struts=()`, as a written gap. Reading the code did not settle this.
4. **The "before" state of the FS2 tiers.** Only `apps` (440 passed, 11 skipped, a075c099) is on record. `vessels` and `sim` have no recent record. The constraint is one run of the whole tiers, at the end, so a failure is checked on the base commit by that one test only.
5. **"0 refused commands" (5.6 item 1).** Each SiFly direct run of `live_desk.md` 7 had 1 "command refused (old epoch)" line: an answer of epoch 0 after the reset. If the MiniPOC runs show the same line, the plan reports it as such and does not rule.
6. **The leg pivot.** The spec names only x (-0.7654 m). The plan takes the full HS point (y 0.381541, z 0.068699: less than 0.1 mm from FS2) because of decision 1.
7. **The step sizes of item 4** (height +0.05 m, speed 6 → 7 m/s) have no source. They are inside the identification speeds and the band of the gate.
8. **The LQI grid of the HS build** (4 to 10 m/s, ±20°/s turns) can need yaw beyond the HS ±15° travel. A trim does not clip. Task 4 reports it and does not change the grid.
9. **The flap and rake signs** of HS and FS2 are taken as equal, as the table of spec 3 shows (only yaw differs). The Task 7 comparison writes the sign of each control column. A sign that is opposite is reported. It is a stop only if the form cannot be made to agree.
10. **`Run.controller_point_m`** is a new field of the HS core `Run`. It is the plan's ruling for "one place" of the reference point, because `load_run` gives only the `Run`.