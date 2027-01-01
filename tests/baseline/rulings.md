# Rulings of the baseline

The keys that `--remove` deleted from or `--change` wrote again in `typed_crafts.json`, with the ruling of each run (`tests/baseline/update.py`). A change section has one line `- digest <craft>: <hex>` for each craft that changed (`update.digest`). An add section (`- kind: add`) is the record of the keys that `--add` wrote, written by hand (the add mode writes no section); it excuses no key.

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

## 2026-12-09: file_minipoc_gomboc, mass_on_joint, reference_boat, small_reference_boat, user_boat

- kind: change
- prefixes: `captive`, `sim/result`, `sim/trim`, `sim/advance`, `sim/warp`
- keys changed: 1017
- digest file_minipoc_gomboc: 4d65bc347dc5e60b24ecc5cf7999ac7856daf0311a3db5d779f6b85adf9c4c14
- digest mass_on_joint: c836329f68c187684f59cdbcd2f279eef52073bed7849ba91e0def9cc859c4e3
- digest reference_boat: d531b7bbd5f6fb88f66c38fc818a6b36fcba48cc58e7756808365d04faebe6b4
- digest small_reference_boat: 09e6f1e3fe0db3173696ac678355cde16d281dec6e76f746d40508130cb11592
- digest user_boat: c1c133662bc9c9c9a05607ba6faf1e6215e2405c4c1bf88af3c4a67b6f6d98ab
- ruling: free-surface design D1 and D3 (Denis 2026-12-08; plan task 13): the default of hs.Solve.free_surface is "wave"; the five crafts with the default solve fly at the height of crafts.HEIGHTS (reference_boat, small_reference_boat, mass_on_joint 0.30 m; user_boat 0.45 m; file_minipoc_gomboc 0.15 m; no source: test ride heights), a captive or prescribed case at the pose of that height and the pitch atan2(heave, surge) (adapter.level_pitch); the coarse wave table (plan ruling P3); keys changed: reference_boat 370 (reference flight 186, sim/result 75), user_boat 261, mass_on_joint 252, file_minipoc_gomboc 88, small_reference_boat 46; 23 new keys (the height pin of each trim: flight/height, its role and straight_wake, one more order row, one more Jacobian column) went in by the add step of the same run before this change, 0 keys gone; no craft that sets "none" changes (tee, tip_plates, two_masses, twin_elevators, rectangular, elliptic, hard_part, tilted_propeller, file_kitefoil, saved_minipoc and saved_kitefoil by C4); reference boat trim at 6 m/s: pitch 1.076 -> 1.724 deg, thrust needed 13.12 -> 18.73 N, buoyancy 17.83 -> 13.95 N, steps 325 -> 265 (Warp the same to 1e-8 rad); MiniPOC Warp trim: pitch -3.663 -> -3.619 deg, buoyancy 40.19 -> 34.21 N; record docs/validation/free_surface.md
- note (2026-12-09, written by hand in the fix round of task 13): the change used two `update.apply` calls on one record run (`record.record_of(name, flight=True)` of the five crafts with the coarse table; drivers `tests/baseline/changes/record_changed.py` and `tests/baseline/changes/apply_change.py`, committed in the final fix wave): first the add mode with the old values of the old keys and the 23 new keys, then the change mode with the whole record. `record.py --change` cannot do this in one run: the change mode refuses a new key below its prefixes, and the add mode refuses an old key that differs

## 2026-12-10: file_minipoc_gomboc, mass_on_joint, reference_boat, small_reference_boat, user_boat

