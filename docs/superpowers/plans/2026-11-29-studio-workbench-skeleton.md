# The studio workbench, plan B step 1: the skeleton — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `hs studio vessels/minipoc/minipoc.yaml` opens a page that shows what the simulator
built (lofts, lattice, frames) with its CAD references, a tree, layers, a camera, and one
selection across the view, the tree and a read-only text.

**Architecture:** A new Python package `studio/server/hydrosandbox_studio/` holds one session
and one worker process; it imports the core (`hydrosandbox`) and holds no geometry rule. A
static page `studio/web/` (SvelteKit, Svelte 5, three.js) draws arrays that the server sends on
one websocket. The core gets one new command, `hs studio`, which starts the server as a child
process.

**Tech Stack:** Python 3.14, Starlette, uvicorn, pytest (environment `studio` of pixi);
Node 24, SvelteKit with `adapter-static`, Svelte 5, three.js (`three/webgpu`), three-mesh-bvh,
`@svgrid/grid`, CodeMirror 6, vitest, Playwright with the Chrome of the machine.

**Spec:** `docs/superpowers/specs/2026-11-28-studio-workbench-design.md` (sections 4, 6, 8, 9,
10, 12, 13, 14, and the block "Results of plan A", items 1, 3 and 8), with
`docs/superpowers/specs/2026-11-28-studio-principles.md` (P1 to P16).

**Scope of this plan.** Plan B of the design has five steps, each shown to Denis. This plan is
step 1 only. Not in this plan: the loop of an edit, errors in the editor, the grid, save, undo
(step 2); the distance, the legend, the cut (step 3); the joint sliders and the poses (step 4);
Rhino references in the page, scenes, the state of the view on disk, the full end-to-end test
(step 5). Each later step gets its own plan after Denis saw the step before it.

## Global Constraints

- The core does not import `hydrosandbox_studio`. The server and the page hold no geometry
  rule: each number on the screen comes from the core (P3, P13).
- Body axes everywhere in the data: +x forward, +y starboard, +z down, metres. The view draws
  them with z up through ONE root rotation (half a turn about x); no array is changed.
- No network use but `http://127.0.0.1:<port>` (P14). No font, script or style from a CDN.
- A session is one top file. The server writes nothing but `build/<stem>/kept/` (the store).
- A reference reaches the page as float32 positions and uint32 indices. A reference over the
  budget is refused with words, never thinned (design 12).
- One heavy job at a time, in the worker, with a memory limit of 8 GB by default.
- Legibility (design 9.1): text of 13 px or more; contrast WCAG AA; a colour is never the only
  signal (a state has a sign and a word); each button has a text label, or an icon with a label
  beside it; the panels are not transparent; no action is only in a context menu (P16).
- Frames are drawn on demand (a change, a camera move), not in a loop.
- `@svgrid/grid` is used only through thin components in `studio/web/src/lib/blocks/`, one file
  for each block. Each npm package is pinned to one exact version (no `^`, no `~`).
- A file copied from the earlier GUI has the line `copied from fcs-webgui at commit 95c7625` at
  its top.
- Project rules: no bare `python` (`pixi run python`, `pixi run -e studio ...`); commits are one
  line, a short subject plus the load-bearing facts and numbers, no co-author line; stage by
  path, never `git add -A` or `-a`; never stage `.trail/` or `.superpowers/`; a refactor deletes
  the old surface and moves its callers in the same commit; comments, messages and documents in
  Simplified Technical English (short sentences, plain words); `src/`, `tests/`, `scripts/` and
  `studio/server/` do not import scipy.
- Machine rules: each heavy command runs under
  `systemd-run --user --scope -q -p MemoryMax=6G -p MemorySwapMax=0 <command>`; one heavy
  command at a time; large or lasting scratch files go to
  `~/claude-scratch/2026-11-29/workbench-skeleton/`, not `/tmp`; `node_modules` and
  `studio/web/build/` are ignored by git and are not staged.
- Tests in a task: the focused tests of the task and the guard set that the task names. The
  whole default tier (`pixi run pytest -q`) runs one time, in Task 11. The validation tier does
  not run (no solver and no craft data change).
- A measured target that is missed is written in the results with its value. It is not tuned
  and it does not stop the other tasks.

## Review Focus

1. **A top file that cannot be read at the start** (a YAML syntax error): the page opens, shows
   the error with its file and line, an empty view and the text; no blank page. Test in Task 4.
2. **A reference file that is missing or over the budget:** the craft is drawn; the node of
   that reference shows the error and its line; the other references are drawn. Test in Task 5.
3. **The server stops while the page is open:** the page shows a band "no link to the server",
   keeps the picture, and tries again; it does not show a stale state as current. Test in
   Task 6.
4. **No WebGPU in the browser:** the view uses the WebGL2 back end and says so in one line; it
   is not a black canvas. Test in Task 1.
5. **A craft with no `mesh` key, and a craft that fails a gate:** the picture comes (display
   plan, or `mesh_unchecked`), the Mesh node says "display plan: the file has no `mesh` key",
   and the failed gate is in Checks with its value. Test in Task 4.

## File structure

```
pixi.toml                                 feature and environment `studio`, tasks
src/hydrosandbox/cli/                     the command line as a package (Task 2), `studio.py` (Task 3)
studio/server/pyproject.toml              the package `hydrosandbox-studio`
studio/server/hydrosandbox_studio/
  __main__.py     arguments, uvicorn, the address line, the browser
  app.py          Starlette: the static page, the websocket route
  protocol.py     PROTOCOL, the names of the messages, the array frames
  messages.py     plain functions: core results -> message documents and arrays
  session.py      one session: the load, the generation, what was sent, the jobs
  worker.py       the worker process, its memory limit, stop
  testing.py      helpers that tests need in a spawned process
studio/server/tests/                      pytest, environment `studio`
studio/web/
  src/lib/link/       protocol.ts, client.ts, session.svelte.ts
  src/lib/view/       renderer.ts, stage.ts, camera.ts, controls.ts, parts.ts, references.ts,
                      lines.ts, pick.ts, axes.ts
  src/lib/blocks/     Panel.svelte, Tree.svelte, Button.svelte, TextInput.svelte, Tabs.svelte, ...
  src/lib/panels/     TreePanel, ThingPanel, TextPanel, LayersPanel, ViewBar, JobStrip, Band
  src/lib/state/      selection.svelte.ts, layers.svelte.ts
  src/lib/text/       editor.ts, places.ts
  src/lib/testing/    the recorded session of the guide catamaran
  e2e/                Playwright
```

## The protocol (version 1)

