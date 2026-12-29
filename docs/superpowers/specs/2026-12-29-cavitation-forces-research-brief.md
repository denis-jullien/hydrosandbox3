# Research brief: forces on a flapped hydrofoil section after cavitation starts

Date: 2026-12-29. Status: draft. This brief is complete by itself. The reader does not need our code.

## 1. The question

**How do lift, drag and moment of a thick, cambered hydrofoil section with a trailing-edge flap change when it cavitates, at a cavitation number K of 0.5 to 1.4?**

We need a rule or a table that we can use for a section that was not in the test. We also need its error.

`K = (p - p_v) / (1/2 rho U^2)`: `p` is the static pressure at the depth of the foil, `p_v` the vapour pressure, `U` the speed. Some sources write sigma.

## 2. Use

A time simulator of foiling boats. It has strips along the span. Each strip reads lift, drag and moment from a table (incidence, flap, Reynolds number). The table has no cavitation now.
The simulator tests flight controllers, so it must show the loss of lift, the rise of drag and the loss of flap effect at the correct speed.

**Conditions:**

| Boat, foil | Depth | Speed and K | Reynolds number |
|---|---|---|---|
| Large boat, main foil | 0.5 m | 25 kt: 1.23. 30 kt: 0.86. 35 kt: 0.63 | about 6.5e6 |
| Small boat, front foil | 0.3 m | 8 m/s: 3.13. 10 m/s: 2.00. 12 m/s: 1.39 | about 0.7e6 |

**Sections:**

| Section | Thickness | Camber | Flap |
|---|---|---|---|
| Large boat, main foil | 14.4 % | 2.55 % | Hinge at 0.65 chord, plain, **open gap** |
| Small boat, front foil | 16.0 % | 2.79 % | Hinge at about 0.6 chord, plain, **open gap** |
| Elevators | 17.5 % | 1.21 % | None |
| Rudders and struts | 17.8 % | 0 | None |

**Not in this brief:** air from the surface (ventilation), tip vortex cavitation, erosion, noise, sections made for full cavitation.

## 3. What is a good answer

| Quantity | Limit for a prediction |
|---|---|
| Lift, as a part of the lift without cavitation | 0.05 |
| Increase of drag | 20 %, or 0.005 where the increase is small |
| Change of moment coefficient | 0.015 |

These are the limits of our own checks. A rule with a larger error can be useful if the error is known. A rule with no test is not sufficient.

## 4. What the tests show

**4.1 No single curve fits all sections.** We divided K by the lift coefficient without cavitation. This scaling is our trial. It is not from a source. The table gives the part of the lift that stays:

| K / lift without cavitation | NACA 4412, 4 and 8 deg | NACA 66(1)-012, 6 and 8 deg |
|---|---|---|
| 0.5 | 0.44 and 0.51 | - and 0.21 |
| 0.7 | 0.71 and 0.73 | 0.30 and 0.42 |
| 0.9 | 0.94 and 0.89 | 0.53 and - |

One section at two angles: about 0.12 or less between the two values. Two sections: a factor of about 2.

**4.2 A section with a flap was tested in cavitating flow.** NACA 64A309 (9 % thick), plain sealed flap, 25 % chord, Reynolds number 2.4e6, 0 deg incidence. Test: Baloga 1979. We have only two lift plots of it, in a handbook (Grumman, Fig. 3.3.5-1 and 3.3.5-2). Values read by eye:

| Flap | Lift with no cavitation | K 0.90 | K 0.53 | K 0.33 | K 0.22 |
|---|---|---|---|---|---|
| 0 deg | 0.235 | 0.235 | 0.235 | 0.235 | 0.12 |
| 2.5 deg | 0.375 | 0.375 | 0.375 | 0.33 | 0.115 |
| 7.5 deg | 0.685 | 0.70 | 0.68 | 0.355 | 0.18 |
| 10 deg | 0.83 | 0.86 | 0.72 | 0.395 | 0.21 |

- **At K 0.53 this section keeps 87 % of its lift with 10 deg of flap, and all of it with 7.5 deg.** Our large boat is at K 0.63 at 35 kt.
- Our calculation for the large boat finds the first cavitation at the flap hinge much earlier (flap 5.4 deg: at each lift at K 0.86).
  The first cavitation and the loss of lift can thus be far apart. The handbook also says that the first effect on lift does not agree with the start of cavitation and "is not predictable".
