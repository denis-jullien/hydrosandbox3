# Studio View Tools Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The studio page gets a view cube, a grid on the plane of the origin with three axis
lines, and a start on WebGPU that a test can prove.

**Architecture:** One module of the page wraps the package `@taulabs/three-viewport-gizmo` in
controlled mode: the cube gives a pose, the stage stays the one owner of the camera. The grid
and the axes are lines in body axes under the turned root of the stage, one layer of the
layers card, read through `shownOf`. The start of the renderer asks for a WebGPU adapter a
second time after a null. No change in the core or in the server.

**Tech Stack:** Svelte 5, TypeScript, three.js 0.187.0 (`three/webgpu`, `WebGPURenderer`),
`@taulabs/three-viewport-gizmo` 3.0.0, vitest, Playwright.

**Spec:** `docs/superpowers/specs/2026-11-30-studio-view-tools-design.md` (the binding
authority). It stands on `docs/superpowers/specs/2026-11-29-studio-page-redesign-design.md`
("the page design").

**The trial (a model, not code to merge):** report
`~/claude-scratch/2026-11-30/view-cube-spike/report.md`; code in the worktree
`~/claude-scratch/2026-11-30/view-cube-spike/wt`, branch `spike-view-cube`
(`studio/web/src/lib/view/cube.ts`, and its changes of `drawing.ts`, `stage.ts`,
`controls.ts`, `start.ts`); scripts `probe.mjs`, `ab.sh`, `adapter.mjs`, `backend.mjs` in
`~/claude-scratch/2026-11-30/view-cube-spike/scripts/` and beside it.

**Order of work:** Task 1, Task 2, Task 3, Task 6, Task 4, Task 5. Task 6 was added after
Task 1 was built (Denis asked for the body axes at the cube and for the axes marker card to
go; he chose a small triad beside the cube).

## Global Constraints

- Branch `studio-view-tools`. One writer at a time in the checkout. Commit after each task:
  one line, a short subject plus the facts and numbers that matter, no co-author line. Stage
  files by path, never `git add -A` or `-a`. Never stage `.trail/` or `.superpowers/`. Never
  run `trail`.
- A change deletes the old surface and moves its callers in the same commit. No shim.
- No change under `src/`, `tests/`, `vessels/` or `studio/server/`. If a task seems to need
  one, stop and report.
- The package: `@taulabs/three-viewport-gizmo` at the exact version 3.0.0, installed with
  `npm install --save-exact --ignore-scripts`. Only `studio/web/src/lib/view/cube.ts` imports
  it. Settings: `controlled: true`, `roll: false`, `frontDirection` = -x, type
  `rounded-cube`.
- The stage is the one owner of the camera: each change of the view goes through
  `stage.setView`. The page draws on demand: nothing draws a frame when nothing moves.
- `shownOf` (`view/show.ts`) is the one rule of what is drawn and what can be picked.
- Body axes: +x forward, +y starboard, +z down. The grid is the plane z = 0 of the body axes.
  The origin is a crossing of two grid lines.
- The page has no copy of a table or a rule of the server or of the core. No control that
  does nothing.
- Text is 13 px or more (a label on a slanted face of the cube is the one exception: 10 px
  or more in the 3/4 view). Each text colour has a contrast of 4.5:1 or more on its ground;
  each mark colour 3:1 or more on the view ground. A colour is never the only signal. Each
  colour is a token of `studio/web/src/lib/theme.css`.
- Each kit component is used only through `studio/web/src/lib/blocks/`. Each npm version is
  exact. The page loads nothing from the network at run time. A class of ours must not have
  the name of a Tailwind utility (`e2e/classes.spec.ts`).
- Imports in the page are `#lib/...` with the `.ts` ending (relative with `.ts` inside one
  folder, as the neighbours do).
- Comments, messages and documents: short sentences in Simplified Technical English.
- Commands: `npm --prefix studio/web run <script>` for the page; `pixi run -e studio ...` for
  the page tasks and the server (there is no bare `python`). In zsh, quote a glob.
