# The checks of the POC craft

Design: `docs/superpowers/specs/2026-12-21-poc-craft-design.md`. Plan:
`docs/superpowers/plans/2026-12-21-poc-craft.md`. Each section holds the results of one task of
the plan. Each number comes from a log or from a table file that the section names.

The craft: `vessels/poc/poc.py`. It is the full POC: a front foil with 2 flaps and 2 struts,
2 aft units (elevator and rudder), 2 propellers and 2 pods. The source is the Gomboc project at
commit `4be11b2`, beam C, date 2026-12-21.

## 1. The section tables

The craft uses `hs.Solve(tables="kept")`. Its solve reads the drag tables from a store. The store
of the POC is `~/claude-scratch/stores/xfoil/poc` (`HS_STORE_POC`). It held one table before
this task: the table of the old section B (key `b138a94c547b9ebe`). That table stays. It is not a
table of the full craft.

Steps (README, "The drag tables step"):
1. `hs.tables_needed(craft, solve, store=hs.Store(<store>))` gave 4 jobs.
2. Each job was written alone with `write_jobs`, and the field `store` of the file was set to the
   store of the POC. The 4 files and their logs are in
   `~/claude-scratch/2026-12-21/poc-craft/tables/` (`job<n>-<key>.json`, `job<n>-<key>.log`,
   `progress.log`).
3. One job at a time: `systemd-run --user --scope -q -p MemoryMax=16G -p MemorySwapMax=0 pixi run -e tables make-tables <jobs file>`.
   XFOIL 6.99 and `cc` were on the machine.

The tables hold NeuralFoil 0.3.3 (size xlarge) values for lift, drag and moment. The table of the
flapped section also holds the hinge moment from XFOIL (`scripts/xfoil_hinge.py`). All 4 tables
use `n_crit` 9 and a trip at x/c 0.05, and an incidence axis of -16 to 20 deg in 73 steps (0.5
deg).

| Section | Key | Parts | Hinge x/c | Flap range | Reynolds range | Reynolds nodes | Make time |
|---|---|---|---|---|---|---|---|
| `POC_main_260723` | `ab3d29d070b9db0b` | `front_foil` | 0.6391 | -9 to 15 deg, 6 nodes | 2.097e6 to 1.995e7 | 7 | 4 s |
| `StrutSec` | `bb95c3d79c565093` | `front_strut_port`, `front_strut_stbd` | no flap | none | 2.966e6 to 1.678e7 | 6 | 1 s |
| `RudderSec` | `47bcc1a857b58ab4` | `rudder_stbd`, `rudder_port` | no flap | none | 1.763e6 to 1.411e7 | 7 | 1 s |
| `minipoc_aft_elev_v3_root_top` | `3641f46e910ac018` | `elevator_stbd`, `elevator_port` | no flap | none | 1.049e6 to 9.976e6 | 7 | 4 s |

Source of each row: the job line of `hs.tables_needed` and the log of its job. The times are
those of `progress.log` (wall time of the command, with the start of pixi). The flap nodes of
the main section are -9.00, -4.20, 0.60, 5.40, 10.20 and 15.00 deg (file `ab3d29d070b9db0b.npz`).

Reynolds range against the band. The chords are 0.15 to 0.90 m and the band is 7.7 to 18.0 m/s:
Reynolds numbers of about 1e6 to 1.4e7 (spec 6.7). The ranges that the tool gave are in the
table. Each range is a stated limit of its table: a point outside it has no table value. All
four ranges are of NeuralFoil and the grid of the maker (factor 2 to the power 0.25).
- The lowest Reynolds number of the table set is 1.049e6 (the elevator). It is the lowest of
  the set.
- The highest is 1.995e7 (the main section). It is above the 1.4e7 of the band estimate.
- The ranges come from the chords of the parts and the band of the solve (`table_jobs`). The
  document does not check them against a flight: the flight is in a later section.

The incidence range of all four tables is -16 to 20 deg. This range is given by the maker, not by
a run of XFOIL.

