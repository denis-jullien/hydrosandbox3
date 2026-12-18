# Parameter panel — design

## Goal

The sidebar is where the boat is commanded and tuned — on a touchscreen, in sunlight. Every parameter,
whatever its source, is one control that cannot write a value the user did not intend, confirms what
the node accepted, and is found quickly — in the sidebar's previous look and heights (little scrolling).

## Decisions (from the brainstorm)

- **One control for every source** — the controller and wave nodes (generic node cards), the CANopen
  objects and the simulator's parameters (`/fcs/sim_param_descriptors`): they were always meant to be
  the same.
- **− / + are the control** (touchscreen); the bar is a **read-only** indicator of the value in its range;
  typing a value stays possible.
- **Edits apply immediately** (throttled while holding), **confirmed** by the node's read-back.
- **The previous look and heights stay** (revised after use): blue card titles, grey labels, 36 px − / +,
  inline switches, small namespace labels, a card per simulator group and per CANopen object. A history
  of changes ("was …", ↺, revert all) was tried and removed: not helpful, and it made the cards taller.

## Defects this fixes (found reading `ParameterControl`)

- **Fake range:** without a declared range the control assumes −100…100 — the bar and its labels show
  it, + disables at 100, and both the buttons and the typed field **clamp** to it: + on a value of 400
  (or typing 400) writes 100.
- **Double step by touch:** each button handles touch and mouse events; the mouse events a browser
  emulates after a tap step it again.
- **Slow holds:** a hold repeats one step every 80 ms, however far the value must go.

## The control

- **Model** (`ParamRow`, from each source's adapter): name (as written back), label and unit (a trailing
  `[unit]` in the name is the unit: `height[m]` → "height", m), group, kind (bool, int, float, text),
  value, optional min / max / step, read-only, description.
- **Range:** with min and max the bar and its end labels show, and − / + / the field clamp to them;
  without, no bar, no labels, no clamping.
- **Step:** the declared step; else, for a range, the power of ten about a hundredth of it (today's
  rule); else from the value's magnitude when the press starts (a tenth of its leading power of ten:
  400 → 10, 0.3 → 0.01; 1 for an integer; 0.01 for 0) — a hold keeps the step it started with
  (9.9 → 10 → 10.1, not 11).
- **Touch:** pointer events (one tap = one step, whatever the device), a hold repeats after 300 ms every
  80 ms and ×10 after 1.5 s, and ends at a limit, when the button loses its pointer or the window its
  focus; the numeric field opens the numeric keypad and applies on enter / blur (a decimal comma read,
  invalid input ignored).
- **Booleans** a switch beside the label; **text and read-only** rows folded under the card's "more".

## Confirmation

- A written row shows **pending** until the node reports the value (the bridge's parameter values for
  that name; the last value of a throttled burst is the one awaited).
- It turns **confirmed** when the reported value equals the written one (within the step's rounding),
  **flagged** when the node reports another value, **unconfirmed** after 2 s without a report.
- The state is one mark after the label, on its line (no extra height): … pending, ✓ confirmed, ! flagged
  (the node's value on hover), ? unconfirmed (a tap sends the value again).
- The control always shows the node's value once it reports; it never keeps an optimistic value the
  node refused.

## Finding things

- Groups are **collapsible**, their open state remembered: a node's dotted namespaces by their small
  label, a simulator group's or CANopen object's card by its title.
- A **filter** at the top of the sidebar narrows every card to the rows whose label, name or
  description matches.

## Sources

- **ROS nodes** (`nodeParams`: controllers, waves) — unchanged discovery; rows as today plus unit.
- **CANopen** (`/fcs_canopen.obj_*` with `describe_parameters`) — the object as the group, the
  sub-index's description as the label, its range and type as today.
- **Simulator** (`sim-params`) — its descriptor's label, unit, group, range, step.
- One card component renders them all; each source supplies rows and a setter.

## Testing

- Unit (first): the unit parsed from a name; the step rules (declared, range, value magnitude,
  integer, zero); clamping only with a range; the confirmation states (pending → confirmed / flagged /
  unconfirmed, a throttled burst); the filter and the groups' order; each adapter's rows.
- Component: a tap = one step (touch and mouse), a hold repeats, keeps its step and stops at a range's
  end, a value outside any fake range kept (400 stays 400 on −), ? sends again, ! names the node's value.
- Live: the controller, wave and simulator cards against the sim (no parameter written without the
  user's go-ahead), the Svelte autofixer, the full suite and the type check.

## Out of scope

- Parameter files (save / load YAML) — unchanged.
- Arrays and byte arrays (not shown today).