- Memory: run each test tier, build, server and browser under a cap:
  `systemd-run --user --scope -q -p MemoryMax=6G -p MemorySwapMax=0 <command>`. One heavy job
  at a time. End a server by its exact pid; never `pkill -f`. One browser at a time (one
  shared GPU). A studio server on the MiniPOC that the user started may run: do not end it.
- Scratch files, logs and pictures: `~/claude-scratch/2026-11-30/studio-view-tools/`. Not
  `/tmp`.
- The guard set of a task, before its commit: `npm --prefix studio/web test`,
  `npm --prefix studio/web run check`, `npm --prefix studio/web run lint`,
  `pixi run -e studio e2e-page`.
- The times of slice 2 stay (MiniPOC, WebGL2 on the GPU: open with results kept 1.98 s, an
  orbit step 33.3 ms, a pick 9.95 ms). A time more than 10 % slower is reported with its
  cause; it is not tuned.
- Gate of a task: **logic** (a test first, then a spec review and a quality review) or
  **look** (the controller judges pictures, and a task review reads the code).
- Not in this slice: Section and Measure; the tabs of a piece; a settings card; a change of
  the five view buttons of the camera bar.

## Review Focus

1. A small window, or two open cards (1280 x 800 with the panel card and the text card): the
   cube is inside the window, in the free area, under no card. Test in Task 1.
2. A click that starts on the cube and ends on the canvas, and the reverse: no part is
   selected and the view does not jump. Test in Task 1.
3. A craft with no scene (`mistake_key`), a craft of 1 mm and a craft of 100 m: the grid has
   a finite step and a finite count of lines, and the page has no error. Tests in Task 2.
4. A browser with no `navigator.gpu`, with an adapter that is null two times, and with a
   request that throws: the page starts on WebGL2 with the right text in the foot line.
   Tests in Task 3.
5. A device pixel ratio of 2 and a resize of the window: the cube keeps its size in CSS
   pixels and its place. Test in Task 1.

---

### Task 1: The view cube

Gate: logic.

**Files:**
- Create: `studio/web/src/lib/view/cube.ts`, `studio/web/src/lib/view/cube.test.ts`
- Modify: `studio/web/package.json`, `studio/web/package-lock.json`,
  `studio/web/src/lib/view/camera.ts` (the 3/4 direction), `view/drawing.ts`, `view/stage.ts`,
  `view/controls.ts`, `view/start.ts` (the fonts), `routes/+page.svelte` (the hooks),
  `panels/covers.ts` if the cover of the fit goes there
- Test: `view/cube.test.ts`, `view/camera.test.ts`, `studio/web/e2e/view.spec.ts`

**Interfaces:**
- Consumes: `Stage` (`setView`, `watchView`, `afterDraw`, `invalidate`, `camera`, `view`),
  `ViewState`, `preset`, `freeArea`, `fit` of `view/camera.ts`; `Drawing.fitAll`.
- Produces:
  - `viewOfPose(pose: GizmoPose, view: ViewState): ViewState` (the pose of the cube, in world
    axes, to our view: the target, the distance and the camera kind of `view` stay).
  - `class ViewCube` with `constructor(stage, free: () => Rect, colours)`, `rect(): Rect`
    (the place of the cube in the window, CSS pixels), `dispose()`.
  - `CUBE_SIZE_PX` (128), `FACE_WORDS` (`Top`, `Bottom`, `Bow`, `Stern`, `Port`, `Stbd`, by
    world axis end: `z`, `nz`, `x`, `nx`, `y`, `ny`).
  - The page hook `__studio.cube`: `rect()`, `faceAt(name)` (the window place of the centre
    of a face that is in sight, else null), `atTarget()` (the face name of the current view,
    or null).
  - `DIRECTIONS.three_quarter` = `normalize([1, -1, 1])`.

- [ ] **Step 1: Look at the package and install it.** `npm view
  @taulabs/three-viewport-gizmo@3.0.0` (license MIT, no dependencies, no install script; stop
  and report if not). `npm --prefix studio/web install --save-exact --ignore-scripts
  @taulabs/three-viewport-gizmo@3.0.0`.

