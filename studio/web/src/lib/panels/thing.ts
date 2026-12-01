// The content of the panel card as data (design 8 of the page redesign): the keys of a thing
// in groups, its facts (a part, a frame or a reference; its place in the text is
// text/places.ts), its checks, the table of a group, the rows of a gate and the things made
// from a source. The server gives the keys, the rows of the tree and the checks; the page has
// no copy of their tables. The numbers are those of the messages (P13): the screen shows at
// most 6 significant digits, with the unit; the full value is in the title.
// Body axes: +x forward, +y starboard, +z down, metres.
import type {
  Check,
  CraftMessage,
  Mark,
  PieceValue,
  ReferenceMessage,
  SceneFrame,
  ScenePart,
  Thing,
  ThingKey,
  TreeNode,
} from "#lib/link/protocol.ts";
import { drivenFrames, drivenParts } from "#lib/view/sets.ts";
import { thingOfFrame, type TabScene } from "#lib/view/tab_scene.ts";
import { massOn } from "./mass.ts";
import { firstNode } from "./tree.ts";

/** A fact: its name, its text on the screen, and its full value (the title on hover). */
export type Fact = { name: string; text: string; full: string };

/** A key of a thing as a row: the key as the server gives it (`flaps.port_half.servo`), its
 *  text in the file, the word of the chip of its origin (`typed`, `formula`, `file`,
 *  `default`, `computed`), and the result of a formula as text (null for another origin). A
 *  value of a piece (`PieceValue`) also has the file and the line that hold the value in effect
 *  (`place`, `cat.yaml:12`) and the text of the piece that the file replaces; else null. */
export type KeyRow = {
  key: string;
  text: string;
  origin: string | null;
  result: string | null;
  place: string | null;
  replaces: string | null;
};

/** A group of the keys of a thing: its id (the first steps of its keys, `from`,
 *  `flaps.port_half`; `keys` for the keys with one step), its title and its rows. */
export type Group = { id: string; title: string; rows: KeyRow[] };

/** A row of the table of a group: the id of the row of the tree (a click selects through it),
 *  the name of the thing, the kind of the row, the frame of the thing and the mark. */
export type TableRow = {
  id: string;
  name: string;
  kind: string;
  frame: string | null;
  mark: Mark | null;
};

/** A link of the panel card to a row of the tree: its id, the name and the kind of its row. */
export type Link = { id: string; name: string; kind: string };

/** The id of the group of the keys with one step. */
export const KEYS_GROUP = "keys";

/** The significant digits on the screen. */
const DIGITS = 6;

/** `value` with 6 significant digits at most and no trailing zero, then its unit (`°` with no
 *  space, another unit after a space). */
export function formatNumber(value: number, unit = ""): string {
  let text = value.toPrecision(DIGITS);
  const [mantissa, exponent] = text.split("e");
  const trimmed = mantissa.includes(".")
    ? mantissa.replace(/0+$/, "").replace(/\.$/, "")
    : mantissa;
  text = exponent === undefined ? trimmed : `${trimmed}e${exponent}`;
  if (text === "-0") text = "0";
  if (unit === "") return text;
  return unit === "°" ? `${text}°` : `${text} ${unit}`;
}

/** The name of a thing on the screen: a frame, a reference and a key of the top file
 *  (`top.body`) without their prefix (protocol.ts, `Thing`). */
export function displayName(thing: string): string {
  return thing.replace(/^(frames|references|top)\./, "");
}

/** The facts of a frame of the scene of a tab: its pivot and its axis in the axes of the tab
 *  (`scene.axes`: the body axes, or the axes of a piece), its signal as the tab names it. */
export function frameFacts(
  frame: SceneFrame,
  scene: Pick<TabScene, "axes" | "signals">,
): Fact[] {
  const axes = scene.axes.words;
  const plain = (name: string, text: string): Fact => ({
    name,
    text,
    full: text,
  });
  const facts = [
    plain("parent", frame.parent ?? "none"),
    plain("kind", frame.kind ?? "no joint"),
    {
      name: `pivot x, y, z (m, ${axes})`,
      text: frame.pivot.map((v) => formatNumber(v)).join(", "),
      full: `${frame.pivot.join(", ")} (m, ${axes})`,
    },
  ];
  if (frame.axis) {
    facts.push({
      name: `axis x, y, z (${axes})`,
      text: frame.axis.map((v) => formatNumber(v)).join(", "),
      full: `${frame.axis.join(", ")} (unit vector, ${axes})`,
    });
  }
  if (frame.limits_rad) {
    const [low, high] = frame.limits_rad.map((v) => (v * 180) / Math.PI);
    facts.push({
      name: "limits",
      text: `${formatNumber(low, "°")} to ${formatNumber(high, "°")}`,
      full: `${frame.limits_rad.join(" to ")} rad`,
    });
  }
  const signal =
    frame.signal === null ? undefined : scene.signals.get(frame.signal);
  if (signal !== undefined) facts.push(plain("signal", signal));
  return facts;
}

