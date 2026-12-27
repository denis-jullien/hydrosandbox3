# Faired strut end: implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:executing-plans (the lead builds it in one session).

**Goal:** a craft file can state that an end of a strut has a fairing; the air of that strut then does not go to the foil.
**Architecture:** one field of `hs.Strut`, kept by the document, the file readers and the reflection. `FlightAir._make_feeds`
makes no `_Feed` for a strut whose lower end is faired. No other rule changes.
**Spec:** `docs/superpowers/specs/2026-12-27-air-from-a-strut-design.md`

## Global constraints

- A craft with no statement: the same document, the same ids and the same results, each bit.
- The statement adds no shape, no drag and no lift.
- Only the two rudders of the MiniPOC get it. The front struts, the POC and the SiFly stay as they are.
- No change of a rule for air from a tip. Text in Simplified Technical English. One-line commits.

## Rulings

- Name: `faired_ends: tuple[str, ...] = ()`, end names of `END_NAMES`, kept in that order.
- An end needs no `ends_on`: the SiFly mast feeds its foil with no declared junction, so it can state a fairing later.
- Layer: the shape layer. A fairing is a thing of the shape of the boat. Cost: the mesh and the kept trims of the MiniPOC are made again one time.
- A `Foil` has no such field: only the end of a strut feeds air.

## Review focus

- A reflected strut: the end changes from "last" to "first" and still stops the air.
- A strut that is written from the foil up ("first" is the low end).
- A fairing stated at the top end only: the air still goes to the foil.
- One text in place of a tuple (`faired_ends="last"`): a refusal with the right form, not four unknown ends.
- One faired strut and one not faired on the same foil: only the faired one stops.

### Task 1: the statement (`definition/parts.py`, `project/document.py`, `importers/foil_file.py`, `cad/solid_file.py`, `definition/reflection.py`)

- [x] Tests in `tests/definition/test_ends_on.py`, `test_reflected.py`, `tests/importers/test_foil_file.py`, `tests/cad/test_solid_file.py`: kept in the order of
  the ends; refused: a text, an unknown end, an end two times; the document and the shape id with and without it; the reflection; the two readers. See them fail.
- [x] `Strut.faired_ends`, the helper `_faired_ends(owner, value, site) -> tuple[str, ...]`, `_LEFT_OUT` and `_PART_LAYERS` (shape) for `Strut`,
  `faired_ends=` of the two `strut()` readers, the swap in `reflected`. See them pass.

### Task 2: the air (`sim/ventilation.py`)

- [x] Tests in `tests/sim/test_ventilation.py`: a faired joint starts no half, for the two sides; the strut starts as before; the tip of the
  same foil still starts; the low end is found for a strut written up and down; the top end only does not stop; one of two struts. See them fail.
- [x] `_make_feeds` leaves out a strut with its low end in `faired_ends`. Module docstring. See them pass.

### Task 3: the MiniPOC and the texts

- [x] A test in `tests/vessels/test_minipoc_file.py`: the two rudders and no other strut state it. See it fail. Then `vessels/minipoc/minipoc.py`,
  `python -m vessels.projects`, `docs/interface.md`, `docs/write-a-craft.md`, `docs/validation/ventilation.md`.
- [x] Flight with the final code: air on the port rudder at 11 s. Expected: equal in each bit to the trial flight "none".
- [x] One fresh reviewer for the whole branch, fixes, then the whole test suite one time.