- [ ] **Step 2: Write the failing unit tests** (`cube.test.ts`, `camera.test.ts`):
  - for each of `top`, `side`, `front`, `back`: `viewOfPose` of the pose of the face (`z`,
    `ny`, `x`, `nx`) gives the basis of `preset(name, view)` within 1e-6, with the same
    target, distance, `ortho` and `targetAt`;
  - `viewOfPose` of the poses of `y` (Port) and `nz` (Bottom) gives a camera that looks
    along (0, -1, 0) in view axes for Port and up along +z for Bottom, with a finite basis;
  - `preset("three_quarter", view)` has its direction along (1, -1, 1) / sqrt(3);
  - `FACE_WORDS` has six different words.

- [ ] **Step 3: Run them.** `npm --prefix studio/web test -- cube camera`. Expected: FAIL
  (no module `cube.ts`; the 3/4 direction).

- [ ] **Step 4: Write `view/cube.ts` and wire it.** Model: the trial file. The cube is
  controlled: its `change` event goes to `stage.setView(viewOfPose(...))`; after each view
  that does not come from the cube the code gives the camera and the target to the cube and
  cancels a flight of the cube. `render()` of the cube runs in one `afterDraw` hook; its
  `invalidate` event calls `stage.invalidate()`. The cube element is a sibling over the
  canvas, in the free area, top right, 8 px from the edges; it is placed again on a resize
  and when a card changes, at most one time for each animation frame. `Drawing` makes and
  disposes the cube.

- [ ] **Step 5: Load each font face before the stage** (`view/start.ts`): the cube asks for
  one frame at each font load.

- [ ] **Step 6: The fit keeps the craft out from under the cube.** `Drawing.fitAll` and the
  first view take the rectangle of the cube as a cover (for the fit only: it is not a cover
  for the cards and the cube is not moved by it).

- [ ] **Step 7: Write the end-to-end steps** (`e2e/view.spec.ts`, the record `cat`):
  - a click at `faceAt("z")` gives the camera of the button Top (compare
    `__studio.view`), and the same for `ny` / Side, `x` / Front, `nx` / Back; after the
    button Top, `atTarget()` is `z`;
  - 2 s after each of these clicks the count of drawn frames does not grow;
  - with the craft fitted, a click on the cube at a place where `__studio.pickAt` gives a
    part selects nothing;
  - a drag that starts on the cube and ends on the canvas selects nothing, and a drag that
    starts on the canvas and ends on the cube turns the view with the orbit and does not
    start a flight of the cube (Review Focus 2);
  - after Fit, the box on the screen of each shown part does not meet `cube.rect()`;
  - at 1280 x 800 with a part selected and the text card open, `cube.rect()` is inside the
    window and meets no card (Review Focus 1);
  - with a device pixel ratio of 2 and after a resize from 1600 x 900 to 1280 x 800, the
    cube is 128 CSS px wide and 8 px from the top and the right of the free area (Review
    Focus 5).

- [ ] **Step 8: Run the guard set.** Expected: all pass; the step of `view.spec.ts` that
  counts frames of the switch "Mass and sensors" passes (it failed in the trial before the
  fonts were loaded first).

- [ ] **Step 9: Commit.**

### Task 2: The grid and the axes

Gate: logic.

**Files:**
- Create: `studio/web/src/lib/view/grid.ts`, `studio/web/src/lib/view/grid.test.ts`
- Modify: `studio/web/src/lib/state/layers.svelte.ts` (the layer `grid`),
  `view/show.ts` (`ShownLayers.grid`), `view/drawing.ts`, `panels/LayersCard.svelte`,
  `panels/FootLine.svelte`, `panels/shell.ts` or the module that makes the foot line text,
  `theme.css` (the tokens of the grid)
- Test: `view/grid.test.ts`, `view/show.test.ts`, `e2e/view.spec.ts`, `e2e/shell.spec.ts`

**Interfaces:**
- Consumes: `craftSize` (the size of the craft of `view/mass_marks.ts`, or the box of the
  lofts), `LineBatch` of `view/lines.ts`, the colours of the axes marker in `theme.css`.
