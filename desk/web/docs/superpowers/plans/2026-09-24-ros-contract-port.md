# fcs-webgui ROS-contract port Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `/viewer` renders any vessel of the ROS simulator from `/robot_description` + `/tf` + `/joint_states`, with the selected lifting-line signal painted per panel on the foil and flap surfaces, force arrows and range cones on their links, and the diagnostics tabs fed by the current topic contract.

**Architecture:** Two repos. Task 1 (fcs-sandbox2) splits the generated wing/flap STLs at the lifting line's panel boundaries and writes a `uint16`-per-facet `.panels` sidecar next to each. Tasks 2–8 (fcs-webgui) load the URDF with `urdf-loader`, fetch meshes and sidecars through foxglove_bridge's asset service, hang the robot under the existing vessel group through one fixed FLU → vessel rotation, paint panels with a TSL material sampling a 1 × N RGBA8 texture, parent overlays to URDF links, and delete the legacy JSON-bridge path.

**Tech Stack:** Python 3 / trimesh / pytest (fcs-sandbox2, `uv`); SvelteKit + Svelte 5, Threlte 8, three r181 (`WebGPURenderer`, TSL), `urdf-loader` 0.13.1, `@foxglove/ws-protocol` 0.8, vitest (fcs-webgui, `npm`).

**Spec:** `/home/denis/chGit/fcs-webgui/docs/superpowers/specs/2026-09-24-ros-contract-port-design.md` (Part A mirrored in `/home/denis/chGit/fcs-sandbox2/docs/superpowers/specs/2026-09-24-panel-split-meshes-design.md`). Topic contract: `/home/denis/chGit/fcs-sandbox2/packages/fcs-apps/ros/README.md` § Topic contract.

## Global Constraints

- Repos: Task 1 in `/home/denis/chGit/fcs-sandbox2` (branch `ros-sim`); Tasks 2–8 in `/home/denis/chGit/fcs-webgui` (branch `ros-contract`). Never push, never open a PR.
- Commits: one short subject line with the load-bearing facts and numbers; no body narrative, no co-author trailer.
- No back-compat shims: a replaced module is deleted and its callers migrated in the same commit.
- Body FSD (+x forward, +y starboard, +z down) inside the simulator; the webgui vessel group's local frame stays body FSD mapped by `coord.ts` `(x, y, z) → (y, −z, −x)`.
- Sidecar format: `meshes/<link>.panels`, little-endian `uint16`, one entry per STL facet in file order, the global LL panel index; panel count ≤ 65535; wing and flap links only.
- Bridge: `ros-view` serves foxglove_bridge on `127.0.0.1:8865`; `/viewer` connects to `ws://<host>:<port>`, `port` from `?port=`, default `8865`. The dashboard `/` keeps its own default and is not touched.
- Webgui gates per task: `npx vitest run` green; `npm run check` reports no more than the 24 baseline errors, all in `src/lib/components/Ranger.svelte`, `src/lib/plugins/uplot-zoom.ts` and `src/routes/api/params/**` (none in files this plan creates or edits).
- Sandbox gates: `uv run --package fcs-apps pytest packages/fcs-apps/tests/description -q -m "not slow"` (reference boat) and without `-m` (MiniPOC too, ~minutes). Do not run the whole `tests/` tree.
- Svelte code: Svelte 5 runes, matching the surrounding files; run the Svelte MCP `svelte-autofixer` on every `.svelte` file you write or edit until it reports no issues.

## Review Focus

1. A second `/robot_description` (simulator restarted with another vessel, or the bridge reconnects) must replace the robot, not stack a second one, and the same URDF re-delivered after a reconnect must not rebuild — Task 4 pins the "same URDF is ignored" rule in `description.test.ts`; Task 8 restarts `ros-view` with the other vessel while the page is open.
2. The URDF is latched and published before the page connects — the robot must still appear (transient-local delivery through the bridge) — Task 8's end-to-end run opens the page after `ros-view` is up.
3. An aux sample shorter than the painted meshes' panel indices (a different vessel's sample, or a partial one) must leave those meshes in their base colour rather than sample outside the texture — Task 5 `overlay.test.ts` "keeps meshes whose panels exceed the sample in base colour".
4. Non-finite per-panel values (NaN/±inf from a diverged solve) must paint grey and must not poison the auto range of the finite ones — Task 2 `panels.test.ts` "paints non-finite values grey and ranges the finite ones".
5. A refused or failing asset fetch (old simulator without `.panels` in the allowlist, bridge without the `assets` capability, a mesh missing) must surface once, not leave a silent empty scene: sidecar refusal → unpainted mesh; STL failure → `error` shown in the viewer's status overlay — Task 3 `assets.test.ts` (error status rejects, disconnect rejects pending) and Task 4 viewer overlay text.

---

### Task 1: Panel-split wing meshes and `.panels` sidecars (fcs-sandbox2)

**Files:**
- Create: `packages/fcs-apps/src/fcs_apps/description/panel_split.py`
- Modify: `packages/fcs-apps/src/fcs_apps/description/__init__.py` (module docstring, `generator_sources`, `asset_uri_pattern`, `write_description`)
- Modify: `packages/fcs-apps/tests/description/test_meshes.py:245-259` (allowlist test)
- Modify: `packages/fcs-apps/ros/README.md` (description paragraph near line 127, topic-contract paragraph after the table)
- Test: `packages/fcs-apps/tests/description/test_panel_split.py`

**Interfaces:**
- Consumes: `overlays.panel_geometry(plant, kinematics) -> dict` (keys `link_names`, `control_points`, `bound_a`, `bound_b`, `chord_hats`, `chords`, `spans`; arrays in the wing link's frame at zero configuration, LL panel order); `mesh.wing_meshes(wing, kinematics) -> dict[link, Trimesh]`; `urdf.Kinematics` (`links[link].origin_fsd`, `links[link].parent`, `wing_link`, `flap_link`).
- Produces: `panel_split.split_at_panels(meshes, panels, kinematics) -> dict[str, tuple[trimesh.Trimesh, np.ndarray]]`, `panel_split.boundary_planes(bound_a, bound_b) -> tuple[np.ndarray, np.ndarray]`, `panel_split.PANELS_SUFFIX = ".panels"`; files `meshes/<link>.panels` in every written description (consumed by Task 4 over the bridge).

- [ ] **Step 1: Write the failing tests**

Create `packages/fcs-apps/tests/description/test_panel_split.py` (the `vessel` fixture is in `conftest.py`: reference boat fast, MiniPOC marked slow):

```python
"""The wing and flap meshes are split at the lifting line's panel boundaries and every facet
names the panel whose strip holds it (``meshes/<link>.panels``, one little-endian uint16 per STL
facet), so the webgui can paint each triangle with its panel's value."""
from types import SimpleNamespace

import numpy as np
import pytest
import trimesh

from fcs_apps.description import wing_dicts, write_description
from fcs_apps.description.mesh import wing_meshes
from fcs_apps.description.overlays import panel_geometry
from fcs_apps.description.panel_split import boundary_planes
from fcs_apps.description.urdf import BODY_FSD


@pytest.fixture(scope="module")
def painted(vessel, tmp_path_factory):
    urdf = write_description(vessel.plant, vessel.composition.sensor_frames,
                             tmp_path_factory.mktemp(vessel.name))
    meshes_dir = urdf.parent / "meshes"
    read = {}
    for sidecar in sorted(meshes_dir.glob("*.panels")):
        mesh = trimesh.load(str(meshes_dir / f"{sidecar.stem}.stl"), force="mesh", process=False)
        read[sidecar.stem] = mesh, np.frombuffer(sidecar.read_bytes(), dtype="<u2")
    return SimpleNamespace(kin=vessel.kin, plant=vessel.plant, meshes_dir=meshes_dir, read=read,
                           panels=panel_geometry(vessel.plant, vessel.kin))


def _wing(painted, link):
    """The wing link owning ``link``'s panels, their global indices, and the offset taking the
    wing link's frame to ``link``'s."""
    kin = painted.kin
    wing = link if link in kin.wing_link.values() else kin.links[link].parent
    index = np.flatnonzero(np.asarray(painted.panels["link_names"]) == wing)
    shift = np.asarray(kin.links[wing].origin_fsd) - np.asarray(kin.links[link].origin_fsd)
    return wing, index, shift


def test_every_wing_and_flap_link_has_one_panel_per_facet(painted):
    kin = painted.kin
    assert set(painted.read) == set(kin.wing_link.values()) | set(kin.flap_link.values())
    stls = {path.stem for path in painted.meshes_dir.glob("*.stl")}
    assert stls - set(painted.read) <= {BODY_FSD}          # the hull and nothing else is unpainted
    count = len(painted.panels["link_names"])
    for link, (mesh, facets) in painted.read.items():
        assert len(facets) == len(mesh.faces) > 0, link
        assert facets.max() < count, link
    owned = np.unique(np.concatenate([facets for _, facets in painted.read.values()]))
    assert np.array_equal(owned, np.arange(count))          # every panel is painted somewhere


def test_split_meshes_keep_the_loft_watertight_and_its_volume(painted):
    lofts = {link: mesh for wing in wing_dicts(painted.plant)
             for link, mesh in wing_meshes(wing, painted.kin).items()}
    for link in painted.read:
        mesh = trimesh.load(str(painted.meshes_dir / f"{link}.stl"), force="mesh")
        assert mesh.is_watertight, link
        assert mesh.volume == pytest.approx(lofts[link].volume, rel=1e-5), link


def test_every_facet_lies_in_its_panels_strip(painted):
    p = painted.panels
    for link, (mesh, facets) in painted.read.items():
        _, index, shift = _wing(painted, link)
        assert np.isin(facets, index).all(), link           # only its own wing's panels
        points, normals = boundary_planes(p["bound_a"][index] + shift, p["bound_b"][index] + shift)
        position = np.searchsorted(index, facets)
        signed = np.einsum("fkd,kd->fk", mesh.triangles_center[:, None, :] - points, normals)
        rows = np.arange(len(facets))
        after_first = position > 0
        assert np.all(signed[rows[after_first], position[after_first] - 1] >= -1e-6), link
        before_last = position < len(points)
        assert np.all(signed[rows[before_last], position[before_last]] <= 1e-6), link


def test_every_panel_owns_upper_and_lower_surface(painted):
    p = painted.panels
    sides = {k: set() for k in range(len(p["link_names"]))}
    for link, (mesh, facets) in painted.read.items():
        _, _, shift = _wing(painted, link)
        for k in np.unique(facets):
            middle = 0.5 * (p["bound_a"][k] + p["bound_b"][k]) + shift
            normal = np.cross(p["chord_hats"][k], p["bound_b"][k] - p["bound_a"][k])
            side = np.sign((mesh.triangles_center[facets == k] - middle) @ normal)
            sides[int(k)] |= set(side[side != 0].tolist())
    assert [k for k, s in sides.items() if s != {-1.0, 1.0}] == []


def test_flap_facets_map_to_the_panels_the_flap_spans(painted):
    p = painted.panels
    taken: dict[str, set[int]] = {}
    for link in painted.kin.flap_link.values():
        mesh, facets = painted.read[link]
        wing, _, shift = _wing(painted, link)
        owned = np.unique(facets)
        assert np.array_equal(owned, np.arange(owned[0], owned[-1] + 1)), link   # contiguous
        for k in owned:
            bound = p["bound_b"][k] - p["bound_a"][k]
            along = mesh.vertices @ bound
            assert along.min() <= (p["control_points"][k] + shift) @ bound <= along.max(), (link, k)
        assert not taken.setdefault(wing, set()) & set(owned.tolist()), link  # flaps don't share
        taken[wing] |= set(owned.tolist())


def test_boundary_planes_bisect_consecutive_panels_and_require_a_chain():
    a = np.array([[0.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 2.0, 0.5]])
    b = np.array([[0.0, 1.0, 0.0], [0.0, 2.0, 0.5], [0.0, 3.0, 1.5]])
    points, normals = boundary_planes(a, b)
    np.testing.assert_allclose(points, b[:2])
    np.testing.assert_allclose(np.linalg.norm(normals, axis=1), 1.0)
    hats = (b - a) / np.linalg.norm(b - a, axis=1, keepdims=True)
    np.testing.assert_allclose(np.sum(normals * hats[:-1], axis=1),
                               np.sum(normals * hats[1:], axis=1))   # bisecting
    with pytest.raises(ValueError, match="chain"):
        boundary_planes(a, b + np.array([0.0, 0.0, 1e-3]))
```

In `test_meshes.py::test_asset_allowlist_admits_the_description_files_only`, the positive loop already iterates every file under `meshes/` (so it now covers `.panels`); add two refused URIs to the negative tuple:

```python
                f"{base}/{directory.parent.name}/{directory.name}/meshes/a.panels.stl.bak",
                f"{base}/{directory.parent.name}/{directory.name}/meshes/a.panel",
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `cd /home/denis/chGit/fcs-sandbox2 && uv run --package fcs-apps pytest packages/fcs-apps/tests/description/test_panel_split.py -q -m "not slow"`
Expected: collection error `ModuleNotFoundError: No module named 'fcs_apps.description.panel_split'`.

- [ ] **Step 3: Implement `panel_split.py`**

```python
"""Wing and flap meshes split at the lifting line's panel boundaries, and the panel of every facet:
the webgui paints each triangle with its panel's value from ``meshes/<link>.panels`` (one
little-endian ``uint16`` global LL panel index per STL facet, in file order).

The lifting line spaces a wing's panels by cosine within each section interval (``fcs_sim``
``panels.py``) while the loft has rings only at the sections, so the meshes are cut here: at each
boundary between consecutive panels of a wing (panel k's ``bound_b`` = panel k+1's ``bound_a``) by
the plane through that point whose normal is the normalised sum of the two panels' unit bound
directions. Both sides are kept and coincident vertices merged, so a mesh stays watertight; on a
strongly curved wing a plane may also cut a far part, which only adds triangles. A facet belongs
to the strip holding its centroid pushed ``PUSH`` into the solid (against its outward normal): the
first plane, in panel order, with the point on its negative side names the panel, past every plane
the last one. The push gives an end cap lying on a boundary plane (a flap's inboard end) to the side
its material is on, where the nearest bound segment would be a tie.
"""
from __future__ import annotations

from collections.abc import Mapping

import numpy as np
import trimesh

from .urdf import Kinematics

PANELS_SUFFIX = ".panels"
PUSH = 1e-6                                  # m, into the solid
MAX_PANELS = int(np.iinfo(np.uint16).max)    # a uint16 index per facet


def split_at_panels(meshes: Mapping[str, trimesh.Trimesh], panels: Mapping,
                    kinematics: Kinematics) -> dict[str, tuple[trimesh.Trimesh, np.ndarray]]:
    """``meshes``: wing and flap link -> mesh in its link frame (``mesh.wing_meshes``);
    ``panels``: ``overlays.panel_geometry``. Returns link -> (split mesh, ``uint16`` global panel
    index per face)."""
    links = np.asarray(panels["link_names"])
    if len(links) > MAX_PANELS:
        raise ValueError(f"{len(links)} panels do not fit a uint16 sidecar (≤ {MAX_PANELS})")
    wing_links = set(kinematics.wing_link.values())
    split: dict[str, tuple[trimesh.Trimesh, np.ndarray]] = {}
    for link, mesh in meshes.items():
        wing = link if link in wing_links else kinematics.links[link].parent
        index = np.flatnonzero(links == wing)
        if index.size == 0:
            raise ValueError(f"link {link!r}: wing link {wing!r} has no lifting-line panels")
        shift = (np.asarray(kinematics.links[wing].origin_fsd, float)
                 - np.asarray(kinematics.links[link].origin_fsd, float))
        points, normals = boundary_planes(panels["bound_a"][index] + shift,
                                          panels["bound_b"][index] + shift)
        cut = _slice(mesh, points, normals)
        split[link] = cut, index[strip_of(cut, points, normals)].astype(np.uint16)
    return split


def boundary_planes(bound_a, bound_b) -> tuple[np.ndarray, np.ndarray]:
    """Points and unit normals, (k − 1, 3) each, of the planes between consecutive panels of one
    wing (``bound_a``/``bound_b`` (k, 3) in panel order). Raises ``ValueError`` unless each panel
    starts where the previous one ends."""
    a, b = np.asarray(bound_a, float), np.asarray(bound_b, float)
    if not np.allclose(b[:-1], a[1:], rtol=0.0, atol=1e-9):
        raise ValueError("a wing's panels must chain: each bound_a at the previous bound_b")
    hat = (b - a) / np.linalg.norm(b - a, axis=1, keepdims=True)
    normals = hat[:-1] + hat[1:]
    return b[:-1], normals / np.linalg.norm(normals, axis=1, keepdims=True)


def strip_of(mesh: trimesh.Trimesh, points: np.ndarray, normals: np.ndarray) -> np.ndarray:
    """Per face, the panel position (in the wing's panel order) of the strip holding its centroid
    pushed ``PUSH`` into the solid."""
    inside = mesh.triangles_center - PUSH * mesh.face_normals
    negative = np.einsum("fkd,kd->fk", inside[:, None, :] - points, normals) < 0.0
    return np.where(negative.any(axis=1), negative.argmax(axis=1), len(points))


def _slice(mesh: trimesh.Trimesh, points: np.ndarray, normals: np.ndarray) -> trimesh.Trimesh:
    for point, normal in zip(points, normals):
        sides = [mesh.slice_plane(point, side, cap=False) for side in (normal, -normal)]
        mesh = trimesh.util.concatenate([side for side in sides if len(side.faces)])
        mesh.merge_vertices()
    return mesh
```

- [ ] **Step 4: Wire it into `write_description`, the key and the allowlist**

In `packages/fcs-apps/src/fcs_apps/description/__init__.py`:

1. Imports: add `from .overlays import panel_geometry` and `from .panel_split import PANELS_SUFFIX, split_at_panels`.
2. `generator_sources`: hash the two new inputs of the sidecars too:

```python
    return {**{f"description/{name}": here / name
               for name in ("__init__.py", "mesh.py", "urdf.py", "overlays.py", "panel_split.py")},
            "fcs_sim/geometry/serialization.py": fcs_sim / "geometry" / "serialization.py"}
```

3. `asset_uri_pattern`: docstring lists `meshes/<link>.panels`; the regex tail becomes

```python
            r"(?:robot\.urdf|meshes/[-\w]+\.(?:stl|panels))$")