- kind: change
- prefixes: `captive`, `sim/result`, `sim/trim`, `sim/advance`, `sim/warp`
- keys changed: 802
- digest file_minipoc_gomboc: e9c983d56777cf783adbcee3be8f7085ea47a7f5b25423a314508de4efa50352
- digest mass_on_joint: c2dacce17fbc10a374706b0b57b5e39f1d45417280e5feb067042d20a5d9d54e
- digest reference_boat: fd84937a261fe9679aaaa441493368fb0613bbb53a676a497417cc5a97864844
- digest small_reference_boat: f1a8db41ce82211f63ba42fa22ce21e6f0ddc6c772ab30bc1de77d1b91e20a3e
- digest user_boat: b2bee489aef4496056eab255746e317491c08e63d7056fc09a1f9500212e6132
- ruling: stage 5 decisions (Denis 2026-12-09; design 19.40), one change for tasks 1 to 3: task 1 (rebuild of the preconditioner on a missed band) changes no key; task 2 (height state of the linear model, fossen2011 Eq. 2.23): sim/warp/linear a, b, eigenvalues of reference_boat, user_boat, mass_on_joint (9 keys) and the new key sim/warp/linear/states/8 of each (3 keys, added by the add step of the same run); task 3 (coarse wave table U_LOW_MS 2.0 m/s, key 560fd8295766): 793 wave keys; keys changed: reference_boat 308 (174 of them the reference flight sim/trim and sim/advance), mass_on_joint 211, user_boat 208, file_minipoc_gomboc 55, small_reference_boat 20; 0 keys gone; the union of the changed keys is the list of task 3 (631 keys, with the 12 linear keys) plus the 174 reference flight keys of reference_boat, no other key; no craft with none changes (the guard passes); reference boat trim at 6 m/s (reference engine): pitch 1.7242 -> 1.7243 deg, rake -0.869 -> -0.872 deg, thrust needed 18.735 -> 18.745 N, buoyancy 13.9533 N (no change at 5 digits); MiniPOC Warp trim (file_minipoc_gomboc): pitch -3.6185 deg (no change at 5 digits), rake 3.3471 -> 3.3469 deg, steps 339 -> 338; record docs/validation/free_surface.md

## 2026-12-10: file_minipoc_gomboc, mass_on_joint, reference_boat, saved_kitefoil, saved_minipoc, user_boat

- kind: change
- prefixes: `captive`, `sim/result`, `sim/trim`, `sim/advance`, `sim/warp`
- keys changed: 1156
- digest file_minipoc_gomboc: 94b424771bd94194a59539094052fa0daaf4c354ee0a8b9fe91aef153590228a
- digest mass_on_joint: 5903db72853e83e187e73acf3f490bb53a76502e1fa286d339d7b91dff63419e
- digest reference_boat: 5972857c08f70d82659033ce89572b00b6ead774fe5d3fc161c7b49d75f6481b
- digest saved_kitefoil: 2837adfa85d5d711ddcbe2f573c4a7dfb697abc864cba7dd4459e33fda8e2160
- digest saved_minipoc: 9f23c50f45e702029528e467b339113d473ddcdce1d01f1a6548f9000eb672bf
- digest user_boat: f73abbd78c77d5e49572c8fb9fd25ecd1ac7bf48c9e9bafcbb146f4ad0533ef2
- ruling: kernel joining (design 2026-12-10-kernel-joining; Denis 2026-12-10 "results inside a band", design 19.40 item 3; 19.41): task 1, the Bi-CGSTAB solve in one kernel (solve_block, 147 -> 95 launches a step), changes the order of the sums of the solve; tasks 2 and 3 and the minors of task 5 keep the bits (2026 warp key arrays equal); keys changed: saved_minipoc 579, mass_on_joint 192, user_boat 175, saved_kitefoil 154, file_minipoc_gomboc 29, reference_boat 27; outside sim/warp 0 changed, 0 new, 0 gone (the prefixes are those of the change of 2026-12-10 of stage 5, which hold the prefixes of all earlier change sections, so that the digest of each craft covers them: a change below sim/warp alone breaks the digests of the earlier sections that hold sim/warp, and test_frozen_keys then fails on 593 keys outside sim/warp); the band of 19.40 item 3, largest of each row (margin): loads and flow 7.8e-05 of the largest value of its group (user_boat sim/warp/advance/step5/joint_load/pitch/total_nm; 0.78), Jacobian and linear model rel 6.2e-05 (reference_boat sim/warp/linear/a; matrix 3.2e-05; 0.62), sorted eigenvalues abs 7.9e-04 1/s (saved_minipoc; 0.79), trim angles abs 5.3e-08 rad (0.01), values near zero (trim residual rows) abs 5.0e-04 N (user_boat sim/warp/trim/row/force_z; 0.50); settle counts: trims -1 to +1 steps, Jacobians -22 to +2 steps in total (reference_boat 5064 -> 5042; one march 125 -> 108 steps: it stops at another local dip of its settle measure, 0.941 against 1.040 on the base, because its trim start moved 263 -> 264 steps), allowed by the re-worded settle row of Denis 2026-12-10 because its Jacobian (3.2e-05) and its trim (angles 1.8e-08 rad at most) stay in their band; the Jacobian spread (the matrix at h minus the matrix at 2 h; no row) changes by up to 0.109 (0.78 of its largest value, saved_minipoc); record docs/validation/step_time.md
- note (2026-12-10, written by hand after the change): the record is one run of `pixi run python -m tests.baseline.record --change sim/warp --ruling ... --out REC.json` on the final tree of kernel joining (src of e66a931); its write with the prefix sim/warp alone was reverted (`test_frozen_keys` failed on 593 keys outside sim/warp, as the ruling says); then `pixi run python -m tests.baseline.changes.apply_change REC.json captive sim/result sim/trim sim/advance sim/warp --write --ruling ...` wrote this section from the same record (its add step: 0 new keys)

