# Ventilation of a foil tip near the surface: design

2026-12-27. Status: **approved by Denis, built on the branch `tip-ventilation`, not merged.**
Built: the start at a near tip and `reach`, the start by the user (`hs.StartAir`), the ROS message, the
service and the launch argument, the colour, the label and the button of the desk, and the check flights
of section 6. The results are in `docs/validation/ventilation.md`, sections 2, 5 and 7. The live run:
its step times are in section 5 of that page, and `desk/web/README.md` ("The air on the foils") tells
what the desk shows. This design adds to
`2026-12-26-ventilation-one-setting-design.md`; the setting stays `hs.Solve(ventilation="off" | "on")`.

Marks: **[source]** from a paper, **[observed]** told by Denis, **[test]** a scratch flight of
2026-12-27, **[choice]** no source. The scripts and results of the flights are in
`~/claude-scratch/2026-12-27/minipoc-elevator/`.

## 1. The event [observed]

The real MiniPOC, in a turn:

- One elevator came near the surface, its tip at the surface or a little under it, and got air at
  about 7 to 8 m/s. Only this elevator had air (seen and heard).
- The loss of lift disturbed the turn severely.
- The air stopped at about 6 m/s, and the turn also had to stop.
- The roll was less than half of the ideal bank. The roll command was a function of the yaw rate.
- Denis supposes that the rudder also lost authority. This was not observed.

No log is known. The height, the roll angle and the load condition of that day are not known.

## 2. What the simulator does

| Flight at 7.5 m/s, turn of 20 deg/s | Result [test] |
|---|---|
| Present rule | No air |
| Air forced on the elevator, boat as defined | Air stays. Almost no effect: the roll changes by 0.4 deg |
| The same, and the rudder of this elevator also gets air | Almost no effect: this rudder has about 1 N |
| Centre of gravity 10 cm aft, air on the elevators only | **The turn fails:** roll 12 to about 0 deg, turn rate 20 to 3 deg/s, slip to -14 deg or more |
| The same, and the rudder also gets air | **Worse:** the flight stops at 12.8 s with more than 60 deg of roll |

"Forced" is a trial start with no source: tip up to 0.2 chord under the surface, and an angle above
1.1 times the return angle. In the last two flights the front foil and other parts also get air,
but only after the turn has failed (from 13.0 s and 11.6 s).

Two results:

1. **The severe effect needs a loaded elevator.** As defined, each elevator carries about 10 N at
   7.5 m/s, 2 % of the weight. With the centre of gravity 10 cm aft it carries about 45 N.
2. **The rudder matters when the elevator is loaded.** This agrees with what Denis supposes.

The model has the centre of gravity at x = 0.794 m (`Parameters.bic`). The load conditions of the
MiniPOC simulation have 0.769 m (8 kg ballast), 0.82 m (design, 71 kg) and 0.881 m (no ballast).
**The value of 0.694 m in the test is not a known condition of the boat.** It only shows the effect
of the load. A different pitch, thrust or roll can also load the elevator.

The bank is a second difference. The test flights bank 12 deg; the ideal bank is 15 deg. At half of
the ideal bank, the struts and rudders must give about half of the 145 N of the turn. In the test
flights they give much less. So the test gives too little load to the rudders.

## 3. What the measurements say about the start

`Fr_c` is the speed over sqrt(g chord). The elevator has about 9 to 11 at 7.5 m/s, for its largest
and its mean chord. Depth is that of the tip, in chords.

| Source | Foil | Angle | Fr_c | Tip | Result |
|---|---|---|---|---|---|
| `bot2025`, `hauville2024` | Heeled T-foils | 6.3 and 8.3 deg from zero lift | 6.3 | 0.5 under to 0.3 out | **No air, 11 points** |
| `binns2008` 5.3 | Moth rudder T-foil | 14.5 deg from zero lift | 3.4 | 0.035 out, under the bow wave | Air |
| `brentjes1964` | Aspect ratio 1.33 | 8 deg, zero-lift angle not printed | 3.5 to 7 | 0.1 to 0.2 under | Air on the full upper side |
| `brentjes1964` fig. 9 | The same | 8 deg | 3.5, 5.2, 7.0 | 0.23, 0.45, 0.60 under | Air in the tip vortex only |
| `ramsen1957` | Flat plates, aspect ratio 0.25 | 7 to 20 deg | - | Under 0.1 | Air. A small angle needs much more speed |
| `wadlin1955a` (NACA Report 1246) fig. 19 | Flat plates, aspect ratio 0.125 to 1 | Limit 11 to 13 deg | - | 0.5 inch under | Air only above this angle, 5 to 9 m/s. The limit is almost flat with speed |
| `ashworthbriggs2018` (thesis, Tasmania) | NACA 0012 T-foil, chord 0.1175 m | 8 deg | 1.9 to 11.2 | 0.1 to 1.7 under | **No air on the foil, 34 tests.** Air in the tip vortex at 12 m/s, 0.22 and 0.43 under |