- Produces:
  - `gridStep(size_m: number): number`: the value `v` of the series 1, 2, 5 times a power of
    ten for which `|log(v) - log(size_m / 20)|` is least; for a size that is not finite or
    not positive, 0.1.
  - `gridLines(step_m: number, size_m: number): { minor: Segment[]; major: Segment[] }`:
    lines on z = 0, parallel to x and to y, each at `k * step_m` from the origin for a whole
    `k`, from `-n` to `n` steps with `n` = the least whole count for which `n * step_m` is 6
    times `size_m` or more, and 400 at most; a line with `k` a multiple of 10 is `major`.
  - `gridFade(distance_m: number, size_m: number): number`: 1 (the full line colour) up to 3
    times `size_m` from the origin, 0 (the colour of the view ground) from 6 times `size_m`,
    and a straight line between the two. The drawing gives each piece of a grid line the
    colour between the line colour and the view ground that `gridFade` gives for its place.
    The colour is opaque (no transparency).
  - `axisLines(size_m: number)`: three segments from the origin, 0.6 of `size_m` long, along
    +x, +y and +z of the body axes.
  - `gridText(step_m: number): string`: `grid 0.1 m` (the digits of the step with no
    exponent; `grid 5 mm` under 0.01 m).
  - `LayerName` gets `"grid"`; `DEFAULT_LAYERS.grid` is `true`; it is apart from the layers
    of a part, as `mass`. `ShownLayers.grid: boolean`.

- [ ] **Step 1: Write the failing unit tests** (`grid.test.ts`, `show.test.ts`):
  - `gridStep`: 2.0 gives 0.1; 1.0 gives 0.05; 3.0 gives 0.2; 0.001 gives 0.00005; 100
    gives 5; `NaN`, 0 and -1 give 0.1;
  - `gridLines(0.1, 2.0)`: each end of each segment has z = 0 and has x and y that are whole
    multiples of 0.1 within 1e-9; one line has all its points at x = 0 and one at y = 0, and
    both are `major`; each `major` line is at a multiple of 1.0; the count of lines is
    `2 * (2 * 120 + 1)`;
  - `gridFade`: 1 at 0 and at 3 times the size, 0.5 at 4.5 times, 0 at 6 times and beyond;
  - `gridLines(0.00005, 0.001)` and `gridLines(5, 100)` have a finite count of lines;
    `gridLines(0.001, 1000)` has `n` = 400 (Review Focus 3);
  - `axisLines(2.0)`: three segments from (0, 0, 0) to (1.2, 0, 0), (0, 1.2, 0), (0, 0, 1.2);
  - `gridText`: `grid 0.1 m`, `grid 5 mm`, `grid 5 m`, `grid 0.05 mm` for 0.00005;
  - `shownOf(...).grid` is the state of the layer `grid`; it does not depend on the
    selection or on an isolation.

- [ ] **Step 2: Run them.** `npm --prefix studio/web test -- grid show`. Expected: FAIL (no
  module `grid.ts`; no `grid` in `ShownLayers`).

- [ ] **Step 3: Write `view/grid.ts` and draw it.** The lines are in body axes, under the
  turned root of the stage, with the depth test on (a part hides the grid behind it; the
  grid hides a part behind it). They are not in the pick and not in the fit. The step and
  the lines are made again only when the size of the craft changes. The far lines fade to
  the colour of the view ground (`gridFade`), so that the edge of the grid is never seen as
  an edge, in each view (the edge can be inside the window: with two cards open, and in the
  Side and Front views, no size keeps it out).

- [ ] **Step 4: The layer, the switch and the foot line.** One switch "Grid and axes" in the
  layers card, on at the start. The foot line shows `gridText` at the left of the link
  state when the layer is on.

