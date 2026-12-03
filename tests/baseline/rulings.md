# Rulings of the baseline

The keys that `--remove` deleted from `typed_crafts.json`, with the ruling of each remove (`tests/baseline/update.py`).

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