```

4. `write_description`, from `kin = kinematics(...)` to the export loop:

```python
    kin = kinematics(plant, sensor_frames)
    lofts = {link: mesh for wing in wing_dicts(plant)
             for link, mesh in wing_meshes(wing, kin).items()}
    painted = split_at_panels(lofts, panel_geometry(plant, kin), kin)
    meshes = {link: mesh for link, (mesh, _) in painted.items()}
    hull = definition.hull
    if hull is not None and hull.mesh_path is not None:
        meshes[BODY_FSD] = hull_mesh(hull)
    uris: dict[str, str] = {}
    for link, mesh in meshes.items():
        path = meshes_dir / f"{link}.stl"
        mesh.export(path)
        uris[link] = path.resolve().as_uri()
    for link, (_, facets) in painted.items():
        (meshes_dir / f"{link}{PANELS_SUFFIX}").write_bytes(facets.astype("<u2").tobytes())
    urdf_path.write_text(urdf_xml(kin, uris, name=definition.name))
    return urdf_path
```

5. Module docstring: `meshes/` holds "one STL per link, in its link frame (wings and flaps split at the lifting line's panel boundaries, the hull on `base_link_fsd`), and a `<link>.panels` sidecar per wing and flap link (`panel_split`)"; the key's source list names `overlays.py` and `panel_split.py`.

- [ ] **Step 5: Document the sidecar in the ROS README**

In `packages/fcs-apps/ros/README.md`, the description paragraph (near line 127): the allowlist admits "`robot.urdf`, `meshes/<link>.stl`, `meshes/<link>.panels`", and add after "flaps cut at their hinges," the words "wings and flaps split at the lifting line's panel boundaries,". After the topic-contract table's closing paragraph add:

```markdown
Mesh sidecars: each wing and flap link's `meshes/<link>.stl` has a `meshes/<link>.panels` beside
it (served by the same bridge asset allowlist, not referenced by the URDF): a little-endian
`uint16` per STL facet, in file order, holding the global lifting-line panel index (the index of
`/fcs/panels` and of per-panel `AuxOutput.values`). The meshes are split at the panel boundaries,
so every facet lies in one panel's strip; viewers paint each triangle with its panel's value.
Foxglove Studio ignores the sidecars.
```

- [ ] **Step 6: Run the description tests**

Run: `cd /home/denis/chGit/fcs-sandbox2 && uv run --package fcs-apps pytest packages/fcs-apps/tests/description -q -m "not slow"`
Expected: PASS (reference boat; all pre-existing description tests too).

Run: `cd /home/denis/chGit/fcs-sandbox2 && uv run --package fcs-apps pytest packages/fcs-apps/tests/description -q`
Expected: PASS for the reference boat and MiniPOC (MiniPOC front foil splits 766 → ~6300 faces; its flap links own panels 0–7 and 8–15).

- [ ] **Step 7: Check the bridge still serves the description**

Run: `cd /home/denis/chGit/fcs-sandbox2 && pixi run -e ros ros-check --vessel minipoc --view`
Expected: exit 0; the `view` check's `fetchAsset` of every URDF mesh succeeds (the allowlist regex change must not refuse the STLs). If the ROS environment is unavailable in your sandbox, say so in the report instead of skipping silently.

- [ ] **Step 8: Commit**

```bash
cd /home/denis/chGit/fcs-sandbox2
git add packages/fcs-apps/src/fcs_apps/description/panel_split.py packages/fcs-apps/src/fcs_apps/description/__init__.py packages/fcs-apps/tests/description/test_panel_split.py packages/fcs-apps/tests/description/test_meshes.py packages/fcs-apps/ros/README.md
git commit -m "description: split wing/flap STLs at LL panel boundaries (bisector planes, strip of centroid pushed 1e-6 m inward) + meshes/<link>.panels uint16/facet sidecar; allowlist admits .panels; MiniPOC flaps own 0-7 / 8-15"
```

---

### Task 2: vitest and the pure vessel modules (frames, panel colours, sidecar expansion)

**Files:**
- Modify: `package.json` (devDependency `vitest`, script `"test": "vitest run"`), `package-lock.json`, `vite.config.ts`
- Create: `src/lib/vessel/frames.ts`, `src/lib/vessel/frames.test.ts`, `src/lib/vessel/panels.ts`, `src/lib/vessel/panels.test.ts`

**Interfaces:**
- Produces:
  - `enuToThree(e: number, n: number, u: number, out?: Vector3): Vector3`
  - `FLU_TO_VESSEL: Quaternion` (FLU → vessel-group local frame)
  - `vesselPoseFromTf(translation: {x,y,z}, rotation: {x,y,z,w}, outPosition: Vector3, outQuaternion: Quaternion): void`
  - `type RampHint = 'auto' | 'sequential' | 'diverging' | 'regime'`
  - `colourRamp(t: number): [number, number, number]`
  - `panelColours(values: ArrayLike<number>, rampHint: RampHint, rangeMin: number, rangeMax: number): Uint8Array` (RGBA8, 4 bytes per element)
  - `expandFacetPanels(sidecar: ArrayBuffer, vertexCount: number): Float32Array`

- [ ] **Step 1: Add vitest**

Run: `cd /home/denis/chGit/fcs-webgui && npm install --save-dev vitest@^4 || npm install --save-dev vitest`
(use the newest vitest that installs cleanly against vite 7). Add `"test": "vitest run"` to `scripts`. In `vite.config.ts` switch the import to `import { defineConfig } from 'vitest/config';` and add, beside `server`:

```ts
	test: {
		include: ['src/**/*.test.ts'],
		environment: 'node'
	}
```

- [ ] **Step 2: Write the failing tests**

`src/lib/vessel/frames.test.ts`:

```ts
import { describe, expect, it } from 'vitest';
import { Quaternion, Vector3 } from 'three';
import { enuToThree, FLU_TO_VESSEL, vesselPoseFromTf } from './frames';

const deg = Math.PI / 180;
const about = (x: number, y: number, z: number, angle: number) =>
    new Quaternion().setFromAxisAngle(new Vector3(x, y, z).normalize(), angle);
// FLU → ENU rotation of a level boat heading north: FLU x → north.
const north = about(0, 0, 1, 90 * deg);

function pose(q: Quaternion, t = { x: 0, y: 0, z: 0 }) {
    const position = new Vector3();
    const quaternion = new Quaternion();
    vesselPoseFromTf(t, { x: q.x, y: q.y, z: q.z, w: q.w }, position, quaternion);
    return { position, quaternion };
}

function expectClose(v: Vector3, x: number, y: number, z: number) {
    expect(v.distanceTo(new Vector3(x, y, z))).toBeLessThan(1e-9);
}

// Vessel-group local frame = body FSD through coord.ts: forward −z, starboard +x, up +y.
const FORWARD = new Vector3(0, 0, -1);
const STARBOARD = new Vector3(1, 0, 0);

describe('enuToThree', () => {
    it('maps east, north, up to three +x, −z, +y', () => {
        expectClose(enuToThree(1, 2, 3), 1, 3, -2);
    });
});

describe('FLU_TO_VESSEL', () => {
    it('sends FLU forward, left, up to vessel −z, −x, +y', () => {
        expectClose(new Vector3(1, 0, 0).applyQuaternion(FLU_TO_VESSEL), 0, 0, -1);
        expectClose(new Vector3(0, 1, 0).applyQuaternion(FLU_TO_VESSEL), -1, 0, 0);
        expectClose(new Vector3(0, 0, 1).applyQuaternion(FLU_TO_VESSEL), 0, 1, 0);
    });
});