## 2026-12-11: file_minipoc_gomboc, mass_on_joint, reference_boat, saved_kitefoil, saved_minipoc, user_boat

- kind: change
- prefixes: `captive`, `sim/result`, `sim/trim`, `sim/advance`, `sim/warp`
- keys changed: 1152
- digest file_minipoc_gomboc: 3e7fcafefb6741d853fe58acf56439236053b4ad6b4619ce1c6c7882845e3388
- digest mass_on_joint: 9bc73cf47e448098e19e946eecd1ce398a77afb5c55b366a1cdda837b26cccd7
- digest reference_boat: fd06f638d5ff950453f49bb3ab276a162e91816067aa8a93300f70b88a2cfe5c
- digest saved_kitefoil: 969a81844ffed1122f486ed144228677533b68644e8348e6c195cd079fef8fc2
- digest saved_minipoc: 7d14cbc696e1de2dfe12c09c41355b198a3afcf66a8ac76c84d4f86f32b4c530
- digest user_boat: 73fbfa88ae1712b3266e7482d9a1298e516956c29c6e128d356cae7fd2e5e8d1
- ruling: fast math V1 (Denis 2026-12-11, "v1", after the measure-only study ~/claude-scratch/2026-12-10/fast-math/report.md; design 19.42): the module _velocity_kernels compiles with the Warp option fast_math (NVRTC --use_fast_math: flush to zero and the approximate fp32 division, reciprocal and square root; fmad was on already); the junction, surface and captive kernels, which inline segment, stay IEEE; the 2026 warp key arrays are byte-equal to those of the study V1; keys changed against b6126d2: saved_minipoc 579, mass_on_joint 191, user_boat 174, saved_kitefoil 154, file_minipoc_gomboc 28, reference_boat 26; outside sim/warp 0 changed, 0 new, 0 gone (prefixes of the change of 2026-12-10 of stage 5, as for kernel joining); the band of 19.40 item 3 against main df1b94c (kernel joining and fast math together), largest of each row (margin): loads and flow 9.33e-05 of the largest value of its group (user_boat sim/warp/advance/step5/joint_load/pitch/total_nm; 0.93), Jacobian and linear model rel 6.33e-05 (reference_boat sim/warp/linear/a; 0.63), sorted eigenvalues abs 7.71e-04 1/s (saved_minipoc; 0.77), trim angles abs 6.6e-08 rad (0.01), values near zero (trim residual rows) abs 4.01e-04 N (user_boat sim/warp/trim/row/force_z; 0.40), settle counts trims -1 to +1 steps, Jacobians -8 to +2 steps (reference_boat 5064 -> 5056); against b6126d2: loads and flow 1.52e-05 (0.15), Jacobian 1.84e-05 (0.18), eigenvalues 1.93e-04 (0.19), trim angles 6.1e-08 rad (0.01), near zero 1.39e-04 N (0.14), Jacobians of reference_boat 5042 -> 5056 steps (its one march goes back from 108 to 125 steps, the main value); 0 keys out of band; no row: the Jacobian spread changes by 0.80 of its largest value against main (saved_minipoc, 0.112) and by 0.25 against b6126d2; record docs/validation/step_time.md
- note (2026-12-11, written by hand after the change): the record is one run of `pixi run python -m tests.baseline.record --change sim/warp --ruling "dry run" --dry-run --out REC.json` on the tree of c50561e (dry run: sim/warp changed 1152, new 0, gone 0; outside 0, 0, 0); then `pixi run python -m tests.baseline.changes.apply_change REC.json captive sim/result sim/trim sim/advance sim/warp --write --ruling ...` wrote this section from the same record (its add step: 0 new keys), with the prefixes of the change of stage 5 for the reason of the note of kernel joining above

