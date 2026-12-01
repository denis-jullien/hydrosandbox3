// The scene of a tab (design 6.2 and 7.3 of the piece tabs; ruling P19): the one builder of
// what the view and the cards of the active tab read. It has the form of the `scene` message,
// with the names that the things of the tab use, and the links that the page reads in place of
// a rule of the names:
//   - `frameThings`: the thing of each frame;
//   - `drivers`: the thing of the servo or the shaft of each signal;
//   - `craftParts`: the part of the craft whose `part` message has the arrays of each part, and
//     its place in the scene of the craft (the colour of the part);
//   - `names`: the name on the screen of a thing (none: the name of its key);
//   - `signals`: the text on the screen of each signal (none: the signal is not shown);
//   - `axes`: the words of the axes of its numbers;
//   - `offset_m`: the origin of the axes of the tab in body axes.
// The craft tab gets the scene of the craft (`craftScene`). A piece tab gets the copy as written
// of its piece (`sceneOfTab` with its `use`): its parts are the craft parts of
// `scene.pieces[use].parts` under the ids of the things of the piece, with their arrays in
// body axes; its frames, point masses, radars and propellers are those of `scene.pieces[use]`,
// in the axes of the piece. A piece has no totals (`mass` is null): the totals of the craft
// are in the craft tab. Its balls keep the total mass of the craft (`scale_kg`).
// The objects in body axes (the arrays, the hinge lines, the references, the outline) are in
// one group that `placeArrays` moves by minus `offset_m`: the one place of the page where the
// offset is used. The marks of a piece are in the axes of the piece already: they do not move.
// No array of the messages is copied or changed: a record of the scene of a piece holds the
// arrays and the records of the messages.
import type { Object3D } from "three/webgpu";
import type {
  CraftMessage,
  Piece,
  PieceThing,
  SceneFrame,
  SceneMass,
  SceneMessage,
  Vector3,
} from "#lib/link/protocol.ts";

/** The words of the axes of the numbers of a tab: in a card and in the box of a pick
 *  (`words`), at the start of the accessible name of the triad of the axes (`name`), and the
 *  hover text of the view cube and the triad (`title`). */
export type Axes = { words: string; name: string; title: string };

export const BODY_AXES: Axes = {
  words: "body axes",
  name: "Body axes",
  title: "Body axes: x forward, y starboard, z down",
};

export const PIECE_AXES: Axes = {
  words: "axes of the piece",
  name: "Axes of the piece",
  title:
    "Axes of the piece: x forward, y starboard, z down, from the origin of the piece",
};

/** The part of the craft that a part of a tab draws: its final name (the `part` message with
 *  the arrays) and its place in the parts of the scene of the craft. */
export type CraftPart = { name: string; index: number };

/** The scene of a tab: the form of the scene message, with the links above. */
export type TabScene = Omit<SceneMessage, "mass"> & {
  /** The totals of the craft; null in a piece tab. */
  mass: SceneMass | null;
  /** The total mass of the craft, the scale of the balls of the point masses (NaN when the
   *  totals of the craft are not finite: then no ball). */
  scale_kg: number;
  /** The origin of the axes of the tab in body axes. */
  offset_m: Vector3;
  craftParts: ReadonlyMap<string, CraftPart>;
  frameThings: ReadonlyMap<string, string>;
  drivers: ReadonlyMap<string, string>;
  names: ReadonlyMap<string, string>;
  signals: ReadonlyMap<string, string>;
  axes: Axes;
};

const finite = (v: unknown): boolean =>
  typeof v === "number" && Number.isFinite(v);

/** Each signal of the scene: of the frames, of the flaps of the parts, of the propellers. */
function signalsOf(
  scene: Pick<SceneMessage, "frames" | "parts" | "propellers">,
): string[] {
  return [
    ...scene.frames.flatMap((f) => (f.signal === null ? [] : [f.signal])),
    ...scene.parts.flatMap((p) => p.flaps.map((flap) => flap.signal)),
    ...scene.propellers.map((p) => p.signal),
  ];
}

const crafts = new WeakMap<SceneMessage, TabScene>();

/**
 * The scene of the craft tab: the scene message with its links. The links come from the two
 * rules of the names of the craft: the thing of a frame is `frames.<name>`, and the servo or
 * the shaft of a signal is its first step (`yaw_stbd` of `yaw_stbd.angle`). The server should
 * send these links (Option B of ruling P19); then this is the one place to change. One scene
 * of the craft for each message.
 */