The present rule misses all starts with the tip under the water. The start has two steps:

1. **Air reaches the tip vortex.** The three points of `brentjes1964` fig. 9 are on one line:
   `depth / chord = 0.3 Fr_c C_L` (0.29, 0.29, 0.31) [fit]. The lift makes a trough in the surface,
   and the trough brings the air to the vortex. The base is small: three points, one foil, read by
   eye, with the lift coefficient interpolated from fig. 11.
   **On the T-foil of the thesis the constant is about 0.1.** Air is in the vortex at 0.064 and
   0.099, starts to enter at 0.118, and is absent at 0.171 and above. Thin filaments without
   surface air occur between and above these. (Lift per depth from its table 5-2, at 2 m/s.) Our
   boats have T-foils, so the constant is 0.1. The short foil of `brentjes1964` has 0.3.
2. **The air goes forward and covers the foil.** This needs a large angle, because the flow must
   separate at the leading edge (`ramsen1957`, `wadlin1955a`). The line of step 1 alone does not give
   the full start: its constant would be 0.04 to 0.38, a factor of about ten between the sources.

Score of the two conditions together, with an angle limit of 9 deg to the zero-lift line and the
constants 0.1 and 0.3:

| Source | Correct with 0.1 | With 0.3 | Remark |
|---|---|---|---|
| T-foils that stayed wet | 11 of 11 | 11 of 11 | |
| Thesis T-foil, 8 deg | 34 of 34 | 34 of 34 | Condition 1 is met in 10 of them with 0.1, so the angle limit is tested up to Fr_c 11 |
| `binns2008` | 1 of 1 | 1 of 1 | C_L estimated |
| `brentjes1964`, air on the full side | 2 of 6 | 6 of 6 | One statement of the paper at three speeds; the zero-lift angle of -1.8 deg is from thin-foil theory |
| `ramsen1957` | 5 of 7 | 5 of 7 | The two misses are at 22 and 24 m/s, with 8 and 7 deg |
| `wadlin1955a` | Starts too early | Starts too early | Its plates stay wet up to 11 to 13 deg |

In total 53 of 59 are correct with 0.1, and 57 of 59 with 0.3. The constant 0.1 is worse for the
short foil and is selected because it agrees with the air seen in the vortex of a T-foil.

The limit is between 8.3 deg (wet) and 9.8 deg (air), so it is known to about 1 deg for these foils.
**The limit of 9 deg is for speeds up to about 12 m/s.** At much higher speeds air covers a plate at
smaller angles (`ramsen1957`, `vaughan1957`): the two misses of `ramsen1957` are at 22 and 24 m/s. A
thicker plate needs more speed (`vaughan1957`, fig. 11); this is not in the law.
`breslin1959` is not in this score: its foils pierce the surface and have their own rule.

**For the MiniPOC** at 7.5 m/s, air reaches the tip vortex when the tip is less than 0.1 cm (10 N),
0.6 cm (45 N) or 1.0 cm (80 N) under the surface. This agrees with "at the surface or slightly
under". The full start does not follow: 45 N needs about 2 deg, and the T-foil of the thesis kept
the water at 8 deg and the same Froude number.

**The tank and the sea are different.** The thesis says that sailors report this start at sea, at
random times, and that its own tank did not give it. Its explanation is a hypothesis: waves,
turbulence and gas in the water let the air of the vortex go forward to the foil. It saw the cloud
in the vortex go forward and back. So the law is a law of calm water, and the event of the MiniPOC
is outside it. No source gives a number for this.

For the stop, `brentjes1964` has strong hysteresis, and the air of the vortex goes away at 1.5 to 2
chords of depth. `binns2008` has a stop with less angle or more depth. This agrees with the present
rule and with the event: the end of the turn gives depth. **No source gives a return speed**, so none
is added.

For the rudder, `rood1975` reports smaller side force on a strut that is attached to a foil with
air. This gives the direction, not a rule for our boats.

## 4. Approaches

| | What | For | Against |
|---|---|---|---|
| **A (proposed)** | The two conditions of section 3 start the air. Step 1 alone gives a warning. The user can also start the air on a named part | A law from measurements; flies the event now | Few points; the event itself does not start by the law: it is a law of calm water |
| B | Only the warning and the start by the user | No new start rule | Misses the measured starts of `binns2008` and `brentjes1964` |
| C | Step 1 alone starts the air on the foil | Shows the event with no input | Wrong for wet T-foils: 10 tests of the thesis, and those of `bot2025` |

## 5. The design (A)

### 5.1 The simulator

1. **The start at a tip near the surface.** For each foil half: the tip is less than
   `0.1 Fr_c C_L` chords under the surface, the heel is less than `STEEP_RAD`, and the angle to the
   zero-lift line is more than 9 deg. The rule for a tip out of the water stays as it is.
2. **A warning for step 1.** Each foil half gives the number `0.1 Fr_c C_L / (depth / chord)`. Above 1,
   or with the tip out of the water, air can reach its tip vortex, and the flight reports it once for
   each time that it occurs. It has no effect on the forces.