describe('vesselPoseFromTf', () => {
    it('gives the identity for a level boat heading north, as the NED path did', () => {
        expect(pose(north).quaternion.angleTo(new Quaternion())).toBeLessThan(1e-9);
    });
    it('points the bow along three +x when heading east', () => {
        expectClose(FORWARD.clone().applyQuaternion(pose(new Quaternion()).quaternion), 1, 0, 0);
    });
    it('raises the bow for a nose-up pitch', () => {
        const q = north.clone().multiply(about(0, 1, 0, -10 * deg));   // −10° about FLU left
        expectClose(FORWARD.clone().applyQuaternion(pose(q).quaternion), 0, Math.sin(10 * deg), -Math.cos(10 * deg));
    });
    it('lowers starboard for a positive (starboard-down) roll', () => {
        const q = north.clone().multiply(about(1, 0, 0, 10 * deg));    // +10° about FLU forward
        expectClose(STARBOARD.clone().applyQuaternion(pose(q).quaternion), Math.cos(10 * deg), -Math.sin(10 * deg), 0);
    });
    it('places the boat at the ENU translation', () => {
        expectClose(pose(north, { x: 1, y: 2, z: 3 }).position, 1, 3, -2);
    });
});
```

`src/lib/vessel/panels.test.ts`:

```ts
import { describe, expect, it } from 'vitest';
import { colourRamp, expandFacetPanels, panelColours } from './panels';

const rgb = (rgba: Uint8Array, i: number) => Array.from(rgba.slice(4 * i, 4 * i + 3));
const GREEN = [0, 255, 0], YELLOW = [255, 255, 0], RED = [255, 0, 0], GREY = [128, 128, 128];

describe('colourRamp', () => {
    it('runs green → yellow → red and clamps', () => {
        expect(colourRamp(-1)).toEqual([0, 1, 0]);
        expect(colourRamp(0.5)).toEqual([1, 1, 0]);
        expect(colourRamp(2)).toEqual([1, 0, 0]);
    });
});

describe('panelColours', () => {
    it('maps a declared regime range absolutely', () => {
        const c = panelColours([0, 0.5, 1], 'regime', 0, 1);
        expect([rgb(c, 0), rgb(c, 1), rgb(c, 2)]).toEqual([GREEN, YELLOW, RED]);
        expect(c[3]).toBe(255);
    });
    it('uses a sequential declared range, but auto-ranges a degenerate one', () => {
        expect(rgb(panelColours([2, 4], 'sequential', 0, 8), 1)).toEqual(YELLOW);
        const auto = panelColours([2, 4], 'sequential', 3, 3);
        expect([rgb(auto, 0), rgb(auto, 1)]).toEqual([YELLOW, RED]);
    });
    it('auto-ranges diverging and auto signals by max |v|', () => {
        const c = panelColours([-2, 1, 0], 'diverging', -1, 1);
        expect([rgb(c, 0), rgb(c, 1), rgb(c, 2)]).toEqual([RED, YELLOW, GREEN]);
    });
    it('paints an all-zero sample green', () => {
        expect(rgb(panelColours([0, 0], 'auto', 0, 0), 1)).toEqual(GREEN);
    });
    it('paints non-finite values grey and ranges the finite ones', () => {
        const c = panelColours([2, Number.NaN, Number.POSITIVE_INFINITY, 1], 'auto', 0, 0);
        expect([rgb(c, 0), rgb(c, 1), rgb(c, 2), rgb(c, 3)]).toEqual([RED, GREY, GREY, YELLOW]);
    });
});

describe('expandFacetPanels', () => {
    const sidecar = (...panels: number[]) => {
        const buffer = new ArrayBuffer(2 * panels.length);
        const view = new DataView(buffer);
        panels.forEach((p, i) => view.setUint16(2 * i, p, true));
        return buffer;
    };
    it("gives a facet's three vertices its panel (little-endian uint16)", () => {
        expect(Array.from(expandFacetPanels(sidecar(7, 300), 6))).toEqual([7, 7, 7, 300, 300, 300]);
    });
    it('rejects a sidecar that does not match the mesh', () => {
        expect(() => expandFacetPanels(sidecar(1, 2), 9)).toThrow('sidecar has 2 facets, mesh has 3');
        expect(() => expandFacetPanels(new ArrayBuffer(3), 3)).toThrow('odd');
    });
});
```

- [ ] **Step 3: Run the tests to verify they fail**

Run: `cd /home/denis/chGit/fcs-webgui && npx vitest run src/lib/vessel`
Expected: FAIL, `Failed to resolve import "./frames"` / `"./panels"`.

- [ ] **Step 4: Implement `frames.ts`**

```ts
// Pose conversions between the ROS view frames (REP-103: `map` ENU, `base_link` FLU) and the
// viewer. The vessel group's local frame stays body FSD mapped by coord.ts, (x, y, z) →
// (y, −z, −x), so the camera rig and water keep working; the URDF robot (root `base_link`, FLU)
// hangs under it through FLU_TO_VESSEL.
//
//   world position  = A · t_ENU             A: ENU → three, (E, N, U) → (E, U, −N)
//   group rotation  = A · R_ENU←FLU · Mᵀ    M = FLU_TO_VESSEL
//
// A level boat heading north gets the identity, as the old NED `/fcs/pose` path gave.

import { Matrix4, Quaternion, Vector3 } from 'three';

export function enuToThree(e: number, n: number, u: number, out = new Vector3()): Vector3 {
    return out.set(e, u, -n);
}

// Matrix4.set is row-major.
const ENU_TO_THREE = new Quaternion().setFromRotationMatrix(new Matrix4().set(
    1, 0, 0, 0,
    0, 0, 1, 0,
    0, -1, 0, 0,
    0, 0, 0, 1,
));

/** FLU → vessel frame: forward → −z, left → −x, up → +y. */
export const FLU_TO_VESSEL = new Quaternion().setFromRotationMatrix(new Matrix4().set(
    0, -1, 0, 0,
    0, 0, 1, 0,
    -1, 0, 0, 0,
    0, 0, 0, 1,
));

const VESSEL_TO_FLU = FLU_TO_VESSEL.clone().invert();
const rotation = new Quaternion();

/** The vessel group's pose from the `map → base_link` transform (ENU translation, FLU → ENU
 *  rotation). */
export function vesselPoseFromTf(
    translation: { x: number; y: number; z: number },
    rotationEnu: { x: number; y: number; z: number; w: number },
    outPosition: Vector3,
    outQuaternion: Quaternion,
): void {
    enuToThree(translation.x, translation.y, translation.z, outPosition);
    rotation.set(rotationEnu.x, rotationEnu.y, rotationEnu.z, rotationEnu.w);
    outQuaternion.copy(ENU_TO_THREE).multiply(rotation).multiply(VESSEL_TO_FLU);
}
```

- [ ] **Step 5: Implement `panels.ts`**

```ts
// Per-panel colours and the `.panels` sidecar (fcs-sandbox2 fcs_apps.description.panel_split:
// one little-endian uint16 global lifting-line panel index per STL facet, in file order).
//
// The ramp and the normalisation are the old Wing.svelte's: regime/sequential signals with a
// finite, non-degenerate declared range map absolutely, (v − min)/(max − min); everything else
// auto-ranges by |v| / max|v| over the finite values of the sample. Non-finite values paint grey.
// Colours are linear RGB, as the old vertex colours were.

export type RampHint = 'auto' | 'sequential' | 'diverging' | 'regime';

const GREY = 128;

/** Green (0) → yellow (0.5) → red (1), clamped. */
export function colourRamp(t: number): [number, number, number] {
    const v = Math.max(0, Math.min(1, t));
    return v < 0.5 ? [v * 2, 1, 0] : [1, 1 - (v - 0.5) * 2, 0];
}

function normaliser(values: ArrayLike<number>, rampHint: RampHint, rangeMin: number,
                    rangeMax: number): (v: number) => number {
    const span = rangeMax - rangeMin;
    if ((rampHint === 'regime' || rampHint === 'sequential')
        && Number.isFinite(rangeMin) && Number.isFinite(rangeMax) && span > 1e-9) {
        return (v) => (v - rangeMin) / span;
    }
    let maxAbs = 1e-9;
    for (let i = 0; i < values.length; i++) {
        const a = Math.abs(values[i]);
        if (Number.isFinite(a) && a > maxAbs) maxAbs = a;
    }
    return (v) => Math.abs(v) / maxAbs;
}

/** RGBA8 per value (alpha 255). */
export function panelColours(values: ArrayLike<number>, rampHint: RampHint, rangeMin: number,
                             rangeMax: number): Uint8Array {
    const normalise = normaliser(values, rampHint, rangeMin, rangeMax);
    const rgba = new Uint8Array(values.length * 4);
    for (let i = 0; i < values.length; i++) {
        const v = values[i];
        const [r, g, b] = Number.isFinite(v)
            ? colourRamp(normalise(v)).map((c) => Math.round(c * 255))
            : [GREY, GREY, GREY];
        rgba.set([r, g, b, 255], 4 * i);
    }
    return rgba;
}

/** The per-vertex `panel` attribute of a non-indexed geometry of `vertexCount` vertices (STLLoader:
 *  vertex i belongs to facet ⌊i/3⌋) from its sidecar. Throws when the counts differ. */
export function expandFacetPanels(sidecar: ArrayBuffer, vertexCount: number): Float32Array {
    if (sidecar.byteLength % 2 !== 0) throw new Error(`sidecar length ${sidecar.byteLength} bytes is odd`);
    const facets = sidecar.byteLength / 2;
    if (vertexCount !== facets * 3) {
        throw new Error(`sidecar has ${facets} facets, mesh has ${vertexCount / 3}`);
    }
    const view = new DataView(sidecar);
    const panel = new Float32Array(vertexCount);
    for (let f = 0; f < facets; f++) panel.fill(view.getUint16(2 * f, true), 3 * f, 3 * f + 3);
    return panel;
}
```

- [ ] **Step 6: Run the tests and the type check**

Run: `cd /home/denis/chGit/fcs-webgui && npx vitest run && npm run check 2>&1 | tail -1`
Expected: all tests PASS; `svelte-check found 24 errors` (the baseline, none in `src/lib/vessel`).

- [ ] **Step 7: Commit**

```bash
cd /home/denis/chGit/fcs-webgui
git add package.json package-lock.json vite.config.ts src/lib/vessel
git commit -m "vessel: vitest + ENU/FLU→three pose (level-north = identity), panel colour ramp (declared-range/auto, non-finite grey), .panels facet→vertex expansion"
```

---

### Task 3: ROS plumbing: asset fetch, topic watcher, viewer bridge URL

**Files:**
- Create: `src/lib/ros/assets.ts`, `src/lib/ros/assets.test.ts`, `src/lib/ros/topics.ts`, `src/lib/ros/url.ts`, `src/lib/ros/url.test.ts`
- Modify: `src/lib/stores/ros-connection.ts` (asset requests), `src/lib/stores/telemetry.ts:566-569` (`connect(url?)`), `src/routes/viewer/+page.svelte:39` (connect URL)

**Interfaces:**
- Produces:
  - `class AssetRequests { open(uri: string): { id: number; promise: Promise<Uint8Array> }; settle(response: FetchAssetResponse): void; rejectAll(reason: string): void; readonly size: number }`
  - `rosConnection.fetchAsset(uri: string): Promise<Uint8Array>` (a private copy of the bytes)
  - `watchTopics(match: (topic: string) => boolean, onMessage: (topic: string, message: any, channel: Channel) => void): () => void`
  - `viewerSocketUrl(href: string): string` and `VIEWER_BRIDGE_PORT = 8865`
  - `telemetry.connect(url?: string)`

- [ ] **Step 1: Write the failing tests**

`src/lib/ros/assets.test.ts`:

```ts
import { describe, expect, it } from 'vitest';
import { FetchAssetStatus, type FetchAssetResponse } from '@foxglove/ws-protocol';
import { AssetRequests } from './assets';

const ok = (requestId: number, bytes: number[]) => ({
    op: 4, requestId, status: FetchAssetStatus.SUCCESS, data: new DataView(new Uint8Array(bytes).buffer),
}) as unknown as FetchAssetResponse;
const failed = (requestId: number, error: string) => ({
    op: 4, requestId, status: FetchAssetStatus.ERROR, error,
}) as unknown as FetchAssetResponse;

describe('AssetRequests', () => {
    it('resolves each request by its id, in any order, with a copy of the bytes', async () => {
        const requests = new AssetRequests();
        const a = requests.open('file:///a.stl');
        const b = requests.open('file:///b.panels');
        expect(a.id).not.toBe(b.id);
        const payload = ok(b.id, [1, 2]);
        requests.settle(payload);
        requests.settle(ok(a.id, [9]));
        expect(Array.from(await a.promise)).toEqual([9]);
        const bytes = await b.promise;
        expect(Array.from(bytes)).toEqual([1, 2]);
        new Uint8Array((payload as { data: DataView }).data.buffer).fill(0);
        expect(Array.from(bytes)).toEqual([1, 2]);
        expect(requests.size).toBe(0);
    });
    it('rejects an error status with the uri and the server message', async () => {
        const requests = new AssetRequests();
        const r = requests.open('file:///x.panels');
        requests.settle(failed(r.id, 'not allowed'));
        await expect(r.promise).rejects.toThrow('file:///x.panels: not allowed');
    });
    it('ignores unknown ids and rejects everything pending on rejectAll', async () => {
        const requests = new AssetRequests();
        const r = requests.open('file:///y.stl');
        requests.settle(ok(r.id + 100, [1]));
        requests.rejectAll('disconnected');
        await expect(r.promise).rejects.toThrow('file:///y.stl: disconnected');
        expect(requests.size).toBe(0);
    });
});
```

`src/lib/ros/url.test.ts`:

```ts
import { describe, expect, it } from 'vitest';
import { viewerSocketUrl } from './url';