Every task that sends or reads a message uses this section. JSON text frames. Each message has
`type` and `t_s` (seconds since the start of the session, for the time measures). An array
travels as one binary frame (raw little-endian bytes, C order) after the JSON message that
lists it: `"arrays": [{"name", "dtype", "shape"}]`, in the order of the frames. `dtype` is
`"f4"` or `"u4"`.

From the page:

| Message | Meaning |
|---|---|
| `{type: "open", protocol: 1}` | the session starts; a wrong version gets `{type: "refused", message}` and a close |
| `{type: "stop", job}` | stop a job |

From the server:

| Message | Fields |
|---|---|
| `session` | `protocol`, `top` (path from the folder), `folder`, `files: [{path, text, kind: "yaml" or "csv"}]` |
| `craft` | `generation`, `vessel: {name, id}` or null, `old` (true: this text has an error and the last good picture stays), `errors: [{kind, message, file, line, column, path}]`, `tree`, `things`, `places`, `checks` |
| `scene` | `generation`, `plan_is_display`, `frames: [{name, parent, kind, pivot, axis, limits_rad, signal}]`, `propellers: [{name, centre_m, axis, diameter_m, frame}]`, `parts: [{name, kind, frame, hash, end_faces, flaps: [{signal, hinge_a, hinge_b, eta}]}]` |
| `part` | `name`, `hash`, arrays `loft_points` f4 (n, 3), `loft_triangles` u4 (k, 3) (the triangles of the loft, then each quad as two triangles), `loft_station` u4 (n), `lattice_corners` f4 (r, 4, 3) (not for a pod), `outline_points` f4 (p, 3), `outline_starts` u4 (stations + 1) |
| `reference` | `name`, `file`, and either `error: {kind, message, file, line, column}` or `hash`, `deflection_m`, `notes`, `groups: [{name, layer, colour, visible, first, count}]` with arrays `points` f4 (n, 3), `triangles` u4 (m, 3) |
| `job` | `id`, `name`, `state` (`waiting`, `running`, `done`, `failed`, `stopped`), `fraction` (null in this plan), `message` |

`tree`: a list of seven nodes in this order: Sources, References, Values, Parts, Frames, Mesh,
Checks. A node: `{id, label, state, count, note, thing, children}`. `state` is `good`,
`missing`, `error` or `waiting`. `thing` is a final name of `things`, or null. Under Parts, a
placed piece is a node with its copies as children. Under Frames, each frame has its child
frames and the parts that it carries. Under References, each file has its groups (after its
`reference` message; the page adds them).

`things`: for each final name (parts, frames, servos, shafts, references):
`{kind, file, key, piece, copy, note, keys: [{key, text, origin, result}]}`. `note` is the
sentence for a copy of a mirrored piece: `port copy of the piece 'aft' (aft.yaml)`. `keys` are
the values that the text gives under `key`, then each default (`origin: "default"`).

`places`: `[{file, path, piece, line, column, end_line, end_column}]`, one for each value of the
top description and of each piece (`Description.spans`). Lines and columns count from 1;
a column counts code points.

`checks`: `[{name, state, value, limit, thing, message}]`: the gates of the mesh report, then
one row with `state: "waiting"` for each `Craft.waiting`.

---

### Task 1: The page skeleton, with the two trials that the design asks first

Design 14 names two risks that step 1 must try before any other work: the WebGL2 back end of
the scene, and the blocks of `@svgrid/grid` that the earlier GUI never used.

**Files:**
- Create: `studio/web/package.json`, `svelte.config.js`, `vite.config.ts`, `tsconfig.json`,
  `playwright.config.ts`, `src/app.html`, `src/routes/+layout.ts`, `src/routes/+page.svelte`,
  `src/lib/theme.css`
- Create: `src/lib/view/renderer.ts`, `src/lib/view/stage.ts`, `src/lib/blocks/Panel.svelte`,
  `src/lib/blocks/Tree.svelte`, `src/lib/blocks/Button.svelte`
- Test: `src/lib/view/renderer.test.ts`, `e2e/trial.spec.ts`
- Modify: `.gitignore` (`node_modules/`, `studio/web/build/`, `studio/web/.svelte-kit/`,
  `studio/web/test-results/`), `pixi.toml` (feature `studio` with `nodejs = "24.*"`, environment
  `studio = ["studio"]`, tasks `build-page`, `test-page`, `e2e-page`)

**Interfaces:**
- Produces: `chooseBackend(want: "webgpu" | "webgl2" | null, hasWebGpu: boolean): "webgpu" | "webgl2"`;
  `makeRenderer(canvas, backend): Promise<WebGPURenderer>` (the WebGL2 back end is
  `new WebGPURenderer({canvas, antialias: true, forceWebGL: true})`);
  `class Stage { root: Group; camera; add(object); invalidate(): void; dispose(): void }` with
  `root.rotation.x = Math.PI` and `camera.up = (0, 0, 1)`; `invalidate()` asks for one frame.
- Produces: `Panel.svelte` props `{title: string, small?: boolean, width?: number}` with its
  content as children (a Svelte 5 snippet); `Tree.svelte` props `{nodes: TreeNode[], selected: string | null, onselect}`;
  `Button.svelte` props `{label: string, onclick}`.
- The page parameter `?gl=webgl2` forces the WebGL2 back end.

Versions (the heads of the registry on 2026-11-29, pinned exactly): `@svgrid/grid` 3.0.40,
`three` 0.187.0, `three-mesh-bvh` 0.10.0, `svelte` 5.59.2, `@sveltejs/kit` 3.4.1,
`@sveltejs/adapter-static` 4.0.1, `vite` 8.4.0, `vitest` 5.1.2, `happy-dom` 21.0.4,
`@playwright/test` 1.65.1, `svelte-check` 4.7.8, `typescript` 7.0.2. If two of them do not
install together, take the newest pair that does and write both versions in the report. No
Threlte and no Tailwind: the scene is plain three.js, the styles are plain CSS with custom
properties in `theme.css`.

- [ ] **Step 1: Make the SvelteKit project.** `adapter-static` with `fallback: "index.html"`,
  `export const ssr = false` in `+layout.ts`. Scripts: `dev`, `build`, `test` (`vitest run`),
  `check` (`svelte-check`), `lint` (`prettier --check .`), `e2e` (`playwright test`).
  `playwright.config.ts` uses `channel: "chrome"` (the Chrome of the machine, no browser
  download) and `vite preview` on port 4173 as its web server.
  Run: `npm --prefix studio/web install && npm --prefix studio/web run build`.
  Expected: `studio/web/build/index.html` exists.

- [ ] **Step 2: Write the failing unit test** `renderer.test.ts`:

```ts
test("the page parameter wins, then WebGPU when the browser has it", () => {
  expect(chooseBackend("webgl2", true)).toBe("webgl2");
  expect(chooseBackend(null, true)).toBe("webgpu");
  expect(chooseBackend(null, false)).toBe("webgl2"); // Review Focus 4
  expect(chooseBackend("webgpu", false)).toBe("webgl2");
});
```

Run: `npm --prefix studio/web test`. Expected: FAIL, `chooseBackend` is not defined.

- [ ] **Step 3: Write `renderer.ts` and `stage.ts`.** The stage draws one frame for each
  `invalidate()` (a flag and one `requestAnimationFrame`); a resize of the canvas calls it. No
  animation loop.

- [ ] **Step 4: Write the trial page.** `+page.svelte`: the canvas fills the window; one box of
  0.4 x 0.2 x 0.1 m at body (1, 0.5, 0.3) with a `MeshStandardNodeMaterial`, one hemisphere and
  one directional light; two floating panels made with `Panel.svelte` (on `SvCollapsible`), one
  with a `Tree.svelte` (on `SvTree`) of three nodes with children, one with a `Button`. A line
  of text in the corner says the back end in use: `WebGPU` or
  `WebGL2 (this browser has no WebGPU)` or `WebGL2 (asked by the page parameter)`. The page sets
  `window.__studio = {backend, frames}` where `frames` counts the drawn frames.

- [ ] **Step 5: Write the end-to-end trial** `e2e/trial.spec.ts`:

```ts
for (const gl of ["webgl2", ""]) {
  test(`the trial page draws with gl=${gl || "default"}`, async ({ page }) => {
    await page.goto(`/?gl=${gl}`);
    await page.waitForFunction(() => (window as any).__studio?.frames > 0);
    const backend = await page.evaluate(() => (window as any).__studio.backend);
    if (gl === "webgl2") expect(backend).toBe("webgl2");
    const before = await page.evaluate(() => (window as any).__studio.frames);
    await page.waitForTimeout(500);
    expect(await page.evaluate(() => (window as any).__studio.frames)).toBe(before); // on demand
    await page.getByText("first node").click();        // the tree block takes a click
    await expect(page.getByText("child of first")).toBeVisible();
    await page.screenshot({ path: `test-results/trial-${gl || "default"}.png` });
    // the box is drawn: the pixel at the projected centre of the box is not the background
  });
}
```

  The last comment is a real assertion in the test: read the screenshot and compare the pixel
  at the centre of the box with the background colour of `theme.css`.
  Run: `npm --prefix studio/web run build && npm --prefix studio/web run e2e`. Expected: PASS
  on both back ends. If the default back end in headless Chrome is not WebGPU, the test still
  passes; the report says which back end the default gave.

- [ ] **Step 6: Report the two trials** in the task report, with the two screenshots (copied
  to `~/claude-scratch/2026-11-29/workbench-skeleton/task1/`): does the WebGL2 back end draw the
  box with z up; does `SvTree` open, close and select; does `SvCollapsible` make a panel small;
  what did not work and what replaced it. A block that fails is replaced by a small component
  of our own in the same file of `blocks/`, and the report says so. That is a result, not a
  failure of the task.

- [ ] **Step 7: Commit** the files of the task by path (not `node_modules`, not `build`).

### Task 2: The command line as a package

`src/hydrosandbox/cli.py` has 1159 lines and gets one more command in Task 3. It is split
first, with no change of behaviour.

**Files:**
- Delete: `src/hydrosandbox/cli.py`
- Create: `src/hydrosandbox/cli/__init__.py` (`main`, the parser, the exit codes),
  `cli/output.py` (`_emit`, `_line`, `_fail`, the number formats), `cli/project.py` (new
  reference, describe, schema, types, cad), `cli/craft.py` (check, build, mesh, stations),
  `cli/reference.py` (references, distance, the kept folder), `cli/motion.py` (pose),
  `cli/export.py` (export rhino)
- Modify: `tests/test_import_boundary.py` (the layer table: `cli` stays one entry at its
  layer), each test that imports a name of the old module

**Interfaces:**
- Produces: `hydrosandbox.cli:main` (the entry point of `pyproject.toml` does not change); each
  command function has the name it has today, in its new module. A name that two modules use
  has no leading underscore and is imported from its module.

- [ ] **Step 1: Record the output of each command before the split.** Run `hs --help`, and for
  each command its `--help`, into `~/claude-scratch/2026-11-29/workbench-skeleton/task2/before/`.
- [ ] **Step 2: Move the code.** No file of the package has more than 400 lines. No function
  body changes but for its imports.
- [ ] **Step 3: Compare.** The same commands into `.../task2/after/`; `diff -r before after`
  prints nothing.
- [ ] **Step 4: Run** `pixi run pytest -q tests/test_cli.py tests/test_import_boundary.py tests/test_guide.py tests/test_readme.py`,
  `pixi run lint`, `pixi run typecheck`. Expected: all pass, 0 errors, and `tests/test_cli.py`
  has the count of tests it had before the task.
- [ ] **Step 5: Commit** (one commit: the old file deleted, the package, the changed tests).

### Task 3: The server package, the page it serves, and `hs studio`

**Files:**
- Create: `studio/server/pyproject.toml`, `hydrosandbox_studio/__init__.py`, `__main__.py`,
  `app.py`, `protocol.py`
- Create: `src/hydrosandbox/cli/studio.py`; modify `src/hydrosandbox/cli/__init__.py`
- Modify: `pixi.toml`: feature `studio` gets `starlette`, `uvicorn`, `websockets`, `httpx` (for
  the test client) and `hydrosandbox-studio = { path = "studio/server", editable = true }`;
  tasks `test-studio = "pytest -q studio/server/tests"`, `lint-studio`, `typecheck-studio`
  (basedpyright on `studio/server`, in the environment `studio`). The default type check
  excludes `studio` (it cannot see Starlette).
- Test: `studio/server/tests/test_app.py`, `tests/test_cli.py`, `tests/test_import_boundary.py`

**Interfaces:**
- Produces: `PROTOCOL = 1` in `protocol.py`;
  `app(top: Path, page: Path | None = None) -> Starlette` with the websocket route `/ws` and the
  static page at `/`; `page_folder() -> Path | None`: the folder of the built page: the
  variable `HYDROSANDBOX_STUDIO_PAGE`, else `studio/web/build` beside the package, None when
  there is no `index.html`.
- Produces: `python -m hydrosandbox_studio <top.yaml> [--port N] [--no-open]`: binds
  `127.0.0.1` only; port 0 by default (a free port); prints one line
  `hs studio: http://127.0.0.1:<port>` after the bind, then opens the browser but with
  `--no-open`.
