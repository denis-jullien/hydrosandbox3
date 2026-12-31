Origin: repository `fcs-webgui`, branch `controller-view`, commit bd78d3b (bd78d3b80b24d169f462e34cac65f2b6d90be3f2), copied 2026-12-18 with `git archive`. The history stays in that repository.
Left out of the copy (they are in fcs-webgui bd78d3b): the agent and tool files `CLAUDE.md`, `GEMINI.md`, `.mcp.json`, `.gemini/`, `.rtk/` and the old specs and plans `docs/superpowers/`.

# sv

Everything you need to build a Svelte project, powered by [`sv`](https://github.com/sveltejs/cli).

## Creating a project

If you're seeing this, you've probably already done this step. Congrats!

```sh
# create a new project in the current directory
npx sv create

# create a new project in my-app
npx sv create my-app
```

## Developing

Once you've created a project and installed dependencies with `npm install` (or `pnpm install` or `yarn`), start a development server:

```sh
set FCS_SYSTEMD_USER=true
npm run dev

# or start the server and open the app in a new browser tab
npm run dev -- --open
```

## Dashboard

`/` is the workspace: a dock holding the 3D viewer, the stats (attitude visualizer and cards), the time
window and a panel per plot, arranged freely — side by side, tabbed, floating or hidden at an edge (drag
a tab; each panel's ⤢ maximizes, ▿ hides it at an edge, ▢ floats it) — and remembered per browser. The
toolbar's Layout menu has three presets (3D, Plots, Both) and Reset; Panels reopens a closed panel and opens the diagnostics (Actuators, with the load about each hinge and joint axis; Sensors; Plant — right of the viewer); a
plot panel's ⚙ opens Configure Graphs at that plot (a side drawer, like the Graphics settings: no grey
overlay, the workspace updates behind it), where each plot's title (its tab) is edited. A
hidden panel costs nothing: the viewer renders no frame, a plot draws nothing until shown. Tick labels
carry as many decimals as their spacing needs, the legend shows each series' latest value while the
cursor is off the plot, and the editor names fields readably ("vn300 · pitch", the raw name on hover).
The dock is `@svgrid/grid` 3.0.6, patched by `patch-package` on install (restoring a maximized panel threw; a side
drawer leaves the viewer's edge fly-out open). The plots
show the telemetry of the viewer's bridge (one connection, one parameter panel): every topic,
whatever its message type. Each number and boolean of a message is a field named after its topic and
path (`/fcs/vn300` `vel_body_ms[0]` → `fcs_vn300_vel_body_ms_0`): array elements by the names array
declared before them (`actuator_names` → `fcs_sample_actuator_positions_rad_flap_P`), messages in an
array by their first string field (`/tf`'s `child_frame_id` → `tf_transforms_base_link_…`), and an
orientation also as roll / pitch / yaw in degrees. A topic carrying a long array (an image, a cloud, a
map) is unsubscribed. Configure Graphs picks each card's field (the attitude visualizer shows Pitch
and Roll, the ranger Height) and each plot's series; a `*` in a series stands for every field it
matches, so the defaults (the simulator's contract) name no vessel's actuators, sensors or wings.
The rows follow the most frequent stamped topic's clock (sim time with the simulator).

### Controller view

Panels also opens **Controller** and **Inspector**, closed by default (the Controller where the 3D
view is, in front; the Inspector right of it, narrow, to be read beside the diagram or the 3D
view): a controller's document as
fcs-poc-pycontrol writes it (`fcs_poc_pycontrol.inspection`, version 9). The running controller's
arrives by itself (`/fcs/controller/document`, latched: the panes watch it from the start, shown
or not, since it is sent once); a file can be opened or dropped on the
Controller panel, and stays on show until **Running** is asked for. Write one without ROS and
without building a solver:

```sh
python -m fcs_apps.compositions.inspection sifly tracking --out sifly-tracking.json
```

Controller is the diagram: the setpoints, what the application wraps around the MPC (a reference
governor, a slew, a steady-state target, a speed loop: the red blocks, as fcs-apps declares them),
the measured state, the observer and the MPC around the craft, which opens onto its parts
("open ▸"); a setpoint port shows what was asked, a reference port what the MPC tracked; the wires are routed around the blocks (ELK, `elkjs`)
and drawn with Svelte Flow (`@xyflow/svelte`), coloured by what they carry, dashed when they close
a loop. A click selects a block; blocks do not take the keyboard. Pointing at a port marks every
wire and port carrying the same signal (its name and its flow: a command and the reference it is
pulled to share a name and are two signals); pointing at a row of the Inspector's Forces table marks
that part's block. Inspector says what the selection
is made of, from the same document: for the MPC what `describe` prints (cost rows and weights, the
trim, the terminal ingredient, what a plan must satisfy, bounds and limits), for the observer its
settings, for the craft its operating point, each part's share of the wrench (one Forces
table: the tick's, the operating point's or the first less the second, chosen above it; a bar
behind each number is its share of the largest of its axis, the parts that add nothing are folded
into one row, a pane too narrow for six columns shows the forces or the moments, and at the
operating point a part's row opens onto its signals, ▸) and the modes (a pole
map on a signed logarithmic scale, each mode's frequency, damping and time constant, the labelled A
and B matrices), for a part its own numbers, states, limits and share. A block's page is one table of four
columns (name, value as designed or at the operating point, value now, unit) in groups that open
and shut: for a part its wrench, signals, states and limits; for the MPC what the tick did, what a
plan must satisfy (each check beside its limit, in red when the tick did not satisfy it), the
horizon, the cost rows by role, the trim, bounds and limits; for the observer its settings and
its estimate; for any block its ports and own numbers, a nested record shut under its type's
name until asked. A live value that is a field of the step is a button: a click adds it to
the plot titled Controller, made when there is none. For the craft the table begins with how it
flies at the operating point and now; under the modes, A and B are maps (a cell per entry, blue
positive and red negative, shaded a decade at a time, the entry written in it), the numbers in
full a click away. A bar beside a range shows
where the operating point sits in it: the trim in its admissible box, a command in its bounds, a
limited state or signal in its limit. Angles are shown in degrees, weights and gains as they are.

`src/lib/inspect` reads exactly one document version and refuses a key it does not know, and a
document that does not hold together: a name twice where rows are keyed on it, a wire to no port, a
point or a matrix not as long as what it is read by (`parse.ts`). Should a pane still fail to draw,
it says why in place of its content. Its fixtures (`src/lib/inspect/fixtures/`) are pycontrol's
golden documents as they were at the copy; the tests read them as they are.

Live: `/fcs/controller/step` (one `ControllerStep` per tick, subscribed only while a pane is
visible, redrawn at most once per frame) belongs to a document by its id, and its values are
shown only on that document. The Controller's strip says how what is on show stands to the
controller (**live**, no steps for N s, steps of another document, waiting, a file) and what the
last tick did (where the command came from, whether it was accepted, the solve time, or why no
command was sent); the command and setpoint ports carry their live values in a slot of fixed
width, so a value never moves a block; the MPC's header turns red on a fallback. The Inspector
adds, for the MPC, the tick's checks beside their limits (each beside the limit it must
satisfy, in red when it does not), each live weight beside its design one
(marked when they differ) and a round mark for now on the range bars (the trim it chose, the
commands, the limited states); for the observer, the live limits and its estimate. The craft's
forces are live too: each part's wrench on the controller's model at the state of the tick on
show, with the parameters it predicts with (so the disturbance row is the observer's estimate),
then the rigid body's own Coriolis wrench, which the equations of motion apply and no part adds,
and their total: the net wrench, mass times acceleration, zero in steady flight, a turn included.
The table shows the tick first; the design trim and their difference are a click away. Each
value is also a plottable field (`fcs_controller_step_part_pitch_Main`). The modes are never live.

Under the strip, a band is the last 60 s of ticks (every one, not only those a frame showed):
green where the controller flew a plan it accepted, amber where it flew a fallback (at least 2 px,
drawn over the rest), grey where it sent no command, nothing where ticks are missing, with their
count beside it. A click holds
both panes on the tick under the pointer until **Resume**; a new epoch, a simulation reset or
another controller lets it go for good. **Save snapshot** writes the held tick's state and controls to a file, which the exporter
turns into an operating point of the document (`--at snapshot.json`): each part's share and the
modes at the moment that tick was flown, opened like any other document (the Inspector's "at"
selector chooses the point).

## ROS viewer

The viewer panel (`/viewer` opens the workspace's 3D preset) renders the vessel of the HS plant (`ros2 launch hs_scene desk.launch.py`; the text below is from fcs-webgui, where the feed was the fcs-sandbox2 task `ros-view
vessel:=<name>`): the URDF from `/robot_description` with meshes (and per-panel `.panels`
sidecars) fetched through foxglove_bridge's asset service, the pose from `/tf` `map → base_link`,
joints from `/joint_states`. It connects to `ws://<host>:8865` (`?port=` to change). Keys: G
paints the loads on the foils (off, force of each strip per metre of span, lift coefficient of each strip), F toggles the force arrows (one for each
part: lattice and section drag; the title of the button gives the scale), V the graphics settings (a drawer), H (or ?)
the help (with the manual-input keys and gamepad buttons) — these keys only while the viewer panel is
visible, never while typing in a field; while the bridge offers the simulator's
`/fcs/reset`, a reset chip leads that row (one click, the service's reply shown on it), and beside it
the button **start air** ("The air on the foils" below). The left sidebar holds every parameter — each controller node's and the wave node's (`/fcs_waves`) — as one touch control: − / + (a hold repeats and speeds up),
a typed value, a bar only for a declared range; each write shows the node's confirmation after the
label (✓, ! when it holds another value, ? without a reply — tap it to send again); a filter at the
top, groups collapse. Arm manual input from the Flight card's chip (green while armed), with M or a gamepad's Start,
then ↑/↓ (W/S, left stick, RT/LT) step or ramp the speed, which holds on release, ←/→ (Q/E, right
stick) turn while held, Space / B set speed 0. The card `hs_sea` of the sidebar sets the sea
(calm, one wave, or a wind sea with a swell; `ros/README.md`, "The sea node"). The water and the Sea card follow
`/fcs/plant/sea`: all components of the sea in which the plant flies, with its fade; the waves of the
foils come from the strip forces of the solver (`/fcs/view/loads`). The viewer needs WebGPU (Chrome/Edge ≥ 121; on Linux, if chrome://gpu shows it disabled, enable
`chrome://flags/#ignore-gpu-blocklist` or `#enable-unsafe-webgpu`). The Graphics panel (V)
sets the sky — Atmosphere (takram's physically based sky, sky lighting and aerial perspective,
`@takram/three-atmosphere`, patched for three r185+ by `patch-package` on install, with volumetric
clouds ported to TSL from `@takram/three-clouds` — its precomputed textures (MIT) are in
`static/takram-clouds/` — that follow the cloud preset / coverage / quality, drift with the sea,
shade the sea and the boat, show in the sea's reflection and the ambient light, add haze, and on High
light shafts) or Classic (the previous sky with volumetric cumulus / cirrus that drift with the
sea's direction and shade the sea and the boat; also the automatic fallback when the takram runtime
fails to load) —, the sun (manual presets or elevation/azimuth, or real time at the location with an
optional date & time: sun, moon and stars from astronomy-engine), the location (presets or custom
lat/lon/alt), the exposure (follows the sun; the slider is relative; in the Atmosphere sky auto
exposure adapts to the scene within ±2 EV so cloud cover doesn't darken the view), the tone mapping
(AgX or ACES), the terrain (Atmosphere sky), the clouds (both skies) and
the render quality (Low/Medium/High; Low draws flat 2D clouds) and a frame-rate cap (30 / 60 / unlimited, 60 by
default: a 144 Hz display otherwise runs every simulation and render 144 times a second) with, on its Render tab, the scene's
polish, each switchable: the boat mirrored in the water (Medium/High; the terrain's planar mirror
also sees the vessel), bloom on the sun and its glints, specular anti-aliasing on the water and
temporal anti-aliasing (TRAA) on High, ambient occlusion in the boat's creases (High; N8AO's WebGPU port, CC0,
vendored in `src/lib/sim/effects/ao/n8ao/`); the sun's
shadow is fitted to the vessel (sharper self-shadows). The terrain streams real elevation
and aerial imagery around the location with `3d-tiles-renderer` — online only: AWS Terrarium
elevation tiles (Mapzen / AWS Open Data: SRTM, GMTED, ETOPO1 and others), imagery per tile from
SWISSIMAGE (© swisstopo; Switzerland and its border regions), else IGN orthophotos (© IGN, Licence
Ouverte / Etalab 2.0; France), else Sentinel-2 cloudless 2016 by EOX (CC BY 4.0; worldwide) —,
levelled so the DEM's water surface at the location is the sea's; the clouds stop at it and the sea
mirrors it (the mirror needs a GPU with more than 16 sampled textures per shader stage). The map follows the boat: the location sits where the boat starts, and when it sails more than 15 km away or onto land the viewer re-anchors the map to put it back on the location's water, behind a GTA V style "wasted" screen (the simulator is never told). Under the
Atmosphere sky the panel's Water tab sets how much of the water's realism layers show:
an effects slider from inspect (0: no spray or foam, the clearest water, so the foils and flaps read)
to realistic (1), with spray, foam & wake and clarity sliders under it; a water type (auto from the
location — alpine lake, clear ocean, coastal — or chosen) tints the water physically (per-channel
absorption through the water depth); an optional seabed at 3–30 m (sand, algae and rock patches with
caustics); the spectral wake — a linear dispersive free-surface solver around the boat (two FFT
bands, the strut band at 2 cm over 20 m on Medium and High; Kelvin angles and unsteady wakes in take-off, turns and heave), forced by the simulator's
per-panel lift (Γ), the struts' thickness and the hull's pressure — displaces the surface: sea + wake,
with the X toggle (exact surface) showing the simulator's sea alone (the wake's FFT: a workgroup-memory kernel,
with Poseidon's radix-2 FFT, MIT, as the fallback; `src/lib/sim/effects/wake/`); a world-fixed trail around the boat — each surface-piercing part's rippled furrow (capillary ripples drawn near the camera,
roughness beyond) and a short bubble streak, the spray's brief landing bubbles and splash rings (its
landings also push the wave solver), breaking foam on steep wakes and the hull's white wash when hull-borne — spreading and fading with Poseidon's foam
dynamics and drawn through its detail texture (MIT);
short-crested detail ripples; and strut spray as a particle fluid — Position Based Fluids with
Akinci surface tension and anisotropic kernels, adapted from matsuoka-601's Particles4All (MIT,
`src/lib/sim/effects/fluid/p4a/`), run on the GPU: each strut's wetted band (Chapman's strut spray law
for when it sprays) sheds one inline sheet from its trailing edge (the rooster tail) that tears into
ligaments and drops, is deflected by the hull, and lands on the waves as brief bubbles and rain ripples,
drawn as liquid (screen-space fluid rendering: its opacity from the drops' pixel coverage, lit where
it is — the sun's shadow, a droplet phase function that glows backlit, the moon at night — refraction, Fresnel sky
reflection and a capped glint, a soft haze at a distance); foam optics as measured (fresh albedo ≈ 0.5 fading to lace, slightly cyan, a
turquoise bubble halo); a spray intensity × (1–50) pushes it towards a race-boat look, and a spray look (opacity, haze,
brightness, glint; discreet by default, all at 1 is the physical look) tunes how it reads. The swell's long parallel crests come from the simulator's sea (every
component shares one heading until it gains directional spreading). Topic
contract: fcs-sandbox2 `packages/fcs-apps/ros/README.md`.
Unit tests: `npm test` (vitest).

### The vortex rings

The button **vortices** (key B) draws the vortex rings of the foils and of their wake (`/fcs/view/flow`,
`ros/README.md` (7)). A line between two rings has the difference of their circulations, and its colour shows that
net strength: blue for minus, grey for 0, red for plus. A line of the wake below 0.001 of the range is not drawn.
Thus in steady flight the wake has only its lines along the flow. The range follows the largest strength, or
is fixed in the Graphics drawer. At low speed the plant has a straight wake and there are no rings: the colour key
says so. The plant makes the data only while the layer or the paint of the circulation is on.

Key G paints the foils: the force of each strip per metre of span, the lift coefficient of each strip, then the
circulation of each ring.

### The air on the foils

The plant sends the ventilation of its struts and foil halves on `/fcs/plant/ventilation`
(`ros/README.md`, "The ventilation"). With no message there is no colour and no label, thus none on a
real boat: it has no sensor for this. The state goes away 3 s after the last message and at a
disconnect.

The colour of the strips. It is on a whole strut or foil half: the model has no front of the air that
moves along the span.

| State | Colour |
|---|---|
| Wet | The colour of the part |
| Air can reach the tip vortex (`reach` above 1) | Amber (`#facc15`). It is a warning: it has no effect on the forces |
| Air | White (`#f8fafc`), mixed with the colour of the part (or with amber) by the size of the air |

A load overlay (key G) has priority: then the strips show the load, and only the label shows the air.

In the toolbar, beside the diagnostics chip, a chip gives the counts of the units with air and with near
air, for example `AIR 2 · NEAR 9`. It is always visible, and its title has each label. After it comes a row
with one label for each unit, which scrolls; a narrow window has no space for it. First comes the air that
a user started, then other air, then near air:

- `AIR  elevator_port port half, up side  1.2 s`: the unit has air, on this side, since this time.
  `, started by user` comes after the side when a user started it.
- `NEAR AIR  elevator_port port half tip` (amber): only the tip vortex can get air.
- `ventilation off` (in the place of the counts): the run has no ventilation.

The button **start air** is there while the bridge offers `/fcs/plant/start_air`. It opens a list of the
units, each with "low-pressure side" and its two sides (up and down, or port and starboard). A choice
starts air at the next step of the plant. Escape, or a press outside, closes the list. This is not a
prediction of a start. The button shows for 3 s that the plant accepted the request (`start sent`) or
refused it (`start air failed`). When the unit has air, the colour and the label show it. When there is
no air, a line below the buttons shows the reason for 10 s, or until the next request:

- the reason of a refusal, for example `rudder_port has air`;
- for a unit that cannot keep the air and loses it in the same step, the note of the plant on
  `/diagnostics`, for example `air did not stay: elevator_port port half: the ventilation ends: it has no air path`.

Air that ends some steps later has no such line. The button is disabled:

- while a call waits for its answer (10 s at most);
- with no ventilation data from the plant (title: "no ventilation data from the plant");
- when the ventilation is off (title: "ventilation is off: start the plant with ventilation:=on").

The button **failure** is there while the bridge offers `/fcs/plant/fail`. It opens a list of the flaps, the
joints, the propellers and the sensors, each with its modes (`ros/README.md`, "Failures"). A choice starts
the failure at the next step of the plant, and it stays until the reset. The button is red and names the
failure while one acts; with more than one it shows their count, and its title names each. The list stays
open after a choice. A refusal shows its reason at the top of the list.

## Building

To create a production version of your app:

```sh
npm run build
```

You can preview the production build with `npm run preview`.

The build is static (`@sveltejs/adapter-static`, fallback `index.html`) in `build/`.

## Rebuild for yocto dev

### From dev machine

npm run build  
scp -r build/\* root@fcs.local:/opt/fcs-webgui/

### Then restart the service

ssh root@fcs "systemctl restart fcs-webgui"

Or as a one-liner:

scp -r build/\* root@fcs:/opt/fcs-webgui/ && ssh root@fcs
"systemctl restart fcs-webgui"