describe('viewerSocketUrl', () => {
    it("defaults to ros-view's bridge port on the page's host", () => {
        expect(viewerSocketUrl('http://localhost:5173/viewer')).toBe('ws://localhost:8865');
    });
    it('takes ?port=', () => {
        expect(viewerSocketUrl('http://10.0.0.2:5173/viewer?port=8767')).toBe('ws://10.0.0.2:8767');
    });
});
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `cd /home/denis/chGit/fcs-webgui && npx vitest run src/lib/ros`
Expected: FAIL, unresolved imports `./assets`, `./url`.

- [ ] **Step 3: Implement `assets.ts` and `url.ts`**

`src/lib/ros/assets.ts`:

```ts
// Pending foxglove_bridge asset fetches (the `assets` capability): one request id per fetch,
// settled by the server's fetchAssetResponse in any order. The bytes are copied because the
// response's DataView may share the socket's receive buffer.

import { FetchAssetStatus, type FetchAssetResponse } from '@foxglove/ws-protocol';

interface Pending {
    uri: string;
    resolve: (bytes: Uint8Array) => void;
    reject: (error: Error) => void;
}

export class AssetRequests {
    #next = 1;
    #pending = new Map<number, Pending>();

    open(uri: string): { id: number; promise: Promise<Uint8Array> } {
        const id = this.#next++;
        const promise = new Promise<Uint8Array>((resolve, reject) => {
            this.#pending.set(id, { uri, resolve, reject });
        });
        return { id, promise };
    }

    settle(response: FetchAssetResponse): void {
        const pending = this.#pending.get(response.requestId);
        if (!pending) return;
        this.#pending.delete(response.requestId);
        if (response.status === FetchAssetStatus.SUCCESS) {
            const { buffer, byteOffset, byteLength } = response.data;
            pending.resolve(new Uint8Array(buffer, byteOffset, byteLength).slice());
        } else {
            pending.reject(new Error(`${pending.uri}: ${response.error}`));
        }
    }

    rejectAll(reason: string): void {
        for (const pending of this.#pending.values()) pending.reject(new Error(`${pending.uri}: ${reason}`));
        this.#pending.clear();
    }

    get size(): number {
        return this.#pending.size;
    }
}
```

`src/lib/ros/url.ts`:

```ts
// The /viewer's bridge: `ros-view` (fcs-sandbox2) serves foxglove_bridge on 8865; `?port=`
// overrides it. The dashboard keeps rosConnection's own default.

export const VIEWER_BRIDGE_PORT = 8865;

export function viewerSocketUrl(href: string): string {
    const url = new URL(href);
    return `ws://${url.hostname}:${url.searchParams.get('port') ?? VIEWER_BRIDGE_PORT}`;
}
```

- [ ] **Step 4: Add `fetchAsset` to `rosConnection`**

In `src/lib/stores/ros-connection.ts`:
- `import { AssetRequests } from '$lib/ros/assets';`
- in `createRosConnection`, beside the channel maps: `const assetRequests = new AssetRequests();`
- in `connect`, after the `client.on('unadvertise', …)` block: `client.on('fetchAssetResponse', (response) => assetRequests.settle(response));`
- in `cleanup()` (called on every disconnect/reconnect): `assetRequests.rejectAll('disconnected');`
- in the returned object, beside `getParameters`:

```ts
        /** One asset through the bridge's `assets` capability (a URI on its allowlist). */
        fetchAsset(uri: string): Promise<Uint8Array> {
            if (!client) return Promise.reject(new Error(`${uri}: not connected`));
            if (!serverCapabilities.includes('assets')) {
                return Promise.reject(new Error(`${uri}: the bridge has no 'assets' capability`));
            }
            const { id, promise } = assetRequests.open(uri);
            client.fetchAsset(uri, id);
            return promise;
        },
```

- [ ] **Step 5: Implement `topics.ts`**

```ts
// watchTopics — subscribe every channel whose topic matches (advertised now or later, across
// reconnects), decode its CDR messages with the channel's own schema and hand them over. The
// connection's refcounted subscribeChannel lets several watchers share a channel.

import { parse as parseMessageDefinition } from '@foxglove/rosmsg';
import { MessageReader } from '@foxglove/rosmsg2-serialization';
import type { Channel } from '@foxglove/ws-protocol';
import { rosConnection } from '$lib/stores/ros-connection';

export type TopicHandler = (topic: string, message: any, channel: Channel) => void;

export function watchTopics(match: (topic: string) => boolean, onMessage: TopicHandler): () => void {
    const bySubscription = new Map<number, { channel: Channel; reader: MessageReader }>();
    const byChannel = new Map<number, number>();
    let offs: Array<() => void> = [];

    function add(channel: Channel) {
        if (!match(channel.topic) || byChannel.has(channel.id)) return;
        let reader: MessageReader;
        try {
            reader = new MessageReader(parseMessageDefinition(channel.schema, { ros2: true }));
        } catch (e) {
            console.warn(`[watchTopics] schema parse failed for ${channel.topic}:`, e);
            return;
        }
        const subscriptionId = rosConnection.subscribeChannel(channel.id);
        bySubscription.set(subscriptionId, { channel, reader });
        byChannel.set(channel.id, subscriptionId);
    }

    function start() {
        for (const channel of rosConnection.getChannels().values()) add(channel);
        offs.push(rosConnection.on('advertise', (channels) => channels.forEach(add)));
        offs.push(rosConnection.on('unadvertise', (ids) => {
            for (const id of ids) {
                const subscriptionId = byChannel.get(id);
                if (subscriptionId === undefined) continue;
                rosConnection.unsubscribeChannel(subscriptionId);
                bySubscription.delete(subscriptionId);
                byChannel.delete(id);
            }
        }));
        offs.push(rosConnection.on('message', (event) => {
            const sub = bySubscription.get(event.subscriptionId);
            if (!sub) return;
            let message: unknown;
            try {
                message = sub.reader.readMessage(event.data);
            } catch (e) {
                console.warn(`[watchTopics] decode failed for ${sub.channel.topic}:`, e);
                return;
            }
            onMessage(sub.channel.topic, message, sub.channel);
        }));
    }

    function stop() {
        for (const subscriptionId of bySubscription.keys()) rosConnection.unsubscribeChannel(subscriptionId);
        bySubscription.clear();
        byChannel.clear();
        offs.forEach((off) => off());
        offs = [];
    }

    const offConnection = rosConnection.subscribe((state) => {
        stop();
        if (state.connected) start();
    });
    return () => {
        offConnection();
        stop();
    };
}
```

- [ ] **Step 6: Connect `/viewer` to the view bridge**

`src/lib/stores/telemetry.ts`: `connect: (url?: string) => { rosConnection.connect(url); },`.
`src/routes/viewer/+page.svelte`: `import { viewerSocketUrl } from '$lib/ros/url';` and in `onMount` replace `telemetry.connect();` with `telemetry.connect(viewerSocketUrl(window.location.href));`.

- [ ] **Step 7: Run the tests and the type check**

Run: `cd /home/denis/chGit/fcs-webgui && npx vitest run && npm run check 2>&1 | tail -1`
Expected: PASS; 24 baseline errors.

- [ ] **Step 8: Commit**

```bash
cd /home/denis/chGit/fcs-webgui
git add src/lib/ros src/lib/stores/ros-connection.ts src/lib/stores/telemetry.ts src/routes/viewer/+page.svelte
git commit -m "ros: bridge asset fetch (id-matched, copied bytes, rejected on disconnect), watchTopics helper, /viewer connects to ros-view's bridge :8865 (?port=)"
```

---

### Task 4: Vessel from the URDF, posed by `/tf`, jointed by `/joint_states`; delete the manifest path

**Files:**
- Modify: `package.json`, `package-lock.json` (dependency `urdf-loader@0.13.1`; remove `@babylonjs/core`, `@babylonjs/loaders`)
- Create: `src/lib/vessel/description.ts`, `src/lib/vessel/description.test.ts`, `src/lib/vessel/Robot.svelte`
- Modify: `src/lib/sim/stores/poseTracker.ts` (topic, packet handling, subscription), `src/lib/sim/stores/servoTracker.ts` (rewrite), `src/lib/sim/components/Vessel.svelte` (rewrite), `src/routes/viewer/+page.svelte` (status overlay)
- Delete: `src/lib/sim/stores/manifest.ts`, `src/lib/sim/types.ts`, `src/lib/sim/airfoilExtruder.ts`, `src/lib/sim/components/Hull.svelte`, `src/lib/sim/components/Wing.svelte`, `src/lib/sim/components/SensorMounts.svelte`, `src/routes/viewer-babylon/`

**Interfaces:**
- Consumes: `rosConnection.fetchAsset`, `watchTopics` (Task 3); `expandFacetPanels`, `vesselPoseFromTf`, `FLU_TO_VESSEL` (Task 2).
- Produces:
  - `interface PaintedMesh { mesh: Mesh; joint: string; flap: boolean; maxPanel: number }` (`joint` = URDF name of the joint above the mesh's link; `flap` = that joint is not fixed)
  - `interface VesselDescription { urdf: string; robot: URDFRobot; painted: PaintedMesh[] }`
  - `vesselDescription: Readable<{ description: VesselDescription | null; error: string | null }>`
  - `buildDescription(urdf: string, fetch?: (uri: string) => Promise<Uint8Array>): Promise<VesselDescription>`
  - `FOIL_COLOUR = '#1f2937'`, `FLAP_COLOUR = '#ea580c'`, `HULL_COLOUR = '#475569'`
  - `Robot.svelte` (renders the robot under FLU_TO_VESSEL, applies joint states each frame)

- [ ] **Step 1: Swap dependencies**

Run: `cd /home/denis/chGit/fcs-webgui && npm install urdf-loader@0.13.1 && npm uninstall @babylonjs/core @babylonjs/loaders && rm -r src/routes/viewer-babylon`
Check `node_modules/urdf-loader/src/URDFLoader.d.ts` for the `loadMeshCb` signature: 0.13 calls it as `(path, manager, material, onComplete(obj, err))`; the code below follows that. Joints and links expose `urdfName`, `isURDFJoint`/`isURDFLink`, `jointType`.

- [ ] **Step 2: Write the failing test**

`src/lib/vessel/description.test.ts` builds a tiny URDF with two meshes through a fake fetch (STL bytes from three's `STLExporter`, so no bridge):

```ts
import { describe, expect, it } from 'vitest';
import { BoxGeometry, Mesh } from 'three';
import { STLExporter } from 'three/examples/jsm/exporters/STLExporter.js';
import { buildDescription, FLAP_COLOUR, FOIL_COLOUR } from './description';

const stl = () => {
    const bytes = new STLExporter().parse(new Mesh(new BoxGeometry()), { binary: true }) as DataView;
    return new Uint8Array(bytes.buffer, bytes.byteOffset, bytes.byteLength).slice();
};
const panels = (facets: number, panel: number) => {
    const out = new Uint8Array(2 * facets);
    const view = new DataView(out.buffer);
    for (let f = 0; f < facets; f++) view.setUint16(2 * f, panel, true);
    return out;
};

const URDF = `<robot name="t">
  <link name="base_link"/>
  <link name="wing"><visual><geometry><mesh filename="file:///d/meshes/wing.stl"/></geometry></visual></link>
  <link name="flap_P_link"><visual><geometry><mesh filename="file:///d/meshes/flap_P_link.stl"/></geometry></visual></link>
  <link name="hull"><visual><geometry><mesh filename="file:///d/meshes/hull.stl"/></geometry></visual></link>
  <joint name="wing_joint" type="fixed"><parent link="base_link"/><child link="wing"/></joint>
  <joint name="flap_P" type="revolute"><parent link="wing"/><child link="flap_P_link"/><axis xyz="0 1 0"/><limit lower="-0.5" upper="0.5" effort="1" velocity="1"/></joint>
  <joint name="hull_joint" type="fixed"><parent link="base_link"/><child link="hull"/></joint>
</robot>`;

function fakeBridge(assets: Record<string, Uint8Array>) {
    const asked: string[] = [];
    const fetch = (uri: string) => {
        asked.push(uri);
        return uri in assets ? Promise.resolve(assets[uri]) : Promise.reject(new Error(`${uri}: refused`));
    };
    return { asked, fetch };
}