- [ ] **Step 5: Write the end-to-end steps:**
  - on `cat`: the foot line has `grid 0.1 m` (or the value that `gridStep` gives for the
    size of `cat`: read the size from the page hook and compute the expected text with the
    same series in the test, by a table, not by a call of the page code); the switch off
    removes the text and draws one frame; on again restores it;
  - a click at the screen place of a part, with the grid between the camera and the part
    (the view from below), selects the part;
  - Fit all gives the same view (within 1e-9) with the layer on and off;
  - after Fit all in the 3/4 view at 1600 x 900: a pixel on a grid line near the origin (a
    place that no part covers) is not the view ground, and the pixel at the screen place of
    the far end of the line x = 0, when that end is inside the window, is the view ground
    within 3 of 255 on each channel;
  - on `mistake_key` (no scene): no error in the console, the foot line has `grid 0.1 m`
    (Review Focus 3).

- [ ] **Step 6: Run the guard set.** Expected: all pass. The accepted pictures of the foot
  line change (the new text): look at each difference, then update them.

- [ ] **Step 7: Commit.**

### Task 3: WebGPU at the start

Gate: logic.

**Files:**
- Modify: `studio/web/src/lib/view/renderer.ts`, `routes/+page.svelte` (the hook
  `__studio.capture`), `studio/web/playwright.server.config.ts` or a new config beside it,
  `studio/web/package.json` (a script if a new config is made), `pixi.toml` (the task
  `e2e-page`, if a script is added)
- Create: `studio/web/e2e/webgpu.server.spec.ts` (name it as the neighbours of the server
  tier)
- Test: `studio/web/src/lib/view/renderer.test.ts`, the new spec

**Interfaces:**
- Produces:
  - `browserHasWebGpu(gpu?: { requestAdapter(): Promise<unknown> })`: true when the first or
    the second request gives an adapter.
  - `__studio.capture(): Promise<{ width: number; height: number; data: Uint8Array }>`: the
    pixels of one frame drawn into a render target (the trial has a model: `capture()` of
    its `cube.ts`). It is for tests only.

- [ ] **Step 1: Write the failing unit tests** (`renderer.test.ts`): a requester that gives
  null and then an adapter gives true, with two calls; one that gives null two times gives
  false, with two calls; one that gives an adapter at once gives true, with one call; one
  that throws gives false; no `gpu` gives false; `startRenderer` with `hasWebGpu` false gives
  the text `WebGL2 (this browser has no WebGPU)` (Review Focus 4).

- [ ] **Step 2: Run them.** Expected: FAIL (one call only today).

- [ ] **Step 3: Change `browserHasWebGpu`.**

- [ ] **Step 4: Write the end-to-end test on WebGPU.** It starts Chrome with the GPU flags
  of `studio/web/scripts/pictures.mjs` plus `--enable-unsafe-webgpu
  --enable-features=Vulkan`, opens the page of the sample craft with a point mass
  (`tests/craft/data/guide/cat_mass.yaml`, a real server, as the server tier does) with no
  `gl` parameter, and:
  - skips, with the reason in the report of the run, when `navigator.gpu.requestAdapter()`
    gives null two times in that browser, or when the adapter is a fallback adapter;
  - else expects `WebGPU` in the foot line; selects `Mass`; reads `__studio.capture()` and
    expects pixels that are not the ground colour inside the screen box of a part, inside
    `cube.rect()`, on a grid line (the screen place of a point of the line x = 0 that no
    part covers) and at the screen place of the centre of gravity.
  The test is in the run of `pixi run -e studio e2e-page`.

- [ ] **Step 5: Run the guard set.** Expected: all pass; the new test passes on this machine
  (the trial got the NVIDIA adapter with these flags) or is skipped with its reason. Say
  which in the report.

- [ ] **Step 6: Commit.**

### Task 4: The look of the cube and of the grid

Gate: look.

**Files:**
- Modify: `studio/web/src/lib/view/cube.ts`, `view/grid.ts`, `theme.css`, `theme.test.ts`,
  `studio/web/scripts/pictures.mjs` (pictures 12 and 13), `README.md` and the comment of
  `pixi.toml` if the command line of the pictures changes,
  `studio/web/e2e/pictures.spec.ts` and its accepted pictures where a picture changes

**Interfaces:**
- Consumes: Tasks 1 to 3.
- Produces: the standard pictures `01` to `13` in
  `~/claude-scratch/2026-11-30/studio-view-tools/final/`: `12-cube-top.png` (the MiniPOC
  after a click on the face Top), `13-grid.png` (the sample catamaran `cat_mass`, the 3/4
  view, the layer on).