export function craftScene(scene: SceneMessage): TabScene {
  const known = crafts.get(scene);
  if (known !== undefined) return known;
  const total = scene.mass.total;
  const totalOk = finite(total.mass_kg) && total.cg_m.every((v) => finite(v));
  const signals = signalsOf(scene);
  const made: TabScene = {
    ...scene,
    scale_kg: totalOk ? total.mass_kg : NaN,
    offset_m: [0, 0, 0],
    craftParts: new Map(
      scene.parts.map((p, index) => [p.name, { name: p.name, index }]),
    ),
    frameThings: new Map(scene.frames.map((f) => [f.name, `frames.${f.name}`])),
    drivers: new Map(signals.map((s) => [s, s.split(".")[0]])),
    names: new Map(),
    signals: new Map(signals.map((s) => [s, s])),
    axes: axesOfTab(null),
  };
  crafts.set(scene, made);
  return made;
}

/** The scenes of the pieces, by the scene of the craft and the `use` of the piece, with the
 *  text of the things of the piece that made each (the same things give the same scene). */
const pieces = new WeakMap<
  SceneMessage,
  Map<string, { things: string; made: TabScene }>
>();

/** The axes of the tab `use` (the craft tab: null): from the tab, so a piece tab says the axes
 *  of the piece also with no scene. */
export const axesOfTab = (use: string | null): Axes =>
  use === null ? BODY_AXES : PIECE_AXES;

/** The references that the view of the tab `use` draws: none in a piece tab with no scene (its
 *  view draws nothing: design 6.2), else each reference of the session. */
export function referencesOfTab<T>(
  use: string | null,
  scene: TabScene | null,
  references: ReadonlyMap<string, T>,
): ReadonlyMap<string, T> {
  return use !== null && scene === null ? new Map() : references;
}

/**
 * The scene of the active tab: of the craft (`use` null), or of the copy as written of the
 * piece `use`. Null with no scene, and for a piece that the messages have not (no craft, a
 * piece that is not in `craft.pieces` or not in `scene.pieces`).
 */
export function sceneOfTab(
  scene: SceneMessage | null,
  craft: CraftMessage | null,
  use: string | null,
): TabScene | null {
  if (scene === null) return null;
  if (use === null) return craftScene(scene);
  const piece = craft?.pieces.find((p) => p.use === use);
  const own = scene.pieces[use];
  if (piece === undefined || own === undefined) return null;
  const things = JSON.stringify(piece.things);
  let ofScene = pieces.get(scene);
  if (ofScene === undefined) pieces.set(scene, (ofScene = new Map()));
  const known = ofScene.get(use);
  if (known !== undefined && known.things === things) return known.made;
  const made = pieceScene(scene, piece);
  ofScene.set(use, { things, made });
  return made;
}

/**
 * The scene of the copy as written of `piece`. Each key comes from the fields of the messages:
 * a thing of the piece by its `written` name and its `kind`, by the final name of its copy as
 * written (`names[0]`), or by the thing of the craft of that copy (`in_craft[0]`). The one
 * thing that no field gives is the driver of a signal: the piece reads the `drivers` of the
 * scene of the craft (the one rule of the owner of a signal is reused, not copied).
 */