3. **An event of the flight:** start of air on one part (a foil half or a strut), its side, and the
   time. It is an input of the step, as the push of a flight is. It is not a setting of `hs.Solve`.
   With `ventilation="off"` it is refused with a clear error.
4. **After the start, the present rules apply.** The air stays or leaves by angle and depth. If the
   part cannot keep the air at that time, the air leaves again, and the event list says so.
5. **The rudder is a separate part.** The user names it also, to fly the case "the rudder has air
   too". There is no automatic path from a foil to its strut, because there is no number for it.
6. **The event list says that the user started the air**, so that nobody reads it as a prediction.
7. **The validation page** gets the tables of section 3 and the limits: few points, and no start
   predicted at a small angle.

### 5.2 The desk

Denis selected these on 2026-12-27: a colour on the foils, a label in the toolbar, on or off at the
start, and a button that starts air. An air pocket with bubbles in the water is not in this design:
the model has no shape for it, so it would be decoration.

**The data.** One new message, `PlantVentilation`, on `/fcs/plant/ventilation`. It has the units by
name (`Outputs.ventilation`) and, for each unit: the air (-1 to 1, the sign is the side), the number
of step 1, the start ratio, the stay ratio, the path, and if the user started the air. It also has
the unit of each strip, in the strip order of `SceneLattice`, and says if ventilation is on. The
plant sends it at most one time for each 50 ms of sim time and at each start and end of air. The
messages that exist now do not change, because other repositories can read them.

**The colour on the foils**, with the strip paint of the load overlay:

| State of the unit | Colour [choice] |
|---|---|
| Wet | The colour of the part, as now |
| Wet, and air can reach the tip vortex (step 1) | Amber |
| Air | White, mixed with the colour of the part by the size of the air |

- The colour is on the whole unit (a foil half or a strut): the model has no front of air along the
  span. The desk does not show one.
- An active load overlay has priority. The label then still shows the air.
- The foils are dark and the flaps are orange (`scene.ts`), so amber is a yellow that is clearly
  different from the orange. A picture of each boat is a check.

**The label in the toolbar**, beside that of the diagnostics:

    [ AIR  port elevator, upper side  1.2 s ]          a unit has air (one line for each unit)
    [ AIR  port elevator, started by user  1.2 s ]     the user started it
    [ NEAR AIR  port elevator tip ]                    step 1 only, amber
    [ ventilation off ]                                the run has no ventilation

There is no label and no colour when no message comes, thus none on a real boat: it has no sensor
for this. Data older than the limit of the other desk data does not stay on the page as present.

**On or off at the start.** The start of the plant (`loop.launch.py`) gets
`ventilation:=on` or `off`. With no value the run file decides, as now; no boat file has it on. The
mesh, and so the scene of the desk, is the same with on and off. The trim has no air, so it must be
the same too, each bit.

**The button.** A service `/fcs/plant/start_air` with the name of a unit and a side. The desk has a
list of the units and a button; the side is the low-pressure side, or the other one when the user
selects it. The plant applies it at its next step, as the event of 5.1. The answer has the reason
of a refusal (ventilation off, wrong name, plant with a fault), and the desk shows it.

**The time of a step.** With air, the plant makes a second flow step. `docs/validation/ventilation.md`
gives 4.2 ms for the reference boat, of 5 ms. In a sea the MiniPOC takes 6.4 ms with the rule and no
air, more than its step of 5 ms. So a flight in real time can be late in a sea or with air.
The time is measured with the desk open, and the page gives the number.

## 6. Checks

- With no event, the flights of the present page that have no tip near the surface with more than
  9 deg are the same, each bit, as before.
- The scores of section 3 are a test in the repository.
- The start occurs at the given step, on the given part and side only.
- The air leaves by the present return rule (one test for angle, one for depth).
- Wrong part, wrong side and `"off"` each give an error that names the cause.
- The desk: each state gives its colour and label; an active load overlay stays; no message gives
  no label. The button starts air on the selected unit, and a refusal shows its reason.
- One live run of the MiniPOC with `lqi`: air started with the button, with a picture of each state
  and the time of a step with the desk open.
- `ventilation:=on` gives the same mesh identity and the same trim, each bit, as the run file.
- **The MiniPOC event as a flight, a check and not a fit:** 7.5 m/s, bank at less than half of the
  ideal value, air on the outer elevator, with and without its rudder; then the turn ends and the
  speed goes to 6 m/s. The page gives what agrees and what does not.

## 7. Decisions for Denis

- **T1. Approach A**, with C left out. If this is wrong: the constant 0.1 and the
  angle limit are two numbers.
- **T2. The load condition of that day.** The mass, the ballast and its place decide if the elevator
  was loaded. Without them the check of section 6 flies the documented 8 kg ballast condition
  (57.54 kg, x = 0.769 m) and the present one, and the page says that the real one is not known.
- **T3. The roll factor of that day**, if it is known. Without it the check uses 0.45 of the ideal
  bank [choice].