## 2026-12-16: elliptic, file_kitefoil, file_minipoc_gomboc, hard_part, mass_on_joint, rectangular, reference_boat, saved_kitefoil, saved_minipoc, small_reference_boat, tee, tilted_propeller, tip_plates, twin_elevators, two_masses, user_boat

- kind: add
- prefixes: `mesh/lattice/*/pivot`
- keys added: 52, one for each lattice (file_minipoc_gomboc 7, saved_minipoc 7, mass_on_joint 4, reference_boat 4, small_reference_boat 4, twin_elevators 4, user_boat 4, file_kitefoil 3, saved_kitefoil 3, tip_plates 3, hard_part 2, tee 2, two_masses 2, elliptic 1, rectangular 1, tilted_propeller 1)
- ruling: PR3 of the SiFly craft plan (designs approved by Denis 2026-12-16): the new field `LatticeMesh.pivot` (SiFly design 8.3, Task 2) adds one key for each lattice; no baseline craft has a moving panel, so each new value is the digest of the empty (0, 2, 3) array (55bc2b4dc593f5690442d766ff5c07627e7ca723aa6387d0bba4e9661f351280); one run of `pixi run python -m tests.baseline.record --add --no-flight`: changed 0, new 52, gone 0; that run does not compare the slow keys (`sim/trim`, `sim/advance`, `sim/warp`); the Warp keys are compared by `test_typed_crafts.py` in the guard set of the task

## 2026-12-16: elliptic, file_kitefoil, file_minipoc_gomboc, hard_part, mass_on_joint, rectangular, reference_boat, saved_kitefoil, saved_minipoc, small_reference_boat, tee, tilted_propeller, tip_plates, twin_elevators, two_masses, user_boat

- kind: add
- prefixes: `layout/flap_whole`, `layout/ring_arm_sign`
- keys added: 32, two for each craft (one of each prefix)
- ruling: PR3 of the SiFly craft plan (designs approved by Denis 2026-12-16): the new fields `Layout.flap_whole` (F,) and `Layout.ring_arm_sign` (R,) (SiFly design 8.3, Task 3) add one key each to each craft; no baseline craft has a moving panel, so each `flap_whole` is all False and each `ring_arm_sign` is all 1.0; `Geometry.flap_arm_m` is `ring_arm_sign * |arm|`, so the keys `captive/*/geometry/flap_arm_m` of each craft keep their digests (1.0 times a value is the same bits); one run of `pixi run python -m tests.baseline.record --add --no-flight`: changed 0, new 32, gone 0; that run does not compare the slow keys (`sim/trim`, `sim/advance`, `sim/warp`); the Warp keys are compared by `test_typed_crafts.py` in the guard set of the task

## 2026-12-16: file_sifly

- kind: add
- prefixes: `appendages`, `bends`, `captive`, `describe`, `ids`, `layout`, `loft_default`, `mesh`, `plan`, `points`, `shape`, `sim` (all keys of the new craft)
- keys added: 573 (appendages 6, bends 14, captive 82, describe 141, ids 8, layout 39, loft_default 18, mesh 154, plan 18, points 18, shape 63, sim 12); no `sim/warp`, `sim/trim` or `sim/advance` key (no trim case: the baseline trims run with no drag tables, and the SiFly trim has the row force_x with the propeller)
- ruling: PR10 of the SiFly craft plan (designs approved by Denis 2026-12-16): the SiFly craft file `vessels/sifly/sifly.py` (way C, T1) joins the baseline as `file_sifly` (`crafts._loaded`: the solve of the file with no drag tables, no store), so the moving panel has frozen keys; height 0.20 m (`crafts.HEIGHTS`, the S2 trim height `P/definition.py:20`); `crafts.MOVED`: `elevator_p` 0.1 rad, `elevator_s` -0.07 rad; `adapter.SHAFT_OF` maps the propeller `shaft` to `shaft`; one run of `pixi run python -m tests.baseline.record --add --craft file_sifly` (dry run first): changed 0, new 573, gone 0; no key of another craft is read or written

## 2026-12-30: file_minipoc_gomboc, mass_on_joint, reference_boat, saved_kitefoil, saved_minipoc, user_boat

