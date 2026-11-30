# Studio page redesign, slice 2: mass, propulsion and sensors. Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The studio shows the mass of the craft: the body and each point mass as rows, the
total mass, the total centre of gravity and the inertia as a result, and marks in the view for
the masses, the radars and the propellers.

**Architecture:** The core gives the totals from the mass matrix that the simulator uses, and
the `scene` gets the body, the point masses and the radars. The server sends them in the
`scene` message and gives the body a row and a thing. The page draws the marks of section 13.2
of the design and shows the ledger of section 13.3. The page computes no mass number.

**Tech Stack:** Python 3 with NumPy (core `src/hydrosandbox/`, Starlette server
`studio/server/`), SvelteKit 3.4.1, Svelte 5, TypeScript, three 0.187, vitest, Playwright
(Chrome of the machine).

**Spec:** `docs/superpowers/specs/2026-11-29-studio-page-redesign-design.md` ("the design"),
section 13 and the rows of section 8 that name slice 2, with the block "Results of slice 1" at
its end (what exists now). Read sections 7, 8, 10 and 13 before a task.

## Global Constraints

- Branch `studio-mass`. One writer at a time in the checkout. Commit after each task: one line,
  a short subject plus the facts and numbers that matter, no co-author line. Stage files by
  path, never `git add -A` or `-a`. Never stage `.trail/` or `.superpowers/`. Never run
  `trail`.
- A change deletes the old surface and moves its callers in the same commit. No shim.
- **No new physics.** Each mass number comes from the mass matrix of the core
  (`sim/body.py`, `fossen2011` Eq. 3.44) or from the keys of the file. The page computes no
  mass, no centre of gravity and no inertia; it may place and scale a drawing from numbers
  that the server sent. Sources for the reading of the matrix: `fossen2011` Eq. 3.44 (the
  matrix about the origin); `lewandowski2004` section 5 (the parallel-axis theorem);
  `uicker2017` section 12.3 (principal axes; the radius of gyration `k = sqrt(I / m)` about a
  principal axis through the centre of mass); `norton1999` section 10.7 (a radius at which
  the whole mass gives the same moment of inertia: the ring of the view).
- Body axes: +x forward, +y starboard, +z down. Places are in metres, body axes, zero joint
  angles. In this slice the totals are for zero angles.
- The page has no copy of a table or a rule of the server or of the core. The server gives
  the key and the mark of each row. The ids of the groups that the page must know come from
  `GROUP` of `studio/web/src/lib/link/protocol.ts`.
- No control that does nothing: a tool or a switch shows only when it changes something.
- Text is 13 px or more. Each text colour has a contrast of 4.5:1 or more on its ground. A
  colour is never the only signal. Each button has a label, or an icon with a label.
- Each kit component is used only through `studio/web/src/lib/blocks/`. Each npm version is
  exact. The page loads nothing from the network at run time. A class of ours must not have
  the name of a Tailwind utility (`e2e/classes.spec.ts` guards it).
- Imports in the page are `#lib/...` with the `.ts` ending. No scipy import anywhere.
- Comments, messages and documents: short sentences in Simplified Technical English.
- Commands: `pixi run ...` for the core, `pixi run -e studio ...` for the server (there is no
  bare `python`). Page commands: `npm --prefix studio/web run <script>`. In zsh, quote a glob.
- Memory: run each test tier, build, server and browser under a cap:
  `systemd-run --user --scope -q -p MemoryMax=6G -p MemorySwapMax=0 <command>`. One heavy job
  at a time. End a server by its exact pid; never `pkill -f`. One browser at a time (one
  shared GPU).
- Scratch files, logs and pictures: `~/claude-scratch/2026-11-30/studio-redesign/slice2/`.
  Not `/tmp`.
- The guard set of a task (run it before the commit; a core task also runs its focused core
  tests): `pixi run -e studio test-studio`, `pixi run -e studio typecheck-studio`,
  `pixi run -e studio lint-studio`, `npm --prefix studio/web test`,
  `npm --prefix studio/web run check`, `npm --prefix studio/web run lint`. Tasks 3 to 5 also
  run `pixi run -e studio e2e-page`. The whole default tier of the core (`pixi run pytest -q`)
  runs one time, in Task 6.