- [ ] **Step 1: Make the "before" pictures** (the standard set on the tree of Task 3) in
  `.../studio-view-tools/task4/before/`.

- [ ] **Step 2: The cube.** The faces, the edges, the hover and the text take tokens of
  `theme.css` (a new token for each role that has none). The text of a face is 16 px when
  the face looks at the person. Measure the height of the letters of `Stbd` and of `Bow` in
  the 3/4 view (the ink box in a picture at device pixel ratio 1): 10 px or more; if not,
  make the cube larger (to 144 px at most) and say what was measured. The words read with a
  contrast of 4.5:1 on the face.

- [ ] **Step 3: The grid and the axes.** Tokens for the minor line, the major line and each
  axis line (the colours of the axes marker). Each has 3:1 or more on the view ground for the
  major line and the axes; the minor line may be fainter (it is not a signal on its own),
  and `theme.test.ts` says so. The grid must read on the light ground, through the pale
  ghost of the hull of the MiniPOC and behind the lofts; it must not take the eye from the
  craft. The axis lines read at the origin.

- [ ] **Step 4: The pictures.** The standard set and the two new ones; one more picture of
  the grid under the craft seen from the side (the grid is a line there) and one at
  1280 x 800. Look at each. No console error.

- [ ] **Step 5: Run the guard set; update an accepted picture only after a look at its
  difference.**

- [ ] **Step 6: Commit.**

### Task 5: The times, the tiers, the documents

Gate: logic.

**Files:**
- Modify: `docs/write-a-craft.md` (section 14: the cube, the layer "Grid and axes", the foot
  line), `README.md` if a sentence changes,
  `docs/superpowers/specs/2026-11-30-studio-view-tools-design.md` (a block "Results" at its
  end), `docs/superpowers/specs/2026-11-29-studio-page-redesign-design.md` (sections 10 and
  19: one sentence each that points to the view-tools design),
  `scripts/measure_workbench_page.py` and `studio/web/scripts/measure_page.mjs` if a new
  measure needs them
- Test: `tests/test_guide.py`, `tests/test_readme.py`

- [ ] **Step 1: Measure the times,** interleaved with the page of `main` (build it in the
  scratch folder; the trial has a model: `ab.sh`), 5 pages each, the MiniPOC, WebGL2 on the
  GPU: open with results kept, open with nothing kept, an orbit step, a pick, a click on
  `Mass`; new: a click on a face of the cube to the last frame of its flight, and the work
  of the main thread for each orbit frame. Report each time more than 10 % slower than
  `main` with its cause. Nothing is tuned.

- [ ] **Step 2: Run the tiers one time each,** under the cap, with logs in the scratch
  folder: `npm --prefix studio/web test`, `run check`, `run lint`; `pixi run -e studio
  e2e-page`; `pixi run -e studio test-studio`, `typecheck-studio`, `lint-studio`. The whole
  core tier (`pixi run pytest -q`) does not run when no file under `src/`, `tests/` or
  `vessels/` changed in the branch: say so, with the output of `git diff --stat
  main..HEAD -- src tests vessels`.

- [ ] **Step 3: Write the guide.** Each sentence true on the head; a word of the page in the
  guide is the exact word of the page.

- [ ] **Step 4: Write the block "Results"** at the end of the view-tools design: what
  exists; the tests and their counts; the times; what differs from the design; the limits a
  person can meet; what waits for Denis. It lists each ruling of the run (the controller
  gives the list).

- [ ] **Step 5: Run** `pixi run pytest -q tests/test_guide.py tests/test_readme.py`.
  Expected: PASS.

- [ ] **Step 6: Commit.**

### Task 6: The body axes beside the cube; the axes marker card goes

Gate: logic. It runs after Task 3 and before Task 4. (Written again on 2026-11-30: Denis
chose a small triad beside the cube, not lines on the cube.)