/** The facts of a part of the scene of a tab: its kind, its frame, its flaps. A flap shows the
 *  text of its signal in the tab (`scene.signals`); a flap whose signal has no text there (a
 *  flap of a piece: no field gives its written signal) has no row. */
export function partFacts(
  part: ScenePart,
  scene: Pick<TabScene, "signals">,
): Fact[] {
  const facts = [{ name: "kind", text: part.kind, full: part.kind }];
  // a part of a piece with no written frame has an empty frame: no row (tab_scene.ts)
  if (part.frame !== "")
    facts.push({ name: "frame", text: part.frame, full: part.frame });
  for (const flap of part.flaps) {
    const signal = scene.signals.get(flap.signal);
    if (signal === undefined) continue;
    const text = `${signal}, eta ${flap.eta.map((v) => formatNumber(v)).join(" to ")}`;
    facts.push({ name: "flap", text, full: text });
  }
  return facts;
}

/** The facts of a reference: its file and its notes, or the message of its error. Its groups
 *  are a group of the card of their own (each with a switch). */
export function referenceFacts(message: ReferenceMessage): Fact[] {
  const plain = (name: string, text: string): Fact => ({
    name,
    text,
    full: text,
  });
  const facts = [plain("file", message.file)];
  if ("error" in message) {
    facts.push(plain("error", message.error.message));
    return facts;
  }
  for (const note of message.notes) facts.push(plain("note", note));
  return facts;
}

/** The facts of `facts` that no key row of the thing shows: a fact with the name and the text
 *  of a key (`kind strut`) goes; a fact with the name of a key and another text stays (the
 *  frame `aft_rake_port` of a copy beside the key `frame aft_rake`). */
export function newFacts(
  facts: readonly Fact[],
  keys: readonly ThingKey[],
): Fact[] {
  return facts.filter(
    (fact) =>
      !keys.some((k) => k.key === fact.name && (k.text ?? "") === fact.text),
  );
}

/** The word of the chip of an origin of the server: `source` (a value read from a file) is
 *  `file`; the other words stay. */
function originWord(origin: string): string | null {
  if (origin === "") return null;
  return origin === "source" ? "file" : origin;
}

/** The keys of a thing as rows: the origin as the word of its chip; a formula has its
 *  result. */
export function keyRows(keys: readonly (ThingKey | PieceValue)[]): KeyRow[] {
  return keys.map((k) => ({
    key: k.key,
    text: k.text ?? "",
    origin: originWord(k.origin),
    result:
      k.origin === "formula" && k.result !== null
        ? formatNumber(k.result)
        : null,
    place: "line" in k ? `${k.file}:${k.line}` : null,
    replaces: "replaces" in k ? k.replaces : null,
  }));
}

/** The named steps of a key: a step of digits is an index of a list (`at_m.0` is one value of
 *  the key `at_m`), not a step of a map. */
function namedSteps(key: string): string[] {
  return key.split(".").filter((step) => !/^\d+$/.test(step));
}

/**
 * The keys of a thing in groups, in the order of the keys of the server (a group is where its
 * first key is). A key with one named step goes to `Keys`. A key with two goes to the group of
 * its first step (`from.source` to `from`, `joint.axis.0` to `joint`). A key with three or
 * more is in a map of named maps: it goes to the group of its first two steps, with the second
 * as its title (`flaps.port_half.servo` to `flaps.port_half`, title `port_half`: one group for
 * each flap; its id is the place inside that the flap row of the tree gives).
 */
export function groupsOf(thing: Thing): Group[] {
  const groups = new Map<string, Group>();
  for (const row of keyRows(thing.keys)) {
    const steps = namedSteps(row.key);
    const [id, title] =
      steps.length <= 1
        ? [KEYS_GROUP, "Keys"]
        : steps.length === 2
          ? [steps[0], steps[0]]
          : [`${steps[0]}.${steps[1]}`, steps[1]];
    let group = groups.get(id);
    if (group === undefined) {
      group = { id, title, rows: [] };
      groups.set(id, group);
    }
    group.rows.push(row);
  }
  return [...groups.values()];
}

/** The key `key` as the file writes it in the group `group`: without the steps of the group
 *  (`servo` in the group `flaps.port_half`). */
export function shortKey(group: Group, key: string): string {
  if (group.id === KEYS_GROUP) return key;
  const head = `${group.id}.`;
  return key.startsWith(head) ? key.slice(head.length) : key;
}

/** The rows of `checks` of the thing `thing`: its gate rows and its measures, in their
 *  order. */
export function checksOf(craft: CraftMessage, thing: string): Check[] {
  return craft.checks.filter((check) => check.thing === thing);
}

/** The rows of `checks` of the gate `gate`: one for each part, in their order. */
export function rowsOfGate(craft: CraftMessage, gate: string): Check[] {
  return craft.checks.filter((check) => check.name === gate);
}

/** The text of the key `key` of `thing`, or null. */
function keyText(thing: Thing, key: string): string | null {
  return thing.keys.find((k) => k.key === key)?.text ?? null;
}

