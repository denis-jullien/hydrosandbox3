# The wave part of the free surface in unsteady motion

Date: 2026-12-31. This page gives the error of a stated limit of the free-surface design (section
12, health line `WAVE_UNSTEADY`). No code changes.

## The limit

The free surface has two parts: the image and the wave part. The wave part comes from the steady
theory (Kelvin-Havelock, `morch1992`). A march multiplies it with the circulation of now. But the
real water has a memory: the waves at the elevator come from the circulation that the front foil had
before.

## The exact linear theory

The trailing sheet of a foil is a sheet of vertical dipoles that stays in the water. Each dipole
makes waves from the moment when the foil leaves it there. The term of the memory is
`-2 (1 - cos(sqrt(g k) t))` under the integral over the wave number k, with `t` the age of the dipole
(`walree1999` eq. 4.35, the transient Green's function).

Check: for a constant circulation this theory gives the wave table of the simulator. The downwash
behind an elliptic foil agrees within 2.5 % at five conditions (the tandem foils below, the MiniPOC at
4.5 and 6 m/s, the POC at 9 and 14 m/s).

The effect of a foil on itself is small: its wave part is 0.1 (chord Froude number 7.3) to 0.4 (4.2)
of its image part.

## Tandem foils of van Walree in heave (measured)

`walree1999` fig. 5.34a and 5.35: two foils, 25 chords apart, chord Froude number 7.31. The lift of
the aft foil for a vertical speed, against the measured value:

| reduced frequency | now | delay | full memory | method of `walree1999` |
|---|---|---|---|---|
| 0.0128 | +4 % | 0 % | 0 % | -5 % |
| 0.0385 | +16 % | -5 % | -7 % | -2 % |
| 0.0510 | +19 % | -5 % | -9 % | +3 % |
| 0.0768 | +17 % | -4 % | -9 % | +5 % |
| 0.1025 | -10 % | -16 % | -13 % | -1 % |

- "now": the simulator as it is.
- "delay": the wave part of a source uses the circulation of the time when the water passed it
  (distance / speed). `walree1999` gives this form, from Kaplan (1955).
- "full memory": the exact linear theory in the solver, for the last 600 time steps (75 chords).

The geometry comes from a drawing with no dimensions, and the struts are left out. So do not read
differences below about 5 %.

## The boats

The same trial with the MiniPOC and the POC (heave at constant speed). The table gives the difference
of the lift of the two elevators from the full memory, as a vector (size and phase):

| boat | speed | 0.25 Hz | 0.5 Hz | 1 Hz | 2 Hz |
|---|---|---|---|---|---|
| MiniPOC, now | 4.5 m/s | 4 % | 6 % | 7 % | 7 % |
| MiniPOC, now | 6 m/s | 3 % | 4 % | 4 % | 4 % |
| MiniPOC, delay | 6 m/s | 3 % | 4 % | 5 % | 4 % |
| POC, now | 9 m/s | 9 % | 11 % | 9 % | 4 % |
| POC, now | 14 m/s | 4 % | 5 % | 5 % | 7 % |
| POC, delay | 14 m/s | 4 % | 5 % | 4 % | 7 % |

The elevators are 7 to 8 chords behind the front foil. At that place the steady wave part is almost
zero, so a delay of it changes almost nothing.

With the delay, the eight flights with the controller (take-off, sea, landing, crash; two boats) keep
the take-off time and the depth of the crash. The height changes by 9 mm at most, the pitch by 0.11
degrees at most.

## Result

- The error of the limit is 3 to 7 % of the oscillating lift of the elevators, and up to 11 % for the
  POC near the take-off speed.
- The delay is not in the simulator: it repairs foils that are far apart, not our boats.
- The full memory is not in the simulator: the trial kept 400 to 500 MB of influence values for one
  speed and one height. A version for flight needs a design of its own.
- A craft with foils more than about 20 chords apart needs one of the two.

Not explained: in head waves the aft foil of the tandem test has 30 % less lift than measured, with
each of the three forms. The aft foil alone has 0.0236 where the pair is measured at 0.0323, so the
interaction does not explain it. The heave test does not show this difference. A steady lift on the
foils (2 and 4 degrees of incidence) makes the difference larger (-39 and -48 % at the lowest
frequency), so it is not the cause.

Scripts and patches: `~/claude-scratch/2026-12-31/explore/wal/` and `patches/`.