**Files:**
- Modify: `studio/web/src/lib/view/axes.ts` (the marker becomes the triad: no card, no
  words), `view/cube.ts`, `view/cube.test.ts`, `view/drawing.ts`, `routes/+page.svelte`,
  `panels/covers.ts`, `panels/Workbench.svelte` (`MARKER_HEIGHT`), `theme.css` and each file
  that names the axes marker; `studio/web/e2e/view.spec.ts` and each spec that names the
  marker
- Test: `view/axes.test.ts` (or the test file of the marker that exists), `view/cube.test.ts`,
  `e2e/view.spec.ts`

**Interfaces:**
- Consumes: `ViewCube` of Task 1 (its area, `rect()`, `show(on)`, the hook `__studio.cube`);
  the drawing of the axes marker of step 1 (an SVG that follows the view); the tokens
  `--axis-x`, `--axis-y`, `--axis-z` of Task 2.
- Produces:
  - The triad: three lines from one point with the letters `x`, `y`, `z` at their ends, in an
    area of `TRIAD_SIZE_PX` (64) by 64 CSS px, centred under the cube, 4 px under it. It is
    in the same area element as the cube and has no card, no border, no ground and no words.
  - `ViewCube.rect()` and the cover for the fit hold the cube and the triad.
  - `__studio.cube.triad()`: for each of `x`, `y`, `z`, the window places of the start and of
    the end of its line (CSS pixels), and `rect` (the box of the triad).
  - The hover text of the cube area: `Body axes: x forward, y starboard, z down`.
  - Deleted: the card of the marker, its words, its cover at the foot right,
    `MARKER_HEIGHT`, the argument `still` of `ViewCube`.

- [ ] **Step 1: Write the failing tests:**
  - unit: the direction on the screen of each line of the triad for a view is the direction
    of the body axis in that view (use the function of the marker that exists; if it has
    tests, they move with it): in the 3/4 view the line `z` goes down the screen; in the Top
    view the line `x` goes up the screen and the line `z` has a length of less than 2 px (the
    marker shows its sign for an axis along the view there: keep it);
  - end-to-end: no element of the old card is in the page (its words `forward`, `starboard`,
    `down` are not in the page text outside a hover text); the triad box is under
    `faceAt`'s cube box, centred within 2 px, and inside the window; at 1600 x 900 with
    nothing selected the right edge of the cube box is 8 px from the right edge of the
    window; in the 3/4 view the end of `z` is lower than its start, the end of `y` is on the
    side of the face Stbd and the end of `x` on the side of the face Bow (compare with
    `faceAt("ny")` and `faceAt("x")`); a screenshot of the triad box has pixels of each of
    the three axis colours; a click in the triad box selects nothing in the view; after F9
    the triad box has no pixel of an axis colour; after Fit all no shown part meets the box
    of the cube and the triad; an orbit of 30 steps gives no placement of the cube.

- [ ] **Step 2: Run them.** Expected: FAIL (the card is there; no triad under the cube).

- [ ] **Step 3: Move the triad and delete the card.** The triad is drawn again at each view
  (it is an SVG; no frame of the 3D view is needed for it). Its letters are 13 px or more,
  each in the colour of its axis. The placement of the cube places both. The text card and
  each thing that used the height of the marker use the free area with no cover at the foot
  right. Expected values of older tests that held the old free area change: update each
  after you understand it, and list them.

- [ ] **Step 4: The two carried items of the review of Task 1:** `show(false)` also turns
  the gizmo off (`gizmo.enabled`), so that a hidden cube takes no input; the observer that
  places the cube also watches text changes of the cards (`characterData`), and an orbit
  still gives no placement.

- [ ] **Step 5: Make the pixel checks of Task 1 robust** (the drawn cube at device pixel
  ratio 2; the F9 step): compare two screenshots of the area, one with the cube and the
  triad drawn and one with them hidden through the test hook `__studio.cube.show(on)`, so
  that the grid behind the cube does not count. Then take away the line that switches the
  grid layer off in those steps.

- [ ] **Step 6: Run the guard set.** The accepted pictures that held the marker card change:
  look at each difference, then update.

- [ ] **Step 7: Commit.**
