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