- kind: change
- prefixes: `captive`, `sim/result`, `sim/trim`, `sim/advance`, `sim/warp`
- keys changed: 1232
- digest file_minipoc_gomboc: 2d66ccc0d8f0a6e297436e9ace905f8ae7ab37eb88ffaf327aafcc3407f03873
- digest mass_on_joint: f75ad3f2b6e186401bb99ca988fddc563f5a8d7f7ca7b6788c02880594f20251
- digest reference_boat: 36b6a9a7e348ca717d3b7edd2e29751fe0863fbd46926123d9759c0b4ad5aaec
- digest saved_kitefoil: c8de2fc71d2211abf4f9543022187d6de1d9a7cd1d98593fc6e6ab6cb8caf174
- digest saved_minipoc: 00b2b032d848c723a30a5ff99270b24963f6897ea2ba2c2e3b1e30a05283569d
- digest user_boat: 8d0dcfc4268383657af82365add7f2df6f8517434ecd40c90aa1ac32fe4097d0
- ruling: step time 2 (Denis 2026-12-30 "a, b and e"; results inside a band, design 19.40 item 3): the wake sum reads one record for each segment (wake_lines), loads it with one 16 byte load, uses the reciprocal square root instruction and one scaled Biot-Savart form (4 pi times the velocity, divided one time at the end); the volume of a loft below the water is a compiled kernel with another order of the sum (sim/trim 8 and sim/advance 72 keys, CPU); keys changed: saved_minipoc 580, mass_on_joint 190, user_boat 174, saved_kitefoil 154, reference_boat 105, file_minipoc_gomboc 29; outside these prefixes 0 changed, 0 new, 0 gone; the band against main 99f8c9ee, largest of each row (margin): loads and flow 2.41e-05 of the largest value of its group (user_boat sim/warp/advance/step1/joint_load/pitch/total_nm; 0.24), Jacobian and linear model rel 2.62e-05 (user_boat sim/warp/linear/a; 0.26), sorted eigenvalues abs 2.88e-04 1/s (saved_minipoc; 0.29), trim angles abs 6.4e-08 rad (0.01), values near zero (trim residual rows) abs 2.15e-04 N (saved_minipoc sim/warp/trim/row/force_z; 0.21), settle counts trims -1 to +1 steps, Jacobians -3 to +5 steps; no row: the Jacobian spread changes by up to 0.73 of its largest value (saved_minipoc); accepted by Denis 2026-12-30; record docs/validation/step_time.md

## 2026-12-30: elliptic, file_kitefoil, file_minipoc_gomboc, file_sifly, hard_part, mass_on_joint, rectangular, reference_boat, saved_kitefoil, saved_minipoc, small_reference_boat, tee, tilted_propeller, tip_plates, twin_elevators, two_masses, user_boat

- kind: add
- prefixes: `layout/strip_ends`
- keys added: 17, one for each craft
- ruling: the loads of the desk (live desk design 6.3 and 7.6.1; Denis 2026-12-30 "yes" to the force arrows and the elevator loads): the new field `Layout.strip_ends` (S, 2, 3), the quarter chord of each strip at its two node lines, adds one key to each craft; no old value changed. The solver does not read the field

## 2026-12-30: saved_minipoc, user_boat

- kind: change
- prefixes: `captive`, `sim/result`, `sim/trim`, `sim/advance`, `sim/warp`, `sim/appendage_loads`
- keys changed: 523
- digest saved_minipoc: 75ecf563d003e697e4fa15af0f8c130c1a759d6ce40c844dd9e1a9d008675123
- digest user_boat: 35ef9cca68a39f372f912d6790a4f5d8427d731e791ab20aa38cba552344050c
- ruling: pods (Denis 2026-12-30 "yes" to the pods design): a pod has the added mass and the turning moment of its panels, a viscous side force, and changes the flow at the foils; saved_minipoc 519 keys changed, user_boat 4 (the wrench of its pod); the panels and the slices of a pod are not recorded, their result (added, eta) is; crafts with no pod keep each value

## 2026-12-30: file_minipoc_gomboc, file_sifly, saved_kitefoil, saved_minipoc, user_boat

- kind: add
- prefixes: `appendages/pods`
- keys added: 14, two for each pod
- ruling: the pods (Denis 2026-12-30 "yes" to the pods design): the added mass and the length factor of each pod

## 2026-12-30: reference_boat, saved_minipoc, user_boat

- kind: add
- prefixes: `sim/appendage_loads`
- keys added: 10, two for each case
- ruling: the pods (Denis 2026-12-30 "yes" to the pods design): the added mass and the water of the pods in the loads

