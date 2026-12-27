# Air along the foil: does it go past the strut?

Status: approach A approved by Denis on 2026-12-27 and built. No result of a flight changes.

## 1. The question

In the MiniPOC event one elevator got air and the turn was strongly disturbed. In the model, air on the outer half of the
elevator stays on that half: it cannot go past the rudder to the inner half. Without ballast the turn is then held, and
only air on the two halves loses it (`docs/validation/ventilation.md`, section 7). The idea was to let the air go from the
outer half to the inner half. This page asks if a source supports that.

## 2. What the sources say

| Source | Test | Where the air goes |
|---|---|---|
| `hauville2024`, section on fig. 9 and 10 | Elliptic wing on a mast with a fuselage, heel 28 degrees, 7 m/s | From the tip along the wing **to the mast**: "forte ventilation sur la demi-aile supérieure", "le long de l'aile, jusqu'au mât de support", only with a heel below about 40 degrees. The pocket is violent and in some cases unstable |
| `bot2025`, section 3.2, fig. 8 | Windfoil wing on a mast with a fuselage, heel 20 and 30 degrees, 7 m/s | "Ventilation on the upper half of the wing". The photo shows air to the mast and a wet lower half |
| `duncan2023`, section 4.3 | T-foil of a Waszp rudder, upright, air from the **strut**, up to 4.5 m/s | From the strut outward, after some unstable tries, "across the whole length of the horizontal". A bulb at the joint: no case of air on the foil |
| `faltinsen2005`, section 6.3.3 | Text on design, no data | One long foil on two struts: air along one strut puts air on the whole foil |
| `ashworthbriggs2018`, section 5.2 | Review | A short event leaves a cavity at the tip only; a longer one can go across the low-pressure side |
| `swales1974`, section 5.1 | Struts with a fence | Air at the nose stops at a fence normal to the surface. The smallest hole in the fence removes the effect |

No source shows air from a tip that goes past the strut of a T-foil. No source gives a speed of the air along the span.

**A check with the lift.** The 11 measured points with air and a known lift (`hauville2024`, `bot2025`; by eye), with the
load law of the model on the upper half and on the whole wing:

| | Mean error of C_L | RMS error | Closer to the test |
|---|---|---|---|
| Air on the upper half (the model) | -0.061 | 0.079 | **11 of 11** |
| Air on the whole wing | -0.326 | 0.331 | 0 of 11 |
| Upper half, no limit at 0 of the load law | -0.073 | 0.089 | **11 of 11** |
| Whole wing, no limit at 0 | -0.356 | 0.360 | 0 of 11 |

The measured C_L with air is 0.22 to 0.35 (one point 0.495). The model has 0.20 to 0.29 with the upper half, and about 0 with
the whole wing. The model already takes a little too much lift away.

Limits: two wings, one laboratory, 7 m/s, steady runs. The two wings have a fuselage at the joint,
which can act as a fence.

## 3. Approaches

- **A. The air from a tip stops at the strut (the model now). Recommended.** Two sources and 11 points agree with it. It costs
  no code in the simulator.
- **B. The air goes past the strut after some time.** It gives the strong effect of the event without ballast. No source
  has it, two tests show the opposite, and the time would be an invented number.
- **C. A front of air that moves along the half.** It is more real in the first moments. No source gives its speed. The model
  now changes a half in 3.5 chords of travel (choice), 0.03 s for the MiniPOC at 7.5 m/s. A slower front makes the effect of
  the air smaller at the start, so it does not explain the event.

## 4. What it says about the event

- With ballast (57.5 kg) the air on the outer half alone loses the turn in the model, after 2.4 to 2.8 s. **So the load of that
  day can explain the strong effect, with no air on the inner half.** This is not a proof: the load is not known.
- **The real MiniPOC has a fairing at the joint of the rudder and the elevator** (Denis, 2026-12-27), as the wings of the tests
  have a fuselage. So the stop at the strut is the likely case for it. The craft file has no fairing, and its size is not
  known here. The user can start the air on the two halves to see the other case (flights C of the page).
- Air on the rudder goes to the elevator, by a rule that exists. The model gives it to one half only, the one on the side
  of the air, and this has no source. `duncan2023` reports the whole foil. This is a different question
  (section 6).

## 5. The proposed change (approach A)

1. `docs/validation/ventilation.md`: the table of section 2 above, and the limit "air from a tip stops at the strut" with its sources.
2. `scripts/validate_ventilation.py`, `foils`: one more column, "C_L with air on the whole wing", so that the check can be
   repeated. A test keeps the count 11 of 11.
3. `sim/ventilation.py`: the sentence on the halves gets its sources. No change of a result.

## 6. Not in this design

- Air from a strut to the two halves of its foil, in place of one. `duncan2023` and `faltinsen2005` point to it. It changes flights in
  which a strut gets air, so it needs its own design and its own checks.
- The joint without a fuselage: no test in the corpus. A picture or a film of the event, or a tow test of the
  elevator, can answer it.