describe('buildDescription', () => {
    it('loads every mesh through the bridge and paints the ones with a sidecar', async () => {
        const box = stl();                                  // 12 facets
        const bridge = fakeBridge({
            'file:///d/meshes/wing.stl': box, 'file:///d/meshes/wing.panels': panels(12, 3),
            'file:///d/meshes/flap_P_link.stl': box, 'file:///d/meshes/flap_P_link.panels': panels(12, 1),
            'file:///d/meshes/hull.stl': box,
        });
        const d = await buildDescription(URDF, bridge.fetch);
        expect(Object.keys(d.robot.joints).sort()).toEqual(['flap_P', 'hull_joint', 'wing_joint']);
        const painted = Object.fromEntries(d.painted.map((p) => [p.joint, p]));
        expect(Object.keys(painted).sort()).toEqual(['flap_P', 'wing_joint']);
        expect(painted.flap_P.flap).toBe(true);
        expect(painted.flap_P.maxPanel).toBe(1);
        expect(painted.wing_joint.flap).toBe(false);
        expect(painted.wing_joint.maxPanel).toBe(3);
        const attribute = painted.wing_joint.mesh.geometry.getAttribute('panel');
        expect(attribute.count).toBe(36);
        expect((painted.flap_P.mesh.material as any).color.getHexString()).toBe(FLAP_COLOUR.slice(1));
        expect((painted.wing_joint.mesh.material as any).color.getHexString()).toBe(FOIL_COLOUR.slice(1));
        expect(bridge.asked).toContain('file:///d/meshes/hull.panels');   // asked, refused, unpainted
    });
    it('leaves a mesh whose sidecar does not match unpainted', async () => {
        const bridge = fakeBridge({
            'file:///d/meshes/wing.stl': stl(), 'file:///d/meshes/wing.panels': panels(5, 0),
            'file:///d/meshes/flap_P_link.stl': stl(), 'file:///d/meshes/hull.stl': stl(),
        });
        const d = await buildDescription(URDF, bridge.fetch);
        expect(d.painted).toEqual([]);
    });
    it('fails when a mesh cannot be fetched', async () => {
        const bridge = fakeBridge({ 'file:///d/meshes/wing.stl': stl() });
        await expect(buildDescription(URDF, bridge.fetch)).rejects.toThrow('refused');
    });
});
```

URDFLoader uses `DOMParser`: set the vitest environment for this file with a first line `// @vitest-environment happy-dom` and add `happy-dom` as a dev dependency (`npm install --save-dev happy-dom`).

- [ ] **Step 3: Run the test to verify it fails**

Run: `cd /home/denis/chGit/fcs-webgui && npx vitest run src/lib/vessel/description.test.ts`
Expected: FAIL, `Failed to resolve import "./description"`.

- [ ] **Step 4: Implement `description.ts`**

```ts
// Vessel description: the latched `/robot_description` URDF (fcs-sandbox2
// fcs_apps.description) → a urdf-loader robot. Meshes are `file://` URIs fetched through
// foxglove_bridge's asset service; beside each STL the bridge may serve a `.panels` sidecar (one
// uint16 lifting-line panel index per facet) — those meshes get a per-vertex `panel` attribute
// and are the ones the panel paint colours. A refused sidecar (the hull) leaves the mesh plain;
// a mismatched one is logged and left plain. The same URDF re-delivered (reconnect) is ignored;
// a new one replaces the robot.

import { readable } from 'svelte/store';
import { BufferAttribute, Mesh, MeshStandardMaterial, type Object3D } from 'three';
import { STLLoader } from 'three/examples/jsm/loaders/STLLoader.js';
import URDFLoader, { type URDFJoint, type URDFRobot } from 'urdf-loader';
import { rosConnection } from '$lib/stores/ros-connection';
import { watchTopics } from '$lib/ros/topics';
import { expandFacetPanels } from './panels';

export const DESCRIPTION_TOPIC = '/robot_description';
export const FOIL_COLOUR = '#1f2937';
export const FLAP_COLOUR = '#ea580c';
export const HULL_COLOUR = '#475569';

export interface PaintedMesh {
    mesh: Mesh;
    /** URDF name of the joint above the mesh's link (a flap's joint = its control name). */
    joint: string;
    /** The joint moves (a flap), as opposed to a wing link's fixed joint. */
    flap: boolean;
    /** Largest panel index in the mesh's sidecar. */
    maxPanel: number;
}

export interface VesselDescription {
    urdf: string;
    robot: URDFRobot;
    painted: PaintedMesh[];
}

export interface DescriptionState {
    description: VesselDescription | null;
    error: string | null;
}

type Fetch = (uri: string) => Promise<Uint8Array>;

const toBuffer = (bytes: Uint8Array) =>
    bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength) as ArrayBuffer;

async function loadMesh(uri: string, fetch: Fetch): Promise<{ mesh: Mesh; maxPanel: number | null }> {
    const sidecarUri = uri.replace(/\.stl$/, '.panels');
    const [stl, sidecar] = await Promise.all([
        fetch(uri),
        sidecarUri === uri ? Promise.resolve(null) : fetch(sidecarUri).catch(() => null),
    ]);
    const geometry = new STLLoader().parse(toBuffer(stl));
    let maxPanel: number | null = null;
    if (sidecar) {
        try {
            const panel = expandFacetPanels(toBuffer(sidecar), geometry.getAttribute('position').count);
            geometry.setAttribute('panel', new BufferAttribute(panel, 1));
            maxPanel = panel.reduce((m, p) => Math.max(m, p), 0);
        } catch (e) {
            console.error(`[vessel] ${sidecarUri}: ${(e as Error).message}; mesh left unpainted`);
        }
    }
    const mesh = new Mesh(geometry, new MeshStandardMaterial({
        color: maxPanel === null ? HULL_COLOUR : FOIL_COLOUR, roughness: 0.8, metalness: 0.0,
    }));
    mesh.castShadow = true;
    return { mesh, maxPanel };
}

function jointAbove(mesh: Object3D): URDFJoint | null {
    let node: Object3D | null = mesh.parent;
    while (node && !(node as { isURDFLink?: boolean }).isURDFLink) node = node.parent;
    const joint = node?.parent as (URDFJoint & { isURDFJoint?: boolean }) | null | undefined;
    return joint?.isURDFJoint ? joint : null;
}

export async function buildDescription(
    urdf: string, fetch: Fetch = (uri) => rosConnection.fetchAsset(uri),
): Promise<VesselDescription> {
    const loader = new URDFLoader();
    const loads: Promise<void>[] = [];
    const painted: PaintedMesh[] = [];
    loader.loadMeshCb = (path, _manager, _material, done) => {
        loads.push(loadMesh(path, fetch).then(({ mesh, maxPanel }) => {
            done(mesh);
            if (maxPanel !== null) painted.push({ mesh, maxPanel, joint: '', flap: false });
        }));
    };
    const robot = loader.parse(urdf);
    await Promise.all(loads);
    for (const p of painted) {
        const joint = jointAbove(p.mesh);
        p.joint = joint?.urdfName ?? '';
        p.flap = joint !== null && joint.jointType !== 'fixed';
        if (p.flap) (p.mesh.material as MeshStandardMaterial).color.set(FLAP_COLOUR);
    }
    return { urdf, robot, painted };
}

export function disposeDescription(description: VesselDescription): void {
    description.robot.traverse((node) => {
        const mesh = node as Mesh;
        if (!mesh.isMesh) return;
        mesh.geometry.dispose();
        (Array.isArray(mesh.material) ? mesh.material : [mesh.material]).forEach((m) => m.dispose());
    });
}

export const vesselDescription = readable<DescriptionState>({ description: null, error: null }, (set) => {
    let current: VesselDescription | null = null;
    let generation = 0;
    const stop = watchTopics((topic) => topic === DESCRIPTION_TOPIC, (_topic, message: { data: string }) => {
        if (message.data === current?.urdf) return;
        const mine = ++generation;
        buildDescription(message.data).then(
            (built) => {
                if (mine !== generation) return disposeDescription(built);
                const old = current;
                current = built;
                set({ description: built, error: null });
                if (old) disposeDescription(old);
            },
            (e: Error) => {
                if (mine !== generation) return;
                console.error(`[vessel] description failed: ${e.message}`);
                set({ description: current, error: e.message });
            },
        );
    });
    return () => {
        stop();
        generation++;
        if (current) disposeDescription(current);
        current = null;
    };
});
```

If the 0.13 type declarations give `loadMeshCb` a different arity, adapt the callback's parameter list to the declared one (the runtime passes four arguments); do not cast the loader to `any`.

- [ ] **Step 5: Run the test**

Run: `cd /home/denis/chGit/fcs-webgui && npx vitest run src/lib/vessel/description.test.ts`
Expected: PASS.

- [ ] **Step 6: Rewire the trackers**

`src/lib/sim/stores/servoTracker.ts` becomes:

```ts
// Joint positions from `/joint_states` (sensor_msgs/JointState, the simulator's measured servo
// positions by actuator name = URDF joint name, rad).

import { writable } from 'svelte/store';
import { rosConnection } from '$lib/stores/ros-connection';
import { watchTopics } from '$lib/ros/topics';

interface ServoState {
    /** joint name → position, rad. */
    positions: Map<string, number>;
}

function createServoTracker() {
    const { subscribe, set } = writable<ServoState>({ positions: new Map() });
    watchTopics((topic) => topic === '/joint_states', (_topic, message: { name: string[]; position: number[] }) => {
        const positions = new Map<string, number>();
        const n = Math.min(message.name.length, message.position.length);
        for (let i = 0; i < n; i++) positions.set(message.name[i], message.position[i]);
        set({ positions });
    });
    rosConnection.subscribe((state) => {
        if (!state.connected) set({ positions: new Map() });
    });
    return { subscribe };
}

