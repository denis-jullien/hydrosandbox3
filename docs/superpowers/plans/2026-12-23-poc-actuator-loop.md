# POC actuator loop Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The six actuators of the POC hydraulics follow a first-order reference of known time `T`, with a speed feedforward and a valve gain for each direction, and `lqi` flies the boat with calm commands.

**Architecture:** The loop is in the three actuator sheets, made of standard Hopsan blocks and written by `scaffold.py`. The FMU keeps its inputs and outputs, so the plant code does not change. A bench script drives the FMU alone, gives the values that have no source, and then the flights of the hydraulics record are made again.

**Tech Stack:** Hopsan 2.24.4 (flatpak), FMI 2.0, FMPy, Python, pixi (`ros` environment for flights), FS2 `lqi`.

**Spec:** `docs/superpowers/specs/2026-12-23-poc-actuator-loop-design.md` (sections 4 and 6). Section 5, the MPC, is a second plan.

## Global Constraints

- Worktree `~/claude-scratch/2026-12-23/poc-actuator-loop/worktree`, branch `poc-actuator-loop`, from `main`. `<W>` is `~/claude-scratch/2026-12-23/poc-actuator-loop`. Large files go there, not in `/tmp`.
- The loop uses only the rod reference, the rod position, pA and pB. No supply pressure, no return pressure, no flow, no `force` input.
- FS2 is at `~/claude-scratch/2026-12-17/controller/fcs-sandbox2`, `8b984281`. It does not change in this plan. pycontrol and fcs-webgui are read only.
- No plant code changes (`src/hydrosandbox/`, `ros/`). The lag flights stay bit equal.
- Do not touch `docs/validation/poc_hydraulics.md`, nor older specs and plans: they are dated records.
- Text in ASD-STE100 Simplified Technical English. A number with no source is called a choice.
- Commits: one line, facts and numbers, no body, no co-author line, no session line. Never commit `.trail/learnings/`.
- Heavy jobs: `systemd-run --user --scope -q -p MemoryMax=16G -p MemorySwapMax=0`, one at a time. Leave 1 GB of the GPU free.
- Focused tests in each task. The whole tiers run one time, in Task 5.
- Nothing is merged or pushed without the word of Denis.

## Review Focus

1. **A reference outside the travel, or a yaw at its end stop:** the shaped reference must stop at a finite value and the rod must come back with no delay after the reference comes back. Test in Task 3.
2. **A load above the stall load:** the net force under the root goes negative. The gain must stay finite and no NaN may reach the plant. Test in Task 3.
3. **A reference that changes sign each 50 ms** (the old oscillation of `lqi`): the actuator must not amplify it. Test in Task 3.
4. **The start with a reference far from the rod start `e0`:** after the 2 s of settling each surface is at its reference within 0.02 deg. Test in Task 2.
5. **A low supply:** the loop calculates with 250 bar while the real pressure is 150 bar. No growing oscillation. Bench case in Task 3.

## Facts for the implementer

- Today's loop is in `actuator_sheet` of `vessels/poc/hydraulics/tools/scaffold.py`, from the comment `# M7 loop` to `valve_slew`. The sheets have not been edited in the GUI since rev 2; Task 2 checks this before `--force`.
- Signs: rod positive when it extends; force `F` positive when it retracts; at rest `pA A1 - pB A2 = F`, with A the full bore.
- Hopsan blocks: `SignalIntegrator2` takes its start from the start value of its port `out`. `SignalLP1Filter` too (`omega` in rad/s). `SignalUnitDelay` breaks an algebraic loop. `SignalDualRoute` gives `in1` when `route` is below 0.5, else `in2`. `SignalSmallerThan` has `in` and `x_limit`. Sources: `<flatpak>/files/componentLibraries/defaultLibrary/**/<name>.hpp`.
- `export_fmu.py [sheet] [output]` takes about 35 s. Another sheet needs another output, and then `SOURCES.md` is not written.
- The bench ideas are in `~/claude-scratch/2026-12-22/poc-hydraulics/runs/step_times.py`.

