# Ventilation with one setting: Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `hs.Solve(ventilation="off" | "on")`, with one start limit and one return limit from measured data.

**Architecture:** The limits are pure functions in a new module, tested against the measured rows. `FlightAir` reads the angle of the water at each strut and foil half on the host, and uses these limits in place of the load limits. The load law and the two engines stay, with one change for thick sections.

**Tech Stack:** Python, NumPy, Warp, pytest, pixi.

**Spec:** `docs/superpowers/specs/2026-12-26-ventilation-one-setting-design.md` (and sections 3 and 7 of `2026-12-25-ventilation-design.md`)

## Global Constraints

- Branch `ventilation-fixes`, worktree `~/claude-scratch/2026-12-26/ventilation/worktree`. Commit there; never push.
- Commit messages: one line with facts and numbers; no body, no co-author or session lines.
- The old surface goes away in the commit that brings the new one: no alias, no shim for `"severe"`, `"mild"`, `"auto"`, `load_ratio`.
- Text in ASD-STE100 Simplified Technical English. Each constant has its source, or the words "fit" or "no source" (choice).
- `"off"` stays the default, with no trace in the document and in the ids. A flight with `"off"`, and a flight with `"on"` in which nothing starts, are bit-equal to `main` 0ce53d20.
- The two engines give the same loads (the present tolerances of the tests).
- Never commit `.trail/learnings/`. Do not touch `CLAUDE.md` and `.gitignore`.
- Heavy jobs: `systemd-run --user --scope -q -p MemoryMax=16G -p MemorySwapMax=0 -p RuntimeMaxSec=<limit> choom -n 0 -- ...`; one GPU process at a time; leave 1 GB of the GPU free.
- Run only the test files that a task touches. The full tier runs one time, in task 5.

## Review Focus

1. A strut at zero slip, or with a load opposite to its angle: the return formula has `C ≤ 0`. Expected: no start, no division by zero, `stay_ratio` 0.
2. A boat at rest or slow, or a part out of the water: speed or depth 0. Expected: finite outputs, no start.
3. A foil whose air came from the strut while its tip is also out of the water, then the strut becomes wet. Expected: the foil keeps its air from the tip.
4. A large rudder angle, or a boat that goes backward: the angle of the water passes 90°. Expected: finite, and no jump of the side from one step to the next while the part has air.
5. A saved copy of a state with air, flown on two times. Expected: the same flight.

---

### Task 1: The load with air of a thick section does not change its sign

**Files:**
- Modify: `src/hydrosandbox/solver/ventilation.py` (`StripFaces`, `strip_faces`, `ventilated_cl`, module docstring), `src/hydrosandbox/solver/device/ventilation.py`, `src/hydrosandbox/solver/device/_ventilation_kernels.py`, `src/hydrosandbox/sim/ventilation.py` (`_thickness` moves out of it)
- Test: `tests/solver/test_ventilation_law.py`, `tests/solver/device/test_ventilation.py`

**Interfaces:**
- Produces: `THICK: Final = 0.12` and `strip_thickness(lay: Layout) -> NDArray` in `solver/ventilation.py` (moved from `sim/ventilation.py`, where `_thickness` and `THICK` go away); `StripFaces.thick: NDArray[np.bool_]`, (S,), True when the thickness over chord is above `THICK + 1e-3`.

The law of a strip becomes `cavity = side (π/2)(α + α_f) + σ_c`, and `cavity = max(cavity, 0)` where `thick`. The rest does not change.

