# Air from a strut to its foil, and a fairing at the joint

Status: approach A approved by Denis on 2026-12-27 and built. Plan: `docs/superpowers/plans/2026-12-27-faired-strut-end.md`.

## 1. The question

When a strut has air down to its lower end, the model gives the air to one half of the foil: the half on the side of the
strut with the air. This had no source. Two questions: does the air go to the two halves, and does a fairing at the joint
stop it? The real MiniPOC has a fairing between the rudder and the elevator (Denis, 2026-12-27). Its craft file has none.

## 2. What the sources say

| Source | Test | Air on the foil |
|---|---|---|
| `duncan2023`, section 4.3, fig. 15 and 16 of the text | T-foil of a Waszp rudder, 13 % thick, up to 4.5 m/s, small yaw | From the strut to the tip, after some unstable tries. **The photos show one half only.** The text says "the whole foil horizontal" and does not name the other half. The front part of the chord stays wet |
| The same, with a bulb at the joint | The same strut | **No case of air on the foil**, 14 cases in all without the bulb (12 of them with a wire on the strut and a water spray together). It is not given how many runs with the bulb had the two. The cavity of the strut passes above the foil. The number of runs with the bulb is not given |
| `wetzel1965`, fig. 6 to 8 | Foil with a wedge strut with a blunt base at mid-span, no yaw, 3.7 to 5.5 m/s | **The two halves.** The strut ends in front of the trailing edge of the foil, so its base opens on the two halves |
| `faltinsen2005`, section 6.3.3 | Text on design, no data | One long foil on two struts: air along one strut puts air on the whole foil |
| `swales1974`, section 5.1 | Fence on a strut | The smallest hole in a fence removes its effect |

**This corrects the page.** `docs/validation/ventilation.md` said that `duncan2023` saw air on the whole foil. The photos
do not show that. The page is corrected with this design.

**Our joints are not that of `wetzel1965`.** From the craft files, with the lowest strip of the strut:

| Joint | Trailing edge of the strut, foil chords behind that of the foil | Part of the foil chord beside the strut |
|---|---|---|
| MiniPOC front struts | 0.39 | 43 % |
| MiniPOC rudders | 0.69 | 10 % |
| POC front struts | 0.56 | 21 % |
| POC rudders | 0.68 | 11 % |
| SiFly mast | 1.43 | 0 % |

So the wake of the strut opens behind the foil, not on it. Then only the air on one side of the strut is near the foil. This
is a deduction from the geometry; no test compares the two positions.

## 3. What it changes in a flight

Trial flights with a scratch script, one each: MiniPOC, 7.5 m/s, 20 deg/s, 0.28 m, no ballast. The user starts air on the
port rudder only, at 11 s. The turn command ends at 13 s.

| Air of the rudder goes to | Largest slip, 11 to 13 s, deg | Turn rate, deg/s | Least lift of the port elevator, N (38 before) | Units with air in the flight | |
|---|---|---|---|---|---|
| One half (the model) | 7.1 | 19.4 to 21.3 | 15 | 2 | turn held |
| The two halves | 21.8 | -6.5 to 30.4 | -8 | 10 | **turn lost** |
| No half (a fairing that stops it) | 5.1 | 19.4 to 20.9 | 37 | 1 | turn held, nearly no effect |

The choice of the rule decides if the turn is lost. So a rule without a source is a risk here.

## 4. Approaches

- **A. Keep one half, and let the craft file state a fairing at a joint, which stops the air. Recommended.** The photos of
  `duncan2023` agree with one half. The bulb of the same tests agrees with the stop. A craft with no statement gives the
  same results as now, each bit.
- **B. Give the air to the two halves.** Only `wetzel1965` shows it, for a strut with a blunt base that ends on the foil. None
  of our joints is like that. It makes the loss of the turn much stronger with no test for our geometry.
- **C. Give the air to the two halves only when the strut ends in front of the trailing edge of the foil.** It agrees with the two
  tests. But no boat of `vessels/` uses it, so it adds a rule with no use now. It can come later.

## 5. The proposed change (approach A)

1. A strut can state that a declared end has a fairing (`hs.Strut`, beside `ends_on`). It adds no shape, no drag and
   no lift: it is only a statement on the air path. The default is no fairing. The name is left to the plan.
2. `sim/ventilation.py`: a joint with a fairing gives no air from the strut to the foil. The rules of the tip do not change:
   air from a tip already stops at the strut.
3. `vessels/minipoc`: the two rudders get the statement, with Denis as the source. The front struts, the POC and the SiFly
   stay as they are until Denis says what is at their joints.
4. `docs/validation/ventilation.md`: the sources, the limits below, and the three flights again with the final code.

Checks: a test that a craft with no statement is equal in each bit; a test that a faired joint gives no air to the foil, and
that the tip of the same foil can still start; the saved craft document keeps the statement; the whole test suite one time.

## 6. Limits

- The bulb was tested at 4.5 m/s or less. At 7.5 m/s nothing is measured. The shape of our fairing is not known, and a
  small gap can let air pass (`swales1974`). So the statement says "stops all air", which can be too good.
- The user can still start air on an elevator half by hand to see the bad case.
- With air from a strut the front part of the chord stays wet in the photos. The model has air on the full chord, so it can take
  too much lift away.
- "One half" comes from photos of one test. The other half is not in the picture: it is not shown to be wet.