- The times of slice 1 stay (open with results kept 1.95 s, an orbit step 33.3 ms, a pick to
  its mark 9.0 ms; targets of the workbench design section 4).
- Gate of a task: **logic** (a test first, then a spec review and a quality review) or
  **look** (the controller judges pictures; the code is reviewed in the final review).
- Not in this slice: a tool that takes a mass item out of the body (design 20.2); the totals
  at joint angles and the sliders (slice 5); the faint lofts for a selected frame (slice 5);
  an edit from the panel (slice 3); a beam cone of a radar (the file has no beam angle).

## Review Focus

1. A craft with no point mass and no radar (the MiniPOC has no point mass; the reference boat
   has no radar): `Sensors` is not shown, `Mass` has the body only, the total is the body, the
   hollow disc of the body is not drawn. Tests in Tasks 1, 2 and 4.
2. A craft with no scene (it does not build, or it waits for its cut): the Mass card shows
   the keys of the body and says that the totals need a craft that builds; no mark, no error.
   Tests in Tasks 2 and 4.
3. A point mass in a mirrored piece: two rows, two places that mirror in y, and a total
   centre of gravity with y = 0 for a craft that is symmetric. Tests in Tasks 1 and 2.
4. An inertia with products, and an inertia with two or three equal principal values: the
   axes are unit, at right angles, the same at each run, and no number is NaN. Test in
   Task 1.
5. A point mass of 1 g and one heavier than the body; a point mass at the total centre of
   gravity: each ball can be seen and picked, no ball is larger than the craft, a pick of
   marks that overlap selects the nearest. Tests in Tasks 3 and 5.

---

### Task 1: The core: the totals of the mass, and the scene

Gate: logic.

**Files:**
- Modify: `src/hydrosandbox/sim/body.py`, `src/hydrosandbox/export/scene.py`,
  `src/hydrosandbox/export/__init__.py`, `docs/interface.md` (made by
  `scripts/interface_summary.py`), `docs/write-a-craft.md`
- Create: `tests/craft/data/guide/cat_mass.yaml`, `tests/craft/data/guide/aft_mass.yaml`
- Test: `tests/sim/test_body.py`, `tests/export/test_scene.py`, `tests/test_guide.py`

**Interfaces:**
- Consumes: `body.mass_matrix(vessel, angles)`, `body.mass_matrix_of`,
  `statics.masses(vessel, angles)`, `statics.point_masses(vessel)`, `Vessel.rigid_body()`,
  `export.pose(scene, angles)` (the pattern for angles by signal name).
- Produces:
  - `body.MassTotals` (frozen record): `mass_kg: float`, `cg_m` (3,), `inertia_cg_kgm2`
    (3, 3), `axes` (3, 3; row `k` is the unit principal axis `k`, body axes),
    `principal_kgm2` (3,), `gyration_m` (3,); item `k` of the last two belongs to `axes[k]`.
  - `body.totals_of(mass_matrix: NDArray) -> MassTotals`: reads a (6, 6) matrix about the body
    origin.
  - `hs.export.mass_totals(scene: Scene, angles: Mapping[str, float] | None = None)
    -> MassTotals`: the totals of `scene.vessel`; `None` is zero joint angles; `angles` by
    signal name, with the rules of `pose`.
  - `Scene.body: BodyScene` (`mass_kg`, `cg_m`, `inertia_cg_kgm2`),
    `Scene.point_masses: tuple[PointMassScene, ...]` (`name`, `mass_kg`, `position_m`,
    `frame`), `Scene.radars: tuple[RadarScene, ...]` (`name`, `position_m`, `boresight` as a
    unit vector, `frame`). Each in the field order of the vessel, read-only arrays.
  - `PropellerScene.signal: str`: the name of the shaft speed signal of the propeller, as
    `FrameScene.signal` names the angle of a servo.
  - The sample craft `tests/craft/data/guide/cat_mass.yaml`: the guide catamaran with a
    point mass `rudder_mass` in the piece `aft_mass.yaml` on the frame of the rudder (the
    mirror gives `rudder_mass_stbd` and `rudder_mass_port`) and one radar `radar` on the body.

- [ ] **Step 1: Write the failing tests of `totals_of`** in `tests/sim/test_body.py`. The
  expected numbers come from the textbook formulas written out in the test, not from
  `mass_matrix_of`:

```python
def test_totals_of_a_body_and_one_point_mass():
    # body 10 kg at (1, 0, 0) with inertia diag(2, 3, 4); a point mass 5 kg at (4, 0, 0)
    matrix = mass_matrix_of(np.diag([2.0, 3.0, 4.0]),
                            (PointLoad("body", 10.0, np.array([1.0, 0.0, 0.0])),
                             PointLoad("p", 5.0, np.array([4.0, 0.0, 0.0]))))
    totals = totals_of(matrix)
    assert totals.mass_kg == pytest.approx(15.0)
    np.testing.assert_allclose(totals.cg_m, [2.0, 0.0, 0.0], atol=1e-12)
    # about the total centre: the body is 1 m away, the point 2 m away, both on x
    np.testing.assert_allclose(totals.inertia_cg_kgm2,
                               np.diag([2.0, 3.0 + 10.0 + 20.0, 4.0 + 10.0 + 20.0]), atol=1e-12)
    np.testing.assert_allclose(totals.axes, np.eye(3), atol=1e-12)
    np.testing.assert_allclose(totals.gyration_m,
                               np.sqrt(np.array([2.0, 33.0, 34.0]) / 15.0), atol=1e-12)

def test_totals_of_the_body_alone_gives_its_own_numbers():      # mass, cg_m, inertia back
def test_totals_axes_with_products_of_inertia():                # a known rotation R of diag(1, 2, 3):
    # axes rows are the columns of R up to the rule of step 3; axes @ I @ axes.T is diagonal
def test_totals_axes_with_equal_principal_values():             # diag(2, 2, 5) and diag(3, 3, 3):
    # the axes are the identity, no NaN, two runs give the same arrays
```

- [ ] **Step 2: Run them.** `pixi run pytest -q tests/sim/test_body.py`. Expected: FAIL, no
  `totals_of`.

- [ ] **Step 3: Implement `MassTotals` and `totals_of` in `sim/body.py`.** With `M` the
  matrix: the mass is `M[0, 0]`; `M[3:, :3]` is `m S(r_g)`, so `r_g` is read from its three
  off-diagonal pairs; the inertia about the centre of gravity is
  `M[3:, 3:] + m S(r_g) S(r_g)` (Eq. 3.44 read backwards); `numpy.linalg.eigh` gives the
  principal values and axes. The rule that makes the axes the same at each run: an inertia
  whose products are all below `1e-12` times its largest moment takes the body axes with no
  eigen call; else the axis with the largest part along x is `axes[0]`, then y among the two
  left, then z, each with its sign made positive along that body axis, and `axes[2]` is
  turned if the three are not right-handed. `gyration_m = sqrt(principal_kgm2 / mass_kg)`.
  The docstring names the sources of the Global Constraints.

- [ ] **Step 4: Run the tests.** Expected: PASS.

- [ ] **Step 5: Write the sample craft.** `cat_mass.yaml` is `cat.yaml` with the piece
  `aft_mass.yaml` in the place of `aft.yaml`, and one part `radar` of the kind `radar` on the
  body. `aft_mass.yaml` is `aft.yaml` with one more part, `rudder_mass`, kind `point_mass`,
  `mass_kg: 0.4`, on the frame of the rudder, at a place on the rudder. The body mass of
  `cat_mass.yaml` is `71.1 - 2 * 0.4`, written as a formula, with a comment: "71.1 kg is the
  mass of the whole craft; each rudder mass comes out of the body". The numbers are sample
  values of the guide. Add to `docs/write-a-craft.md`, in the section on the parts that are
  not lifting parts (find it by `point_mass`), a short block "The mass of a rudder" that shows
  these lines and says: a point mass has no inertia of its own; the total is the body plus
  the point masses; when the mass of the body is the mass of the whole craft, take each item
  out of it. Follow how `tests/test_guide.py` ties a block of the guide to a data file.

- [ ] **Step 6: Write the failing tests of the scene** in `tests/export/test_scene.py`:

```python
def test_scene_has_the_body_the_point_masses_and_the_radars():
    # cat_mass: body.mass_kg == 71.1 - 0.8; two point masses, names rudder_mass_stbd and
    # rudder_mass_port, 0.4 kg each, positions that mirror in y, frame = the frame of each rudder;
    # one radar with boresight (0, 0, 1)
def test_mass_totals_of_the_sample_craft():
    totals = hs.export.mass_totals(scene)
    assert totals.mass_kg == pytest.approx(71.1)
    assert totals.cg_m[1] == pytest.approx(0.0, abs=1e-12)        # symmetric craft
    # equal to totals_of(body.mass_matrix(vessel, zero angles)), bit for bit
def test_mass_totals_of_a_craft_with_no_point_mass_is_the_body():  # cat.yaml: mass, cg, inertia
def test_a_propeller_of_the_scene_names_its_shaft_signal():        # the MiniPOC: two propellers
def test_mass_totals_moves_a_point_mass_with_its_frame():
    # a rudder angle that is not zero: the place of rudder_mass_* is pose-moved; the total
    # mass is the same; the cg changes by (0.4 * move_stbd + 0.4 * move_port) / 71.1
```

- [ ] **Step 7: Run them** (`pixi run pytest -q tests/export/test_scene.py`). Expected: FAIL.

- [ ] **Step 8: Implement** `BodyScene`, `PointMassScene`, `RadarScene`, the three fields of
  `Scene`, their fill in `scene()`, and `mass_totals` beside `pose` in `export/scene.py`;
  export the new names in `export/__init__.py`. `mass_totals` calls `body.mass_matrix` and
  `body.totals_of` (the layer `export` may import `sim`: `tests/test_import_boundary.py`).

- [ ] **Step 9: Run** `pixi run pytest -q tests/sim/test_body.py tests/sim/test_statics.py
  tests/export tests/craft tests/test_guide.py tests/test_readme.py
  tests/test_import_boundary.py tests/test_pyright.py`, after
  `pixi run python scripts/interface_summary.py` if `test_readme` asks for a new
  `docs/interface.md` (read the script for how it writes). Expected: PASS.

- [ ] **Step 10: Commit.**

---

### Task 2: The server: the `scene` message, the body as a thing, the records

Gate: logic.

**Files:**
- Modify: `studio/server/hydrosandbox_studio/scene.py`, `craft.py`, `tree.py`, `protocol.py`,
  `scripts/record_studio_session.py`, the records under `studio/web/src/lib/testing/`,
  `studio/web/src/lib/link/protocol.ts`, each page file and test that names the thing
  `values` or the protocol number
- Test: `studio/server/tests/test_messages.py`, `test_session.py`, `test_app.py`

**Interfaces:**
- Consumes: Task 1 (`Scene.body`, `Scene.point_masses`, `Scene.radars`,
  `hs.export.mass_totals`).
- Produces (`PROTOCOL = 3`):
  - `scene` message, new fields:
    `"mass": {"body": {"mass_kg", "cg_m", "inertia_cg_kgm2"}, "total": {"mass_kg", "cg_m",
    "inertia_cg_kgm2", "axes", "gyration_m"}}` (a matrix is three rows of three numbers; the
    totals are those of zero angles);
    `"point_masses": [{"name", "mass_kg", "position_m", "frame"}]`;
    `"radars": [{"name", "position_m", "boresight", "frame"}]`;
    each item of `"propellers"` gets `"signal"`.
  - The thing of the body: kind `body`, key `["body"]`, with its `keys` as each other thing.
    Its row is the first row of the group `mass`: node id `mass/body`, label `body`, icon
    `body`. The group `mass` is then in each tree of a craft that reads.
  - The ids of the two things that are a key of the top file: `top.values` and `top.body`
    (a name of the core has no dot, `_checks.check_name`; a part with the name `values` or
    `body` keeps its own thing). This closes ruling S30 of slice 1.
  - `GROUP_OF_KIND["body"] = "mass"`; `GROUP` of `protocol.ts` gets `mass`.
  - The record `studio/web/src/lib/testing/cat_mass/` (`session.json`, its frames and
    `craft.json`), and each other record made again.
  - Page types in `protocol.ts`: `SceneMass`, `ScenePointMass`, `SceneRadar`, and the three
    fields of `SceneMessage`.

- [ ] **Step 1: Write the failing server tests** in `test_messages.py`:

```python
def test_scene_message_has_the_mass_the_point_masses_and_the_radars():
    # cat_mass: total mass 71.1; body 70.3; two point masses; one radar; each vector a list of 3
def test_scene_message_of_a_craft_with_no_point_mass():   # cat: [] and [], total == body
def test_the_body_is_a_thing_and_the_first_row_of_mass():
    # things["top.body"]["kind"] == "body"; its keys hold body.mass_kg with its origin;
    # tree: group mass, children ids ["mass/body", "mass/rudder_mass_stbd", "mass/rudder_mass_port"]
def test_a_part_with_the_name_values_or_body_keeps_its_own_thing():
    # a craft text with parts `values` and `body`: four things, no one replaces another
def test_mass_has_the_body_row_with_no_craft():
    # mistake_key: the group mass and its body row are in the tree; the thing has its keys
```

  and in `test_app.py`: a page of protocol 2 is refused with both numbers (the test that
  exists, with the new numbers).

- [ ] **Step 2: Run** `pixi run -e studio test-studio`. Expected: the new tests FAIL.

- [ ] **Step 3: Implement.** `scene_message` gets the three fields (numbers through `number`
  and `vector` of `values.py`). `craft.things` adds the body and renames the two ids;
  `tree.py` builds the body row first in `mass` and uses the new ids. `PROTOCOL = 3`.

- [ ] **Step 4: Record again.** Add `cat_mass` to `CRAFTS` of
  `scripts/record_studio_session.py` and make its whole session record as the one of `cat`
  (read the script: the page tests need the frames of the parts). Run
  `pixi run -e studio python scripts/record_studio_session.py` under the memory cap.

- [ ] **Step 5: Move the page to protocol 3.** `protocol.ts`: the number, the types, `GROUP`.
  Change each test and fixture of the page that names the thing `values` (the page source has
  no such literal: `npm --prefix studio/web run check` and the unit tests show the places).
  No new drawing and no new panel in this task: the page works as before with the new
  messages, and the group `Mass` shows the body row with the card of its keys.

- [ ] **Step 6: Run the guard set and** `pixi run -e studio e2e-page`. Expected: PASS (the
  picture tests may need new accepted pictures for the tree with the row `Mass`; look at each
  difference before you accept it, and name each in the report).

- [ ] **Step 7: Commit.**

---

### Task 3: The page: the marks in the view

Gate: logic.

**Files:**
- Create: `studio/web/src/lib/view/mass_marks.ts`, `mass_marks.test.ts`
- Modify: `studio/web/src/lib/view/show.ts`, `drawing.ts`, `pick.ts`, `boxes.ts`,
  `state/layers.svelte.ts`, `panels/LayersCard.svelte`, `panels/ribbon.ts`, `panels/tree.ts`
  (`meshShown` has a sister for `Mass`), and their tests
- Test: `view/show.test.ts`, `view/pick.test.ts`, `view/boxes.test.ts`,
  `panels/ribbon.test.ts`, `e2e/view.spec.ts`, `e2e/ribbon.spec.ts`

**Interfaces:**
- Consumes: Task 2 (`SceneMessage.mass`, `.point_masses`, `.radars`, `.propellers`,
  `GROUP.mass`), `shownOf` (the one rule of what is drawn), `Hit` of `pick.ts`.
- Produces:
  - `LayerName` gets `"mass"` (label "Mass and sensors", off at the start).
  - `mass_marks.ts`: pure functions that give the geometry of each mark as arrays, and one
    class `MassMarks` (as `SceneMarks` of `marks.ts`) with `sync(scene)`, the objects by thing
    key, and `dispose()`:
    `ballRadius(mass_kg: number, total_kg: number, size_m: number): number`,
    `ringPoints(centre, axis, radius_m, segments): Float32Array`,
    `discQuarters(centre, radius_m): {...}`, `beamSegment(radar, length_m): Float32Array`,
    `propellerDisc(propeller, segments): Float32Array`.
  - `ShownLayers.mass(key: string): boolean`: true when the layer is on, or the thing is
    selected, or the group `Mass` is selected (then for each mass mark).
  - `ShownLayers.faint: boolean`: true when the selection is the group `Mass` or holds only
    things with no loft (a point mass, the body, a radar, a propeller, a shaft).
  - A selected shaft shows the disc of each propeller that it drives: the propellers whose
    `signal` is a signal of that shaft, by the rule that `view/sets.ts` has for a servo and
    its frames (one rule for both; design 8, "a propeller or a shaft").
  - `Hit` gets the kind `"mark"` with `name` (the key of the thing: `top.body` for the two
    discs and the rings); a click on a mark selects its thing, as a part.
  - `boxOfThings` gives a box for a mass item, a radar and a propeller, so `Fit` works on
    them; `isDrawn` of `ribbon.ts` says true for them when their mark is shown.