---

### Task 1: The bench, and the baseline of today's loop

**Files:**
- Create: `scripts/poc_actuator_bench.py`
- Test: `tests/plant/test_poc_actuator_bench.py`

**Interfaces:**
- Consumes: `hydrosandbox.plant.fmu_drive.FmuDrive`, `LINKS` of `vessels/poc/plant_hydraulic.py` (with `runpy`).
- Produces:
  - `time_to(part: Sequence[float], level: float, dt_s: float) -> float`: seconds to the first crossing, linear between samples; NaN if there is none.
  - `rate_10_90(part: Sequence[float], size: float, dt_s: float) -> float`
  - `following_error(reference: Sequence[float], angle: Sequence[float], dt_s: float, skip_s: float) -> float`: mean of reference minus angle after `skip_s`.
  - `peak_to_peak(angle: Sequence[float]) -> float`
  - Command: `python scripts/poc_actuator_bench.py --fmu <file> --out <file.json> [--case steps|ramp|all_six|load|hold|flip]...`. No `--case` runs all.

Cases, exchange 1 ms, internal step 50 us, settling 2 s. All angles in deg, both signs of motion:

| Case | What |
|---|---|
| `steps` | One port surface, 0.1, 0.5 and 2 deg; loads 0, trim, and margin (flap 9 kN m, rake 25 kN m, yaw 6 kN m, each load sign). Gives t63, t90, overshoot |
| `ramp` | One port surface at 5 deg/s (flap, yaw) and 2.5 deg/s (rake) for 1 s, trim loads. Gives the following error after 0.5 s |
| `all_six` | All six at once: flap 10, rake 5, yaw 20 deg, there and back; loads -6986, -6941 and 633 N m (the largest of the flights). Gives the 10 to 90 % rate for each surface and direction, and the lowest junction pressure |
| `load` | Constant reference; the load steps from 0 to the trim load. Gives the largest error and the error after 1 s |
| `hold` | Constant loads and references for 5 s. Gives the peak to peak of each surface |
| `flip` | All six references change by plus and minus 0.5 deg each 50 ms for 3 s, trim loads. Gives the rms of the angle over the rms of the reference, and the lowest junction pressure |

Trim angles and trim loads: constants in the script, printed one time from `Plant(load_run("vessels/poc/plant_hydraulic.py")).record` as `step_times.py` does. A comment gives the commit.

- [ ] **Step 1: Write the failing tests** for the four functions

```python
def test_time_to_interpolates():
    assert time_to([0.0, 0.5, 1.0], 0.75, 0.001) == pytest.approx(0.0015)
def test_time_to_gives_nan_when_the_level_is_not_reached():
    assert math.isnan(time_to([0.0, 0.5], 0.9, 0.001))
def test_time_to_of_an_exact_lag():
    part = [1 - math.exp(-k * 0.001 / 0.1) for k in range(1000)]
    assert time_to(part, 1 - math.exp(-1), 0.001) == pytest.approx(0.1, abs=1e-4)
def test_rate_10_90_of_a_line():
    assert rate_10_90([k / 100 for k in range(101)], 5.0, 0.001) == pytest.approx(50.0)
def test_following_error_of_a_late_ramp():
    ref = [k * 0.001 for k in range(1000)]; late = [max(0.0, r - 0.02) for r in ref]
    assert following_error(ref, late, 0.001, 0.5) == pytest.approx(0.02)
def test_peak_to_peak():
    assert peak_to_peak([1.0, -1.0, 0.5]) == 2.0
```