- [ ] **Step 1: Write the failing tests.** In `test_ventilation_law.py`: `test_a_thick_section_with_air_has_no_reversed_load`: faces with `lower_rad=-0.3`, `thick=[True, False]`, `alpha_e=0.1`, `cl_wet=0.6`, `sigma=0.02`, `air=1`: the first strip gives exactly 0.0, the second `0.5π(0.1 - 0.3) + 0.02`; the mirror case (`air=-1`, `upper_rad`, `alpha_e=-0.1`, `cl_wet=-0.6`) gives 0.0 and the opposite value. `test_a_thick_section_above_zero_keeps_the_law`: `alpha_e=0.5` gives the law for both. `test_the_thickness_of_the_strips`: NACA 0012 gives False, NACA 0016 gives True.
- [ ] **Step 2: Run them; they fail** (`thick` is not a field).
- [ ] **Step 3: Implement** in the reference law and in the kernel `air_pass` (one more int array `thick`, written by `write_air`).
- [ ] **Step 4: The twin.** In `test_twin_of_a_ventilated_march` one strip group has `thick` True and a face angle that gives a negative cavity load; the test asserts that at least one strip is at the limit. The present tolerance.
- [ ] **Step 5: Run** `pixi run pytest tests/solver/test_ventilation_law.py tests/solver/device/test_ventilation.py tests/sim/test_ventilation.py`. Expected: pass.
- [ ] **Step 6: Commit.**

### Task 2: The limits, with the measured rows

**Files:**
- Create: `src/hydrosandbox/sim/ventilation_limits.py`, `tests/data/ventilation/starts_returns.json`, `tests/data/ventilation/foil_tips.json`, `tests/sim/test_ventilation_limits.py`
- Read: `~/claude-scratch/2026-12-26/ventilation/evidence/` (`data.json`, `rules.py`, `wetload.py`, `round3.py`)

**Interfaces:**
- Produces (angles in rad, arrays or floats):

```python
START_MARGIN: Final = 1.1          # no source (choice)
def strut_start_angle(sigma_v): ...                 # min(21 deg, 28 deg * sigma_v), fit
def strut_return_froude(load, depth_ratio): ...     # harwood2016 eq. 4.5; load <= 0 gives inf
def tip_start_angle(froude_c): ...                  # 1.3 (2 + 78 / Fr_c^2) deg, fit
def tip_return_angle(froude_c): ...                 # 10 / Fr_c deg, fit (fridsma1963)
TIP_OUT: Final = 0.3               # chords, fit
STEEP_RAD: Final = math.radians(45.0)               # no source (choice)
```

- [ ] **Step 1: The data files.** `starts_returns.json`: one entry for each row of `data.json` that `rules.py` judges: source, figure, event, section, depth ratio, `Fn_h`, `sigma_v`, angle, group, and the calculated wet load at the moved values that the judge reads (angle / 1.25 and x 1.25 for a start; `Fn_h` x and / 1.25 for a return; the row itself for the other two events). `foil_tips.json`: the 44 points (source, heel, angle, zero-lift angle, tip out, `Fr_c`, ventilated). A header in each file tells how it was made and that the wet loads are calculated.
- [ ] **Step 2: Write the failing tests.**
  - `test_the_starts`: over all rows, right / late / early = 284 / 181 / 30 of 495, and 7 of 178 wet points ventilate.
  - `test_the_returns`: 124 / 70 / 61 of 255, and 20 of 139.
  - `test_the_foil_tips`: 41 of 44 right.
  - `test_eq_4_5_by_hand`: `load=0.5, depth_ratio=1.0` against the value of the printed formula, written out with numbers in the test.
  - `test_there_is_a_loop_at_each_speed`: for `Fn_h` 0.6 to 14, depth ratio 0.5 to 3, `sigma_v` 0.4 to 20 and a load `C = a sin(angle)` with `a` 1.5, 2.5 and 3.5: the smallest angle that starts is 1.2 times the largest angle that returns, or more, or there is no start. Report the smallest ratio in the test message. If a slope outside the evidence breaks it, state which, and do not change the limit.
  - `test_a_load_of_zero_or_below`: `strut_return_froude(0.0, 1.0)` and `(-0.1, 1.0)` are `inf`, with no warning.
- [ ] **Step 3: Run; they fail** (no module). **Step 4: Implement.** **Step 5: Run; they pass.**
- [ ] **Step 6: Commit.**