## 2026-12-31: file_kitefoil

- kind: add
- prefixes: `appendages/pods`
- keys added: 2, two for the one pod
- ruling: the pods (Denis 2026-12-30 "yes" to the pods design): the added mass and the length factor of the pod, left out on 2026-12-30 because this craft runs only in the slow tests (Denis 2026-12-31 "yes" to this step); no old value changed

## 2026-12-31: file_minipoc_gomboc, mass_on_joint, reference_boat, saved_kitefoil, saved_minipoc, user_boat

- kind: change
- prefixes: `sim/result`, `sim/trim`, `sim/advance`, `sim/warp`, `captive`, `sim/appendage_loads`
- keys changed: 1300
- digest file_minipoc_gomboc: 6e166ed47660660fc6dbae639f9653b852158a6f9a33b6dc1edcf8b0e18a0d20
- digest mass_on_joint: e7d1d9d4ffcd649c81c584a3d94baa607fe26c4ffa563641c01c51c803abe8c1
- digest reference_boat: 7fad02b3530a91210fa132b5f48933a12f9e95630d374dfa0fee1bd6c3b3d320
- digest saved_kitefoil: 595921934f4a853fcc67fbaab1a08cd8ddd86dc2b90e70b209229d955c0a4029
- digest saved_minipoc: 2090adf9bd28500e1711a528efab3db2b37acc4a6068800514aae3fae00afd20
- digest user_boat: 8a4652d3c03de148e46690488757d4897cfe4d6a9a1c8e794e8b199b92b7138c
- ruling: the far wake (built in the free exploration that Denis gave on 2026-12-31): the sums read the far wake rows in groups (`Solve.wake_merge` 0.2, a choice set by the measured error), and the chunks of a sum are those of the live rows; keys changed: `sim/warp` 1128, `sim/advance` 155, `sim/trim` 17 (the last two: the flight of the reference boat); `sim/appendage_loads` 0 (named because the section of 2026-12-30 has it with the others); outside these prefixes 0 changed, 0 new, 0 gone; the band of design 19.40 item 3 against main 94ea5c4d for the GPU keys of the 5 other crafts, largest of each row (margin): loads and flow 4.51e-05 of the largest value of its group (user_boat sim/warp/advance/step1/joint_load/pitch/total_nm; 0.45), Jacobian and linear model rel 4.13e-05 (user_boat sim/warp/linear/a; 0.41), sorted eigenvalues abs 5.35e-04 1/s (user_boat; 0.53), trim angles abs 3.0e-08 rad (0.00), trim residual rows abs 1.79e-04 N (saved_minipoc sim/warp/trim/row/force_z; 0.18), settle counts trims +2 steps, Jacobians +9 and +13 steps; no row: the Jacobian spread changes by up to 0.96 of its largest value (saved_minipoc); the reference boat (195 keys, with its fp64 flight) is inside the same bands, its fp64 loads within 6.7e-07; record docs/validation/step_time.md, "The far wake"

## 2026-12-31: file_kitefoil, file_minipoc_gomboc, file_sifly, saved_kitefoil, saved_minipoc, user_boat

- kind: change
- prefixes: `captive`, `sim/result`, `sim/trim`, `sim/advance`, `sim/warp`, `sim/appendage_loads`, `appendages/pods`
- keys changed: 159
- digest file_kitefoil: a2968b304888cf7f3b4773fb2aab4c7494050d663edf79b4b5622b89cff40c4c
- digest file_minipoc_gomboc: 80852754b2306ea877893c23ebb9de36f8ba11728b7112668585b2d579d30880
- digest file_sifly: ae5da2e880e5290c2c0146fdccb32c16ea2ac46bd805e6278e0111e66ccb289e
- digest saved_kitefoil: e08c6fd39d426a6205ef12c4505ea0ec40968760ee29a9f26fbfa0e159abadc8
- digest saved_minipoc: afe0014c2c0dcc0d5676de0d3cb559005ce5f435ce02859d030eba04d7dd8ccc
- digest user_boat: 3769caaaccf13d93daa25a61fabbc8bb9e997bbe1b294f7b2b5aabc707bcb534
- ruling: the fast start (built in the free exploration that Denis gave on 2026-12-31): the source panels of the pods are compiled code (numba, `katz1991` 10.4.1, the same equations), and the build and the kept net of a pod use one BLAS thread; the order of the sums changed, so the last bits changed: the largest difference 1.6e-15 of the group (band 1e-4)