- [ ] **Step 2: Run them.** `pixi run pytest -q tests/plant/test_poc_actuator_bench.py`. Expected: import error.
- [ ] **Step 3: Write the script.**
- [ ] **Step 4: Run the tests again.** Expected: 6 passed. `pixi run lint`: no error.
- [ ] **Step 5: Baseline.** Run all cases on the FMU of `main`, output `<W>/bench/today.json`. Check: the t63 of the `steps` at the trim load agree within 1 ms with `~/claude-scratch/2026-12-22/poc-hydraulics/runs/step_times.json`, and `hold` gives about 0.022 deg for the rakes. If not, stop and find the cause.
- [ ] **Step 6: Commit.** Message with the baseline t63 of 0.1 deg for each surface.

---

### Task 2: The loop in the sheets

**Files:**
- Modify: `vessels/poc/hydraulics/tools/scaffold.py` (`actuator_sheet`)
- Create: `vessels/poc/hydraulics/tools/check_loop.py`
- Modify (written by the tools): `vessels/poc/hydraulics/models/*.hmf`, `poc_fmu.fmu`, `SOURCES.md`, `tools/reference_short_sea.json`
- Test: `tests/vessels/test_poc_actuator_loop.py`

**Interfaces:**
- Consumes: the bench of Task 1.
- Produces: sheet parameters `t_ref` (s), `v_max` (m/s, at the rod), `kff` (-), `w_load` (rad/s), `n_min` (-); component names `ref_shaped`, `ref_speed`, `load_est`, `v_ext_full`, `v_ret_full`, `v_full`, `speed_cmd` in each sheet.

The loop, with `A1 = pi/4 bore^2`, `A2 = pi/4 (bore^2 - rod^2)`, `ps = ps_design`, `pt = pt_design`:

```
ref_speed   = clip((ref - ref_shaped) / t_ref, -v_max, v_max)
ref_shaped  = integral of ref_speed, start e0
speed_cmd   = kff ref_speed + kv (ref_shaped - x)
load_est    = LP(pA A1 - pB A2), corner w_load
v_ext_full  = q_nom sqrt(max(ps A1 - pt A2 - load_est, n_min ps A2) / (dp_land (A1^3 + A2^3)))
v_ret_full  = q_nom sqrt(max(ps A2 - pt A1 + load_est, n_min ps A2) / (dp_land (A1^3 + A2^3)))
v_full      = v_ext_full if speed_cmd >= 0 else v_ret_full
xv          = xv_max speed_cmd / v_full - kpf HP(pA - pB)
```

After `xv` the chain stays: `M7_hold` (1 kHz), `M7_delay`, `valve_dead_time`, `valve_slew`, valve. The shaping runs at the internal step and not at 1 kHz; with `t_ref` = 0.1 s the difference is about 0.5 %, and the README says so.

First values: `t_ref` 0.1 s, `kff` 1, `w_load` 2 pi 10 rad/s, `n_min` 0.1, `kv` and `kpf` as today, `v_max` 1.0 m/s (no limit in effect; Task 3 sets it). The description of each parameter says "choice" where there is no source.

- [ ] **Step 1: Guard.** Copy `models/` to `<W>/models_today`, run `scaffold.py --force` with no change, and compare with `tools/semdiff.py`. Expected: no difference. If there is one, stop: the sheets have a GUI edit that must go into `scaffold.py` first.
- [ ] **Step 2: Write the failing tests** (`FmuDrive` on the committed FMU, exchange 1 ms, start at 0 deg with the loads of `tests/plant/test_fmu_drive.py`)

```python
@pytest.mark.parametrize("thing", ["flap_port", "rake_port", "yaw_port"])
@pytest.mark.parametrize("step_deg", [0.5, -0.5])
def test_a_small_step_takes_the_time_of_the_reference(thing, step_deg):
    assert t63_ms(thing, step_deg) == pytest.approx(100.0, abs=15.0)

def test_the_two_directions_take_the_same_time():     # flap, load -6239 N m
    assert abs(t63_ms("flap_port", 0.5) - t63_ms("flap_port", -0.5)) < 5.0

def test_the_start_far_from_the_middle():             # start: flap -8, rake 8, yaw 30 deg
    assert all(abs(off) < 0.02 for off in off_deg_after_start().values())
```

