# Viewer pilot HUD: setpoints in the sidebar, manual input, foam halo fix

2026-09-24. Approved in brainstorming. Follows the ROS-contract port
(`2026-09-24-ros-contract-port-design.md`), which moved the controller setpoints into a
right-panel `ControlTab` with fixed ±10 ranges, no units, and a dark-on-dark input look.

## Intent

`/viewer` becomes a place to *fly* the sim, not only watch it: setpoints live in the left
sidebar as they did before the port (light theme, units, sane ranges); speed and turn rate
can be driven from the keyboard or a gamepad; the HUD shows actual vs target at a glance;
the white pixelated halo around the hull is gone.

Success: with `ros-view` running, open `/viewer`: the sidebar lists height/pitch/roll/speed/
turn_rate in m, °, m/s, °/s; arming manual input (switch, M, or gamepad Start) and pressing
↑ raises the speed setpoint by 0.1 m/s per tap, holding ramps it, releasing holds it;
holding → turns, releasing returns turn_rate to 0; the flight card shows each value
`actual → target`; dragging to orbit selects no text; the hull outline has no white fringe.

## Decisions (user)

| Topic | Decision |
| --- | --- |
| Speed input | Cruise control: tap = ±1 step, hold = ramp, release holds |
| Turn input | Spring-return: held = turn, release → turn_rate 0 |
| Arming | Explicit toggle (sidebar switch, M key, gamepad Start); disarmed input does nothing |
| Layout | Pilot HUD: sidebar = setpoints + manual input; flight card top-left; actuator strip bottom; right panel = diagnostics only |

## 1. Setpoints in the sidebar

