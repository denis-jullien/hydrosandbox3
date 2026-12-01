# Studio page: the view tools (view cube, grid and axes)

2026-11-30. A short design: a small slice between slice 2 and slice 3 of the page redesign
(`docs/superpowers/specs/2026-11-29-studio-page-redesign-design.md`). Its global constraints,
its tokens and its rules for tests, pictures and times apply here.

## 1. Intent and the reason

Denis looked at Tau (https://github.com/taucad/tau) and wants what its viewer has: the view
cube, the ground grid with the axes, and the Section and Measure tools. This slice gives the
first two. They help a person to know where the view looks and how large the craft is.

- Goal: a view cube that turns the view and shows its direction; a grid and three axis lines
  that give the scale and the origin.
- Not in this slice: Section and Measure (slice 4, with the cut of the reference tools); the
  tabs of a piece (their own design); a settings card as the one of Tau (field of view, up
  direction, matcap).
- Anti-goal: a view tool that makes the page draw when nothing moves, or that takes a click
  that was for a part.

## 2. What exists

- A bar of camera tools at the top centre of the free area: Fit, Top, Side, Front, Back, 3/4,
  Perspective / Orthographic, Layers (`panels/ViewBar.svelte`). A small axes marker at the
  foot right. The view draws on demand (`view/stage.ts`).
- A trial of the cube is done: `~/claude-scratch/2026-11-30/view-cube-spike/report.md`, code
  in the worktree `.../view-cube-spike/wt` (branch `spike-view-cube`, file
  `studio/web/src/lib/view/cube.ts`). The trial code is a model, not code to merge.

## 3. Approaches

**The cube.**

1. The package `@taulabs/three-viewport-gizmo` 3.0.0 (MIT; the fork that Denis named).
   **Chosen.** Measured in the trial: it works on WebGL2 and on WebGPU with the NVIDIA
   adapter, with settings only; the orbit step stays at 33.3 ms; the page grows by 28 kB gzip
   (+4.8 %). It has no dependency and no install script. Its cost: the version is three days
   old and has one maintainer.
2. A cube of our own (about 300 lines): no dependency and full control of the labels. Not
   chosen: it is work that the package already did. It is the fallback if an update of the
   package breaks the page.
3. The original `three-viewport-gizmo` 2.2.0: not chosen; it was not tried on WebGPU.

**The plane of the grid.**

1. The plane z = 0 of the body axes, with a grid line on each of the axes x and y.
   **Chosen by Denis** ("the grid should be aligned on origin, otherwise confusing"). It has
   an exact meaning: the grid is the plane of the origin, and each line is at a whole count of
   steps from it. On the MiniPOC it goes through the hull (the origin is the centre of
   gravity).
2. Under the craft (the lowest point of the lofts): it reads as a ground, as in Tau, and it
   does not cut the craft. Not chosen: a grid that is not at the origin says nothing exact.

## 4. The view cube

- The package, at the exact version 3.0.0, installed with `--ignore-scripts`. One module of
  ours wraps it (`view/cube.ts`); no other file imports the package.
- Settings (from the trial): `controlled: true` (the cube writes no camera: each pose goes
  through `stage.setView`, so the stage stays the one owner of the camera), `roll: false`,
  `frontDirection: -x` (with +x the label "Top" is upside down in our Top view), the type
  `rounded-cube` (the plain cube has gaps that the craft shows through).
- The place: the top right of the free area, 8 px from its edges. It moves when a card opens
  and when the window changes. It is never under a card.
- The faces: Top, Bottom, Bow, Stern, Port, Stbd. A click on a face gives the camera of our
  button for that side (Top, Side = Stbd, Front = Bow, Back = Stern); Port and Bottom are new
  views. A click on a corner gives the view from that corner. A drag on the cube turns the
  view.
- The bar keeps its buttons in this slice. The button and the cube stay in step in both
  directions. The 3/4 view moves to the corner Top-Bow-Stbd (it is 12 degrees from there
  today), so that the page has one 3/4 view and not two that are almost equal.
- The look: the colours and the font are the tokens of `theme.css`. The text of a face is
  16 px when the face looks at the person. On a slanted face it is smaller (a 3D label); the
  look task measures it and keeps it at 10 px or more in the 3/4 view.
- Fit and the first view keep the craft out from under the cube: the rectangle of the cube
  is a cover for the fit only.
- Draw on demand stays: the cube has no loop of its own. The page loads each font face before
  it makes the cube (the cube asks for one frame at each font load).
- A click or a drag on the cube selects nothing. The hover of the page works beside it.
- Known and accepted: a pointer move over the cube draws the whole scene again (7 frames for
  a sweep of 21 moves in the trial).
- **The body axes are a small triad beside the cube, and the card at the foot right goes
  away** (Denis, 2026-11-30). He first asked for the axes on the cube as in Tau ("can we have
  the axis drawn with the cube like tau ? then we can delete the bottom axis view"). A
  mock-up showed the fault of that: z points down and the craft is seen from above, so a
  line z on the cube is behind the cube in the usual view (Tau has z up). He chose the other
  form ("do B"): three short lines from one point, just under the cube, that turn with the
  view, with the letters x, y, z at their ends and the colours of the axis lines of the
  scene. All three are always in sight. It is the drawing of the marker of step 1, with no
  card and no words.
- The card with the words "x forward, y starboard, z down" is deleted. The hover text of the
  cube and of the triad is "Body axes: x forward, y starboard, z down" (P13 of the
  principles).
- F9 hides the cube and the triad together. The cover for the fit holds both.
- With no card at the foot right, the free area is wider and the cube is in the top right
  corner of the view.

## 5. The grid and the axes

- One layer, "Grid and axes", in the layers card. It is on at the start. (This is a change
  from "off at the start" in my first proposal: Denis liked the grid of Tau. One default.)
- The grid: square cells on the plane z = 0 of the body axes. The origin is a crossing of
  two grid lines: each line is at a whole count of steps from the origin, and the axes x and
  y lie on grid lines. The step is the value of the series 1, 2, 5 times a power of ten that
  is nearest to one twentieth of the size of the craft; it does not change with the zoom. A
  heavier line each ten cells, counted from the origin. With no craft that builds, the step
  is 0.1 m.
- The grid is discreet (Denis: "grid on tau seamed more discrete, maybe transparency?"):
  thin lines of one dark tone that are transparent, about 10 % for a line and 22 % for a
  heavier line (the look task tunes the values). A line over a part only tints the part. The
  grid is not a signal on its own, so its lines have no contrast minimum.
- The grid reaches 6 times the size of the craft from the origin and becomes fainter from 3
  times: the fade is round, by the distance from the origin. Its end can be inside the window
  (with two cards open, or in the Side view, no size keeps it out), but it is never seen as
  an edge.
- The foot line gives the step when the layer is on: `grid 0.1 m`.
- The axes: three lines from the origin of the body, each along the positive direction (x
  forward, y starboard, z down), with the colours of the axes marker, 0.6 of the size of the
  craft long.
- The grid and the axes are behind the craft where the craft covers them, and the craft is
  behind the grid where the grid covers it: the grid is a real plane in the scene. They
  cannot be picked, and Fit does not count them.
- In a tab of a piece (its own design), the same layer is at the origin of the piece.
- They work on WebGL2 and on WebGPU. The builder chooses lines or a node material; the model
  of Tau is `packages/viewer/src/graphics/three/materials/infinite-grid-material.ts`
  (Apache-2.0: if code is copied, its notice comes with it).
- Later, not now: after a trim, the grid can be the water surface.

## 6. WebGPU at the start of the page

The trial found that a headless Chrome gives no WebGPU adapter at the first call and gives
the NVIDIA adapter at the next one; the page asks one time, so it starts on WebGL2. The page
asks a second time after a null. One new end-to-end test opens the page on WebGPU with the
NVIDIA adapter and checks that the craft, the cube, the grid and the mass marks are drawn (by
a read-back of the frame); it is skipped, with the reason, when the browser gives no adapter.
This closes the wait "WebGPU on the NVIDIA card is still not tried".

## 7. Tests, pictures and times

- Unit tests: the pose of the cube to our view and back; the step of the grid for sizes from
  1 mm to 100 m; each grid line is at a whole count of steps from the origin.
- End-to-end: a click on each face gives the camera of its button; the page draws no frame
  when nothing moves, after each cube action; a click on the cube over a part selects nothing;
  after Fit the craft is not under the cube; the layer switch hides the grid and the axes; the
  foot line gives the step.
- Pictures: the standard pictures change (the cube, the grid). Two new ones: the cube after a
  click on Top; the grid and the axes on the sample catamaran. Denis sees them before a merge.
- Times, measured as in slice 2 and interleaved with the page of `main`: the open (the fonts
  load before the stage now), the orbit step, the pick. A time more than 10 % slower is
  reported with its cause; it is not tuned.

## 8. What this changes in the page redesign design

- Section 10: the camera bar stays; the cube is added; the 3/4 view moves by 12 degrees.
- Section 6: the axes marker card at the foot right is deleted; the body axes are a small
  triad under the cube.
- Section 19: the two risks "a view cube ... is not tried" and "WebGPU on the NVIDIA card is
  still not tried" are closed by the trial and by section 6.
- The layers card gets one layer.

## 9. Left to the builder

The way the grid is drawn; the names inside `view/`; the exact font size and the size of the
cube within the rules of section 4; how the test of section 6 starts its browser.

## 10. My calls, for Denis to check

Decided by Denis: the grid is on the plane of the origin, with lines through the origin
(section 3), and it is discreet and transparent (section 5); the body axes are a small triad
beside the cube and the axes marker card is deleted (section 4).

- The layer is on at the start (section 5).
- The bar keeps its five view buttons beside the cube (section 4).
- The face words are Top, Bottom, Bow, Stern, Port, Stbd (section 4).
- The 3/4 view moves to the cube corner (section 4).
- Section 6 is in this slice.

## Results of the view-tools slice (2026-11-30)

This block is the record of the build of this design on the branch `studio-view-tools` (from
`main` bd72445), in six tasks of the plan `docs/superpowers/plans/2026-11-30-studio-view-tools.md`:
Task 1 (the cube), Task 6 (the body axes beside the cube), Task 2 (the grid and the axis lines),
Task 3 (WebGPU at the start), Task 4 (the look), Task 5 (the times, the tiers, the documents),
built in the order 1, 2, 3, 6, 4, 5. The text above is the design as Denis approved it, with the
changes of sections 4 to 7 that his decisions made during the build. Where the build differs
from it, item 4 says so. Each number says how it was found: "measured in Task 5" (the logs are in
`~/claude-scratch/2026-11-30/studio-view-tools/task5/`), or "reported by Task N" (the report of
that task). The records of the run (the ledger, the reports, the reviews, the pictures, the
logs) are outside the repository, in `~/claude-scratch/2026-11-30/studio-view-tools/` and in the
folder of the run of the plan. A final review of the whole branch came after Task 5, and one fix
wave after the final review (item 8).

### 1. What exists

The page (`studio/web/`); no file under `src/`, `tests/`, `vessels/` or `studio/server/`
changed in the branch.

- The view cube (Task 1; the look of Task 4): `view/cube.ts` wraps the package
  `@taulabs/three-viewport-gizmo` at the exact version 3.0.0 (installed with
  `--ignore-scripts`); no other file imports it. Controlled mode (each pose of the cube goes
  through `stage.setView`), roll off, `frontDirection` -x, the type `rounded-cube`. The cube is
  136 px with an edge radius of 0.16 of a face half width; its words are 18 px, weight 600,
  with an anisotropic filter of 8 samples. Its colours are tokens of the page (faces
  `--panel-background`, words `--panel-text`, edges `--panel-border`; under the pointer the
  colours of a chosen row). It is at the top right of the free area, 8 px from its edges. It
  is placed again after a change of a card, a bar or the window, at most one time in an
  animation frame, and not during an orbit (V7).
- A click on a face gives the view of its button: Top, Side (`Stbd`), Front (`Bow`), Back
  (`Stern`). `Port` and `Bottom` give new views. A click on an edge or a corner gives the view
  from it. A drag on the cube turns the view. A click or a drag on the cube selects nothing.
  The 3/4 view and the first view look from the corner Top-Bow-Stbd, (1, -1, 1) / sqrt(3), at
  the same distance as before (reported by Task 1).
- Fit, the Fit of a selection, the first view, a view button and a click on the cube put the
  target at the centre of the fit area: the larger strip of the free area out of the area of
  the cube and the triad (`fitAreaOf`, `freeIn` of `view/camera.ts`; V8).
- The page loads its font faces before it makes the stage (`view/start.ts`): the cube asks for
  one frame at each font load.
- The body axes (Task 6; the look of Task 4): `view/axes.ts`, `BodyTriad`, an SVG of 80 px
  under the cube (4 px gap), with an arrow of 26 px and a letter of 14 px for each body axis,
  and a sign (a circle of 12 px with a dot or a cross) for an axis across the screen. Each line
  and letter has a casing in the colour of the view ground. The area of the cube and the triad
  is 136 x 220 px; its hover text is `Body axes: x forward, y starboard, z down`. The axes
  marker card at the foot right, its words and `MARKER_HEIGHT` are deleted. F9 hides the cube
  and the triad with the cards (V6); a hidden cube takes no input and is no cover of the fit.
- The grid and the axis lines (Task 2; the look of Task 4): `view/grid.ts` and a line material
  of ours in `view/lines.ts` (`PlaneFade`). Square cells on the plane z = 0 of the body axes;
  each line at a whole count of steps from the origin; the step is 1, 2 or 5 times a power of
  ten, the nearest in log to a twentieth of the size of the craft; with no scene or no loft
  yet, 0.1 m (V12); a heavy line each tenth line. The lines reach 6 sizes (400 steps at most)
  and fade from 3 to 6 sizes by the distance from the origin (round, V10, V11), and with the
  angle of the line of sight to the plane, from alpha 0 at 10 degrees to the full alpha at 30
  degrees (V16). One tone (`--grid-line`) with the alpha 0.07 (a line) and 0.15 (a heavy
  line); depth test, no depth write, the first of the transparent objects (V13). Three opaque
  axis lines from the origin, a quarter of the size long and 1.5 px wide, in `--axis-x`,
  `--axis-y` (#1a7e37, V15) and `--axis-z`. Not picked, not in a fit.
- The layer "Grid and axes" under the heading `Marks` of the layers card, on at the start
  (`shownOf(...).grid`). The foot line gives the step when the layer is on: `grid 0.1 m`
  (`gridText`; under 0.01 m in mm).
- WebGPU at the start (Task 3): `browserHasWebGpu` (`view/renderer.ts`) asks for an adapter a
  second time after a null; a request that throws gives WebGL2. `Stage.capture` draws one frame
  with the cube into a render target and reads it back (`__studio.capture`). The end-to-end
  test `e2e/webgpu.server.spec.ts` (the project `webgpu` of `playwright.server.config.ts`, with
  the GPU flags and `--enable-unsafe-webgpu --enable-features=Vulkan`) opens `cat_mass` on a real
  server and checks by a read-back that the parts, the faces of the cube, a heavy grid line and
  the disc of the centre of gravity are drawn; its init script gives null at the first adapter
  request of the page, so that each run tests the second request (V14). The shared server
  helpers moved to `e2e/server.ts`.
- Test hooks: `__studio.cube` (`rect`, `cubeRect`, `triad`, `faceAt`, `atTarget`, `placed`,
  `show`), `__studio.grid`, `__studio.capture`.
- `studio/web/scripts/pictures.mjs` makes three new pictures: `12-cube-top.png` (the Top view
  after a click on the face Top), `13-grid.png` (cat_mass in the 3/4 view: the grid and the axis
  lines) and `14-triad.png` (the cube and the triad at a device pixel ratio of 3) (Task 4).
- The measure scripts (Task 5): `studio/web/scripts/measure_page.mjs` and
  `scripts/measure_workbench_page.py` have the measures of item 3 (the work of the input
  handlers of an orbit move; on a second page of each server: the frames after a click that
  clears the selection, the clicks on the faces of the cube, with the counts of WebGL2 calls
  and the long animation frames; the orbit in each state of the cube and of the grid layer),
  `--tools`, `--kept-from`, the field `has_cube`, and the page folder of
  `HYDROSANDBOX_STUDIO_PAGE`. The interleaved run of item 3 ran before the orbit in each state
  was added; the split run used the script as committed.

The pictures of the end of the slice, 1600 x 900, WebGL2 on the GL of the NVIDIA card:
`~/claude-scratch/2026-11-30/studio-view-tools/final/` (`01-open.png` to `14-triad.png`;
reported by Task 4). No accepted picture of `e2e/pictures.spec.ts` changed in Task 4. They are
not in the repository.

### 2. The tests and their counts

The counts grew in the slice from those of `main` (item 2 of the results of slice 2 in the
page design: page unit tests 436 in 45 files, end-to-end steps 114 on recorded messages and 2
on a real server): page unit tests 491 (47 files), end-to-end steps 132 on recorded messages
and 3 on a real server (the new WebGPU test). Reported by Task 4 on `bcebcf6` (logs in
`task4/`), and seen again in Task 5 on the same page code (the table). The fix wave added two
unit tests (one in a new file) and one end-to-end step: 493 (48 files) and 133 (the counts and
the runs of the wave are at the end of this item). The core and the server
did not change (`git diff --stat main..HEAD -- src tests vessels studio/server` is empty;
`task5/tiers/core-diff.txt`), so their counts are those of `main` and the whole core tier did
not run again (the core default tier: 2628 passed on `282dbc4`, as the results of slice 2 in
the page design say; Task 5 saw no log of it). The server tests ran one time in Task 5.

Task 5 ran the tiers one time on `bcebcf6` with the two measure scripts of Task 5 (the page
code of the tree of Task 4), one at a time, each under a 6 GB memory cap (logs in
`task5/tiers/`). They ran before the user asked for fewer runs on his machine; after that
message only the tests of the documents ran.

| Tier | Result | Time |
|---|---|---|
| `npm --prefix studio/web test` (vitest) | 491 passed (47 files) | 2.6 s |
| `npm --prefix studio/web run check`, `run lint` | 0 errors, 0 warnings; formatting clean | 9 s |
| `pixi run -e studio e2e-page` (build, `e2e`, `e2e:server`) | 132 passed (7.7 min), then 3 passed (15.7 s; the WebGPU test ran on the NVIDIA adapter, not skipped) | 8 min 6 s |
| `pixi run -e studio test-studio` | 107 passed | 99 s |
| `pixi run -e studio typecheck-studio`, `lint-studio` | 0 errors; all checks passed | 3 s |
| `pixi run pytest -q tests/test_import_boundary.py` (it reads `scripts/`); `ruff check` and `basedpyright` on `scripts/measure_workbench_page.py` | 15 passed; clean; 0 errors | 8 s |
| `pixi run pytest -q tests/test_guide.py tests/test_readme.py`, after the documents | 29 passed, 1 deselected | 36 s |

`e2e-page` builds the page into `studio/web/build` (the folder that a studio server of the
checkout serves) before its tests. The cost of this slice for the test tier: the replay tier of
the page tests draws in software (SwiftShader). This slice makes each frame there about 67 %
longer (about 133 ms on `main`, about 222 ms on the branch; item 3), and the tier went from
about 3.2 to about 7.7 minutes: the 114 tests that are also on `main` went from 193.7 s to
262.7 s (+36 %), and the 18 new tests take 199.6 s (the final review, from the two logs
`task5/tiers/e2e-page.log` and
`~/claude-scratch/2026-11-30/studio-redesign/slice2/merge/e2e-page.log`). Two new steps of the
cube also wait about 23 s each for idle frames (the comments of `e2e/view.spec.ts`). On the
graphics card the page is not slower in this way: an orbit step is two display frames on both
(item 3).

What the new tests hold, by task (reported by each task):

- Task 1, the cube: unit tests of `cube.ts` (the faces z, ny, x and nx give the camera of the
  buttons Top, Side, Front and Back within 1e-6, also orthographic; Port and Bottom; a pose on
  the vertical; the 3/4 view on the corner; the place; `faceOnScreen`; `axisEndOf`) and of
  `camera.ts` (`freeIn`, `targetAtCentre`); end to end on `cat`: a click on each of four faces
  gives the view of its button and then no frame in 2 s; a click or a drag on the cube over a
  part selects nothing and the view does not jump; the first view, Fit and the Fit of a
  selection keep the parts out from under the cube (with control fits that put a part under
  it); at 1280 x 800 with two cards the cube is in the window and under no card; at a device
  pixel ratio of 2 the drawn cube keeps its size and place after a resize; F9 hides the cube.
- Task 6, the body axes: unit tests of the triad (the directions of the arrows for the body
  axes, the signs, the box); end to end: the drawn SVG of the triad follows the view (Top,
  after an orbit, after F9 and a view of Quick find), the hover text, the words of the old card
  are not in the page, the area is hidden after F9.
- Task 2, the grid: unit tests of `gridStep` (1 mm to 100 m), `gridLines` (each line a whole
  count of steps from the origin; a finite count for crafts of 1 mm and 100 m), `gridFade`,
  `gridSize`, `shownOf(...).grid`; end to end: the layer switch hides the grid and the axis
  lines, the foot line gives the step, `mistake_key` has a grid of 0.1 m, the pixels of the fade
  (round, the far end, the cut at the camera plane), a click on a part through the grid selects
  the part, Fit all is the same with the layer on and off.
- Task 3, WebGPU: unit tests of `browserHasWebGpu` (no `navigator.gpu`, null two times, a request
  that throws, the second request after a null); the WebGPU test of item 1 (it failed with the
  second request removed, and with the cube out of the capture).
- Task 4, the look: the contrast of the tokens that the cube reads (`theme.test.ts`), the box of
  the triad for 503 views, `gridSightFade`; end-to-end checks of the grid moved to places that
  hold the fade with the angle, with tighter tolerances; no accepted picture of
  `e2e/pictures.spec.ts` changed in the branch.
- The fix wave (item 8): a unit test of `labelCovers` (`cube.test.ts`: the rectangles that a
  label of a mark keeps off, with the cube shown and hidden); a unit test that reads the cut
  rule of three.js 0.187 in the file that the page imports (`view/lines.test.ts`); one end-to-end
  step on `cat_mass` (the label of the total keeps off the cube and the triad; it failed on the
  page before the fix); "the fade is round" compares the sums of squares of 5 x 5 px.

The counts at the end of the branch, each with its tree and who ran it:

- The whole page tiers ran in Task 5 on the page code of `ae3da6b` (that of `bcebcf6`): vitest
  491 (47 files), `e2e-page` 132 + 3, the server tests 107 (the table above).
- The fix wave ran only the tests that cover its changes (V17), each on the tree of the wave
  at the time of its run (the unit tests and the first end-to-end runs on its first commit;
  the tests of the documents and the changed step of slice 2 on its later commits):
  vitest of `cube.test.ts` (16) and `lines.test.ts` (1), then the whole vitest one time: 493
  passed (48 files); `check` 0 errors, `lint` clean; after one build of the fixed page, three
  end-to-end tests by title (the new label step, "F9 hides the view cube and the triad", "the
  fade is round"): 3 passed; then the label step of slice 2 after its change (A1 in item 8): 1
  passed. After the documents: `tests/test_guide.py`, `tests/test_readme.py`
  and `tests/test_import_boundary.py`, 44 passed, 1 deselected; `ruff check` of
  `scripts/measure_workbench_page.py` clean.
- The controller ran the whole page tier one last time, on the tree after the fix wave
  (`0d4b61a`): `e2e-page` 133 passed (7.9 minutes), then 3 passed (the server tests and the
  WebGPU test). The commit after it changes documents and comments only.

### 3. The times

All measured in Task 5, interleaved with the page of `main`. A is the page of `main` (bd72445),
B the page of the branch head (bcebcf6); each was built from a git worktree in the scratch
folder (`task5/build-A`, `task5/build-B`). Both ran with the same server code (that of the
checkout: `git diff --stat main..HEAD -- studio/server src tests vessels` is empty), the same
copy of the kept results of the MiniPOC (`task5/kept-minipoc`, one copy for all rounds), and the
measure scripts of Task 5 before the orbit in each state was added. The order of the rounds: A B
B A A B B A A B, from 21:27:02 to 21:45:18 (`task5/ab/run.log`). Each round is
`scripts/measure_workbench_page.py --runs 1`: one counted open with results kept and one with
nothing kept (each after one open that is not counted), then one page that is open; so each
value of A and of B is the median of 5 pages. Each server and the script ran under a 6 GB memory
cap; a headless Chrome with `--enable-gpu --ignore-gpu-blocklist --use-angle=gl`, `?gl=webgl2`,
1600 x 900. The GL renderer of each round: `ANGLE (NVIDIA Corporation, NVIDIA GeForce RTX 5060
Ti/PCIe/SSE2, OpenGL ES 3.2)`. The field `has_cube` of each round is false for A and true for B:
the variable `HYDROSANDBOX_STUDIO_PAGE` reached each server. The results:
`task5/ab/<round>-<A|B>/page_times.json` and `interact-0.json`; the table: `task5/ab/table.txt`.

| What | A, median | B, median | Change | A: rounds 1, 4, 5, 8, 9 | B: rounds 2, 3, 6, 7, 10 |
|---|---|---|---|---|---|
| Open with results kept, to the first frame with all parts and both references | 2.215 s | 2.159 s | -2.5 % | 2.215, 2.242, 2.193, 2.457, 2.184 | 2.189, 2.167, 2.159, 1.891, 1.878 |
| Open with nothing kept, to the same frame | 9.223 s | 8.980 s | -2.6 % | 9.212, 9.348, 9.126, 9.375, 9.223 | 8.980, 9.140, 8.928, 8.964, 9.122 |
| Open with nothing kept, to the `craft` message with no waiting check | 11.56 s | 11.27 s | -2.6 % | 11.51, 11.65, 11.44, 11.66, 11.56 | 11.26, 11.45, 11.22, 11.27, 11.50 |
| An orbit step (50 steps on each page) | 33.3 ms | 33.3 ms | 0 % | 33.35, 33.3, 33.3, 33.4, 33.3 | 33.3, 33.4, 33.3, 33.3, 33.3 |
| A pick click to the mark of its key in the text (20 picks on each page) | 9.6 ms | 10.55 ms | +9.9 % | 9.3, 9.5, 9.95, 9.9, 9.6 | 10.6, 9.5, 10.05, 10.55, 10.6 |
| A click on the row `Mass` to the frame after its marks (20 clicks) | 47.95 ms | 47.9 ms | -0.1 % | 47.9, 48.0, 48.0, 47.9, 47.95 | 47.9, 47.75, 48.0, 47.9, 48.05 |
| An orbit step with the group `Parts` / `Mass` selected (50 steps each) | 33.35 / 33.3 ms | 33.3 / 33.3 ms | 0 % | | |
| The work of the main thread in each drawn frame of that orbit, `Parts` | 0.7 ms | 1.0 ms | **+43 %** | 0.7, 0.9, 0.8, 0.7, 0.7 | 1.1, 1.0, 1.0, 0.7, 1.0 |
| The same, `Mass` | 1.1 ms | 1.4 ms | **+27 %** | 1.0, 1.1, 1.1, 0.9, 1.1 | 1.4, 1.4, 1.4, 1.3, 1.3 |
| New: the work of the input handlers of each pointer move of that orbit, `Parts` / `Mass` | 0.3 / 0.3 ms | 0.4 / 0.3 ms | **+33 %** / 0 % | 0.3, 0.35, 0.3, 0.3, 0.3 | 0.4, 0.4, 0.4, 0.2, 0.3 |
| A pick with the layer "Mass and sensors" on | 9.15 ms | 9.45 ms | +3.3 % | 8.75, 9.2, 9.15, 9.05, 10.05 | 9.45, 9.2, 8.75, 10.15, 9.95 |
| New: a click that clears the selection, frames drawn after it (5 clicks) | 1 | 1 | | 1 in each click | 1 in each click |
| New: the same, the work of that frame | 1.2 ms | 1.4 ms | **+17 %** | 1.2, 1.3, 1.1, 1.0, 1.2 | 1.4, 1.4, 1.4, 1.5, 1.5 |
| New: the same, from the click to the frame after the drawn frame | 27.7 ms | 27.6 ms | -0.4 % | 19.8, 27.7, 28.1, 17.7, 31.0 | 28.9, 22.0, 19.6, 29.3, 27.6 |
| New, B only: the same with the layer "Grid and axes" off | | 28.4 ms; 1 frame; work 1.0 ms | | | 24.8, 22.2, 29.4, 28.4, 29.8 |
| New, B only: a click on the face Top of the cube from the 3/4 view, to the frame after the last frame of the turn (5 clicks) | | 424.1 ms, 25 frames | | | 424.1, 423.8, 424.1, 424.1, 424.0 |
| New, B only: the same for the face Stbd | | 174.4 ms, 10 frames | | | 174.6, 174.3, 174.4, 174.6, 174.4 |

No long task (50 ms or more) in any orbit, pick, click on `Mass`, click that clears the
selection or turn of the cube, on A or on B. The observer of `long-animation-frame` gave no
entry, also in the probe of the replay tier below, where each frame was a long task of 130 to
225 ms: so its silence shows nothing, and the long tasks are the measure. Three long tasks in
each open with results kept on A, four on B (in all 651 and 688 ms, medians; +5.7 %). The
server starts in 0.23 s on both.

The times more than 10 % slower than A, with what the measures show:

- **The work of a drawn frame of an orbit (+43 % with `Parts`, +27 % with `Mass`; about +0.3
  ms).** The change is measured; its cause is not shown. A second run on B split the frame
  (`task5/split/`, rounds A B B A A B, one page each, `--tools`; each B page does the orbit in
  each state of the cube and of the layer "Grid and axes", in an order and its reverse): the work
  of a frame is 0.95 ms with the cube and the grid, 0.9 ms with the grid off, 0.5 ms with the
  cube hidden by its test hook, 0.4 ms with both off (medians of 6 orbits each); A in the same
  run: 0.85 ms. The WebGL2 draw calls of a frame (counted by a wrapper of the WebGL2 calls): A
  45; B 79 with the cube and the grid, 74 with the grid off, 50 with the cube hidden, 45 with
  both off. So in a frame of B the cube with its triad takes about 0.45 to 0.5 ms and 29 draw
  calls, and the grid and the axis lines about 0.05 to 0.1 ms and 5 draw calls. The hook hides
  the cube and the triad together, so the split does not separate the draw of the cube from the
  work that the triad makes in a frame. (The trial measured `render()` of the cube at 0.39 to
  0.44 ms a frame.) The split does not show why B is slower than A: with the cube and the grid
  off, B was 0.40 ms against 0.85 ms of A, with the same 45 draw calls. That run was made in
  other conditions than the run above: nothing selected (the run above had `Parts` selected), a
  second page of each server, and a wrapper on each WebGL2 call; A was 0.85 ms there against
  0.7 ms in the interleaved run. A has the axes marker card, but the measure did not split the
  frame of A. A CPU profile of one orbit frame on each page would show the cause; it was not
  made. The orbit step does not change: 33.3 ms, two display frames at 60 Hz.
- **The work of the input handlers of a move with `Parts` (0.3 to 0.4 ms, +33 %).** The cause
  is not shown. The difference is one step of the clock of the page (0.1 ms); with `Mass` and
  in the split run each state gives 0.3 ms. The input handler of B also turns the cube and
  draws the triad again (`watchView` of `cube.ts`); A draws the marker card there. A CPU profile
  of the moves would show it.
- **The work of the frame after a click that clears the selection (+17 %, 1.2 to 1.4 ms).**
  The difference is measured; its cause is not shown. The frame has 79 draw calls on B and 45
  on A, but that count does not explain it: with the layer "Grid and axes" off, the frame of B
  has 74 draw calls and 1.0 ms of work, less than the 1.2 ms of A (the table, the row of these
  clicks with the layer off; `task5/ab/table.txt`). Those clicks come later in the page, after
  the clicks on the cube, so their order can also change the time. The first click of each
  page B is about 1 ms more than the next clicks (2.3 to 2.4 ms against 1.1 to 1.7 ms); no
  shader program is made (0 `createProgram`, 0 `compileShader` in each click). What that first
  millisecond is, is not shown. The clicks of B in the order grid on, off, off, on (or a CPU
  profile) would show the cause; they were not made.
- The time from such a click to the frame after its frame is the same on A and B (27.7 and
  27.6 ms); for the first click of each page it is 17.7 against 25.2 ms (+42 %). It is the
  wait for the display frame: the drawn frame starts 3 to 16 ms after the click on both pages,
  as the click falls in the frame of 16.7 ms, and its work is 1 to 2.4 ms.

The pick is 9.9 % slower (9.6 to 10.55 ms), just under the limit. The picks take two parts in
turn and are in two groups: `rudder_stbd` 7.55 to 8.05 ms on A, 7.7 to 8.3 ms on B;
`front_foil` 11.65 to 11.95 ms on A, 12.2 to 13.25 ms on B (the medians of each page, from
`pick_ms` of `task5/ab/<round>-<A|B>/interact-0.json`; the even picks are `rudder_stbd`). The
median of 20 picks lies between the two groups, so it moves more than each group. The measure
does not split the work of a pick; the cube draws in the frame of a pick too, but its part in
the pick was not measured.

The open of B is not slower. B has the `scene` message 0.3 s earlier than A (1.62 against
1.93 s with results kept, 1.52 against 1.81 s with nothing kept, each round); its first frame
is 2.5 % earlier. The cause of the earlier `scene` is not shown.

The turn of the cube: 25 frames in 424 ms for Top, 10 frames in 174 ms for Stbd; each frame of
a turn 1.0 to 1.3 ms of work (medians), at most 16.8 ms to the next frame: no lost display
frame.

The frames after a click that clears the selection in the replay tier of the page tests (the
question of Task 2: two frames of about 200 ms each). Measured with a probe under the settings
of `playwright.config.ts` (the Chrome of the machine, headless, no launch flag, 1280 x 800,
`vite preview`, the record of `cat`), on the page of A and of B (`task5/probe/`, not
interleaved, one run each): the renderer of that tier is
`ANGLE (Google, Vulkan 1.3.0 (SwiftShader Device (Subzero) (0x0000C0DE)), SwiftShader
driver)`, a software rasteriser on the CPU. There each drawn frame is one long task: on A 131
to 136 ms (17 draw calls); on B 222 to 225 ms with the grid (51 draw calls) and 182 to 187 ms
with the grid off (46 draw calls). An orbit frame takes the same time (117 to 133 ms on A, 217
ms on B, the time to the next frame). Each click made one frame, with no shader program made,
and the second and third clicks cost the same as the first. So the frames of about 200 ms are
the cost of any frame of the page on SwiftShader at 1280 x 800, not of the click: on the head,
the grid adds about 40 ms to such a frame, and the cube with the rest of the branch about 50
ms (not split). On the GPU (the MiniPOC, above) such a click makes one frame of 1.2 to 1.4 ms
of work. Not shown: why the probe of Task 2 saw two frames for each click and this probe one
(the probe of Task 2 ran on the trees of Task 2 and on b4aa48f).

The size of the built page (the files `.js`, `.css` and `.html`, gzip at level 9;
`task5/size.txt`): A 2 085 767 B (gzip 578 269 B), B 2 171 599 B (gzip 608 972 B): +85 832 B
(+4.1 %), gzip +30 703 B (+5.3 %). The trial gave +78 683 B and +27 965 B gzip with the cube
alone. The source maps of a build of B (`vite build --sourcemap`, `task5/size-split.txt`) give
71 918 B of the package of the cube (about 84 % of the growth); its part alone is 26 480 B
gzip (an estimate: gzip of that part apart from the rest).

The machine: one RTX 5060 Ti (16 GB, 11.5 GB free, 0 to 19 % in use at the start of each
round), shared with the desktop, Zed (204 MiB) and the corpus server (202 MiB, idle); a studio
server of the user (idle, not used); no other heavy job of this task at the same time. The
load average was 0.73 to 1.22 at the start of the rounds (`task5/ab/machine-*.txt`).

### 4. What differs from the design

Decisions of Denis during the build (2026-11-30). These are his, in his words; they are not
rulings. Sections 3 to 5 above already have them.

- The view cube of the package goes into the page ("ok", after the trial).
- "humm the grid should be aligned on origin, otherwise confusing": the grid is the plane
  z = 0 of the body axes, with lines through the origin (not a ground under the craft).
- "grid on tau seamed more discrete, maybe transparency?": thin transparent grid lines.
- "can we have the axis drawn with the cube like tau ? then we can delete the botom axis
  view ?" and, after a mock-up showed that a line z on the cube is behind the cube when the
  craft is seen from above, "do B": a small triad under the cube with all three lines always
  in sight; the card at the foot right is deleted.
- "yes runed first": a process with states uses the library `runed` first, XState in reserve.
  This is for later slices; nothing of it is in this slice.
- The word Top on the cube: "a" (setting A, as built): the word is upright in the Top view
  (the bow is up) and upside down in the usual 3/4 view. He saw the picture of both settings
  (`~/claude-scratch/2026-11-30/studio-view-tools/task4/top-word-compare.png`).

The rulings of the controller in this run, in the order of the ledger, each with its cost if
it is wrong (in the words of the list of rulings of the run, `task-5-rulings.md` in the folder
of the run of the plan). "(D)" marks a ruling that changes what this design or the page design
says; the others do not change the text of a design (they are about a choice that the design
left open, or about how the run was made). Denis has not seen them. The fix wave made the costs
of V8 and V12 more exact (final review, M5) and added V17 to V19; the controller added V20 and
V21 after the review of the wave.

- V1: Task 2 added a page hook for the size of the craft that the grid uses. Cost if wrong:
  none.
- V2: in the unit tests of the cube a face pose is written by hand in the form of the package;
  the end-to-end steps are the proof against the real cube. Cost if wrong: a unit test that
  proves less than it says; the end-to-end steps catch a wrong face.
- V3: the size of the cube is one constant; the look task changed it with the expected value
  of its test. Cost if wrong: none.
- V4: models of the run: builders and task reviewers on Opus, the look task and the final
  review on Fable, small re-checks on Sonnet. Cost if wrong: money or a weaker task.
- V5: no approval round for the plan (the standing workflow: the design is approved, the plan
  is written and run, the merge is his decision after pictures). Cost if wrong: work on a plan
  he would have changed; nothing is merged without him.
- V6: the cube (and the triad) hide with F9, as the camera bar does. Cost if wrong: one line.
- V7: the placement of the cube does not run during an orbit; it runs when a card or the
  window changes. Cost if wrong: a place of the cube that is one frame late after a card
  change.
- V8 (D): a view button and a click on a face of the cube put the target at the centre of the
  fit area (the free area out of the cube), as Fit does, not at the centre of the whole free
  area. Cost if wrong: the views of the buttons and of the cube are centred on the fit area,
  not on the whole free area: at 1280 x 800 with two cards open the target is 114 px lower
  than slice 1 put it.
- V9: the triad of the package is not used: it draws the world axes of three.js, where y and z
  point the other way from the body axes. (Later replaced by Denis's choice of a triad beside
  the cube.) Cost if wrong: none now.
- V10: the grid reaches 6 times the size of the craft and fades from 3 times; its end can be
  inside the window but is never seen as an edge. The plan said "3 times" and "the edge is not
  in the window", which cannot both hold (measured: the edge was 116 to 129 px inside the
  window after Fit). Cost if wrong: a person who zooms far out sees the grid end in nothing.
- V11: the fade of the grid is round (by the distance from the origin) and is worked out for
  each drawn point. Cost if wrong: a material of ours for the grid lines that must hold on
  WebGL2 and WebGPU; it copies one rule of three.js 0.187 (the cut of a line at the camera
  plane), which a test guards.
- V12: with a scene and no part yet, the grid uses the step of "no craft" (0.1 m). Cost if
  wrong: the grid is made again one time for each part that makes the craft larger while the
  parts come in at an open.
- V13: the grid lines are transparent with no contrast minimum (the grid is not a signal on
  its own); the three axis lines stay solid with 3:1. Cost if wrong: an order fault between
  the grid and a faint loft behind the plane (a tint).
- V14: the WebGPU test forces the first adapter request of the page to null, so that it proves
  the second request each time. Cost if wrong: none.
- V15: the green of the y axis is #1a7e37 (one step darker than the marker of step 1), so that
  the letter y has 4.5:1 on the view ground. The SVG of the triad keeps a name for a screen
  reader with the axis words. Cost if wrong: none.
- V16 (D): look values: the cube is 136 px with tighter corners; its words are 18 px face on
  (section 4 says 16; at 16 the capitals on a slanted face were 9 px, under the 10 px rule);
  the grid fades with the angle between the line of sight and its plane, from 10 to 30
  degrees. Cost if wrong: constants; the click zones of the edges and corners of the cube are
  narrower (0.26 and 0.36 of a face half-width), so an edge or corner view is a little harder
  to hit.
- V17: after Denis's words "can you stop running so much test": no whole tier in a task or a
  fix round; the fix wave ran only the tests that cover its changes; reviewers ran nothing; the
  page tiers run one time on the final tree. Before this, each task and each fix round of this
  run ran the whole page tier (about a dozen runs). Cost if wrong: a fault that only a whole
  run shows is found at the last run, not in the task that made it.
- V18: the review of Task 5 and the final review ran in parallel; the findings of both went
  into the one fix wave. Cost if wrong: the final reviewer read documents that the wave then
  changed; the one review of the wave covers them.
- V19: the items that the final review said can wait are not fixed; they are listed (item 7
  and the new item 8). The behaviours that the final review declined to judge are listed for
  Denis (item 6) and not changed. Cost if wrong: they stay as known small faults.
- V20: no test is shown to guard that the fade of the grid is round in the material (item 8,
  A3). It is real and it is deferred: there is no second fix wave, and the guard needs a trial
  build and more test runs, which Denis asked to stop (V17). The smallest guard (a second far
  crossing near an axis, at the same distance from the origin, in the same view: the ratio is
  about 1 for a round fade and about 2 for a square one) goes into the first step of the next
  slice. Cost if wrong: a later change of the grid material could make the fade square again
  and no test would say so; the effect is a look fault (the grid ends in a square). (Closed:
  Task 1 of the piece tabs, see A3 in item 8.)
- V21: the controller wrote the last commit of the branch, with documents and comments only:
  V20 and V21, the gap of A3, the last whole run, and the sentences and comment lines that the
  review of the wave named. Cost if wrong: a sentence that no reviewer read.

What differs from the text above with no ruling:

- The camera bar keeps its five view buttons (section 4 says so; listed as a call of the
  controller in section 10).
- The 3/4 view moved by 12 degrees to the corner of the cube (section 4).
- The WebGPU start (section 6): the null of the first adapter request is a race in a cold
  browser (null before about 300 ms), not a rule of the first request. The page asks a second
  time after a null. Measured by the controller: 10 of 10 cold starts of the real page on
  WebGPU with the NVIDIA adapter (`task3/cold10/runs.log`).
- Found by Task 5, against sections 4 to 7 on the head:
  - Section 5, the axis lines: "0.6 of the size of the craft long"; built: 0.25 of the size
    and 1.5 px (Task 4: at 0.6 the line x went to the edge of the window on the catamaran).
  - Section 5, the grid alpha: "about 10 % ... and 22 %"; built: 7 % and 15 % (Task 4; the
    section lets the look task tune the values).
  - Section 5, the fade: also a fade with the line of sight (V16), so the Side, Front and Back
    views show no grid line with the orthographic camera, and only faint lines near the camera
    with the perspective camera (reported by Task 4).
  - Section 4, the words: on a slanted face in the 3/4 view the capitals are 10 to 12 px; the
    small letters `o`, `t` and `w` are 7 to 8 px (reported by Task 4).
  - Section 6, "skipped ... when the browser gives no adapter": the test is skipped when its
    own two requests give no adapter or a fallback adapter. When they give the adapter and the
    page still starts on WebGL2, the test fails (no skip).
  - Section 7, pictures: three new pictures (12, 13, 14), not two.
  - Section 7, times: the open with the fonts loaded first is in item 3; the open on WebGPU is
    not measured.
- Found by the final review, against sections 4 and 7:
  - Section 7, "the pose of the cube to our view and back": the way to our view is a function
    (`viewOfPose`); the way back has none, because the package reads the camera itself in
    `update()`.
  - Sections 4 and 7: no end-to-end step clicks an edge or a corner of the cube, or the faces
    `Port` and `Bottom`. Only unit tests hold them (the button 3/4 looks from the corner of the
    cube; the poses of `Port` and `Bottom` in `cube.test.ts`).

### 5. Limits

These are the limits that a person can meet. The limits of slices 1 and 2 stay.

- A click on an edge or a corner of the cube needs more care than on a face (V16).
- With the layer "Grid and axes" on, the grid goes through the hull of the MiniPOC (its origin
  is the centre of gravity).
- Seen along its plane (the Side, Front and Back views) the grid is not drawn; the axis lines
  stay.
- A hover on the cube draws the whole view again (measured in the trial: 7 frames for a sweep
  of 21 pointer moves).
- A window lower than about 390 px has no rule for the cube and the triad (the triad can go
  over the foot line). Measured in Task 5 at 1280 px wide: the box of the triad ends 364 px
  from the top of the window, and the foot line starts above that end in a window lower than
  388 px (the foot line is 24 px high; `task5/probe/replay-B.json`). The list of rulings says
  about 370 px, from before Task 4 made the area of the cube and the triad 24 px higher.
- The package of the cube is version 3.0.0, three days old at the time of the trial, with one
  maintainer; it is pinned, and each update needs a look at its changes.
- Headless Chrome gives WebGPU only with two flags (`--enable-unsafe-webgpu
  --enable-features=Vulkan`); each other test and each picture of the page uses WebGL2.
- The replay tier of the page tests draws in software (SwiftShader). This slice makes each
  frame there about 67 % longer (about 133 ms on `main`, about 222 ms on the branch), and the
  tier takes about 7.7 minutes (about 3.2 on `main`; item 2). On the graphics card the page is
  not slower in this way.

### 6. What waits for Denis

1. The merge of `studio-view-tools` (he sees the pictures first: `final/01-open.png`,
   `12-cube-top.png`, `13-grid.png`, `14-triad.png`).
2. The rulings of item 4, most of all V8, V10, V13, V16.
3. The piece-tabs design (`docs/superpowers/specs/2026-11-30-studio-piece-tabs-design.md` on
   the branch `studio-piece-tabs`): approved by "ok" as the controller read it; its plan is not
   written. Two things to write into it: `runed` (`PersistedState`) for the list of tabs, and
   "the origin of the piece" without the axes marker card.
4. Older: the rulings of slice 2 (M9, M15 to M19) and of slice 1 marked (D); an interleaved
   measure of the pick time; his real rudder mass.
5. Behaviours that stay as they are (V19; the final review did not judge them, or said they
   can wait): the Bottom view of the cube has the stern up on the screen (the rule of the
   package); the cube takes keys when it has the focus (the arrows, Home, the digits 1 to 6: a
   feature of the package, not in the guide); the wheel does nothing over the triad; the layers
   are not kept across a load of the page (the grid is on at each open).
6. A CPU profile of an orbit frame on the page of `main` and of the branch, if he wants the
   +0.3 ms of item 3 explained.

### 7. Known small items, not fixed

The task reviews named these Minor items; the controller deferred them. Task 5 checked each on
the head (`bcebcf6`); the items that a later task fixed are not here (the `characterData` of the
observer, `gizmo.enabled` in `show`, one `TRIAD_IN_AREA`, the F9 colour check, the change of the
view while the cube is hidden, the depth of the axis line x against the grid line y = 0), nor
the items that the fix wave fixed (item 8). The new items that can wait are in item 8.

- The cube (`view/cube.ts`): `faceOnScreen` uses the camera numbers of the package (26 degrees,
  7 half widths) that the package does not export; no rule and no test for a free area
  narrower than 136 px or lower than the area of the cube (the cube can go left of the free
  area; the triad can go over the foot line); no comment says that `faceOnScreen` and
  `axisEndOf` serve the test hook only.
- The grid: the build of the pieces calls `gridLines` two times; the page state `gridStep` has
  the name of the function; the far plane (100 times the camera distance) can cut the grid when
  the camera is nearer than 3 % of the size to the target; `applyShown` has eight positional
  arguments.
- The WebGPU test: its two rudder checks read the white edge of the mass ball, not the rudder;
  the literals 0.5 and 25 have no name;
  `e2e/server.ts` does not end the child when the 30 s start limit rejects (older code that
  moved); no collection of console messages or page errors; the GPU flags are a copy of the
  list of `scripts/pictures.mjs`.
- Other tests: the two "no `navigator.gpu`" unit tests inject nothing (happy-dom has no `gpu`);
  no committed test of the row flip of `Stage.capture` on WebGL2; `renderer.test.ts` imports
  `./renderer` with no `.ts`; `meets`, `Rect` and `AxisEnd` are copied in `e2e/view.spec.ts`;
  the 3/4 view has unit tests in more than one file; fixed waits of 300 ms in the end-to-end
  helpers.
- Tolerances: the Side-view check has a tolerance of 3 of 5.3.
- Constants and words: `font-weight` 600 and `stroke-width` literals in `axes.ts`; the cube
  contrast test does not check that `drawing.ts` reads those tokens; the letter box is written
  again as literals in `axes.test.ts`; the comment of `browserHasWebGpu`.
- `e2e/replay.ts` `settles` waits two page frames first (Task 2): it lets one frame through that
  lands up to two page frames after the old 200 ms mark. Item 3 explains the frames of about
  200 ms that made it fail.
- Output noise older than this slice: the Vite warning of a chunk over 1000 kB; a hint of
  vitest about happy-dom.

### 8. The final review and the fix wave

The final review of the whole branch (`bd72445..ae3da6b`; read only, no run) found no Critical
issue, 4 Important and 10 Minor. It checked these and found them sound: one owner of the camera
(checked in the source of the package: the controlled mode writes no camera); one rule for the
fit area (`fitAreaOf`); no frame loop; the body axes right in the words of the cube, the triad,
the grid and the axis lines; no left-over of the marker card or of the trial.

The fix wave (V17, V18) fixed these items of the final review and of the review of Task 5:

- A1: a number label of a mass mark could lie on the view cube and the triad (`relabel` gave
  `labelPlace` only the cards and the bars). Now the area of the cube and the triad is one more
  rectangle that a label keeps off while it shows (`labelCovers` of `cube.ts`); it is not a
  cover of the cards or of the fit. A unit test and one end-to-end step on `cat_mass` hold it;
  the step failed on the page before the fix (the label at x 1124 met the area at x 1136). The
  label step of slice 2 put the disc at the right edge with a fit in a square that met the area
  (x 1190 to 1270, y 200 to 500; the area at 1280 x 800 is x 1136 to 1272, y 144 to 364): its
  square is now under the area, with the same checks.
- A2: the test "F9 hides the view cube and the triad" (27.0 to 27.4 s) has a limit of 60 s, as
  its two neighbours have; their comments say that the replay tier draws in software.
- A3: "the fade is round" compares the sums of the differences from the ground over squares of
  5 x 5 px, not the darkest pixel (a sum does not change with the place of a line in its
  pixels); it reads the near crossing in the view of Fit, where no thin line is in its square.
  The ratio was 0.32 in the run of the wave (bounds 0.2 and 0.75). The tokens give 0.43 for
  this ratio; the cause of the difference is not shown. **A gap that the review of the wave
  found (V20):** this change took away the one check that was shown to fail for a square fade.
  With the unknown factor, a square fade could read about 0.66 and pass. So no test is shown to
  guard that the fade of the grid is round in the material (`view/lines.ts`); the unit tests of
  `gridFade` test the pure function only. The fade is round on the head (measured in Task 2
  when it was fixed; the pictures of Task 4). The guard exists now: Task 1 of the piece tabs
  added it to `e2e/grid.spec.ts` (measured 0.986, with the bounds 0.7 to 1.26; a copy of the
  page with a square fade gives 1.571 and fails).
- A4: `measure_page.mjs` writes the results of the older measures before the measures of the
  view tools; a `--kept-from` that is not a folder stops the script with exit code 2; a run
  with a click that drew no frame (`ms` null) is left out of the median, with its count
  (`left_out`).
- A5: a unit test (`view/lines.test.ts`) reads the cut rule of three.js 0.187 in the file that
  the page imports, and fails when that rule changes.
- A6: the comment of `settles` gives the measured cause of the long frames (SwiftShader).
- The documents: items 2 to 7 of this block (the causes that are not shown, the pick times by
  part, the cost for the test tier, the costs of V8 and V12, V17 to V19, the items of item 7
  that the wave fixed) and one sentence of the guide (section 14: the craft is upright).

The review of the wave (`ae3da6b..0d4b61a`, read only): each item is done except A3 (above,
V20); the red run of A1 is real; the changed step of slice 2 keeps each of its checks.

For the plan of the next slice: the split of `e2e/view.spec.ts` (1984 lines at `ae3da6b`, 226 s
of the 462 s of the tier) as its first step, with the guard of the round fade (V20); then the
items that wait (V19): the wheel over the
triad; an end-to-end click on an edge, a corner and the faces `Port` and `Bottom`; the three fade
functions that only tests call (`gridFade`, `gridFadeAt`, `gridSightFade`); the test-hook code
in the production page; the split of `studio/web/scripts/measure_page.mjs`; its `pointermove`
hook (Task 5) that runs during the measures of slice 2; and each item that the triage table of
the final review marks "can wait".
