// The content of the panel card as data (design 8 of the page redesign): the facts of a thing
// that the scene or a reference gives, its checks, the table of a group, the rows of a gate and
// the point masses on the frame of a part. The worker
// gives the rows of each thing, the rows of the tree and the checks; the page has no copy of
// their tables. The numbers are those of the messages (P13): the screen shows at most 6
// significant digits, with the unit; the full value is in the title.
// Body axes: +x forward, +y starboard, +z down, metres.
import type {
  Check,
  Mark,
  ReferenceMessage,
  SceneFrame,
  ScenePart,
  SolveMessage,
  TreeNode,
} from "#lib/link/protocol.ts";
import type { CraftScene } from "#lib/view/sets.ts";
import { massOn } from "./mass.ts";
import { firstNode } from "./tree.ts";

/** A fact: its name, its text on the screen, and its full value (the title on hover). */
export type Fact = { name: string; text: string; full: string };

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

/** The name of a thing on the screen when the page has no row and no label for it: its key
 *  with no prefix (protocol.ts, `CraftMessage`: `frames.rake` gives `rake`). */
export function displayName(thing: string): string {
  return thing.replace(/^(frames|references|flaps|actuators|files)\./, "");
}

/** The facts of a frame of the scene: its pivot and its axis in body axes, its signal. */
export function frameFacts(frame: SceneFrame): Fact[] {
  const axes = "body axes";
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
  if (frame.signal !== null) facts.push(plain("signal", frame.signal));
  return facts;
}

/** The facts of a part of the scene: its kind, its frame, its flaps (each with its signal). */
export function partFacts(part: ScenePart): Fact[] {
  const facts = [
    { name: "kind", text: part.kind, full: part.kind },
    { name: "frame", text: part.frame, full: part.frame },
  ];
  for (const flap of part.flaps) {
    const text = `${flap.signal}, eta ${flap.eta.map((v) => formatNumber(v)).join(" to ")}`;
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

/** The rows of `checks` of the thing `thing`: its gate rows and its measures, in their order.
 *  None before the `solve` message. */
export function checksOf(solve: SolveMessage | null, thing: string): Check[] {
  return (solve?.checks ?? []).filter((check) => check.thing === thing);
}

/** The rows of `checks` of the gate `gate`: one for each part, in their order. */
export function rowsOfGate(solve: SolveMessage | null, gate: string): Check[] {
  return (solve?.checks ?? []).filter((check) => check.name === gate);
}

/** The frame of the thing `key` in the scene: of a part, a propeller, a point mass or a
 *  radar; null for another thing or with no scene. */
function frameOf(scene: CraftScene | null, key: string): string | null {
  const named = (list: readonly { name: string; frame: string }[]) =>
    list.find((each) => each.name === key)?.frame;
  return (
    named(scene?.parts ?? []) ??
    named(scene?.propellers ?? []) ??
    named(scene?.point_masses ?? []) ??
    named(scene?.radars ?? []) ??
    null
  );
}

/**
 * The table of the group `group` (a key of the tree): each thing of its rows, at any depth,
 * one time, in the order of the tree. A row with a place inside (a flap) is not a thing of the
 * table. The kind is the kind of the row (its icon); the mark is the mark of the server.
 */
export function tableOfGroup(
  tree: readonly TreeNode[],
  scene: CraftScene | null,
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
          frame: frameOf(scene, thing),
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
 * The mass items on the frame of the part `part` (design 13.3: "the panel of a part lists the
 * mass items on the frame of that part"), from the scene: the point masses whose frame is the
 * frame of the part in the scene (mass.ts `massOn`). Each as a link to its row of the tree; an
 * item with no row is left out. Empty for a thing that is not a part of the scene, or with no
 * scene.
 */
export function massOf(
  tree: readonly TreeNode[],
  scene: CraftScene | null,
  part: string,
): Link[] {
  const frame = scene?.parts.find((p) => p.name === part)?.frame;
  if (frame === undefined) return [];
  return massOn(scene, frame).flatMap((row) => linkOf(tree, row.thing) ?? []);
}
