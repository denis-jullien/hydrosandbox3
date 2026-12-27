# Ventilation of a foil tip near the surface: design

2026-12-27. Status: **proposed, waits for the approval of Denis.** No code is changed. It adds to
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

- Air enters through the tip vortex, so a tip under the water can start. The present rule misses this.
- The start needs a **highly loaded** foil. The measured wet points go up to 8.3 deg.
- **No source has a foil at Fr_c 9 to 11 with a small angle.** This is the case of the MiniPOC. With
  45 N the elevator has a lift coefficient of only about 0.11.
- So the data give no start rule that predicts the event. A rule that starts at such a small angle
  would be a guess, and outside its speed it is against 11 measured points.

For the stop, `brentjes1964` has strong hysteresis, and the air of the vortex goes away at 1.5 to 2
chords of depth. `binns2008` has a stop with less angle or more depth. This agrees with the present
rule and with the event: the end of the turn gives depth. **No source gives a return speed**, so none
is added.

For the rudder, `rood1975` reports smaller side force on a strut that is attached to a foil with
air. This gives the direction, not a rule for our boats.

## 4. Approaches

| | What | For | Against |
|---|---|---|---|
| **A (proposed)** | The user starts the air on a named part at a given time. The stay, the load and the stop come from the model | Flies the event now. Tests a controller against it. No false physics | Does not predict when the event occurs |
| B | A start rule for a tip up to 0.2 chord under, with an angle of more than 9 deg | Catches the `binns2008` and `brentjes1964` cases; keeps the 11 wet points | The limit is between 8.3 deg and about 10 deg, from few points. It does not start in the MiniPOC event |
| C | A start at small angles, as in the test flights | Shows the event with no input | A guess. Starts where nobody has measured one |

B can be added later with no change to A.

## 5. The design (A)

1. **An event of the flight:** start of air on one part (a foil half or a strut), its side, and the
   time. It is an input of the step, as the push of a flight is. It is not a setting of `hs.Solve`.
   With `ventilation="off"` it is refused with a clear error.
2. **After the start, the present rules apply.** The air stays or leaves by angle and depth. If the
   part cannot keep the air at that time, the air leaves again, and the event list says so.
3. **The rudder is a separate part.** The user names it also, to fly the case "the rudder has air
   too". There is no automatic path from a foil to its strut, because there is no number for it.
4. **The event list says that the user started the air**, so that nobody reads it as a prediction.
5. **The validation page** gets the table of section 3 and the limit: a start with the tip under the
   water is not predicted.

## 6. Checks

- With no event, all flights are the same, each bit, as before.
- The start occurs at the given step, on the given part and side only.
- The air leaves by the present return rule (one test for angle, one for depth).
- Wrong part, wrong side and `"off"` each give an error that names the cause.
- **The MiniPOC event as a flight, a check and not a fit:** 7.5 m/s, bank at less than half of the
  ideal value, air on the outer elevator, with and without its rudder; then the turn ends and the
  speed goes to 6 m/s. The page gives what agrees and what does not.

## 7. Decisions for Denis

- **T1. Approach A**, with B and C left out. If this is wrong: B is a small addition later.
- **T2. The load condition of that day.** The mass, the ballast and its place decide if the elevator
  was loaded. Without them the check of section 6 flies the documented 8 kg ballast condition
  (57.54 kg, x = 0.769 m) and the present one, and the page says that the real one is not known.
- **T3. The roll factor of that day**, if it is known. Without it the check uses 0.45 of the ideal
  bank [choice].