### Task 3: One setting in the flight

**Files:**
- Modify: `src/hydrosandbox/sim/ventilation.py`, `src/hydrosandbox/sim/advance.py`, `src/hydrosandbox/mesh/solve.py`, `src/hydrosandbox/project/document.py`, `src/hydrosandbox/solver/ventilation.py` (`flat` goes away), `docs/interface.md`, `README.md`, `docs/make-a-sea.md`, `tests/sim/test_ventilation.py`, `tests/sim/test_trim_case.py`, and each other place that names a removed value
- Consumes: tasks 1 and 2; `solver.sea_step.water_velocity(step, points)`, the onset of the body at a point (`reference.step`), `lift_tables.strip_potential`

**Interfaces:**
- Produces:

```python
Solve.ventilation: Literal["off", "on"] = "off"

@dataclass(frozen=True)
class UnitAir:
    air: float          # as now
    load: float         # as now
    start_ratio: float  # |angle| over its start limit
    stay_ratio: float   # strut: Fn_h / F_r (0 when the load is 0); foil part: |angle| over its return angle
    path: str | None    # as now

FlightAir.step(state, nu, angles, pose, sea: SeaStep | None) -> (AirState, AirInput | None, lines)
```

- `AirState`: `setting` goes away; `ratio` becomes `start` and `stay`; a new array `origin` (0 none, 1 the surface, 2 a strut): where the air of the part came from.

**The rules (spec sections 4 to 6), as decided for the code:**

| Item | Rule |
|---|---|
| Angle of a strip | `atan2(V·n, V·t)`: `V` the water velocity relative to the strip point (body motion and sea), `t` its chord direction toward the trailing edge, `n` its normal toward the upper side, all at the joint angles of the step. No induced velocity |
| Angle of a strut | Mean over the wet area of the angle to the chord line |
| Angle of a foil part | The same mean of the angle minus `alpha_0p`, plus `tau_p` times the flap angle on a strip with a flap |
| Side | The sign of the angle. `C` = side x wet load |
| Path of a strut | As now: it goes through the plane |
| Path of a tip | The highest point of the part is more than `TIP_OUT` chords above the plane, and the span line of the part is less than `STEEP_RAD` from the plane |
| Start of a strut | Path, angle above `strut_start_angle`, `Fn_h > START_MARGIN F_r(C, h/c)` |
| Return of a strut | `C ≤ 0`, or `Fn_h < F_r`, or no path, or out of the water |
| Start of a foil part at its tip | Path, angle above `tip_start_angle` |
| Start of a foil part from a strut | The strut has air to its lower end (as now), the part is on its side with the air, the angle on that side is above `tip_return_angle`, not choked, not blocked |
| Return of a foil part | Angle on the side of the air below `tip_return_angle`; or out of the water; or `origin` strut, the strut path is gone or choked, and no tip path; or `origin` surface, no path, and each point 2 chords deep or more |
| Change | 3.5 chords of travel (no source; between `waid1968` and `aguiarferreira2026`) |
| Wet face | The calculated one, always |