## 2026-12-31: file_minipoc_gomboc, mass_on_joint, reference_boat, saved_kitefoil, saved_minipoc, user_boat

- kind: change
- prefixes: `captive`, `sim/result`, `sim/trim`, `sim/advance`, `sim/warp`, `sim/appendage_loads`
- keys changed: 1143
- digest file_minipoc_gomboc: e2716b200db476f19b953b302452d7ab5781c023e8ba306832cf35e1524ad008
- digest mass_on_joint: d5b8d4e8e0ff31093b86242cdaa7ae37c5af0ae2827c6d4b58d1cb0219114d99
- digest reference_boat: 0ccf115aabece325b995ac84927459f1433754d39fe2ac1fc87d011abe0441aa
- digest saved_kitefoil: 2baf82e84a59ad9b685e4084e1588d4f533d62337ef887f6aa953dcd93c11796
- digest saved_minipoc: c791e9592115ece0e4645934799ebdd9d0fb3fee6e69e68d1df96bb77aa9a43a
- digest user_boat: eaa70a8e7e0fb15ef65de5ccc1cc472ccc9e811a67586fa0b6b662c8eab2f0da
- ruling: the stop test of the solve and the parallel cut (built in the free exploration that Denis gave on 2026-12-31): the iterations of the GPU solve stop at a relative residual of 2^-23 (`kelley1995` Algorithm 3.6.3; before: always 5), and `cut_parts` runs in one block of threads with the same equations; only `sim/warp` keys changed: 1143 of them, all in the bands of 19.40 (trim angles 8.8e-9 rad of 1e-5)

## 2026-12-31: file_minipoc_gomboc, mass_on_joint, reference_boat, saved_minipoc, user_boat

- kind: change
- prefixes: `captive`, `sim/result`, `sim/trim`, `sim/advance`, `sim/warp`, `sim/appendage_loads`, `sim/statics`
- keys changed: 183
- digest file_minipoc_gomboc: f84e847a45a6a8728c1b0fec193b6dd5425e87fcd4cce4ac6e7510a7eee8c5b9
- digest mass_on_joint: 21c6942570e09e332ec647ce4a321222265c168a8f2011823add3a056dd1c51e
- digest reference_boat: 03b38d7fc1901f758ad6e4ca55a43b0a67793c720f8892af7bc5f23cc15525b1
- digest saved_minipoc: 803c7d7e5c6840ceab5ec25b17c954804d1b82344f69bc9c69adc5358d295a7e
- digest user_boat: da304587677549976e597f726fd149cc91a18066f6e0cf467bf2cbfb2cdff67e
- ruling: the CPU part of the step (Denis 2026-12-31 "yes" to the compiled small calculations): the side load of a pod, the strut section at the water, the wet volume of a loft, the fit of the plane of the sea and the sea at the hull stations are compiled code (numba) with the same equations; the order of the sums changed, so the last bits changed

## 2027-01-01: file_minipoc_gomboc, file_sifly, mass_on_joint, reference_boat, small_reference_boat, user_boat

- kind: change
- prefixes: `captive`, `sim/result`, `sim/trim`, `sim/advance`, `sim/warp`, `sim/appendage_loads`, `sim/statics`
- keys changed: 817
- digest file_minipoc_gomboc: 47d24b3f5897b41b7f4f23682785fab65c866f2013d0834d0e90b0f8ea645f1f
- digest file_sifly: 8d0085d784fcd4321aaca9f195050db88dc92e4c65315f67bd34a6da65fad9a9
- digest mass_on_joint: 836e8077edf718e85e10b4e5c8b8cec94c6184606d8eced37ccb7a8a8a2cd2aa
- digest reference_boat: 2fb83744fa6ebddf991099dd032cc1e775ceb489c628fa527770c0ea09b0ead4
- digest small_reference_boat: e3d50f4b9cd90cf3fb09b1b5ba87b9b55e286268fe3620046f4cf8043314b2c4
- digest user_boat: db865e25809f48d52f39d30bc904f51474d76b8919d83a1c944b4d6337695d4e
- ruling: the false strut force near the surface (Denis 2027-01-01, "yes" to find the cause and repair it on a local branch): the collocation point of a laid-out strut ring keeps its uncut place in its ring (katz1991 12.3; before, a bend of the root line put it out of a thin ring), and the middle of a chordwise strut segment gets no velocity from the image of its own segment (before, a force of 1 / depth); only crafts with a strut that the plane cuts change; the reference captive values change by 9.4e-3 of a part wrench at most (MiniPOC front strut), 1.6e-3 on the other crafts