- This section is thinner than ours, has a smaller flap and has no gap. We do not know if ours behaves the same.

**4.3 The steady range has a gap.** A cavity of about 0.75 to 1.33 chord moves strongly. Forces there are means of a shaking flow. The drag has its maximum near this state.

## 5. What we tried

| Method | Result |
|---|---|
| 2-D unsteady CFD (OpenFOAM, Schnerr-Sauer cavitation model), NACA 4412 | 8 points. Lift too low and drag too high at all of them. Mesh, time step, number of nuclei and surface tension do not explain it: the lift is still about 20 % too low at K 0.66 |
| Panel method, cavity longer than 1.33 chord | Lift error up to 0.07, drag 5 to 22 % too high, same angle as the test. Two sections. Applies at K below about 0.4 to 0.5 |
| Panel method with boundary layer, cavity on the foil | With start and length of the cavity from the test: K good, lift within 7 %, **drag 39 to 45 % too low**. With only K given: no result at 6 of 6 points, because the start of the cavity is not known |
| Lowest pressure from XFOIL as the start of cavitation | 12 of 23 groups are more than 0.15 in K from the test (NACA 4412). NACA 66(1)-012: 3 of 5 |

## 6. Research questions, most important first

**Q1. Force tests with a flap in cavitating flow.** Which tests give lift, drag and moment against K for a section with a trailing-edge flap?
Done when: the tables or plots of Baloga 1979 are found, and each other test of this type is listed with section, flap, gap, Reynolds number and range of K.

**Q2. Force tests on thick sections.** Which tests give the same for sections of 12 to 18 % thickness with camber, at K 0.4 to 1.5?
Done when: we have at least three more sections, or a clear statement that they do not exist.

**Q3. A rule from one section to another.** Is there a published rule for the K at which lift falls, and for the loss after it, from shape or pressure distribution? Look also at propeller sections, pump blades, rudders and tidal turbines.
Done when: a rule is found with a check on a section that was not used to make it, or none is found in these four fields.

**Q4. The loss at the end of the cavity.** Which measurement or law gives the momentum loss (or drag) where a cavity closes on the foil?
Known: Villeneuve 1993 measured the layer behind the cavity on a foil 4 % thick. The momentum thickness is 15 to 30 % above his code just behind the cavity, and equal to it from 0.6 chord on. A rule "extra drag = constant times K times length" is right for one foil (Brewer 1995) and wrong for the NACA 66(1)-012 (3 of 15 points): the incidence has an effect.
Done when: we have a law with its test, or measured boundary layers behind a cavity.

**Q5. Where the cavity starts on a smooth, round nose and at a flap hinge.** Which rule gives the start when K is known? What does an open hinge gap change?
Known: laminar separation is one rule (Franc and Michel 1985). It gave results at only 2 of 6 points for the NACA 4412 in our method.

**Q6. CFD with proved forces.** Which published 2-D or 3-D CFD agrees with measured lift **and** drag at K 0.5 to 1.4, on a section that it was not adjusted to? Which model, mesh and cost?

**Q7. Our own test.** What does it cost to test our section with its flap in a cavitation tunnel? Mohammed Arab 2022 used 3-D printed foils in the tunnel of the French naval academy (IRENav), with a force balance, at a Reynolds number of 1e6.
What can logs of a boat at 30 to 35 kt give, and which sensors are necessary?

## 7. Leads

**To get (we do not have the full text):**