- [ ] **Step 1: Write the failing unit tests** in `mass_marks.test.ts`, `show.test.ts`,
  `pick.test.ts`, `boxes.test.ts`:

```ts
test("the volume of a ball is in proportion to its mass", () => {
  const a = ballRadius(1, 70, 2), b = ballRadius(8, 70, 2);
  expect(b / a).toBeCloseTo(2, 6);                       // 8 times the mass, 2 times the radius
});
test("a ball of 1 g can be seen and a ball heavier than the body is not larger than the craft", () => {
  expect(ballRadius(0.001, 70, 2)).toBeGreaterThanOrEqual(0.004 * 2);
  expect(ballRadius(200, 70, 2)).toBeLessThanOrEqual(0.08 * 2);
});
test("a ring has the radius of gyration, its centre at the centre of gravity, and its plane at right angles to its axis", ...);
test("the hollow disc of the body is not made when the body is at the total centre", ...);   // within 1 mm
test("the beam line starts at the radar and goes along its boresight", ...);
test("the mass layer is off at the start; a selected point mass shows its mark; the group Mass shows each mass mark and makes the lofts faint", ...);
test("a selected radar or propeller shows its mark and makes the lofts faint; a selected part does not", ...);
test("a selected shaft shows the disc of each propeller that it drives, and no other", ...);
test("a ray through two marks gives the nearest; a shown part in front of a mark wins; a hidden mark is not picked", ...);
test("the box of a point mass holds its ball; the box of the body holds the rings", ...);
```

- [ ] **Step 2: Run** `npm --prefix studio/web test`. Expected: the new tests FAIL.

- [ ] **Step 3: Implement.** `ballRadius` is `size_m * clamp(c * cbrt(mass / total), 0.004,
  0.08)` with one constant `c` in the file (`size_m` is the largest side of the box of the
  craft). Each mark is a child of the group of its frame, as the hinges, so that it moves with
  its frame. The faint lofts use one opacity number in `view/parts.ts`. `drawing.ts` owns a
  `MassMarks` beside its `SceneMarks`; `applyShown` sets what is visible from `shownOf` only.
  The ribbon: a mass item, a radar, a propeller and a shaft have `Show text` and, when their
  mark is drawn, `Fit`; `Isolate` does not show for them (it hides parts and they have no
  loft). The layers card gets the switch "Mass and sensors".

- [ ] **Step 4: Write the end-to-end steps** on the record `cat_mass`, and on `minipoc` for
  the propellers: the switch of the layers card shows and hides the marks (a hook of
  `window.__studio` gives the visible marks by key, as it gives the selection); a click on the
  row `rudder_mass_port` shows its ball with the layer off; a click on a ball selects its row;
  a click on `Mass` shows each mass mark; `Fit` on a point mass changes the view; with the
  MiniPOC, `Propulsion` then a propeller row shows its disc.

- [ ] **Step 5: Run the guard set and** `pixi run -e studio e2e-page`. Expected: PASS.

- [ ] **Step 6: Commit.**

---

### Task 4: The page: the Mass card and the cards of the new kinds

Gate: logic.

**Files:**
- Create: `studio/web/src/lib/panels/mass.ts`, `mass.test.ts`,
  `studio/web/src/lib/panels/PanelMass.svelte`, `studio/web/src/lib/blocks/icons/body.svg`
- Modify: `panels/PanelCard.svelte`, `PanelGroup.svelte`, `PanelThing.svelte`,
  `panels/thing.ts`, `panels/shell.ts`, `blocks/Icon.svelte`, `routes/gallery/+page.svelte`
- Test: `panels/mass.test.ts`, `panels/thing.test.ts`, `e2e/panel.spec.ts`

**Interfaces:**
- Consumes: Task 2 (the thing `top.body`, the rows of the group `mass`, `SceneMessage.mass`,
  `.point_masses`), Task 3 (the marks follow the selection), `tableOfGroup`, `KeyRows`.
