# Rulings of the baseline

The keys that `--remove` deleted from or `--change` wrote again in `typed_crafts.json`, with the ruling of each run (`tests/baseline/update.py`). A change section has one line `- digest <craft>: <hex>` for each craft that changed (`update.digest`).

## 2026-12-02: rectangular

- prefixes: `sim/order`, `sim/limits/flap`, `sim/time_constant/flap`, `captive/moved`
- keys removed: 40
- ruling: T19: a validation wing with no flap has no command (the servo `flap` drove nothing; each captive/moved key was equal to its captive/plain twin)

## 2026-12-02: elliptic

- prefixes: `sim/order`, `sim/limits/flap`, `sim/time_constant/flap`, `captive/moved`
- keys removed: 40
- ruling: T19: a validation wing with no flap has no command (the servo `flap` drove nothing; each captive/moved key was equal to its captive/plain twin)

## 2026-12-03: tilted_propeller

- prefixes: `sim/actuator_limits`
- keys removed: 8
- ruling: F3 of stage 2: keyed again by neutral names

## 2026-12-03: defined_minipoc

- prefixes: `*`
- keys removed: 1347
- ruling: W4 (stage 3 plan, Task 9): vessels/minipoc/define.py is deleted (the craft file vessels/minipoc/minipoc.py is the craft; baseline craft file_minipoc); its craft defined_minipoc goes whole

## 2026-12-03: defined_kitefoil

- prefixes: `*`
- keys removed: 580
- ruling: W4 (stage 3 plan, Task 9): vessels/kitefoil/define.py and its CAD binding are deleted (the craft file vessels/kitefoil/kitefoil.py is the craft, a solid craft at the CAD origin; baseline craft file_kitefoil); its craft defined_kitefoil goes whole

## 2026-12-03: saved_minipoc