- Produces: `hs studio <top.yaml> [--port N] [--no-open]`: runs that module as a child process
  with the same Python, passes its output through, waits for it, and ends it on Ctrl-C.

- [ ] **Step 1: Write the failing tests.** In `tests/test_cli.py` (default environment, where
  the package is not installed):

```python
def test_hs_studio_names_the_environment_when_the_server_is_not_installed(capsys):
    assert main(["studio", "tests/craft/data/guide/cat.yaml", "--no-open"]) == 2
    assert "pixi run -e studio hs studio" in capsys.readouterr().err
```

  In `tests/test_import_boundary.py`: no file under `src/` has the text `hydrosandbox_studio`
  but `cli/studio.py`, which names it only as a string (`find_spec`, `-m`).
  In `studio/server/tests/test_app.py`:

```python
def test_the_page_is_served_and_a_wrong_protocol_is_refused(tmp_path):
    (tmp_path / "index.html").write_text("<title>studio</title>")
    client = TestClient(app(CAT, page=tmp_path))
    assert "studio" in client.get("/").text
    with client.websocket_connect("/ws") as ws:
        ws.send_json({"type": "open", "protocol": 99})
        assert ws.receive_json()["type"] == "refused"

def test_no_built_page_gives_a_page_that_says_how_to_build_it():
    assert "pixi run -e studio build-page" in TestClient(app(CAT, page=None)).get("/").text

def test_the_module_prints_its_address_and_binds_the_loop_address_only():
    # start `python -m hydrosandbox_studio CAT --no-open`, read the first line of its output:
    # it matches r"hs studio: http://127\.0\.0\.1:(\d+)$"; GET / on that port answers; end it.
```

  `CAT` is `tests/craft/data/guide/cat.yaml`. A top file that does not exist ends the module
  with exit code 2 and one line that names the file.
- [ ] **Step 2: Run them; they fail** (`pixi run pytest -q tests/test_cli.py -k studio`,
  `pixi run -e studio test-studio`).
- [ ] **Step 3: Write the package, the app and the command.** In this task the websocket
  answers `open` with a `session` message only (Task 4 adds the rest).
- [ ] **Step 4: Run** the tests of Step 1, `pixi run lint`, `pixi run typecheck`,
  `pixi run -e studio lint-studio`, `pixi run -e studio typecheck-studio`. Expected: pass.
- [ ] **Step 5: Try it by hand:** `pixi run -e studio hs studio tests/craft/data/guide/cat.yaml --no-open`
  prints the address; `curl` of the address gives the trial page of Task 1. Put the output in
  the report.
- [ ] **Step 6: Commit.**

### Task 4: The session: from a top file to the messages of the picture

**Files:**
- Create: `hydrosandbox_studio/messages.py`, `session.py`; modify `app.py`
- Create: `scripts/record_studio_session.py`, `studio/web/src/lib/testing/cat/` (its output)
- Test: `studio/server/tests/test_messages.py`, `test_session.py`

**Interfaces:**
- Consumes (core, all public): `hs.craft.read(path, texts) -> Text`;
  `hs.craft.load(path, texts, store, costly="kept") -> Craft`; `Craft.plan`, `.vessel`,
  `.text`, `.names`, `.frame_names`, `.waiting`, `.references`, `.import_report`;
  `hydrosandbox.mesh.mesh_unchecked(vessel, plan, import_report=...)` with `.report`
  (`.document()`, `.passed`, `.failed()`); `hs.export.display_plan(vessel)`;
  `hs.export.scene(vessel, mesh, plan_is_display=...) -> Scene`; `hs.store.Store(folder)`;
  `Text.origin_of(path, piece)`, `Description.spans`; the errors `InvalidCraft`
  (`data["errors"]`), `NeedsKept`, `HsError.document()`.
- Produces, in `messages.py` (plain functions, no websocket, no state):
  `craft_message(generation: int, text: Text, craft: Craft | None, report, old: bool) -> dict`;
  `scene_message(generation: int, scene: Scene, hashes: Mapping[str, str]) -> dict`;
  `part_message(part: PartScene) -> tuple[dict, list[bytes]]` (its `hash` is the sha256 of the
  frames, 16 hex digits); `tree(text, craft, report) -> list[dict]`;
  `things(text, craft) -> dict[str, dict]`; `places(text) -> list[dict]`;
  `checks(craft, report) -> list[dict]`; `frames_of(arrays) -> list[bytes]`.
- Produces, in `session.py`: `class Session(top: Path)` with
  `async def open(self, send) -> None` (sends `session`, then the result of the first load) and
  `texts: dict[Path, str]` (empty in this plan; step 2 fills it). `send` is
  `async (message: dict, frames: list[bytes]) -> None`. For each connection the session keeps
  the hash of each part that it sent there and sends a `part` only when its hash changed. A
  second `open` (a reload of the page, a second tab) gets the whole state of the one session.
- A core function that is missing for a message (for example, the keys of a kind with their
  defaults) is added to the core as a public function with a test in `tests/`; the server
  imports no private name of the core.

- [ ] **Step 1: Write the failing tests** `test_messages.py` (on the guide catamaran `CAT` and
  on `vessels/minipoc/minipoc.yaml`, loaded with `costly="kept"` and a store in `tmp_path`):

```python
def test_the_tree_has_the_seven_steps_in_the_order_of_the_work():
    labels = [node["label"] for node in tree(text, craft, report)]
    assert labels == ["Sources", "References", "Values", "Parts", "Frames", "Mesh", "Checks"]

def test_a_placed_piece_is_a_group_with_its_copies():          # MiniPOC, piece `aft`
    aft = node(tree(...), "Parts", "aft")
    assert {c["thing"] for c in aft["children"]} >= {"rudder_stbd", "rudder_port"}

def test_a_copy_says_which_copy_it_is_and_where_its_line_is():
    port = things(text, craft)["rudder_port"]
    assert port["copy"] == "port" and port["piece"] == "aft"
    assert port["note"] == "port copy of the piece 'aft' (aft.yaml)"
    assert (port["file"], port["key"]) == ("aft.yaml", ["parts", "rudder"])

def test_the_keys_of_a_thing_have_the_typed_values_and_the_defaults():
    keys = {k["key"]: k for k in things(text, craft)["front_foil"]["keys"]}
    assert keys["incidence_deg"]["origin"] == "typed" and keys["incidence_deg"]["result"] == 2.0
    assert any(k["origin"] == "default" for k in keys.values())

def test_each_place_is_a_span_of_the_text_pass():
    for place in places(text):
        span = text.span(tuple(place["path"]), place["piece"])
        assert (place["line"], place["column"]) == (span.line, span.column)

def test_a_part_message_holds_the_loft_as_triangles_in_float32():
    header, frames = part_message(scene.parts[0])
    shapes = {a["name"]: a["shape"] for a in header["arrays"]}
    part = scene.parts[0]
    assert shapes["loft_points"] == [len(part.loft_points), 3]
    assert shapes["loft_triangles"] == [len(part.loft_tris) + 2 * len(part.loft_quads), 3]
    assert len(frames[0]) == 4 * 3 * len(part.loft_points)
    # each triangle of each quad has the winding of the quad (same normal sign)

def test_a_measure_that_waits_is_a_check_that_waits():          # carry-over of plan A
    rows = checks(craft_with_waiting, report)
    assert [r["state"] for r in rows if r["name"] == "source_position"] == ["waiting"] * n

def test_a_craft_with_no_mesh_key_says_display_plan():          # Review Focus 5
    assert node(tree(...), "Mesh")["note"] == "display plan: the file has no `mesh` key"

def test_a_failed_gate_is_a_check_with_its_value():             # Review Focus 5
    # a craft with no `mesh` key that fails a gate with the display plan: the twin that item 8
    # of "Results of plan A" names (`step_ratio` on its elevators)
    assert any(r["state"] == "error" and r["name"] == "step_ratio" for r in rows)
```

  And `test_session.py`, with the test client of Starlette:

```python
def test_open_gives_the_session_the_craft_the_scene_and_each_part_one_time():
    kinds = [m["type"] for m in received_until_idle(ws)]
    assert kinds[:3] == ["session", "craft", "scene"]
    assert kinds.count("part") == len(scene_of(CAT).parts)

def test_a_second_open_gets_the_whole_picture_again():          # a reload of the page
    assert kinds_of_second_connection == kinds_of_first_connection

def test_a_top_file_with_a_syntax_error_opens_with_its_error():  # Review Focus 1
    # a copy of CAT in tmp_path with a YAML syntax error on line 3
    craft = next(m for m in received if m["type"] == "craft")
    assert craft["vessel"] is None and craft["old"] is False
    assert craft["errors"][0]["line"] == 3 and "scene" not in kinds

def test_the_recorded_session_of_the_page_is_current():
    # scripts/record_studio_session.py writes the messages and the frames of CAT;
    # the files in studio/web/src/lib/testing/cat/ are byte-equal to a new record.
```

- [ ] **Step 2: Run them; they fail.** `pixi run -e studio test-studio`.
- [ ] **Step 3: Write `messages.py`, then `session.py`.** The load, the mesh and the scene run
  in a thread (`anyio.to_thread.run_sync`), under a generation number. With no `mesh` key the
  mesh uses `display_plan`. A `NeedsKept` error and the waiting measures go to the worker in
  Task 5; in this task the session sends the craft with its waiting checks and stops there.
  The record script writes `session.json` (the list of messages, with `t_s` set to 0) and one
  `.bin` file for each frame.
- [ ] **Step 4: Run** `pixi run -e studio test-studio`, the two lint and type check tasks.
  Expected: pass.
- [ ] **Step 5: Measure** the time from `open` to the last `part` for the MiniPOC with a kept
  folder (median of 5, after one call) and write it in the report with the sizes of the frames.
- [ ] **Step 6: Commit.**

### Task 5: The worker, the jobs, the references and the measures that wait

**Files:**
- Create: `hydrosandbox_studio/worker.py`, `testing.py`; modify `session.py`, `messages.py`
- Test: `studio/server/tests/test_worker.py`, `test_session.py`

**Interfaces:**
- Consumes: `hs.craft.reference(craft, name, *, budget, store) -> Reference`;
  `hs.craft.steps.run(kind, job) -> (arrays, record)`; `Waiting.kind`, `.key`, `.part`, `.job`;
  `hs.craft.measure(craft, store) -> Craft`; `hs.store.Store(folder).put/get`;
  `hs.reference.BUDGET`.
- Produces: `class Worker(steps: Mapping[str, str], memory_limit_bytes: int = 8 * 2**30)`:
  `steps` maps a job kind to `"module:function"`; the function takes one plain document and
  gives one plain document. `submit(kind, document) -> int` (a job id); `async results()`
  yields `(id, state, document_or_error)`; `stop(id)` ends the process and starts a new one;
  `close()`. One job runs at a time; the others wait in order. The process is made with the
  `spawn` method; it calls `resource.setrlimit(resource.RLIMIT_AS, ...)` before it imports a
  step.
- Produces, the steps of the session (`hydrosandbox_studio.worker`):
  `reference_step({top, texts, name, budget, folder})`: loads the craft with `costly="kept"`
  and calls `hs.craft.reference` with the store of `folder`; the result stays on the disk; it
  gives `{key}` or the document of the error. `measure_step({kind, key, job, folder})`:
  `steps.run`, then `Store(folder).put`. `load_step({top, texts, folder})`:
  `hs.craft.load(costly="compute", store=...)` for a craft that needs a kept STEP cut.
- Produces, in `messages.py`: `reference_message(spec, reference) -> tuple[dict, list[bytes]]`
  and `reference_error(spec, error) -> dict`.
- The session, after the first picture: one `reference` job for each reference of the craft
  (in the order of the file), then one `measure` job for each `Craft.waiting`. When a
  `reference` job is done, the session reads the reference from the store (a `get`, 0.02 s) and
  sends `reference`. When the last `measure` job is done, it calls `measure(craft, store)`,
  makes the report again and sends a new `craft` message (the checks no longer wait); no part
  is sent again. Each change of a job sends `job`. When the first load raises `NeedsKept`, the
  session sends a `craft` message with `vessel: null` and one waiting check that names the
  step, runs one `load` job, then loads again.

- [ ] **Step 1: Write the failing tests** `test_worker.py` (the helper functions are in
  `hydrosandbox_studio/testing.py`, because a spawned process imports them by name):

```python
async def test_a_job_gives_its_document():
    worker = Worker({"echo": "hydrosandbox_studio.testing:echo"})
    job = worker.submit("echo", {"a": 1})
    assert await next_result(worker) == (job, "done", {"a": 1})

async def test_jobs_run_one_at_a_time_in_order(): ...           # two `sleep_then` jobs

async def test_a_stopped_job_leaves_nothing_and_the_next_job_runs(tmp_path):
    job = worker.submit("write_slowly", {"file": str(tmp_path / "out")})
    worker.stop(job)
    assert await next_result(worker) == (job, "stopped", None)
    assert not (tmp_path / "out").exists()
    assert (await next_result_of(worker.submit("echo", {})))[1] == "done"

async def test_a_job_over_the_memory_limit_fails_and_the_worker_answers_after_it():
    worker = Worker(STEPS, memory_limit_bytes=2 * 2**30)
    job = worker.submit("allocate", {"bytes": 4 * 2**30})
    _, state, error = await next_result(worker)
    assert state == "failed" and "memory" in error["message"]
    assert (await next_result_of(worker.submit("echo", {})))[1] == "done"

async def test_an_error_of_the_core_comes_back_as_its_document(): ...   # kind, message, data
```

  And in `test_session.py`:

```python
def test_a_reference_comes_as_float32_points_and_uint32_triangles():   # CAT has planform.stl
    header = next(m for m in received if m["type"] == "reference")
    assert [a["dtype"] for a in header["arrays"]] == ["f4", "u4"]

def test_a_missing_reference_file_gives_its_error_and_the_craft_stays():  # Review Focus 2
    # a copy of CAT in tmp_path with `references.planform.file` set to a file that is not there
    ref = next(m for m in received if m["type"] == "reference")
    assert ref["error"]["line"] == line_of_the_file_key and "part" in kinds

def test_the_checks_stop_waiting_when_the_measures_are_done():           # MiniPOC, tmp store
    last = [m for m in received if m["type"] == "craft"][-1]
    assert all(r["state"] != "waiting" for r in last["checks"])
    assert kinds.count("part") == len(parts)                             # no part sent twice

def test_stop_of_a_reference_job_gives_stopped_and_the_server_answers(): ...
```

- [ ] **Step 2: Run them; they fail.**
- [ ] **Step 3: Write `worker.py`, then the jobs of the session.** A memory error in the
  process (`MemoryError`, or a process that the limit ends) gives the state `failed` with the
  message `the job passed its memory limit of <N> GB`. If `RLIMIT_AS` at 8 GB stops the STEP
  reader of the MiniPOC (the kernel can reserve address space that it does not use), do not
  raise the limit in silence: report the measured peak address space and the failure.
- [ ] **Step 4: Run** `systemd-run --user --scope -q -p MemoryMax=6G -p MemorySwapMax=0 pixi run -e studio test-studio`
  and the lint and type check tasks. Expected: pass.
- [ ] **Step 5: Measure on the MiniPOC**, each under the memory cap, and write in the report:
  open with nothing kept (delete a copy of the kept folder first; the time to the last
  `reference` message and to the `craft` message with no waiting check), open with results
  kept, and the peak memory of the server and of the worker.
- [ ] **Step 6: Commit.**

### Task 6: The link of the page and the drawn craft

**Files:**
- Create: `src/lib/link/protocol.ts`, `client.ts`, `session.svelte.ts`, `src/lib/view/parts.ts`,
  `references.ts`, `lines.ts`, `src/lib/panels/Band.svelte`, `JobStrip.svelte`
- Modify: `src/routes/+page.svelte` (the trial box and the trial panels go away),
  `vite.config.ts` (the dev server sends `/ws` to `127.0.0.1:8765`)
- Test: `src/lib/link/client.test.ts`, `session.svelte.test.ts`, `src/lib/view/parts.test.ts`

**Interfaces:**
- Consumes: the protocol section; the recorded session `src/lib/testing/cat/` (Task 4);
  `Stage` (Task 1).
- Produces: the types of each message in `protocol.ts`, and `PROTOCOL = 1`;
  `class Link { constructor(url); onmessage(handler); send(message); state: "connecting" | "open" | "closed" }`:
  it joins each JSON message with its frames before it calls the handler
  (`handler(message, arrays: Record<string, Float32Array | Uint32Array>)`); after a close it
  tries again after 1 s, 2 s, 4 s, then each 10 s; on a new link it sends `open` again.
- Produces: `session` (a Svelte 5 state object): `files`, `craft`, `scene`,
  `parts: Map<name, PartArrays>`, `references: Map<name, ReferenceData>`, `jobs`, `link`,
  `backend`; a `craft` message with `old: true` keeps the scene and the parts.
- Produces: `partObjects(part, arrays) -> {loft: Mesh, lattice: LineSegments2, outlines: LineSegments2}`;
  `referenceObjects(reference, arrays) -> Map<groupName, Mesh>` (one geometry, one draw group
  for each group of the file; a group with `visible: false` starts hidden);
  `lines.ts`: the line batch of the earlier GUI (`/home/denis/chGit/fcs-webgui/src/lib/vessel/vortexLines.ts`,
  read-only; copy it and make its styles general: `lattice`, `outline`, `axis`, `hinge`).
- The reference is drawn as a ghost: one flat colour, 35 % opaque, no depth write, drawn after
  the lofts. Each part has its own colour from a list of eight in `theme.css`.

- [ ] **Step 1: Write the failing tests:**

```ts
test("a message with arrays reaches the handler with its typed arrays", ...);
  // feed the recorded frames of one `part`: arrays.loft_points is a Float32Array of n * 3
test("the recorded session gives one part object for each part of the scene", ...);
test("a craft message that is old keeps the parts and sets the band", ...);
test("after a close the link tries again and sends open", ...);       // Review Focus 3, fake timers
test("while the link is closed the session says so", ...);            // session.link === "closed"
test("the loft geometry has the triangles and the points of the message", ...);
test("a reference has one draw group for each group of the file", ...);
```

- [ ] **Step 2: Run them; they fail.** `npm --prefix studio/web test`.
- [ ] **Step 3: Write the link, the session state and the objects.** `Band.svelte` shows, with
  a sign and words: `no link to the server (trying again)`; `old: the text has N error(s)`;
  the back end line of Task 1. `JobStrip.svelte` at the foot: each job with its name, its
  state as a word, and a button `Stop` (it sends `stop`).
- [ ] **Step 4: Run** the unit tests, `npm run check`, `npm run lint`. Expected: pass.
- [ ] **Step 5: Look.** Build the page; start
  `pixi run -e studio hs studio vessels/minipoc/minipoc.yaml --port 8765 --no-open` under the
  memory cap; take a screenshot with Playwright on each back end into
  `~/claude-scratch/2026-11-29/workbench-skeleton/task6/`. The report says what the pictures
  show: all parts, both references under them, z up.
- [ ] **Step 6: Commit.**

### Task 7: The camera, the views, the fit in the free area, the axes marker

**Files:**
- Create: `src/lib/view/camera.ts`, `controls.ts`, `axes.ts`, `src/lib/panels/ViewBar.svelte`
- Test: `src/lib/view/camera.test.ts`