- [ ] **Step 1: The tests of the rule, first.** Change `_Flight` so that the angle comes from the sway in `nu` and the load by hand. Replace the tests of the two settings and of `"auto"` by: a strut starts above 21° with `C` on its side and not below; it keeps its air down to `Fn_h = F_r` and returns at the next step; zero slip and a load opposite to the angle give no start and `stay_ratio` 0; the five lines of Review Focus; a rudder angle adds to the slip; a sea with a side velocity gives the same angle as that sway in calm water; a tip 0.35 chords out starts at a large angle and 0.25 does not; a part at 50° does not start; the half on the side of the air gets it, the other not; the choked case as now; `"severe"`, `"mild"`, `"auto"` are refused with the two values in the message.
- [ ] **Step 2: Run; they fail. Step 3: Implement.** Remove `start_limits`, `late_return`, `CHANGE_CHORDS`, `TIP_DEPTH`, `flat`, `Setting`. Keep the short way of a step in which nothing has air and nothing starts.
- [ ] **Step 4: Flights through `hs.build`.** Keep the present tests of `"off"` and no start (bit-equal), the two engines, the wet step errors, the straight wake, and the end of a sea. Add `test_slip_up_and_down_gives_one_start_and_one_return`: the slip of the test boat goes up through its start and back to 0; one `ventilation_started` and one `ventilation_ended` line for the strut, at `Fn_h` 2.5 and 4.
- [ ] **Step 5: The time of a step.** MiniPOC, nothing has air: the time of `FlightAir.step` in calm water and in a JONSWAP sea against the time of the whole step, on an idle computer, median of 200 steps. Limit: 5 % of the step. If the sea is above it, read the water at three strips of each part (choice) and say so in the docstring.
- [ ] **Step 6: Texts.** `docs/interface.md` (made as the repository makes it), README, `make-a-sea.md`, the docstring of `Solve`: the setting, the two ratios, the limits of spec section 7 in short. `rg -n '"severe"|"mild"|load_ratio' src docs/*.md docs/validation README.md ros scripts tests` gives only the page and the scripts of task 4.
- [ ] **Step 7: Run** the ventilation, trim-case, document and sea-flight tests, and ruff. **Commit.**

### Task 4: The validation

**Files:**
- Modify: `scripts/validate_ventilation.py`, `docs/validation/ventilation.md`, `docs/superpowers/specs/2026-12-25-ventilation-design.md` (one line at the top: which sections the new design replaces)
- Read: `evidence.md`, `~/claude-scratch/2026-12-26/ventilation-review/physics.md`

- [ ] **Step 1: Load law (spec check 5).** The 62 points with the calculated face: rms 0.05 or less (it was 0.036). The two points of `breslin1959` that the review found missing (F = 2, 22.6°, C 0.93 and 0.845) are in the table, with the rms with and without them. The 17.5 % strut of `wetzel1957` fig. 22b, four points: report the errors, and that its chord is not known.
- [ ] **Step 2: Foil tips in the real solver (check 4).** 38 of the 44 points or more. Report each error, and the lift with air as now.
- [ ] **Step 3: Wet load against the tests (check 9).** The table of `evidence.md` section 8, with the real solver where the script has the case.
- [ ] **Step 4: Half the time step and two times the strips (check 7)** for one strut with air: load change below 5 %.
- [ ] **Step 5: Write the page again** for one setting: result in short, the start and return scores, the loop figure as a table of 8 to 10 rows, the load, the foil tips, the limits (spec section 7), what is not checked. Section 6 (boats) says "task 5" until task 5 fills it.
- [ ] **Step 6: Commit.** If a check fails, do not change a constant: report it.

### Task 5: The boats, and the full tests

**Files:**
- Modify: `scripts/ventilation_flights.py` (one setting `"on"`, and the extra case below), `docs/validation/ventilation.md`

- [ ] **Step 1: The script.** `SETTINGS` goes away. `ratio` keeps the largest `start_ratio` and `stay_ratio` of each part, and the time with `stay_ratio` above 1. A new option `--slip` gives a start by force: the case `slip` holds a side push that takes the slip of the boat above its start limit, then lets it go, so that a start, a loss of force and a return occur in a flight with a controller.
- [ ] **Step 2: Fly** the turn and the sea of the MiniPOC, the POC and the SiFly, and the case `slip` of the MiniPOC. At most 2 flights at a time. Results in `~/claude-scratch/2026-12-26/ventilation/flights/`.
- [ ] **Step 3: The page, section 6:** starts, returns, the largest ratios, the motion; and the difference to the flights with `"severe"` in the old page.
- [ ] **Step 4: Full tier one time** (`pixi run test`, as the repository runs it, with the GPU visible), and the ROS tests that the repository has for a flight. Report the totals and each failure by name.
- [ ] **Step 5: Commit.**