- [ ] **Step 3: Run them.** Expected: the time tests fail (today 15 to 34 ms).
- [ ] **Step 4: Write the loop in `scaffold.py`.** Remove `Kp_gain`, the expression `kp` and what only it used. Write the sheets with `--force`. `scaffold.py --check`: 0 layout issues. Look at one preview (`render_preview.py`): the loop must be readable.
- [ ] **Step 5: `check_loop.py`.** It runs `poc_replay.hmf` with `hscratch.run_hcli`, and for each of the six actuators calculates `load_est`, `v_ext_full` and `v_ret_full` in Python from the logged `p_VA`, `p_VB` and the sheet parameters. Exit 1 if `v_ext_full` or `v_ret_full` differs by more than 1e-3 of the no-load value after 0.6 s, or if `v_full` is not that of the sign of `speed_cmd`. Also run it one time on a copy with `A1` and `A2` changed over in `v_ext_full`: it must exit 1.
- [ ] **Step 6: Export.** `export_fmu.py`, then `fmu/validate_fmu.py`: "FMU matches the sheets", exit 0. `check.py` shows differences on purpose; look at each one, then `check.py --update`.
- [ ] **Step 7: Run the tests** of Step 2, `tests/vessels/test_poc_hydraulics_files.py`, `tests/plant/test_fmu_drive.py` and `tests/vessels/test_poc_plant_hydraulic.py`. Expected: pass. A test of the last two that waits a fixed time for a step may need a longer time because of `t_ref`; change the time and not the tolerance, and say it in the report.
- [ ] **Step 8: Commit.** Message with t63 for the three surfaces and the two directions of the flap.

---

### Task 3: The values that have no source, and the bench results

**Files:**
- Modify: `scaffold.py`, the sheets, `poc_fmu.fmu`, `SOURCES.md`, `reference_short_sea.json` (as Task 2)
- Modify: `vessels/poc/hydraulics/README.md`
- Create: `docs/validation/poc_actuator_loop.md` (bench part)
- Test: `tests/vessels/test_poc_actuator_loop.py`

**Interfaces:**
- Consumes: the bench, the sheet parameters of Task 2.
- Produces: final `v_max`, `w_load`, `n_min` (and `kv`, `kpf` if they move) in the sheets; the table of `v_max` in deg/s for each surface, which the MPC plan reads.

Variants are copies of `models/` in `<W>/variants/<name>/`, exported to `<W>/variants/<name>.fmu`.

- [ ] **Step 1: `v_max`.** Case `all_six` with `v_max` 1.0 m/s. For each kind: the lowest rate of the two sides and the two directions, times 0.9 (a choice: it leaves the position loop some speed), as m/s at the rod for 0 deg. Write it in the sheets.
- [ ] **Step 2: `w_load`.** Variants of 2, 5, 10 and 20 Hz. Cases `steps`, `load`, `hold`. Take the highest corner whose `hold` is not above 0.022 deg for each surface; if all pass, the one with the smallest largest-error of `load`.
- [ ] **Step 3: `n_min`.** Variants of 0.05, 0.1 and 0.2, case `steps` with the margin loads. Take 0.1 unless it oscillates; report the three.
- [ ] **Step 4: Low supply.** A variant with `p_set` 150 bar for the supply and `ps_design` 250 bar in the six instances. Cases `steps` and `hold`: no oscillation that grows.
- [ ] **Step 5: Judge the bench** on the final values:

| Check | Limit |
|---|---|
| t63 of 0.1 and 0.5 deg, trim and zero load | 100 ms +- 15 |
| Extend against retract, the same cases | 5 ms |
| `ramp`: following error to the shaped reference, `kff` 1 against 0 | at most 25 % |
| `hold`: each surface | at most 0.022 deg peak to peak |
| `load`: error after 1 s | not larger than `today.json` |
| `flip`: ratio of rms | below 1 |