- Produces:
  - `mass.ts`: `ledgerOf(scene: SceneMessage | null, rows: TreeNode[]): Ledger`, where
    `Ledger = { items: LedgerRow[]; total: LedgerTotal | null }`; `LedgerRow = { thing: string;
    label: string; kind: "body" | "point_mass"; mass_kg: number | null; at_m: Vec3 | null;
    frame: string | null }`; `LedgerTotal = { mass_kg; cg_m; inertia_cg_kgm2; axes;
    gyration_m }` (the numbers of the message, not computed);
    `massOn(scene: SceneMessage | null, frame: string): LedgerRow[]` (the point masses on a
    frame).
  - `PanelMass.svelte`: the card of the group `Mass`.

- [ ] **Step 1: Write the failing unit tests** in `mass.test.ts`, on the records:

```ts
test("the ledger of cat_mass: the body, then the two rudder masses, then the total of the message", ...);
// items: body 70.3 kg at its cg_m, frame body; rudder_mass_stbd and _port 0.4 kg with their
// places and frames; total.mass_kg 71.1 (read from scene.mass.total, not summed)
test("the ledger of the MiniPOC: the body only, and the total is the body", ...);
test("the ledger with no scene: the rows of the tree with no number, and no total", ...);
test("the mass on the frame of a rudder is its rudder mass; on the body of cat_mass there is none", ...);
```

- [ ] **Step 2: Run** `npm --prefix studio/web test`. Expected: the new tests FAIL.

- [ ] **Step 3: Implement the ledger and the cards.**
  - The card of `Mass` (design 13.3): one row for the body and one for each point mass, with
    the mass, the place and the frame; a row is a link to its thing. A result block: the total
    mass, the total centre of gravity, the inertia about it (three rows), then for each
    principal axis its direction and its radius of gyration. Then the line, word for word:
    "The total is the body plus the point masses. If the mass of the body is the mass of the
    whole craft, take each item out of it." With no scene: the rows with no number, and the
    line "The totals need a craft that builds."
  - The card of the body and of a point mass: the keys (the card that exists), then the same
    result block. The card of a point mass also says: "A point mass has no inertia of its
    own."
  - The card of a part gets the group "Mass on its frame" when `massOn` is not empty: one row
    for each, a link to the mass item.
  - The cards of a radar, a propeller and a shaft are the key card that exists; check each
    with a test (kind word, crumb, foot line).
  - Numbers: a mass with 3 decimals and `kg`; a place and a radius in metres with 4 decimals;
    an inertia with 4 significant digits and `kg m2`; mono digits, right-aligned.
  - The icon `body` (our own SVG, 16 px, as the others), in the tree and in the gallery.

- [ ] **Step 4: Write the end-to-end steps** in `e2e/panel.spec.ts` on `cat_mass`, `minipoc`
  and `mistake_key`: the card of `Mass` (rows, total 71.100 kg, the line of text); a click on
  a row selects the mass item (crumb `Craft › Mass › rudder_mass_port`, kind `POINT MASS`);
  the card of `rudder_port` has "Mass on its frame" with one row that selects the mass; the
  MiniPOC has the body only; `mistake_key` has the line about a craft that builds; a new
  generation with no point mass clears a selected point mass (Review Focus 1 and 2); keys
  only: the rows of the ledger take the focus with Tab and select with Enter.

- [ ] **Step 5: Run the guard set and** `pixi run -e studio e2e-page`. Expected: PASS.

- [ ] **Step 6: Commit.**

---

### Task 5: The look of the marks and of the Mass card

Gate: look. Model for look judgment.

**Files:**
- Modify: `studio/web/src/lib/view/mass_marks.ts`, `view/parts.ts` (the faint opacity),
  `studio/web/src/lib/theme.css` (tokens for the marks), `panels/PanelMass.svelte`,
  `studio/web/scripts/pictures.mjs` (three more pictures), `e2e/pictures.spec.ts` and its
  accepted pictures
- Test: `view/mass_marks.test.ts`, `e2e/pictures.spec.ts`, `e2e/view.spec.ts`

**Interfaces:**
- Consumes: Tasks 3 and 4.
- Produces: the pictures `09-mass.png` (`cat_mass`, the group `Mass` selected),
  `10-point-mass.png` (`cat_mass`, `rudder_mass_port` selected), `11-propulsion.png` (the
  MiniPOC, a propeller selected, the layer "Mass and sensors" on) of `pictures.mjs`, which
  takes one more argument, `--mass-url`.