## 2027-01-01: elliptic, file_kitefoil, file_minipoc_gomboc, file_sifly, hard_part, mass_on_joint, rectangular, reference_boat, saved_kitefoil, saved_minipoc, small_reference_boat, tee, tilted_propeller, tip_plates, twin_elevators, two_masses, user_boat

- kind: add
- prefixes: `captive/*/loads/segment_velocity_ms`
- keys added: 34
- ruling: the water load inside the hydraulic step (Denis 2027-01-01, design 2027-01-01-hydraulic-linear-load-design.md): the new field `Loads.segment_velocity_ms` adds one key to each captive case of each craft; one run of `python -m tests.baseline.record --add`: changed 0, new 34, gone 0

## 2027-01-01: file_kitefoil, file_minipoc_gomboc, file_sifly, hard_part, mass_on_joint, reference_boat, saved_kitefoil, saved_minipoc, small_reference_boat, user_boat

- kind: change
- prefixes: `captive`, `sim/result`, `sim/trim`, `sim/advance`, `sim/warp`, `sim/appendage_loads`, `sim/statics`
- keys changed: 0
- digest file_kitefoil: 48b75402231548f10f74871604d4971e4385873d3eabade9e166c604909237f7
- digest file_minipoc_gomboc: 2bc4f35e4355adbb77dfaa374f1506626eba16a5eaa96b20ef379661f23cd78d
- digest file_sifly: 323e44e9442761be96e56a8b27c4cd0dfe1e80eecc30542c140a546e6fb94dcc
- digest hard_part: f58d2b927cc88c2cbf672a77533a9bbd4606b02eff8a4d9d7479bc80f02a8bde
- digest mass_on_joint: 565f2cd895609c4f06b51f02a9ffc5455cdb9cfbc0202f3fc65ff3140d5eaa48
- digest reference_boat: f1fef95497b4407664f045220ad49e78580f4bc9bf6006b70021cb9906bcc9e9
- digest saved_kitefoil: 06439798f3e03bdfe2b38b47e92ce6c5be135f93e5d3afa23d25d676aa054549
- digest saved_minipoc: e92b144746a54450eb20a0db806503f2a0f2cefd8886d50ca84e736fa88d77d0
- digest small_reference_boat: 1d4f315d14cc9e84671c8bda5a2cfbf258716ec8d879794c66eac70d6dbc1822
- digest user_boat: 9eac503e5c8ec92d95094726111132d772d269ccb9dce590fbb250dc19fdb4ec
- ruling: new digests only, written by hand after the 34 added keys of the section above (`update.py`: an `--add` below the prefixes of a change makes its digest fail); each old value is equal to that of cae593dc, whose digests held

## 2027-01-01: file_minipoc_gomboc, mass_on_joint, reference_boat, saved_kitefoil, saved_minipoc, user_boat

- kind: change
- prefixes: `captive`, `sim/result`, `sim/trim`, `sim/advance`, `sim/warp`, `sim/appendage_loads`, `sim/statics`
- keys changed: 1130
- digest file_minipoc_gomboc: 0f4bb567fe8eed2ec63e3f094c5602822dda1bed60b1d540637ed33d184daf4c
- digest mass_on_joint: 8f3127d65078e975b1a517b894c16e38ab72abd9052039959448fd18ba275095
- digest reference_boat: 7af81966fc3bab1b601a04e96779fd7474a97cc4fd39d12d13986d4282230e2f
- digest saved_kitefoil: d60a1949dd8a3b8221df44c505eacd5e8e901698dae72e1d53cf86f3be09289d
- digest saved_minipoc: 0a1ab27b40bc3146acfd6ad218a724f589d73a9a64f3e602b260a441c5062d11
- digest user_boat: 27a71029280018524b69bf0b30210489a03716b54965c9a5987b7cd831307d29
- ruling: Denis 2027-01-01 ("yes" to one block for each part with at most 8 iterations): the preconditioner of the GPU solve has one block for each part in place of one for each rigid group, each block is made again on a dry change, and a march step has at most 8 iterations (5 before); only keys below `sim/warp` changed (other rounding of the solve); `record --change sim/warp` wrote the values, this section has the digests below all prefixes of the section before