| Source | Reason | State |
|---|---|---|
| Baloga, P. (1979). *Flapped hydrofoil tests: water tunnel tests of the NACA 64A-309 foil section fitted with an adjustable flap in fully-wetted and cavitating flows.* Caltech, GALCIT report HSWT 1131. NASA STAR number N79-33439, from its ADS code. **AD-A075969** | Q1: lift, drag and moment with a flap. **The most important one** | **Found and read, 2026-12-29:** archive.org, 84 pages, with tables. In our corpus as `baloga1979`. See section 12 |
| Jones, E. A. and MacKay, M. (1979). *Water tunnel tests on a NACA 16-309 section equipped with a simple, sealed flap.* DREA Technical Memorandum 79/C, AD-A080617 | Q1. **Found and read, 2026-12-29.** Lift and moment in cavitating flow. This brief said before that its forces are for flow with no cavitation only: that was wrong. See section 11 | archive.org, 66 pages |
| Grumman, *Hydrofoil Design Criteria and Specifications*, Volume IIA, **pages 3.3.8-89 to the end** | Q1. The contents list names lift, moment and drag of the flapped 64A309 (3.3.8.6), six "Cavitation Effects" plots at fixed incidence and flap (Fig. 3.3.8.6-26 to -31) and flap drag (3.3.9.4). **As important as Baloga 1979, and it uses his data** | Our file (foils.org number 71193, 316 pages) stops at page 3.3.8-88. The rest is not in the files 71186 (Volume III, control), 71190 (Volume IIB, first half) or 71191 (Volume I, general). The site refuses programs: a person must look |
| The same work, **Volume IIB, from Fig. 3.5.8 on** (1984) | Its contents list names foil cavitation (3.8), ventilation of struts and foils (3.9) and a figure "Cavitation Drag" (4.1.1.1-2). The text of 3.5.8 says that the front foil of the boat SHIMRIT had "substantial" cavitation above a lift coefficient of 0.35: lift measured at full scale, Fig. 3.5.8-16 | Our file (71190, 98 pages) stops at page 3.5-50, before the figures of 3.5.8 |
| The same work, **Volume II** (the rules that IIA and IIB support; foils.org 71213, 93 pages) | **Read, 2026-12-29. No forces in cavitating flow and no test data.** It gives rules for where the lift curve stops being straight (3.3.5, 3.8): not the first vapour, but the vapour pressure at a fixed place on the chord. Foil with incidence control: upper surface at 15 % chord, lower surface at 0.5 % chord, and the worst place at mid-chord. Foil with a flap: upper surface 5 % chord in front of the hinge, in place of the 15 % station. IIA 3.3.5.1 says that this boundary is found by test and "is not predictable"; the reason for 15 % must be in IIB 3.8, which we do not have. It asks for no cavitation test of a flap. Its drag equation (3.3.9-1) is for wet flow, and it says that no water data support it | Not tested by us. The lift curves of `kermeen1956` and `kermeen1956a` can test the 15 % rule; Jones and MacKay 1979 and the two plots of the 64A309 can test the hinge rule |

**Open, found on 2026-12-29, not yet evaluated:**

| Source | Content |
|---|---|
| Layne (1976), DTNSRDC SPD-326-07, AD-A032272 | Q1: 3-D foils, NACA 16-309 and 64A309, flap up to 17.5 deg, incidence up to 12 deg, lift and drag against speed. The flap effect falls with speed at large flap angles. Depth is one chord, so the surface has an effect |
| Baloga (1982), Caltech HSWT 1139 | NACA 66 (modified) and YS-920, smooth and rough. Tables of lift, drag and moment. Most points are near the start of cavitation, few are far below it |
| Caltech HSWT 1142 (1987) | NACA 66 (modified), 0 to 6 deg, smooth and rough nose. Forces and pressure at 13 points, down to cavitating flow |
| Wade (1964), Caltech E-79-6 | Section with a flat lower side. Lift, drag and moment against K, and cavity length |
| Wade (1965), Caltech E-133.3 | Q5: flat plate with full cavity, 20 % flap, hinge gap up to 10 % of the chord. A gap lowers lift and moment at 20 deg of flap. Drag does not change |

**Read already, do not search again:** Villeneuve 1993, Kermeen 1956 (47-5 and 47-7), Kinnas and Fine 1993, Fine 1992, Brewer 1995, Brewer and Kinnas 1997, Krishnaswamy 2000, Kinnas 2003, Sun 2008 (UT Austin 08-2: no search for the cavity start in 2-D),
Pellone 2000, Vaz 2005, Shen and Dimotakis 1989, Srivastava 2024, Ji 2013, Vernengo 2017, Brennen 2014, Mohammed Arab 2022 (start of cavitation only), the Grumman hydrofoil handbook.

## 8. Rules for the research

1. Give author, year, title, page, and figure or table number for each number.
2. Keep measured and calculated values apart. Say which one each number is.
3. For each test give: section, chord, flap, gap, Reynolds number, roughness, wall correction, and which pressure defines K (vapour or measured in the cavity). The two differ.
4. Say when a flow is not steady, and if the forces are means.
5. If the full text was not read, say so. An abstract is a lead, not a source.
6. Do not fill a gap with an estimate. "Not found", with the places searched, is a good result.
7. Do not go around a site that refuses automatic reading. List the document, and a person will get it.