function pieceScene(scene: SceneMessage, piece: Piece): TabScene {
  const craft = craftScene(scene);
  const own = scene.pieces[piece.use];
  const things = Object.entries(piece.things).flatMap(([id, thing]) =>
    thing.kind === "values" ? [] : [{ id, thing: thing as PieceThing }],
  );
  /** The thing of the piece of `kind` with the written name `written`. */
  const written = (kind: PieceThing["kind"], name: string) =>
    things.find((e) => e.thing.kind === kind && e.thing.written === name);
  /** The thing of the piece whose copy as written is the thing of the craft `id`. */
  const ofCraft = (id: string | undefined) =>
    id === undefined
      ? undefined
      : things.find((e) => e.thing.in_craft[0] === id);
  /** The thing of the piece of `kind` whose copy as written has the final name `final`. */
  const ofFinal = (kind: PieceThing["kind"], final: string) =>
    things.find((e) => e.thing.kind === kind && e.thing.names[0] === final);
  /** The thing of the piece that drives the signal of the craft `signal`. An exception to
   *  ruling P19, by ruling P21: the piece reads the `drivers` of the scene of the craft (the one
   *  rule of the owner of a signal, `split(".")[0]`) through `in_craft[0]`. Why: to read the
   *  keys `joint.servo` and `shaft` here would be a second copy of a rule of the core, and a
   *  flap has no such key. The cure: the server sends the driver of each signal (Option B); then
   *  this line and the craft rule go. */
  const driverOf = (signal: string | null) =>
    signal === null ? undefined : ofCraft(craft.drivers.get(signal))?.id;
  const root = own.frames.find((f) => f.parent === null)?.name ?? null;
  const names = new Map<string, string>();
  const frameThings = new Map<string, string>();
  const drivers = new Map<string, string>();
  const signals = new Map<string, string>();
  const named = <T extends { name: string }>(item: T): T => {
    const found = written("part", item.name);
    if (found === undefined) return item;
    names.set(found.id, item.name);
    return { ...item, name: found.id };
  };
  for (const frame of own.frames) {
    const found = written("frame", frame.name);
    if (found === undefined) continue;
    frameThings.set(frame.name, found.id);
    names.set(found.id, frame.name);
    if (frame.signal === null) continue;
    // the signal as written; its servo through the frame of the craft of the copy as written
    signals.set(frame.signal, frame.signal);
    const final = found.thing.names[0];
    const driver = driverOf(
      scene.frames.find((f) => f.name === final)?.signal ?? null,
    );
    if (driver !== undefined) drivers.set(frame.signal, driver);
  }
  const craftParts = new Map<string, { name: string; index: number }>();
  const parts = Object.entries(own.parts).flatMap(([name, final]) => {
    const index = scene.parts.findIndex((p) => p.name === final);
    const found = written("part", name);
    if (index < 0 || found === undefined) return [];
    const part = scene.parts[index];
    // the frame as written; a part on the frame that carries the piece is on its root. Never a
    // final name: with neither, the frame is empty and the card shows no frame row
    const frame = ofFinal("frame", part.frame)?.thing.written ?? root ?? "";
    names.set(found.id, name);
    craftParts.set(found.id, { name: final, index });
    // a flap: its servo through the link of the craft; its signal has no written text
    for (const flap of part.flaps) {
      const driver = driverOf(flap.signal);
      if (driver !== undefined) drivers.set(flap.signal, driver);
    }
    return [{ ...part, name: found.id, frame }];
  });
  const propellers = own.propellers.map((propeller) => {
    const item = named(propeller);
    if (item === propeller) return item;
    signals.set(propeller.signal, propeller.signal);
    const final = written("part", propeller.name)!.thing.names[0];
    const craftPropeller = scene.propellers.find((p) => p.name === final);
    const driver = driverOf(craftPropeller?.signal ?? null);
    if (driver !== undefined) drivers.set(propeller.signal, driver);
    return item;
  });
  return {
    ...scene,
    frames: own.frames,
    parts,
    point_masses: own.point_masses.map(named),
    radars: own.radars.map(named),
    propellers,
    mass: null,
    scale_kg: craft.scale_kg,
    offset_m: own.offset_m,
    craftParts,
    frameThings,
    drivers,
    names,
    signals,
    axes: axesOfTab(piece.use),
  };
}

/** The frame of the thing `thing` in `scene`, or undefined. */
export function frameOfThing(
  scene: TabScene | null,
  thing: string,
): SceneFrame | undefined {
  return scene?.frames.find((f) => scene.frameThings.get(f.name) === thing);
}

/** The thing of the frame `name` of `scene`, or undefined (a frame with no thing: the frame
 *  that carries a piece). */
export function thingOfFrame(
  scene: TabScene | null,
  name: string,
): string | undefined {
  return scene?.frameThings.get(name);
}

/** True when the servo or the shaft `thing` drives `signal` in `scene`. */
export function drives(
  scene: TabScene | null,
  signal: string | null,
  thing: string,
): boolean {
  return signal !== null && scene?.drivers.get(signal) === thing;
}

/** Put the group of the objects in body axes (the arrays of the parts, the hinge lines, the
 *  references, the outline) in the axes of the tab of `scene`: moved by minus its offset. The
 *  one place of the page where the offset of a piece is used. True when the group moved. */
export function placeArrays(group: Object3D, scene: TabScene | null): boolean {
  const [x, y, z] = scene?.offset_m ?? [0, 0, 0];
  const p = group.position;
  if (p.x === -x && p.y === -y && p.z === -z) return false;
  p.set(-x, -y, -z);
  group.updateMatrix();
  return true;
}