`$lib/vessel/setpointSpec.ts` — viewer-side table of known controller setpoint keys (the
controller's ROS parameters carry no descriptors; values are SI, angles in rad):

| key | display unit | range (display) | step | to SI |
| --- | --- | --- | --- | --- |
| height | m | −0.5 … 1.0 | 0.01 | ×1 |
| pitch | ° | −10 … 10 | 0.1 | ×π/180 |
| roll | ° | −20 … 20 | 0.5 | ×π/180 |
| speed | m/s | 0 … 15 | 0.1 | ×1 |
| turn_rate | °/s | −30 … 30 | 0.5 | ×π/180 |

Unknown keys: unit `''`, range ±10, step 0.01, ×1. Exports `specOf(key)`, `toDisplay`,
`toSi`. Order in the UI follows the table, unknown keys after, alphabetically.

`controllerParams.ts` changes:

- `controllerSetpoints` becomes a writable-backed store so writes update the local value
  immediately (optimistic).
- `setSetpoint(name, si)` updates locally and hands the value to a throttled writer:
  at most one `setParameters` per 100 ms carrying only values changed since the last send;
  one `getParameters` re-list 500 ms after the last write of a burst (confirms the
  controller accepted it). The throttle core is a pure `createThrottledWriter({ send, relist,
  now/timers })` so it is vitest-testable.

`$lib/components/SetpointsCard.svelte` — sidebar group "Setpoints" rendering
`ParameterControl` per setpoint in display units; mounted in `AppSidebar` above
`SimParamsCard`. The "Waiting for configuration…" placeholder only shows when setpoints,
sim params and CANopen config are all empty. `hud/tabs/ControlTab.svelte` is deleted and
the Control tab removed from `DiagPanel`.

## 2. Manual input

`$lib/vessel/manualInput.ts` — pure core + store.

Core `createManualInput(opts)` (no DOM), advanced by `tick(dt, inputs)` where `inputs` is
`{ speedAxis: -1..1, speedTap: -1|0|1, turnAxis: -1..1, stop: boolean }`:

- **Speed (cruise):** a tap moves `speedTarget` ±0.1 m/s; a sustained axis ramps it at
  `axis × 1.0 m/s²`; clamped to the speed spec range; release holds. `stop` sets 0.
- **Turn (spring-return):** `turnTarget` = `turnAxis × 30 °/s` for analog input; key input
  ramps the axis toward ±1 at 3 /s and back toward 0 at 6 /s on release (so a key press is
  a smooth input, not a step).
- **Arming:** `armed` false by default. While disarmed, `tick` changes nothing and emits
  nothing. Arming seeds `speedTarget` from the controller's current `speed` setpoint and
  `turnTarget` = 0. Disarm (manual, gamepad disconnect, ROS disconnect, setpoints list
  empty) sets `turn_rate` to 0 once and stops emitting; speed is left where it is.
- Emits `speed` / `turn_rate` (SI) through `setSetpoint` only when the value changed.

Sources (browser-only module `manualInputDevices.ts`, started by `/viewer` onMount):

- **Keyboard:** ↑/W speed up, ↓/S speed down, ←/Q turn port, →/E turn starboard,
  Space stop, M arm toggle. `event.code`, ignored while an input/textarea/contenteditable
  has focus, `preventDefault` only for handled keys while armed (M always). Keydown sets a
  tap on first press and a held axis afterwards (auto-repeat ignored).
- **Gamepad:** standard mapping; polled once per animation frame. Left stick Y (inverted)
  or RT − LT → speed axis; right stick X → turn axis; 0.12 radial deadzone rescaled to
  0..1; Start → arm toggle (edge), B → stop. The first connected pad is used; its `id`
  is shown in the sidebar. Disconnect of the active pad disarms.
- Per-frame `tick(dt)` merges the two sources (keyboard wins when both non-zero).

`$lib/components/ManualInputCard.svelte` — sidebar group "Manual input": arm switch,
source line (🎮 pad id / ⌨ keyboard), live speed/turn targets, compact legend of keys and
buttons. Only rendered on `/viewer`.

## 3. Pilot HUD layout

- **FlightCard** (replaces `TelemetryCard`, top-left): rows h, θ, φ, |v|, ψ̇ as
  `actual → target`. ψ̇ actual = `(ω_y sin φ + ω_z cos φ) / cos θ` from `/fcs/vn300`
  (body FSD). Target from the setpoint of the same key (display units); a row turns amber
  when |actual − target| exceeds a per-key tolerance (h 0.05 m, θ 1°, φ 2°, v 0.5 m/s,
  ψ̇ 3°/s). Missing target → `actual` only. Render timing (frame, Δ latest) in one dim
  footer line.
- **ActuatorStrip** (replaces `ControlsCard`, bottom-left): one horizontal bar per servo,
  centred at 0, full scale ±20°, fill = actual, thin tick = cmd, value label; one bar per
  propeller, 0 … max seen (≥ 60 rev/s), fill = cmd.
- **ViewerToolbar** (replaces `HelpCard`, top-right): chips `F arrows`, `G overlay:<sig>`,
  `D diag`, `?` — clickable, highlighted when on. `?` toggles a popover with camera and
  key help (also bound to the `?`/`H` key).
- **DiagPanel:** tabs Actuators / Sensors / Plant; `diagPanelOpen` default false; sits
  below the toolbar.
- All HUD overlays get `select-none`; ParameterControl is only used on light surfaces.

## 4. Foam halo

`Water.svelte`: the foam mask becomes
`foam = step(0, z_dif) · (1 − smoothstep(0.6·edge_scale, edge_scale, z_dif))` and
`depth_color_adj = mix(base, edge_color, foam)`. Pixels whose depth sample lies in front of
the water (z_dif < 0, i.e. the low-res prepass texel hit the hull at its silhouette) no
longer foam. `REFRACTION_TARGET_MAX_EDGE` 1280 → 2048.

## Testing

- vitest: `setpointSpec` (conversions, unknown fallback, ordering); throttled writer
  (coalescing, only-changed, re-list after burst); manual-input core (tap step, ramp,
  clamp, spring-return, disarmed no-op, arm seeds speed, disarm zeroes turn once).
- svelte-autofixer clean on every new/changed component; `npm run check` clean.
- Manual browser check with the sim: sidebar setpoints, arm + keys, gamepad (if present),
  flight card targets, halo gone, no text selection on drag.

## Out of scope

Setpoint descriptors published by the controller (fcs-sandbox2 change); height/pitch/roll
from the gamepad; touch joystick.