/**
 * The things made from the source of a source row. `source` is the place inside that the row
 * gives, `<piece>/<name>` (`''` for the top file: `/front`). The things are those of that
 * piece (or of the top file) whose key `from.source` has the text `<name>`, in the order of
 * `things`.
 */
export function madeFrom(
  things: Readonly<Record<string, Thing>>,
  source: string,
): string[] {
  const cut = source.indexOf("/");
  if (cut < 0) return [];
  const piece = source.slice(0, cut) === "" ? null : source.slice(0, cut);
  const name = source.slice(cut + 1);
  return Object.entries(things)
    .filter(
      ([, thing]) =>
        thing.piece === piece && keyText(thing, "from.source") === name,
    )
    .map(([key]) => key);
}

/** The frame of the thing `key`: the frame of the scene (a part, a propeller), else the key
 *  `frame` of a thing that is not a copy. The key of a copy names the frame of its piece
 *  (`rake`), not the frame of the copy (`rake_port`): with no scene it has none. */
function frameOf(
  craft: CraftMessage,
  scene: TabScene | null,
  key: string,
): string | null {
  const drawn =
    scene?.parts.find((p) => p.name === key)?.frame ??
    scene?.propellers.find((p) => p.name === key)?.frame;
  if (drawn !== undefined) return drawn;
  const thing = craft.things[key];
  if (thing === undefined || thing.copy !== null) return null;
  return keyText(thing, "frame");
}

/**
 * The table of the group `group` (a key of the tree): each thing of its rows, at any depth,
 * one time, in the order of the tree. A row with a place inside (a flap) and a second row of
 * the same thing (a CAD group of a reference) are not things of their own. The kind is the
 * kind of the row (its icon); the mark is the mark of the server.
 */
export function tableOfGroup(
  tree: readonly TreeNode[],
  craft: CraftMessage,
  scene: TabScene | null,
  group: string,
): TableRow[] {
  const top = firstNode(tree, (n) => n.group === group && n.inside === null);
  if (top === null) return [];
  const seen = new Set<string>();
  const rows: TableRow[] = [];
  const walk = (nodes: readonly TreeNode[]) => {
    for (const node of nodes) {
      const thing = node.thing;
      if (thing !== null && node.inside === null && !seen.has(thing)) {
        seen.add(thing);
        rows.push({
          id: node.id,
          name: node.label,
          kind: node.icon,
          frame: frameOf(craft, scene, thing),
          mark: node.mark,
        });
      }
      walk(node.children);
    }
  };
  walk(top.children);
  return rows;
}

/** The link to the row of the thing `thing` itself (not of a place inside it), or null. */
function linkOf(tree: readonly TreeNode[], thing: string): Link | null {
  const row = firstNode(tree, (n) => n.thing === thing && n.inside === null);
  return row === null ? null : { id: row.id, name: row.label, kind: row.icon };
}

/**
 * What the servo `servo` drives (design 8: "what it drives, as links"), from the scene: the
 * frames whose signal it drives, then the parts with a flap whose signal it drives (the scene
 * names no flap: the link goes to the row of the foil). Each as a link to its row of the tree;
 * a thing with no row is left out. Empty for a thing that drives nothing, or with no scene.
 */
export function drivesOf(
  tree: readonly TreeNode[],
  scene: TabScene | null,
  servo: string,
): Link[] {
  const things = [
    ...drivenFrames(scene, servo).flatMap(
      (frame) => thingOfFrame(scene, frame) ?? [],
    ),
    ...drivenParts(scene, servo),
  ];
  return things.flatMap((thing) => linkOf(tree, thing) ?? []);
}

/** The owner of the place `inside` of the thing `thing` (a flap of its foil), for the line
 *  `flap of front_foil`: the link to the row of the thing, with the kind of the row of the
 *  PLACE (`flap`). Null with no place, or when the tree has no row of the place or of the
 *  thing. */
export function ownerOf(
  tree: readonly TreeNode[],
  thing: string,
  inside: string | null,
): Link | null {
  if (inside === null) return null;
  const place = firstNode(
    tree,
    (n) => n.thing === thing && n.inside === inside,
  );
  const owner = linkOf(tree, thing);
  if (place === null || owner === null) return null;
  return { ...owner, kind: place.icon };
}

/**
 * The mass items on the frame of the part `part` (design 13.3: "the panel of a part lists the
 * mass items on the frame of that part"), from the scene: the point masses whose frame is the
 * frame of the part in the scene (mass.ts `massOn`). Each as a link to its row of the tree; an
 * item with no row is left out. Empty for a thing that is not a part of the scene, or with no
 * scene.
 */
export function massOf(
  tree: readonly TreeNode[],
  scene: TabScene | null,
  part: string,
): Link[] {
  const frame = scene?.parts.find((p) => p.name === part)?.frame;
  if (frame === undefined) return [];
  return massOn(scene, frame).flatMap((row) => linkOf(tree, row.thing) ?? []);
}