- [ ] **Step 1: Take the three pictures** of the page as Tasks 3 and 4 left it (servers of the
  MiniPOC and of `tests/craft/data/guide/cat_mass.yaml`; `pictures.mjs`; GPU flags, WebGL2).
  Save them as `before-*.png` in the scratch folder.

- [ ] **Step 2: Make the marks read**, against section 13.2 of the design:
  - the total centre of gravity: a disc in four quarters, two dark and two light, that faces
    the camera, with a size on the screen that does not change with the zoom (as the pivots
    of the frames, `scalePivots`); the total mass as a label beside it (the label block of the
    pick labels, if it fits; else a sprite);
  - the body alone: a smaller hollow disc, only when it is not at the total;
  - the three rings: thin lines, one colour each with a different dash for each axis (a
    colour is not the only signal), drawn over the faint lofts;
  - a point mass: a ball with its mass as a label when it is selected;
  - a radar: a puck and a thin line along its beam, long enough to read (a share of the size
    of the craft);
  - a propeller: the rim of a disc of its diameter and a short line on its axis;
  - a selected mark has the accent colour and the outline rule of a selected part;
  - the faint lofts: the marks read through them and the craft can still be recognised.
  Each colour is a token of `theme.css` with a contrast of 3:1 or more on the view ground.

- [ ] **Step 3: Unit tests for what Step 2 fixes** (the screen size of the disc at two zooms;
  the dash of each ring; a 1 g ball and a 200 kg ball on screen, Review Focus 5) and one
  end-to-end step: at 1280 x 800 the label of the total does not go under a card.

- [ ] **Step 4: Take the pictures again** (`09`, `10`, `11`, and `01` to `08` to see that
  nothing else changed). Add picture tests for the Mass card and for the header and ribbon
  with a point mass selected, with the canvas hidden as the others (`e2e/pictures.css`).

- [ ] **Step 5: Run the guard set and** `pixi run -e studio e2e-page`. Expected: PASS.

- [ ] **Step 6: Commit.** The report names each picture and each choice of look.

---

### Task 6: The times, the whole tiers, the documents

Gate: logic.

**Files:**
- Modify: `docs/write-a-craft.md` (section 14, the page), `README.md` (the studio section, if
  a sentence changes), `docs/superpowers/specs/2026-11-29-studio-page-redesign-design.md` (a
  block "Results of slice 2" at its end)
- Test: `tests/test_guide.py`, `tests/test_readme.py`

**Interfaces:**
- Consumes: Tasks 1 to 5; `scripts/measure_workbench_page.py` and
  `studio/web/scripts/measure_page.mjs` (the times of slice 1 were made with them).

- [ ] **Step 1: Measure the times** as slice 1 did (5 runs, the MiniPOC, WebGL2 on the GPU):
  open with results kept, open with nothing kept, an orbit step, a pick to its mark, and one
  new time: a click on `Mass` to its marks. Compare with slice 1 (1.95 s, 9.04 s, 33.3 ms,
  9.0 ms). A time that is more than 10 % slower is reported with its cause; it is not tuned.

- [ ] **Step 2: Run the whole tiers one time**, each under the memory cap, with its log in
  the scratch folder: `pixi run pytest -q`; `pixi run -e studio test-studio`;
  `typecheck-studio`; `lint-studio`; `npm --prefix studio/web test`, `run check`, `run lint`;
  `pixi run -e studio e2e-page`.

- [ ] **Step 3: Write the guide.** Section 14 of `docs/write-a-craft.md`: the group `Mass`
  and its card, the result block and what each number is (with the words "about the total
  centre of gravity" and "at zero joint angles"), the marks of the view and the layer "Mass
  and sensors", the cards of a radar and of a propeller. Each sentence must be true on the
  head; check each against the page.

- [ ] **Step 4: Write "Results of slice 2"** in the design: what exists; the tests and their
  counts; the times; what differs from section 13 and section 8; the limits a person can
  meet; what waits for Denis. It lists each ruling of the run (the controller gives the
  list).

- [ ] **Step 5: Run** `pixi run pytest -q tests/test_guide.py tests/test_readme.py`. Expected:
  PASS.

- [ ] **Step 6: Commit.**