**Interfaces:**
- Produces (pure functions, no renderer):
  `fit(box: Box3, view: ViewState, window: Size, free: Rect) -> ViewState` where
  `ViewState = {position, target, up, ortho: boolean, fovDeg, orthoHeight}`; after it, the
  eight corners of the box are inside `free` with a margin of 5 % and the centre of the box is
  at the centre of `free`;
  `preset(name: "top" | "side" | "front" | "back" | "three_quarter", view) -> ViewState`, in
  body axes: `top` looks along +z (down) with +x up on the screen; `side` looks from starboard
  (along -y) with z up; `front` looks from ahead (along -x); `three_quarter` from ahead,
  starboard and above;
  `freeArea(window: Size, panels: Rect[]) -> Rect`: the largest rectangle of the window that no
  panel covers.
- Produces: `Stage.setView(view: ViewState): void` and `Stage.view: ViewState` (the stage
  owns the two cameras).
- Produces: `ViewBar.svelte` with the buttons `Fit`, `Top`, `Side`, `Front`, `Back`, `3/4`, and
  a switch `Perspective / Orthographic`; the orbit centre is the target of the view state;
  orbit, pan and zoom call `stage.invalidate()`.
- Produces: `axes.ts`: a marker in the lower right corner with three arrows and the words
  `x forward`, `y starboard`, `z down`; it turns with the camera.

- [ ] **Step 1: Write the failing tests:**

```ts
test("after a fit the box is inside the free area and centred in it", () => {
  for (const ortho of [false, true]) {
    const free = { x: 320, y: 0, w: 900, h: 700 };            // a panel of 320 px at the left
    const view = fit(box, { ...start, ortho }, { w: 1600, h: 900 }, free);
    for (const corner of corners(box)) expect(inside(project(corner, view, win), free)).toBe(true);
    expect(project(center(box), view, win).x).toBeCloseTo(free.x + free.w / 2, 0);
  }
});
test("top looks down with the bow up; side has z up and the bow to the right", ...);
test("the free area of a window with a left and a right panel is the band between them", ...);
test("a switch from perspective to orthographic keeps the size of the target on the screen", ...);
```

- [ ] **Step 2: Run; fail. Step 3: Write the code.** The controls are `OrbitControls` of the
  three.js examples with `camera.up = (0, 0, 1)`; if it does not keep z up with the turned
  root, write the orbit by hand (about 80 lines) and say so in the report.
- [ ] **Step 4: Run** the unit tests, `check`, `lint`. **Step 5: Look:** screenshots of the five
  views of the MiniPOC and of a fit with the tree panel open, in `.../task7/`.
- [ ] **Step 6: Commit.**

### Task 8: The tree, the panel of the selected thing, the layers, one selection

**Files:**
- Create: `src/lib/state/selection.svelte.ts`, `layers.svelte.ts`,
  `src/lib/panels/TreePanel.svelte`, `ThingPanel.svelte`, `LayersPanel.svelte`,
  `src/lib/blocks/TextInput.svelte`, `Switch.svelte`
- Test: `src/lib/state/selection.svelte.test.ts`, `layers.svelte.test.ts`,
  `src/lib/panels/tree.test.ts`

**Interfaces:**
- Produces: `selection = {things: string[], from: "view" | "tree" | "text" | null}` with
  `select(things: string[], from)` and `clear()`; a thing is a final name of `craft.things`.
- Produces: `filterTree(nodes, text) -> nodes`: a node stays when its label or the label of a
  node under it holds `text` (case ignored); `withReferenceGroups(tree, references) -> tree`.
- Produces: `layers`: for all and for each part: `loft`, `lattice`, `outlines`, `frames`,
  `points` (off in this plan: no point is drawn), `hinges`; for each reference and each of its
  groups: `visible`. `visibleOf(layer, part) -> boolean` (the part value wins when it is set).
- The panel of the selected thing shows: its name; its note (the copy of a mirrored piece);
  `file:line`; its keys with their values, the defaults marked with the word `default`; the
  buttons `Show text`, `Isolate`, `Fit`. `Isolate` hides the other parts and the button then
  reads `Show all`.
- Each panel can be made small (its title only) and wider or narrower (`SvSplitter` or a drag
  edge of our own); its place is fixed: the tree at the left, the thing panel beside it, the
  text at the right, the layers at the foot. The key `F9` hides all panels and shows the view
  alone; the key map is one file, `src/lib/keys.ts`. `freeArea` of Task 7 gets the rectangles
  of the panels that are shown.
- The tree: a step shows its state as a sign and a word, and its count. A step with an error
  is open at the start. A click on a node with a `thing` selects it.

- [ ] **Step 1: Write the failing tests:**

```ts
test("the filter keeps a node whose child matches", ...);
test("a selection from the tree is the selection of the page", ...);
test("the layer of a part wins over the layer of all", ...);
test("the groups of a reference are nodes under its file after its message", ...);
test("a step with an error is open; a good step is closed", ...);     // on the recorded session
```

- [ ] **Step 2: Run; fail. Step 3: Write the code. Step 4: Run** the unit tests, `check`,
  `lint`. The frames layer draws, for each frame, its pivot as a point and, for a revolute
  joint, its axis as a line of 0.1 m, from the `scene` message.
- [ ] **Step 5: Look:** screenshots in `.../task8/`: the tree of the MiniPOC with `Parts` open;
  the panel of `rudder_port`; the lattice layer on; the reference group `StrutPort` hidden.
- [ ] **Step 6: Commit.**

### Task 9: The pick in the view

**Files:**
- Create: `src/lib/view/pick.ts`; modify `stage.ts`, `parts.ts`, `references.ts`
- Test: `src/lib/view/pick.test.ts`

**Interfaces:**
- Consumes: `three-mesh-bvh` (`computeBoundsTree`, `acceleratedRaycast`), `selection`, `layers`.
- Produces: `nearest(ray, parts, references, layers) -> Hit | null` with
  `Hit = {kind: "part", name, point} | {kind: "reference", name, group, point}`; `point` is in
  body axes, metres. A hidden thing is not picked. A part in front of a reference wins when it
  is nearer.
- A click on a part selects it (`from: "view"`). A click on a reference shows its group and the
  point in a small box: `lifting_surfaces: StrutPort at (0.948, -0.372, 0.288) m body axes`. A
  hover shows the name beside the cursor. A selected part has an outline (its section outlines
  and its silhouette edges in the selection colour, 3 px, and the word `selected` in its panel:
  the colour is not the only signal).
- A pointer event on a panel does not reach the canvas.
- Produces, for the end-to-end test: `window.__studio.project(thing) -> {x, y} | null`, the
  place on the screen of the centre of the box of a part.

- [ ] **Step 1: Write the failing tests:**