- prefixes: `import`, `mesh/gate/source_position`, `describe/import_report`
- keys removed: 140
- ruling: W4 (stage 3 plan, Task 9): the import report (hs.ImportReport, PartDeviation, mesh/import_report.py) and the gate source_position (mesh/position.py) are deleted, and the import_report.json of the frozen fixture with them (design 6.1: the check of the distance of a part to its source and the import report go; the solid kind has its gate source_distance): the import/* keys, the source_position gate rows and the describe rows of the import report of saved_minipoc go

## 2026-12-03: saved_kitefoil

- prefixes: `import`, `mesh/gate/source_position`, `describe/import_report`
- keys removed: 61
- ruling: W4 (stage 3 plan, Task 9): the import report (hs.ImportReport, PartDeviation, mesh/import_report.py) and the gate source_position (mesh/position.py) are deleted, and the import_report.json of the frozen fixture with them (design 6.1: the check of the distance of a part to its source and the import report go; the solid kind has its gate source_distance): the import/* keys, the source_position gate rows and the describe rows of the import report of saved_kitefoil go

## 2026-12-03: elliptic, hard_part, mass_on_joint, rectangular, reference_boat, small_reference_boat, tee, tilted_propeller, tip_plates, twin_elevators, two_masses, user_boat

- prefixes: `describe/import_report`
- keys removed: 12 (one null row of each craft; in the net diff of Task 9b)
- ruling: W4 (stage 3 plan, Task 9): the describe rows of the import report go with the import report. They went by `--update describe/import_report` of the free family `describe` (log `rec/update_describe.log` of Task 9b: gone 14, outside the prefix changed 0, new 0, gone 0), not by `--remove`; this record is written by hand in the fix round of Task 9b. The other 2 of the 14 were the null rows of file_minipoc and file_kitefoil, added and removed inside Task 9b (not in its net diff)

## 2026-12-04: mass_on_joint

- prefixes: `sim/trim`, `sim/advance`
- keys removed: 378
- ruling: the owner's decision of 2026-12-04, the test diet: the reference-engine flight keys of this craft are removed; its Warp keys and all its other keys stay; the reference engine keeps the flight of the reference boat (reference_boat sim/trim, sim/advance)
- note (2026-12-04, written after the remove): on the day of the remove this craft had no Warp keys. Its Warp trim, Jacobian and linear keys were added in 3cb8b52, and its Warp march (sim/warp/advance, 315 keys: the removed march on Warp) in bc937d9

## 2026-12-04: user_boat

- prefixes: `sim/trim`, `sim/advance`
- keys removed: 348
- ruling: the owner's decision of 2026-12-04, the test diet: the reference-engine flight keys of this craft are removed; its Warp keys and all its other keys stay; the reference engine keeps the flight of the reference boat (reference_boat sim/trim, sim/advance)
- note (2026-12-04, written after the remove): its Warp march (sim/warp/advance, 290 keys: the removed march on Warp) was added in bc937d9

## 2026-12-04: reference_boat

- prefixes: `sim/viscous`
- keys removed: 378
- ruling: the owner's decision of 2026-12-04, the test diet: the reference-engine viscous flight keys of this craft (sim/viscous) are removed; its Warp keys, its reference flight keys (sim/trim, sim/advance) and all its other keys stay; the reference engine keeps the flight of the reference boat

## 2026-12-07: file_minipoc

- prefixes: `*`
- keys removed: 1225
- ruling: B1 (design 2026-12-07-craft-decisions): the MiniPOC craft file takes three Gomboc values (yaw +-15 deg, 116.7 rev/s, wake fraction 0.09); 19 frozen keys change (6 sim/limits, 13 sim/warp/trim: trimmed shaft 39.870 -> 36.530 rev/s); the craft comes back as file_minipoc_gomboc

## 2026-12-08: file_minipoc_gomboc, mass_on_joint, reference_boat, saved_kitefoil, saved_minipoc, user_boat

- kind: change
- prefixes: `sim/warp`
- keys changed: 1142
- digest file_minipoc_gomboc: c4bdf795943deb676da028d5dc86910c96c2e66a3869ed265c18d9df43b5b35d
- digest mass_on_joint: 6f63d6c73c47d006df2f1f17aef3eadbba09677527aab257e3de6b314a22ee88
- digest reference_boat: 800ec114459987f4b00050f1d5618642189c0f9884a0bf4d41f188c321f06671
- digest saved_kitefoil: 08fd6c417266e4217652526a2145403bd2ce0bd03f8f2e1fd3fbaad79d3eb204
- digest saved_minipoc: a14ddff2e4a4c18428c107cd42fe653debe0184507bb8cef4ae98ce64af56a73
- digest user_boat: 5f7df8b546a42debd65a71b289e590431abd3ac5931f4e7eb235a21d1b01d651
- ruling: K1 and H3 of the step-time design (wake sum by segment, exact; host arithmetic, same bits in its own check): last bits of the Warp flow; largest change rel 5.3e-05 of the largest value of its group (user_boat sim/warp/advance/step1/joint_load/pitch/flow_nm), Jacobian matrix rel 2.7e-05, sorted eigenvalues abs 1.3e-04, part loads abs 5.5e-04 N; near-zero values: lateral loads of a symmetric craft up to 3.2e-07 N m abs, trim residual rows up to 3.1e-04 N abs; the Jacobian spread (the matrix at h minus the matrix at 2 h) up to rel 1.1, the settle step counts by 1 to 14 steps; record docs/validation/step_time.md; Denis 2026-12-07 route a
- note (2026-12-08, written by hand after the change): the first text of the ruling line gave 3.2e-07 abs for the trim residual rows too; they change by up to 3.1e-04 N (mass_on_joint `sim/warp/trim/row/force_z`, old value 4.1e-04 N)
- note (2026-12-08, written after the change by the fix wave of the final review): the digest lines were not written by the change; the fix wave computed them with `update.digest` from `typed_crafts.json` of commit ae9c327 (no change of the file since then)

## 2026-12-08: hard_part, reference_boat, saved_kitefoil, saved_minipoc, user_boat

- kind: change
- prefixes: `captive/tables`, `sim/result`, `sim/warp`
- keys changed: 633
- digest hard_part: f5145518b75e12eb858bee3780ac4ab422fb4afddfec7b894aad1a518df012f1
- digest reference_boat: f0a31e90a1bc78a12dde850df937c62ef44b431d829bb952e68ffccaed313f7c
- digest saved_kitefoil: 47056cbc1a76c0d0a8dd96882a860bad92398c68399d4fcdd67a2bff3238d438
- digest saved_minipoc: 145252dccf5ef67ca238fca87192843b56c682a8f4a585d1ed597bbbfc199747
- digest user_boat: 751a45820c1b342465040c33f74d980307236b5425b2a7500f24dcb51e823258
- ruling: lift corrections design D1: lift=factors default with tables (part A, Denis 2026-12-08; the adapter passes lift as the simulator does, ruling R10 of its plan); keys changed: reference_boat 87, user_boat 13, saved_minipoc 511 (138 reference engine, 373 sim/warp/viscous), saved_kitefoil 12, hard_part 10; no craft with no tables changes and the reference flight of reference_boat does not change; MiniPOC Warp viscous trim: pitch -2.750 -> -2.111 deg, rake 1.963 -> 1.550 deg, shaft 56.06 -> 55.99 rev/s, steps 329 -> 322; the other keys are array digests; prefix sim/warp, not sim/warp/viscous, so that the digest of saved_minipoc also covers the keys of the step-time change