The error to the shaped reference in `ramp` is the following error minus `t_ref` times the rate. If a check fails, tune `kv` (40, 60, 80, 100 1/s), then `kpf` (1, 3 and 10 times 1e-12) in variants, and report the table. If no combination passes, stop this task as BLOCKED with the table; do not change a limit.

- [ ] **Step 6: Write the failing tests** of the Review Focus

```python
def test_a_step_is_not_faster_than_v_max():            # rake 5 deg, no load
    assert rate_10_90_deg_s("rake_port", 5.0) <= V_MAX_DEG_S["rake"] * 1.05
def test_the_rod_comes_back_from_a_reference_outside_the_travel():
    # yaw to 60 deg for 1 s, back to 0: within 0.1 deg after 35/v_max + 5 t_ref
def test_a_load_above_the_stall_load_gives_finite_values():
    # flap 30 kN m for 1 s, then the trim load: each value finite, at the reference 2 s later
def test_a_reference_that_changes_side_each_period_is_not_amplified():
    assert flip_ratio() < 1.0
```

  The third is a finding, not a tolerance, if the FMU itself stops: report it.
- [ ] **Step 7: Export the final FMU,** then as Task 2 Step 6, `check_loop.py`, and the four test files of Task 2 Step 7. Expected: pass.
- [ ] **Step 8: README.** The section on the loop: the equations, the parameters, "choice" or source for each. Run `margins.py` again and replace the tables and the findings of "Margin cases", with the date. The open item on `kpf` and `kv` stays. `docs/validation/poc_actuator_loop.md`: today against new for each case, the variants, the table of `v_max`.
- [ ] **Step 9: Commit.** Message with `v_max` in deg/s for each kind and the bench verdict.

---

### Task 4: The flights

**Files:**
- Modify: `docs/validation/poc_actuator_loop.md`
- Modify: `docs/superpowers/specs/2026-12-23-poc-actuator-loop-design.md` (values found, one block "Results")

**Interfaces:**
- Consumes: the final FMU; the commands and the environment of `docs/validation/poc_hydraulics.md` section 2; `scripts/poc_hydraulics_record.py`.
- Produces: `<W>/runs/` with flights `a`, `b`, `rt`, height, speed, and their tables.

- [ ] **Step 1: Flight `a`** (lockstep, `lqi`, 5 s + 60 s), then the record script. Judge **calm**: the rms change of each surface command in one period is below 0.05 deg, and the rms of 35 to 65 s is at most 1.2 times that of 5 to 35 s.
- [ ] **Step 2: If it is not calm, stop** and report BLOCKED with the spectrum of the commands and the table. Do not tune further: the inference on the cause is then wrong, and that is a result for Denis.
- [ ] **Step 3: The other flights:** `b` (bit equal to `a`), real time 60 s (0 late steps), height +0.2 m at 20 s, speed +2 kt at 20 s.
- [ ] **Step 4: The lag flight** of the POC, 60 s: bit equal to `~/claude-scratch/2026-12-22/poc-hydraulics/after/`.
- [ ] **Step 5: The record.** The tables of `poc_hydraulics.md` sections 1, 3, 4 and 7 with three columns: lags, today's loop, new loop. Say plainly if the height step is slower or faster than each. State the limits of design section 7. If `a` is calm, say that only the actuator loop changed, and what this proves about the cause and what it does not.
- [ ] **Step 6: Commit.** Message with rms of the commands, junction pressure mean, pump flow mean, overshoot, slowest step.

---

### Task 5: The whole tiers

- [ ] **Step 1:** One time each, logs in `<W>/tiers/`: `pixi run test-all`, `pixi run -e ros test-ros`, `pixi run lint`, `pixi run typecheck` (6 errors on `main`, in `test_ends_on.py` and `test_junction_snap.py`), `pixi run -e ros typecheck-ros`. Expected: no failure, no new type error.
- [ ] **Step 2:** Add the counts to `docs/validation/poc_actuator_loop.md` and commit.