Confidence of NeuralFoil (the field `confidence` of the table; the minimum over the whole table,
free and tripped): `ab3d29d070b9db0b` 0.0004, `bb95c3d79c565093` 0.034, `47bcc1a857b58ab4` 0.007,
`3641f46e910ac018` 0.511. A low value is at the ends of the incidence axis, at the
flap ends or at the Reynolds ends; this document does not map them.

### 1.1 Points with no convergence

NeuralFoil gives a value at each node of the 3 tables with no flap and of the lift, drag and
moment of the flapped table (no NaN in `cl`, `cd`, `cm`, `confidence` of the 4 files). The
points of XFOIL are the hinge moment of the main section only.

Log of the main section: `42 of 42 sweeps ended by a kill {'failed': 1, 'nan': 60}`. The table
has `ch` and `ch_cl` on 6 flap nodes, 7 Reynolds nodes and 73 incidences: 3066 cells. After the
hinge step:
- 12 holes were filled by the maker (`ch_filled` 12), 0 cells are empty (`ch_empty` 0).
- 835 of 3066 cells (27 %) have no value (NaN in `ch` and `ch_cl`): XFOIL gave no converged
  point there, and the maker did not fill them.
- Largest `|ch_cl - cl|`: 0.0130 within 5 deg at the flap node nearest 0 (`ch_cl_gap` 0.01303);
  0.1111 over the whole table at flap 15 deg, Re 1.371e7, incidence 2 deg.

The cells with no value, by flap node (of 511 each): -9.00 deg 151, -4.20 deg 112, 0.60 deg 145,
5.40 deg 131, 10.20 deg 134, 15.00 deg 162. By Reynolds node (of 438 each, 2.097e6 first): 111,
116, 120, 111, 124, 125, 128.

The incidence band where each flap node has a hinge value at all Reynolds numbers (file
`ab3d29d070b9db0b.npz`):

| Flap node | Incidence with a value at all 7 Reynolds nodes | Incidence with a value at one node or more |
|---|---|---|
| -9.00 deg | -9.5 to 15.0 deg | -11.0 to 15.5 deg |
| -4.20 deg | -6.5 to 14.0 deg | -13.5 to 20.0 deg |
| 0.60 deg | -13.0 to 12.0 deg | -13.5 to 13.0 deg |
| 5.40 deg | -16.0 to 10.0 deg | -16.0 to 11.0 deg |
| 10.20 deg | -16.0 to 10.0 deg | -16.0 to 11.0 deg |
| 15.00 deg | -16.0 to 8.0 deg | -16.0 to 9.0 deg |

(The first and last values of the incidence of the cells with a value; a cell with no value can be
inside the range.) The hinge moment is a limit of the table outside these bands: the table gives
no hinge value there. The bands are a stated limit; this document makes no claim on how a flight uses a cell with no value. The 3 tables with no flap have no hinge.

Table with no hinge and no XFOIL point: `StrutSec`, `RudderSec` and
`minipoc_aft_elev_v3_root_top` have 0 XFOIL points. Their count of points with no convergence
is 0 by this definition.

### 1.2 The check

Run `~/claude-scratch/2026-12-21/poc-craft/tables/check.py`, log `check.log`, with the 3 stores in
the environment (`HS_STORE`, `HS_STORE_SIFLY`, `HS_STORE_POC`):

- `hs.tables_needed(craft, solve, store=hs.Store(<store of the POC>))` gives `()`: no job.
- `hs.build(craft, hs.mesh(craft, solve), solve, store=hs.Store(<store of the POC>))` with
  `tables="kept"` works. Mesh time 0.15 s, build time 2.24 s (one run, warm file cache; the time
  is not a gate).
- The mesh gives 4 notes, all of one kind: the joint of two elements is inside its declared
  tolerance (rule 2 of the spec): `front_foil` 2 joints (leading edges 0.000129 m apart, chords
  0.00052 m apart, `joint_gap_m` 0.001 m, `joint_angle_deg` 0) and the two elevators 1 joint
  each (leading edges 1.26e-05 m apart, 0.0304 deg, `joint_gap_m` 2e-05 m, `joint_angle_deg`
  0.05). The build gives no other note and no health line (a health line comes in a march, not
  in the build).