export const servoTracker = createServoTracker();
```

`src/lib/sim/stores/poseTracker.ts`:
- header comment: the source is `/tf` (`tf2_msgs/TFMessage`), transform `map → base_link` (ENU translation, FLU → ENU rotation, sim-time stamp), converted by `vesselPoseFromTf`; the rest of the comment (buffer, render delay, shared clock) stays.
- `const TOPIC = '/tf';` delete `SCHEMA_NAME`, `EXTRAPOLATE_MAX_DT` if unused; imports: drop `parseMessageDefinition`, `MessageReader`, `Channel`, `fcsPosToThreeInto`, `fcsQuatToThree`; add `import { watchTopics } from '$lib/ros/topics';` and `import { vesselPoseFromTf } from '$lib/vessel/frames';`.
- replace `applyPacket`'s signature and first lines with:

```ts
    interface TransformStamped {
        header: { stamp: { sec: number; nanosec: number }; frame_id: string };
        child_frame_id: string;
        transform: {
            translation: { x: number; y: number; z: number };
            rotation: { x: number; y: number; z: number; w: number };
        };
    }

    function applyTf(message: { transforms: TransformStamped[] }) {
        for (const t of message.transforms) {
            if (t.header.frame_id === 'map' && t.child_frame_id === 'base_link') applyPacket(t);
        }
    }

    function applyPacket(message: TransformStamped) {
        const simT = rosStampSeconds(message.header.stamp);
        const wallT = performance.now() * 1e-3;
        const newPosThree = new Vector3();
        const newQuatThree = new Quaternion();
        vesselPoseFromTf(message.transform.translation, message.transform.rotation, newPosThree, newQuatThree);
```

  (the buffer append, offset EMA, `set`, `publishTiming` and diagnostics below stay as they are).
- delete `subscriptionId`, `reader`, `cleanupFns`, `trySubscribe`, `setup`; replace the connection block with:

```ts
    watchTopics((topic) => topic === TOPIC, (_topic, message) => applyTf(message));

    rosConnection.subscribe((s) => {
        if (!s.connected) teardown();
    });
```

  where `teardown` keeps only the state reset (`state = { ...INITIAL }; set(state); localSimT = NaN; lastFrameTimeMs = null; lastTickFrameMs = -1; renderTimingWritable.set(TIMING_INITIAL);`).

- [ ] **Step 7: `Robot.svelte` and the new `Vessel.svelte`**

`src/lib/vessel/Robot.svelte`:

```svelte
<!--
  Robot — the vessel from its URDF (`vesselDescription`), inside the vessel group through the fixed
  FLU → vessel-frame rotation; joint positions from `/joint_states` applied every frame (URDF joint
  names = actuator names).
-->
<script lang="ts">
    import { T, useTask } from '@threlte/core';
    import { get } from 'svelte/store';
    import { vesselDescription } from '$lib/vessel/description';
    import { FLU_TO_VESSEL } from '$lib/vessel/frames';
    import { servoTracker } from '$lib/sim/stores/servoTracker';

    const description = $derived($vesselDescription.description);

    useTask(() => {
        const robot = description?.robot;
        if (!robot) return;
        for (const [name, position] of get(servoTracker).positions) {
            if (robot.joints[name]) robot.setJointValue(name, position);
        }
    });
</script>

{#if description}
    {#key description.urdf}
        <T.Group quaternion={FLU_TO_VESSEL.toArray()}>
            <T is={description.robot} />
        </T.Group>
    {/key}
{/if}
```

`src/lib/sim/components/Vessel.svelte`: keep the header comment's pose/interpolation paragraphs (drop the wave-probe paragraphs), the `vessel-update` stage and the `useTask` pose block; delete the wave probe (constants, `waveProbe`, its `useTask` part and its `<T.Group>`), the manifest/Hull/Wing/SensorMounts/wavesTracker imports and `get`. Markup:

```svelte
<T.Group bind:ref={group}>
    <Robot />
    <ForceArrows />
</T.Group>
```

with `import Robot from '$lib/vessel/Robot.svelte';`.

- [ ] **Step 8: Viewer status overlay and deletions**

`src/routes/viewer/+page.svelte`: replace the `manifest` import with `import { vesselDescription } from '$lib/vessel/description';` and the `{:else if !$manifest}` block with:

```svelte
    {:else if !$vesselDescription.description || $vesselDescription.error}
        <div class="absolute top-1/2 left-1/2 -translate-x-1/2 -translate-y-1/2 z-20 pointer-events-none">
            <div class="bg-slate-900/70 text-slate-200 px-3 py-1.5 rounded font-mono text-xs">
                {$vesselDescription.error ? `Vessel description failed: ${$vesselDescription.error}` : 'Waiting for /robot_description…'}
            </div>
        </div>
```

(also update the page's header comment: "Connection / description-waiting overlays"). Delete `src/lib/sim/stores/manifest.ts`, `src/lib/sim/types.ts`, `src/lib/sim/airfoilExtruder.ts`, `src/lib/sim/components/Hull.svelte`, `src/lib/sim/components/Wing.svelte`, `src/lib/sim/components/SensorMounts.svelte`. Then `grep -rn "manifest\|airfoilExtruder\|sim/types\|viewer-babylon\|babylon" src` must print nothing.

- [ ] **Step 9: Run the tests and the type check; autofix the Svelte files**

Run the Svelte MCP `svelte-autofixer` on `Robot.svelte`, `Vessel.svelte` and `viewer/+page.svelte`.
Run: `cd /home/denis/chGit/fcs-webgui && npx vitest run && npm run check 2>&1 | tail -1`
Expected: PASS; 24 baseline errors.

- [ ] **Step 10: Commit**

```bash
cd /home/denis/chGit/fcs-webgui
git add -A package.json package-lock.json src
git commit -m "viewer: vessel from /robot_description (urdf-loader, meshes + .panels via bridge assets), pose from /tf map→base_link, joints from /joint_states; delete manifest path, lofted Hull/Wing/SensorMounts, viewer-babylon + babylon deps"
```

---

### Task 5: Panel paint (TSL material, overlay selection incl. per-flap)

**Files:**
- Create: `src/lib/vessel/overlay.ts`, `src/lib/vessel/overlay.test.ts`, `src/lib/vessel/paint.ts`
- Modify: `src/lib/vessel/Robot.svelte` (apply paint), `src/lib/sim/stores/viewerOptions.ts` (G cycles per-panel and per-flap signals), `src/lib/sim/stores/auxOutputsTracker.ts:16-18` (schema comment)

**Interfaces:**
- Consumes: `PaintedMesh`, `VesselDescription`, `FOIL_COLOUR`, `FLAP_COLOUR` (Task 4); `panelColours`, `RampHint` (Task 2); `auxOutputsTracker` samples (`AuxOutputSample`: `kind`, `names`, `values`, `rampHint`, `rangeMin`, `rangeMax`).
- Produces:
  - `interface PaintTarget { joint: string; flap: boolean; maxPanel: number }`
  - `interface OverlaySample { kind: string; names: string[]; values: ArrayLike<number>; rampHint: RampHint; rangeMin: number; rangeMax: number }`
  - `type PaintMode = 0 | 1 | 2` (base, per-panel texture, own colour)
  - `planOverlay(sample: OverlaySample | null, targets: PaintTarget[]): { panelRgba: Uint8Array | null; modes: { mode: PaintMode; rgb: [number, number, number] }[] }`
  - `class PanelPaint { paint(mesh: Mesh, base: string): PaintHandle; setColours(rgba: Uint8Array): void; dispose(): void }`, `interface PaintHandle { set(mode: PaintMode, rgb: [number, number, number]): void }`

- [ ] **Step 1: Write the failing test**

`src/lib/vessel/overlay.test.ts`:

```ts
import { describe, expect, it } from 'vitest';
import { planOverlay, type OverlaySample } from './overlay';

const wing = { joint: 'front_foil_joint', flap: false, maxPanel: 15 };
const flapP = { joint: 'flap_P', flap: true, maxPanel: 7 };
const flapS = { joint: 'flap_S', flap: true, maxPanel: 15 };
const sample = (kind: string, values: number[], names: string[] = []): OverlaySample =>
    ({ kind, names, values, rampHint: 'auto', rangeMin: 0, rangeMax: 0 });

describe('planOverlay', () => {
    it('paints nothing without a sample or for kinds that are not per panel or per flap', () => {
        for (const s of [null, sample('scalar', [1])]) {
            const plan = planOverlay(s, [wing, flapP]);
            expect(plan.panelRgba).toBeNull();
            expect(plan.modes.map((m) => m.mode)).toEqual([0, 0]);
        }
    });
    it('samples the panel texture on every mesh for a per-panel signal', () => {
        const plan = planOverlay(sample('per_panel', Array.from({ length: 16 }, (_, i) => i)), [wing, flapP, flapS]);
        expect(plan.panelRgba?.length).toBe(64);
        expect(plan.modes.map((m) => m.mode)).toEqual([1, 1, 1]);
    });
    it('keeps meshes whose panels exceed the sample in base colour', () => {
        const plan = planOverlay(sample('per_panel', Array(10).fill(1)), [wing, flapP]);
        expect(plan.modes.map((m) => m.mode)).toEqual([0, 1]);
    });
    it('tints each flap with its own value for a per-flap signal, by joint name', () => {
        const plan = planOverlay(sample('per_flap', [4, -2], ['flap_S', 'flap_P']), [wing, flapP, flapS]);
        expect(plan.panelRgba).toBeNull();
        expect(plan.modes.map((m) => m.mode)).toEqual([0, 2, 2]);
        expect(plan.modes[2].rgb).toEqual([1, 0, 0]);         // |4| is the max → red
        expect(plan.modes[1].rgb).toEqual([1, 1, 0]);         // |−2|/4 → yellow
    });
});
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `cd /home/denis/chGit/fcs-webgui && npx vitest run src/lib/vessel/overlay.test.ts`
Expected: FAIL, unresolved `./overlay`.

- [ ] **Step 3: Implement `overlay.ts`**

```ts
// What each painted mesh shows for the selected aux signal: a per-panel signal paints every
// mesh from the shared panel-colour texture (mode 1) unless the mesh's sidecar names panels
// beyond the sample; a per-flap signal tints each flap mesh with its own value by joint name
// (mode 2); anything else, and no selection, leaves the base colour (mode 0).

import { panelColours, type RampHint } from './panels';

export type PaintMode = 0 | 1 | 2;

export interface PaintTarget {
    joint: string;
    flap: boolean;
    maxPanel: number;
}

export interface OverlaySample {
    kind: string;
    names: string[];
    values: ArrayLike<number>;
    rampHint: RampHint;
    rangeMin: number;
    rangeMax: number;
}

export interface OverlayPlan {
    panelRgba: Uint8Array | null;
    modes: { mode: PaintMode; rgb: [number, number, number] }[];
}

const BASE = { mode: 0 as PaintMode, rgb: [0, 0, 0] as [number, number, number] };

export function planOverlay(sample: OverlaySample | null, targets: PaintTarget[]): OverlayPlan {
    if (sample?.kind === 'per_panel') {
        const panelRgba = panelColours(sample.values, sample.rampHint, sample.rangeMin, sample.rangeMax);
        const n = sample.values.length;
        return {
            panelRgba,
            modes: targets.map((t) => (t.maxPanel < n ? { mode: 1 as PaintMode, rgb: BASE.rgb } : BASE)),
        };
    }
    if (sample?.kind === 'per_flap') {
        const rgba = panelColours(sample.values, sample.rampHint, sample.rangeMin, sample.rangeMax);
        return {
            panelRgba: null,
            modes: targets.map((t) => {
                const i = t.flap ? sample.names.indexOf(t.joint) : -1;
                if (i < 0) return BASE;
                return { mode: 2 as PaintMode, rgb: [rgba[4 * i] / 255, rgba[4 * i + 1] / 255, rgba[4 * i + 2] / 255] };
            }),
        };
    }
    return { panelRgba: null, modes: targets.map(() => BASE) };
}
```

- [ ] **Step 4: Implement `paint.ts`**

```ts
// PanelPaint — one vessel's panel colours as a 1 × N RGBA8 texture (nearest filtering, linear
// values like the old vertex colours) shared by a TSL material per painted mesh. The renderer is
// WebGPURenderer, so node materials, not ShaderMaterial. Each material picks, per its mode
// uniform, the base colour (0), the texture at its vertex `panel` attribute (1: all three vertices
// of a triangle carry the same panel, so edges are crisp), or its own colour uniform (2).

import { Color, DataTexture, NearestFilter, RGBAFormat, UnsignedByteType, type Mesh } from 'three';
import { MeshStandardNodeMaterial } from 'three/webgpu';
import { attribute, select, texture, uniform, vec2 } from 'three/tsl';
import type { PaintMode } from './overlay';

export interface PaintHandle {
    set(mode: PaintMode, rgb: [number, number, number]): void;
}

function makeTexture(rgba: Uint8Array, n: number): DataTexture {
    const t = new DataTexture(rgba, n, 1, RGBAFormat, UnsignedByteType);
    t.magFilter = NearestFilter;
    t.minFilter = NearestFilter;
    t.needsUpdate = true;
    return t;
}

export class PanelPaint {
    #texture = makeTexture(new Uint8Array([0, 0, 0, 255]), 1);
    #count = uniform(1);
    #nodes: ReturnType<typeof texture>[] = [];
    #materials: MeshStandardNodeMaterial[] = [];

    /** Replace `mesh`'s material (its geometry has the `panel` attribute) with a painted one over `base`. */
    paint(mesh: Mesh, base: string): PaintHandle {
        const mode = uniform(0);
        const own = uniform(new Color());
        const sampled = texture(this.#texture, vec2(attribute('panel', 'float').add(0.5).div(this.#count), 0.5));
        this.#nodes.push(sampled);
        const material = new MeshStandardNodeMaterial({ roughness: 0.8, metalness: 0.0 });
        material.colorNode = select(mode.equal(1), sampled.rgb, select(mode.equal(2), own, uniform(new Color(base))));
        (mesh.material as { dispose(): void }).dispose();
        mesh.material = material;
        this.#materials.push(material);
        return {
            set(m, rgb) {
                mode.value = m;
                own.value.setRGB(rgb[0], rgb[1], rgb[2]);
            },
        };
    }

    setColours(rgba: Uint8Array): void {
        const n = rgba.length / 4;
        if (n !== this.#texture.image.width) {
            const old = this.#texture;
            this.#texture = makeTexture(rgba.slice(), n);
            for (const node of this.#nodes) node.value = this.#texture;
            old.dispose();
        } else {
            (this.#texture.image.data as Uint8Array).set(rgba);
            this.#texture.needsUpdate = true;
        }
        this.#count.value = n;
    }

    dispose(): void {
        this.#texture.dispose();
        this.#materials.forEach((m) => m.dispose());
    }
}
```

If three r181's TSL exports differ (e.g. `select` named `cond`), use the r181 name — `npm run check` is the arbiter.

- [ ] **Step 5: Paint in `Robot.svelte`**

Add to its script:

```ts
    import { FLAP_COLOUR, FOIL_COLOUR } from '$lib/vessel/description';
    import { PanelPaint, type PaintHandle } from '$lib/vessel/paint';
    import { planOverlay, type OverlaySample } from '$lib/vessel/overlay';
    import { auxOutputsTracker } from '$lib/sim/stores/auxOutputsTracker';
    import { viewerOptions } from '$lib/sim/stores/viewerOptions';

    let paint: PanelPaint | null = null;
    let handles: PaintHandle[] = [];

    // A new description gets its own paint; the old one's texture and materials go with it.
    $effect(() => {
        const d = description;
        if (!d) return;
        const current = new PanelPaint();
        handles = d.painted.map((p) => current.paint(p.mesh, p.flap ? FLAP_COLOUR : FOIL_COLOUR));
        paint = current;
        return () => {
            current.dispose();
            if (paint === current) {
                paint = null;
                handles = [];
            }
        };
    });

    // Keep the aux channels subscribed while a signal is selected.
    $effect(() => {
        if ($viewerOptions.overlaySignal === null) return;
        return auxOutputsTracker.acquire();
    });

    $effect(() => {
        const d = description;
        const key = $viewerOptions.overlaySignal;
        const sample = key ? ($auxOutputsTracker.samples.get(key) ?? null) : null;
        if (!d || !paint) return;
        const plan = planOverlay(sample as OverlaySample | null, d.painted);
        if (plan.panelRgba) paint.setColours(plan.panelRgba);
        plan.modes.forEach((m, i) => handles[i]?.set(m.mode, m.rgb));
    });
```

The paint effect must run before the plan effect for a new description; Svelte 5 runs effects in declaration order, so keep this order.

- [ ] **Step 6: G cycles per-panel and per-flap signals**

In `src/lib/sim/stores/viewerOptions.ts`, `cycleOverlay` and `probeForFirstOverlay` take `[...auxOutputsTracker.getAvailable('per_panel'), ...auxOutputsTracker.getAvailable('per_flap')]` instead of the per-panel list (update the two doc comments). In `auxOutputsTracker.ts` the schema comment names `fcs_interfaces/msg/AuxOutput` and fcs-sandbox2 `fcs_apps.aux_outputs` (`KIND_TO_INT`, `RAMP_TO_INT`) instead of the `fcs_sandbox.*` paths.

- [ ] **Step 7: Run the tests and the type check; autofix**

Run `svelte-autofixer` on `Robot.svelte`.
Run: `cd /home/denis/chGit/fcs-webgui && npx vitest run && npm run check 2>&1 | tail -1`
Expected: PASS; 24 baseline errors.

- [ ] **Step 8: Commit**

```bash
cd /home/denis/chGit/fcs-webgui
git add src/lib/vessel src/lib/sim/stores/viewerOptions.ts src/lib/sim/stores/auxOutputsTracker.ts
git commit -m "viewer: panel paint — TSL material per foil/flap mesh sampling a 1×N RGBA8 panel texture (crisp per facet), per-flap tint by joint name, G cycles per_panel + per_flap"
```

---

### Task 6: Link-parented overlays: force arrows and range cones

**Files:**
- Create: `src/lib/vessel/linkOverlays.ts`, `src/lib/vessel/linkOverlays.test.ts`, `src/lib/vessel/LinkOverlays.svelte`
- Modify: `src/lib/sim/components/Vessel.svelte` (replace `<ForceArrows />`), `src/lib/vessel/Robot.svelte` (mount `LinkOverlays`), `src/lib/sim/components/hud/tabs/SensorsTab.svelte` (A121 section from the new range store)
- Delete: `src/lib/sim/components/ForceArrows.svelte`, `src/lib/sim/stores/forcesTracker.ts`, `src/lib/sim/stores/rangeTracker.ts`

**Interfaces:**
- Consumes: `VesselDescription.robot` (`robot.links[name]`, Task 4); `watchTopics` (Task 3); `viewerOptions.showArrows`.
- Produces:
  - `NEWTONS_PER_METRE = 500`
  - `lineOfAction(F: Vector3, M: Vector3, out?: Vector3): Vector3 | null` (null when |F| < 1e-6 N)
  - `coneShape(range: number, fieldOfView: number, maxRange: number): { length: number; radius: number; echo: boolean }`
  - `wrenches: Readable<Map<string, { force: Vector3; torque: Vector3 }>>` (frame_id → latest, `/fcs/forces/*`)
  - `ranges: Readable<Map<string, { range: number; fieldOfView: number; minRange: number; maxRange: number }>>` (frame_id → latest, `/fcs/sensor/*`)

- [ ] **Step 1: Write the failing test**

`src/lib/vessel/linkOverlays.test.ts`:

```ts
import { describe, expect, it } from 'vitest';
import { Vector3 } from 'three';
import { coneShape, lineOfAction } from './linkOverlays';

describe('lineOfAction', () => {
    it('is the point of the wrench line closest to the link origin', () => {
        const F = new Vector3(0, 0, -100);
        const p = new Vector3(1, 2, 0);
        const M = new Vector3().crossVectors(p, F);
        expect(lineOfAction(F, M)!.distanceTo(p)).toBeLessThan(1e-12);
    });
    it('is undefined for a vanishing force', () => {
        expect(lineOfAction(new Vector3(0, 0, 1e-9), new Vector3(1, 0, 0))).toBeNull();
    });
});

describe('coneShape', () => {
    const fov = (50 * Math.PI) / 180;
    it('reaches the echo', () => {
        const c = coneShape(0.8, fov, 2);
        expect(c.echo).toBe(true);
        expect(c.length).toBe(0.8);
        expect(c.radius).toBeCloseTo(0.8 * Math.tan(fov / 2), 12);
    });
    it('reaches max range without an echo', () => {
        for (const r of [Number.POSITIVE_INFINITY, Number.NaN]) {
            const c = coneShape(r, fov, 2);
            expect(c.echo).toBe(false);
            expect(c.length).toBe(2);
        }
    });
});
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `cd /home/denis/chGit/fcs-webgui && npx vitest run src/lib/vessel/linkOverlays.test.ts`
Expected: FAIL, unresolved `./linkOverlays`.

- [ ] **Step 3: Implement `linkOverlays.ts`**

```ts
// Frame-locked overlays, parented to URDF links so link-frame data needs no transform:
// `/fcs/forces/<wing>` (WrenchStamped about the wing link origin, in its frame) → an arrow on
// the line of action p = F × M / |F|², 1 m per 500 N (the Studio markers' scale);
// `/fcs/sensor/<rf>` (Range in its link, +x boresight) → a cone of the field of view out to the
// reading, or to max range when there is no echo.

import { readable } from 'svelte/store';
import { Vector3 } from 'three';
import { watchTopics } from '$lib/ros/topics';

export const NEWTONS_PER_METRE = 500;

export function lineOfAction(F: Vector3, M: Vector3, out = new Vector3()): Vector3 | null {
    const f2 = F.lengthSq();
    if (f2 < 1e-12) return null;
    return out.crossVectors(F, M).divideScalar(f2);
}

export function coneShape(range: number, fieldOfView: number, maxRange: number) {
    const echo = Number.isFinite(range);
    const length = echo ? range : maxRange;
    return { length, radius: length * Math.tan(fieldOfView / 2), echo };
}

type Xyz = { x: number; y: number; z: number };

export const wrenches = readable(new Map<string, { force: Vector3; torque: Vector3 }>(), (set) => {
    const latest = new Map<string, { force: Vector3; torque: Vector3 }>();
    return watchTopics((topic) => topic.startsWith('/fcs/forces/'),
        (_topic, message: { header: { frame_id: string }; wrench: { force: Xyz; torque: Xyz } }) => {
            const { force: f, torque: m } = message.wrench;
            latest.set(message.header.frame_id, {
                force: new Vector3(f.x, f.y, f.z), torque: new Vector3(m.x, m.y, m.z),
            });
            set(new Map(latest));
        });
});

export const ranges = readable(
    new Map<string, { range: number; fieldOfView: number; minRange: number; maxRange: number }>(),
    (set) => {
        const latest = new Map<string, { range: number; fieldOfView: number; minRange: number; maxRange: number }>();
        return watchTopics((topic) => topic.startsWith('/fcs/sensor/'),
            (_topic, message: { header: { frame_id: string }; range: number; field_of_view: number; min_range: number; max_range: number }) => {
                latest.set(message.header.frame_id, {
                    range: message.range, fieldOfView: message.field_of_view,
                    minRange: message.min_range, maxRange: message.max_range,
                });
                set(new Map(latest));
            });
    },
);
```

- [ ] **Step 4: `LinkOverlays.svelte`**

```svelte
<!--
  LinkOverlays — force arrows (F toggles) and range-finder cones attached to the robot's URDF
  links (`robot.links[frame_id]`); geometry lives in link frames, so the robot's pose and joints
  carry them. Objects are added imperatively (Threlte's <T is> would re-parent the link itself).
-->
<script lang="ts">
    import { onDestroy } from 'svelte';
    import {
        ArrowHelper, ConeGeometry, DoubleSide, Mesh, MeshBasicMaterial, Vector3, type Object3D,
    } from 'three';
    import type { URDFRobot } from 'urdf-loader';
    import { viewerOptions } from '$lib/sim/stores/viewerOptions';
    import { coneShape, lineOfAction, NEWTONS_PER_METRE, ranges, wrenches } from '$lib/vessel/linkOverlays';

    let { robot }: { robot: URDFRobot } = $props();

    const ECHO = 0x22c55e;
    const DROPOUT = 0xef4444;
    // Unit cone, apex at the link origin, opening along +x to x = 1, radius 1.
    const coneGeometry = new ConeGeometry(1, 1, 24, 1, true).translate(0, -0.5, 0).rotateZ(Math.PI / 2);
    const arrows = new Map<string, ArrowHelper>();
    const cones = new Map<string, Mesh<ConeGeometry, MeshBasicMaterial>>();
    const direction = new Vector3();
    const origin = new Vector3();

    function attach<T extends Object3D>(frame: string, make: () => T, into: Map<string, T>): T | null {
        const link = robot.links[frame];
        if (!link) return null;
        let object = into.get(frame);
        if (!object) {
            object = make();
            link.add(object);
            into.set(frame, object);
        }
        return object;
    }

    $effect(() => {
        const show = $viewerOptions.showArrows;
        for (const [frame, { force, torque }] of $wrenches) {
            const arrow = attach(frame, () => new ArrowHelper(new Vector3(1, 0, 0), new Vector3(), 1, 0xfacc15), arrows);
            if (!arrow) continue;
            const at = lineOfAction(force, torque, origin);
            arrow.visible = show && at !== null;
            if (!at) continue;
            arrow.position.copy(at);
            arrow.setDirection(direction.copy(force).normalize());
            arrow.setLength(force.length() / NEWTONS_PER_METRE);
        }
    });

    $effect(() => {
        for (const [frame, r] of $ranges) {
            const cone = attach(frame, () => new Mesh(coneGeometry, new MeshBasicMaterial({
                transparent: true, opacity: 0.25, side: DoubleSide, depthWrite: false,
            })), cones);
            if (!cone) continue;
            const shape = coneShape(r.range, r.fieldOfView, r.maxRange);
            cone.scale.set(shape.length, shape.radius, shape.radius);
            cone.material.color.setHex(shape.echo ? ECHO : DROPOUT);
        }
    });

    onDestroy(() => {
        for (const arrow of arrows.values()) { arrow.removeFromParent(); arrow.dispose(); }
        for (const cone of cones.values()) { cone.removeFromParent(); cone.material.dispose(); }
        coneGeometry.dispose();
    });
</script>
```

In `Robot.svelte`, inside the `{#key description.urdf}` block after the group: `<LinkOverlays robot={description.robot} />` (import it from `$lib/vessel/LinkOverlays.svelte`). In `Vessel.svelte` remove `<ForceArrows />` and its import.

- [ ] **Step 5: Sensors tab ranges and deletions**

In `SensorsTab.svelte` replace the `rangeTracker` import with `import { ranges } from '$lib/vessel/linkOverlays';` and the A121 grid's fixed left/right rows with one row per sensor:

```svelte
            {#each [...$ranges] as [frame, r] (frame)}
                <div class="text-slate-400">{frame}</div>
                <div class="text-right">{fmt(r.range, 3)}</div>
                <div class="text-right text-slate-500">[{fmt(r.minRange, 2)}, {fmt(r.maxRange, 2)}]</div>
            {/each}
```

(`fmt` already prints `—` for `+inf`). Delete `ForceArrows.svelte`, `forcesTracker.ts`, `rangeTracker.ts`; `grep -rn "forcesTracker\|rangeTracker\|ForceArrows" src` must print nothing.

- [ ] **Step 6: Run the tests and the type check; autofix**

Run `svelte-autofixer` on `LinkOverlays.svelte`, `Robot.svelte`, `Vessel.svelte`, `SensorsTab.svelte`.
Run: `cd /home/denis/chGit/fcs-webgui && npx vitest run && npm run check 2>&1 | tail -1`
Expected: PASS; 24 baseline errors.

- [ ] **Step 7: Commit**

```bash
cd /home/denis/chGit/fcs-webgui
git add -A src
git commit -m "viewer: force arrows (/fcs/forces/<wing>, line of action F×M/|F|², 500 N/m) and A121 cones (/fcs/sensor/*, FoV to reading or red to max) parented to URDF links; delete forcesTracker/rangeTracker/ForceArrows"
```

---

### Task 7: Diagnostics on the current contract; delete the dead trackers

**Files:**
- Create: `src/lib/vessel/vn300.ts`, `src/lib/vessel/controllerParams.ts`, `src/lib/vessel/controllerParams.test.ts`
- Modify: `src/lib/sim/components/hud/TelemetryCard.svelte`, `src/lib/sim/components/hud/tabs/SensorsTab.svelte`, `src/lib/sim/components/hud/tabs/ActuatorsTab.svelte`, `src/lib/sim/components/hud/tabs/ControlTab.svelte`, `src/lib/sim/components/hud/DiagPanel.svelte`, `src/lib/sim/components/hud/HelpCard.svelte`, `src/lib/sim/components/hud/ControlsCard.svelte` (if they list H), `src/lib/sim/stores/viewerOptions.ts` (drop `nmpcHorizonVisible`/`toggleNmpcHorizon`), `src/routes/viewer/+page.svelte` (drop `NmpcGhost`, KeyH), `src/lib/sim/components/Water.svelte` (calm)
- Delete: `src/lib/sim/components/NmpcGhost.svelte`, `src/lib/sim/components/hud/tabs/EstimatorTab.svelte`, `src/lib/sim/stores/{hudTracker,nmpcHorizonTracker,nmpcStatusTracker,heightEstimateTracker,observerBiasTracker,radarFilteredTracker,wavesTracker,sensorStatsTracker,transportStatsTracker,actuatorsTracker,imuTracker}.ts`

**Interfaces:**
- Consumes: `watchTopics`; `rosConnection.getParameters/setParameters/on('parameterValues')`; `servoTracker`; `auxOutputsTracker`; `poseTracker` (buffer: last entry `positionThree.y` = height above the map origin, m); `quaternionToEuler` from `$lib/types`.
- Produces:
  - `vn300: Readable<Vn300 | null>` with `Vn300 { quaternion: {x,y,z,w}; omega: number[]; velNed: number[]; velBody: number[]; accelBody: number[]; insStatus: number }` from `/fcs/vn300`
  - `CONTROLLER_PARAM = /^\/?(fcs_[A-Za-z0-9_]+_controller)\.([A-Za-z0-9_]+)$/`, `setpointsOf(parameters: { name: string; value: unknown }[]): { name: string; node: string; key: string; value: number }[]`
  - `controllerSetpoints: Readable<{ name; node; key; value }[]>` and `setSetpoint(name: string, value: number): void`

- [ ] **Step 1: Write the failing test**

`src/lib/vessel/controllerParams.test.ts`:

```ts
import { describe, expect, it } from 'vitest';
import { setpointsOf } from './controllerParams';

describe('setpointsOf', () => {
    it("keeps the controller nodes' numeric parameters except use_sim_time", () => {
        const got = setpointsOf([
            { name: '/fcs_minipoc_controller.height', value: 0.1 },
            { name: '/fcs_minipoc_controller.speed', value: 4.5 },
            { name: '/fcs_minipoc_controller.strategy', value: 'pid' },
            { name: '/fcs_minipoc_controller.use_sim_time', value: true },
            { name: '/fcs_minipoc_simulator.realtime_factor', value: 1 },
            { name: 'fcs_reference_controller.pitch', value: 0 },
        ]);
        expect(got).toEqual([
            { name: '/fcs_minipoc_controller.height', node: 'fcs_minipoc_controller', key: 'height', value: 0.1 },
            { name: '/fcs_minipoc_controller.speed', node: 'fcs_minipoc_controller', key: 'speed', value: 4.5 },
            { name: 'fcs_reference_controller.pitch', node: 'fcs_reference_controller', key: 'pitch', value: 0 },
        ]);
    });
});
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `cd /home/denis/chGit/fcs-webgui && npx vitest run src/lib/vessel/controllerParams.test.ts`
Expected: FAIL, unresolved `./controllerParams`.

- [ ] **Step 3: Implement `controllerParams.ts` and `vn300.ts`**

`src/lib/vessel/controllerParams.ts`:

```ts
// The controller's setpoints are its ROS parameters (fcs-sandbox2 fcs_apps.ros.controller
// declares one double per composition setpoint, read every control tick), reached through the
// bridge's parameter capability: all parameters are listed once per connection, filtered to the
// `fcs_<vessel>_controller` nodes' numeric ones, and written back with setParameters.

import { readable } from 'svelte/store';
import { rosConnection } from '$lib/stores/ros-connection';

export const CONTROLLER_PARAM = /^\/?(fcs_[A-Za-z0-9_]+_controller)\.([A-Za-z0-9_]+)$/;
const REQUEST_ID = 'viewer-controller-setpoints';

export interface Setpoint {
    name: string;
    node: string;
    key: string;
    value: number;
}

export function setpointsOf(parameters: { name: string; value: unknown }[]): Setpoint[] {
    const out: Setpoint[] = [];
    for (const { name, value } of parameters) {
        const match = CONTROLLER_PARAM.exec(name);
        if (!match || match[2] === 'use_sim_time' || typeof value !== 'number') continue;
        out.push({ name, node: match[1], key: match[2], value });
    }
    return out;
}

export const controllerSetpoints = readable<Setpoint[]>([], (set) => {
    const off = rosConnection.on('parameterValues', (event) => {
        if (event.id === REQUEST_ID) set(setpointsOf(event.parameters));
    });
    const offConnection = rosConnection.subscribe((state) => {
        if (state.connected) rosConnection.getParameters([], REQUEST_ID);
        else set([]);
    });
    return () => {
        off();
        offConnection();
    };
});

export function setSetpoint(name: string, value: number): void {
    rosConnection.setParameters([{ name, value, type: 'float64' }] as never);
    rosConnection.getParameters([], REQUEST_ID);
}
```

(`setParameters` takes the ws-protocol `Parameter[]`; pass `{ name, value, type: 'float64' }` typed as that — drop `type` if the 0.8 `Parameter` type has no such field, and remove the `as never` once the type checks.)

`src/lib/vessel/vn300.ts`:

```ts
// Latest `/fcs/vn300` (fcs_interfaces/Vn300: body FSD sensor axes, NED world, quaternion
// body → NED as x, y, z, w).

import { readable } from 'svelte/store';
import { watchTopics } from '$lib/ros/topics';

export interface Vn300 {
    quaternion: { x: number; y: number; z: number; w: number };
    omega: number[];
    velNed: number[];
    velBody: number[];
    accelBody: number[];
    insStatus: number;
}

export const vn300 = readable<Vn300 | null>(null, (set) =>
    watchTopics((topic) => topic === '/fcs/vn300', (_topic, m) => {
        const [x, y, z, w] = Array.from(m.quaternion_xyzw as ArrayLike<number>);
        set({
            quaternion: { x, y, z, w },
            omega: Array.from(m.omega_rad),
            velNed: Array.from(m.vel_ned_ms),
            velBody: Array.from(m.vel_body_ms),
            accelBody: Array.from(m.linear_accel_body_ms2),
            insStatus: m.ins_status,
        });
    }));
```

- [ ] **Step 4: Rewire the cards and tabs**

- `TelemetryCard.svelte`: drop `telemetry` and `transportStatsTracker` (imports, `onMount`, the three bridge rows and the separator above them). Values:

```ts
    import { poseTracker, renderTiming } from '$lib/sim/stores/poseTracker';
    import { vn300 } from '$lib/vessel/vn300';
    import { quaternionToEuler } from '$lib/types';

    const height = $derived($poseTracker.buffer.at(-1)?.positionThree.y);
    const attitude = $derived($vn300 ? quaternionToEuler($vn300.quaternion) : null);   // FSD/NED, degrees
    const speed = $derived($vn300 ? Math.hypot(...$vn300.velNed) : undefined);
```

  rows: `h` = `fmt(height, 3, 'm')`, `θ` = `fmt(attitude?.pitch, 2, '°')`, `φ` = `fmt(attitude?.roll, 2, '°')`, `|v|` = `fmt(speed, 2, 'm/s')`; render-timing rows unchanged. (`fmt` accepts `undefined`.)
- `SensorsTab.svelte`: replace the IMU section's source with `$vn300` — rows x/y/z of `omega` [rad/s] and `accelBody` [m/s²] in body FSD, plus a `v NED` row and `INS status`; update the explanatory note to "body FSD (x forward, y starboard, z down); acceleration gravity-removed (VN-300)". Delete the per-sensor stats section, `sensorStatsTracker`, `imuTracker` and the `onMount`.
- `ActuatorsTab.svelte`: rewrite the table from `$servoTracker.positions` (name, position in degrees) and, per flap, the hinge torque from the `ll_core/hinge_torques` aux sample (`names` = flap joint names; acquire `auxOutputsTracker` in `onMount`); header comment says so; delete the `/fcs/actuators/loads` columns.
- `ControlTab.svelte`: replace the NMPC/observer/HUD blocks with one "Setpoints" section: for each `$controllerSetpoints` entry a `ParameterControl` (`label={s.key}`, `name={s.name}`, `value={s.value}`, `kind="float"`, `min={-10}`, `max={10}`, `step={0.01}`, `onChange={(v) => setSetpoint(s.name, v as number)}`) and a muted "no controller parameters" line when empty. Header comment: setpoints are the controller node's live parameters (height m, pitch/roll rad, speed m/s).
- `DiagPanel.svelte`: tabs `control`, `actuators`, `sensors`, `plant` (remove `estimator` from `TabId`, `TABS`, the import and the branch; update its header comment).
- `viewerOptions.ts`: remove `nmpcHorizonVisible`, `toggleNmpcHorizon`. `viewer/+page.svelte`: remove the `NmpcGhost` import and element, the `KeyH` branch, and "H" from the header comment. `HelpCard.svelte`/`ControlsCard.svelte`: remove any H / NMPC-horizon keybind line.
- `Water.svelte`: remove the `wavesTracker` import; above the uniform upload add `// Calm sea: the ROS contract publishes no wave field yet.` and `const comps: { amplitude: number; omega: number; direction: number; phase: number }[] = [];` in place of `const comps = $wavesTracker.components;`.

- [ ] **Step 5: Delete the dead modules**

`git rm` `NmpcGhost.svelte`, `EstimatorTab.svelte` and the eleven tracker files listed above. Then `grep -rnE "hudTracker|nmpcHorizonTracker|nmpcStatusTracker|heightEstimateTracker|observerBiasTracker|radarFilteredTracker|wavesTracker|sensorStatsTracker|transportStatsTracker|actuatorsTracker|imuTracker|NmpcGhost|EstimatorTab" src` must print nothing.

- [ ] **Step 6: Run the tests and the type check; autofix**

Run `svelte-autofixer` on every `.svelte` file this task edited.
Run: `cd /home/denis/chGit/fcs-webgui && npx vitest run && npm run check 2>&1 | tail -1`
Expected: PASS; 24 baseline errors.

- [ ] **Step 7: Commit**

```bash
cd /home/denis/chGit/fcs-webgui
git add -A src
git commit -m "viewer HUD on the ROS contract: VN300 + A121 sensors, joint_states + hinge_torques actuators, controller setpoints as live params, h/θ/φ/|v| from /tf + /fcs/vn300; calm water; delete NMPC ghost, estimator tab and 11 legacy trackers"
```

---

### Task 8: End-to-end verification and docs

**Files:**
- Modify: `README.md` (fcs-webgui: a "ROS viewer" section), `/home/denis/chGit/fcs-sandbox2/packages/fcs-apps/ros/README.md` (viewing section: point at the webgui)

This task is run by the controller (it needs a browser via the chrome-devtools MCP and the ROS environment); record every observation in the report.

- [ ] **Step 1: Start the loop and the viewer**

```bash
cd /home/denis/chGit/fcs-sandbox2 && pixi run -e ros ros-view vessel:=minipoc strategy:=pid   # background
cd /home/denis/chGit/fcs-webgui && npm run dev -- --port 5173                                  # background
```

Wait until the simulator logs flight (joint states streaming), then open `http://localhost:5173/viewer` in the chrome-devtools MCP (`new_page`). The page connects after the URDF was latched (Review Focus 2).

- [ ] **Step 2: Check the scene**

With `evaluate_script` and screenshots:
- no console errors (`list_console_messages`); `Waiting for /robot_description…` gone;
- every URDF link with a visual has a mesh (count the robot's meshes against the `<visual>` count of `/robot_description`, reading the URDF from the page's store or from `.cache/ros/description/.../robot.urdf`);
- a flap link's world quaternion changes over one second while flying (joint states applied);
- press G until `ll_core/cl_per_panel` is selected: a screenshot shows distinct colour strips along the front foil, flaps included; read the canvas pixel colour at the front foil before and after selecting (they differ);
- press G to `ll_core/hinge_torques`: the flaps are tinted, the wings back to base colour;
- press F: arrows appear at the wings; the two A121 cones are visible (green when echoing).

- [ ] **Step 3: Replace the vessel while the page is open (Review Focus 1)**

Stop `ros-view`, start `pixi run -e ros ros-view vessel:=reference`; the page reconnects and shows the reference boat only (one robot: the MiniPOC meshes are gone), panels paint with its 10-panel sample. Stop everything.

- [ ] **Step 4: Docs**

fcs-webgui `README.md`, new section:

```markdown
## ROS viewer

`/viewer` renders the vessel of fcs-sandbox2's ROS simulator (`pixi run -e ros ros-view
vessel:=<name>`): the URDF from `/robot_description` with meshes (and per-panel `.panels`
sidecars) fetched through foxglove_bridge's asset service, the pose from `/tf` `map → base_link`,
joints from `/joint_states`. It connects to `ws://<host>:8865` (`?port=` to change). Keys: G
cycles the per-panel / per-flap signal painted on the foil surfaces, F toggles the per-wing force
arrows, D the diagnostics panel. Topic contract: fcs-sandbox2 `packages/fcs-apps/ros/README.md`.
```

fcs-sandbox2 ROS README, viewing section: one sentence — "fcs-webgui's `/viewer` renders the same contract with panels painted on the foil surfaces (it reads the `.panels` sidecars); Foxglove Studio shows them as `/fcs/markers` quads."

- [ ] **Step 5: Commit both**

```bash
cd /home/denis/chGit/fcs-webgui && git add README.md && git commit -m "README: ROS viewer (ros-view :8865, URDF + .panels via bridge assets, G/F/D keys)"
cd /home/denis/chGit/fcs-sandbox2 && git add packages/fcs-apps/ros/README.md && git commit -m "ROS README: fcs-webgui /viewer paints panels from the .panels sidecars"
```