```ts
test("a ray along -z of the view through a part gives that part and the point in body axes", ...);
  // two unit squares at body z = 0.2 and z = 0.5, a ray from above (body z = -1 towards +z):
  // the hit is the square at z = 0.2 and hit.point.z is 0.2 within 1e-6
test("a hidden part is not picked; the thing behind it is", ...);
test("a pick on a reference gives the name of its group", ...);        // the group ranges
```

- [ ] **Step 2: Run; fail. Step 3: Write the code. Step 4: Run** the unit tests, `check`,
  `lint`. **Step 5: Measure** the time of one pick on the MiniPOC with its STEP reference
  (839 416 triangles): the build of the search tree and the median of 100 picks, in the report.
- [ ] **Step 6: Commit.**

### Task 10: The read-only text and its place in the selection

**Files:**
- Create: `src/lib/text/editor.ts`, `places.ts`, `src/lib/panels/TextPanel.svelte`,
  `src/lib/blocks/Tabs.svelte`
- Test: `src/lib/text/places.test.ts`

**Interfaces:**
- Consumes: `session.files`, `craft.places`, `craft.things`, `selection`.
- Packages (exact versions, the heads on the day of the task): `@codemirror/state`,
  `@codemirror/view`, `@codemirror/language`, `@codemirror/lang-yaml`, `@codemirror/search`.
- Produces: `offsetOf(text: string, line: number, column: number) -> number`: the UTF-16
  offset of a place whose column counts code points;
  `placeOf(thing, things, places) -> Place | null`: the span of the key that makes the thing;
  `thingsAt(file, offset, text, places, things) -> string[]`: the final names whose key holds
  the cursor (both copies of a mirrored piece, starboard first).
- The text panel: one tab for each file of the session (`SvTabs`), a CodeMirror view with
  `EditorState.readOnly`, YAML highlight for a `.yaml` file, plain text for a `.csv` file. A
  selection that does not come from the text opens the file of the thing, scrolls to its line
  and marks its span. A click in the text selects `thingsAt(...)` (`from: "text"`). The button
  `Show text` of the thing panel does the same as a selection. A click on a step of the tree
  that has an error opens the file of its first error at its line (design 9.2).

- [ ] **Step 1: Write the failing tests:**

```ts
test("a column counts code points: a character outside the BMP before the value is one column", () => {
  expect(offsetOf("a: '𝑥' # c\nb: 2", 1, 9)).toBe(9 + 1);   // one surrogate pair before column 9
});
test("the place of rudder_port is the key `parts.rudder` of aft.yaml", ...);   // recorded MiniPOC things
test("the cursor in the key of a mirrored piece gives both copies, starboard first", ...);
test("the cursor in a comment or in a file that makes nothing gives no thing", ...);
test("the first error of a step gives its file and its offset", ...);
```

  For the second and third tests, add the things and the places of the MiniPOC to the record
  script of Task 4 (`studio/web/src/lib/testing/minipoc/craft.json`, no arrays).
- [ ] **Step 2: Run; fail. Step 3: Write the code. Step 4: Run** the unit tests, `check`,
  `lint`, and `pixi run -e studio test-studio` (the record test).
- [ ] **Step 5: Commit.**

### Task 11: The whole step: end-to-end, times, documents, the full tier

**Files:**
- Create: `studio/web/e2e/skeleton.spec.ts`, `scripts/measure_workbench_page.py`
- Modify: `studio/web/playwright.config.ts` (its web server is
  `pixi run -e studio python -m hydrosandbox_studio tests/craft/data/guide/cat.yaml --port 8791 --no-open`),
  `README.md`, `docs/write-a-craft.md` (a section "See the craft in the studio": the command,
  what the page shows, what it does not do yet), `docs/interface.md`, the design (a block
  "Results of plan B, step 1" at its end; the approved text is not changed)
- Delete: `studio/web/e2e/trial.spec.ts` and the trial code that nothing uses

- [ ] **Step 1: Write the end-to-end test** (WebGL2 back end, the guide catamaran):

```ts
test("open the catamaran, pick a part in the tree, see its line; pick in the view", async ({ page }) => {
  await page.goto("/?gl=webgl2");
  await expect(page.getByText("Parts")).toBeVisible();
  await page.getByText("Parts").click();
  await page.getByText("foil", { exact: true }).click();                 // a part of cat.yaml
  await expect(page.locator(".cm-selected-thing")).toContainText("foil");
  await expect(page.getByText(/cat\.yaml:\d+/)).toBeVisible();
  const frames = await page.evaluate(() => (window as any).__studio.frames);
  await page.waitForTimeout(500);
  expect(await page.evaluate(() => (window as any).__studio.frames)).toBe(frames);   // on demand
  // a click on the canvas at the projected centre of the other hull selects it:
  // window.__studio.project(name) gives the point; the panel of the thing then shows its name
  // a click on the tree panel at a place over a part does not change the selection
});
test("the server stops: the band says no link; it starts again: the picture is current", ...);
```

  Use the real names of the parts of `tests/craft/data/guide/cat.yaml`.
- [ ] **Step 2: Run it.** `npm --prefix studio/web run build && npm --prefix studio/web run e2e`
  under the memory cap. Expected: PASS.
- [ ] **Step 3: Measure the times of the page** with `scripts/measure_workbench_page.py` (it
  starts the server on the MiniPOC and a headless Chrome through Playwright, 5 runs after one,
  each back end): from the navigation to the first frame that holds all parts and both
  references, with results kept and with nothing kept (a copy of the kept folder is removed
  first); the `t_s` of each message; the time of a camera move to its frame. Compare with the
  targets of design 4: open with results kept under 3 s; open with nothing kept under 30 s with
  the jobs shown. A missed target is written with its value.
- [ ] **Step 4: The pictures for Denis**, in
  `~/claude-scratch/2026-11-29/workbench-skeleton/show/`: the MiniPOC at open; the three
  quarter view with the lattice on; the port rudder picked, with its panel and its line in
  `aft.yaml`; the tree with `Checks` open; the STEP group `StrutPort` hidden; the same view on
  WebGL2 and on WebGPU side by side.
- [ ] **Step 5: Write the documents.** The results block has: what exists; the two trials of
  Task 1 with their results; each test of design 10 that this step owns, with its file and
  name; the times with the targets; what differs from the design; limits; what waits for Denis.
- [ ] **Step 6: Run the whole default tier one time**, under the memory cap:
  `pixi run pytest -q`, `pixi run lint`, `pixi run typecheck`, then
  `pixi run -e studio test-studio`, `lint-studio`, `typecheck-studio`, and in `studio/web`:
  `npm test`, `npm run check`, `npm run lint`, `npm run e2e`. Expected: all pass; the default
  tier has the count of plan A (2608 passed, 1 skipped) plus the new tests of Tasks 2 to 4.
- [ ] **Step 7: Commit.**