## 9. What to deliver

1. A table of all force tests found, with the items of rule 3 and the range of K.
2. One short answer for each question: found, partly found or not found, with sources.
3. The files, or the exact place to get them.
4. The three best next steps, with reasons.

## 10. What we do with the answer

| Result | Next step |
|---|---|
| Q1 gives Baloga 1979 | Read the values. Check first if one rule fits the 4412, the 66(1)-012 and the flapped 64A309, with one section kept out of the fit |
| Q3 gives a tested rule | Check it on our data, then use it with its error |
| Q4 and Q5 give laws | Add them to our panel method. Repeat the same gates, with the same limits |
| Q6 gives a proved CFD method | Repeat its case first, then our section with its flap |
| Nothing for Q1 to Q6 | Q7: test our own section. Until then the simulator shows the margin and a warning, and no force |

## 11. Answer received, and our first check (2026-12-29)

Denis supplied a research report. Its short answer: no published rule moves the forces from one section to another; no test has a flap with an open gap; Baloga 1979 is not available online; one new test with a flap is open, Jones and MacKay 1979.

**We read Jones and MacKay 1979 ourselves. The report describes it correctly:**

- NACA 16-309, 9 % thick, sealed flap of 25 % chord, chord 6 in, Reynolds number 2.49e6. K 2.04, 1.26, 0.90, 0.53, 0.33, 0.22. Flap -10 to 10 deg, incidence about -4 to 4 deg. Plots only, no tables.
- Lift +/-0.0035 and moment +/-0.0051 (estimate of the tunnel). No wall correction. **The authors do not trust the drag** (section 5 and 7 of the source).
- The large loss of lift comes when the cavity from the hinge or mid-chord goes past the trailing edge, not at the start of cavitation (sections 6.2 and 7).
- With the cavity past mid-chord, peaks of force were 2 to 4 times the steady value (section 4). A table of means does not show this.

**Seen in Fig. 11 (0 deg incidence), not in the report:** where the lift falls, the curves for flap 2.5 to 10 deg come together. The lift then depends on K and very little on the flap. Lift coefficient divided by K there, values read by eye:

| Section | K 0.22 | K 0.33 | K 0.53 |
|---|---|---|---|
| NACA 16-309, flap 5 to 10 deg | 0.64 to 0.82 | 0.85 to 1.03 | 1.08 to 1.19 |
| NACA 64A309, flap 7.5 and 10 deg | 0.82, 0.95 | 1.08, 1.20 | 1.36 (10 deg only) |

From the table of 4.1 the same number is 0.88 to 1.04 for the NACA 4412 and 0.42 to 0.60 for the symmetric NACA 66(1)-012. For the 64A309 at K 0.22 with flap 0 and 2.5 deg it is 0.55 and 0.52.

**Hypothesis. Tested on 2026-12-29: a miss** (design, section 15.5; scripts/lift_ceiling.py). A ceiling for the lift. The upper side cannot have a pressure below the vapour pressure, so the lift coefficient is at most about K plus the mean pressure coefficient of the lower side. That side stays wet, and a wet calculation can give its pressure.
It would explain why camber and flap help and a symmetric section is worse. We saw it after we looked at the data. Thus the rule and its limits must be written down before the test, and all four sections must be in the test.
It says nothing about drag.

**Not checked by us:** all other sources of the report. Many are abstracts or second-hand (marked A and S there). Its explanation of our CFD error (loss of energy in the mixture model, Suzuki and Kato 2013) comes from an abstract.

## 12. Baloga 1979 is found and tested (2026-12-29)

The research report said that it is not online. That is wrong: it is AD-A075969 on archive.org. Its Table III has lift, drag, moment and the place of the cavity for 37 pairs of incidence and flap. We typed it (`cfd/hydrosandbox_cfd/baloga.py`).

We then did the first step of section 10. **One rule for the four sections is a miss**, for lift, drag and moment (design, section 18.5). In one section the curves come together much better, but we saw that after the result.
So Q3 stays open, and Q2 (thick sections) and Q6 (a proved CFD method) are now the most important ones. Q6 has a test case with a flap now.
