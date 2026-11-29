// The facts of the selected thing as words (design 9.2): its place in the text, its keys, the
// facts of a part, a frame or a reference. The numbers are those of the messages (P13): the
// screen shows at most 6 significant digits, with the unit; the full value is in the title.
// Body axes: +x forward, +y starboard, +z down, metres.
import type {
  Place,
  ReferenceMessage,
  SceneFrame,
  ScenePart,
  Thing,
  ThingKey,
} from "#lib/link/protocol.ts";

/** A fact: its name, its text on the screen, and its full value (the title on hover). */
export type Fact = { name: string; text: string; full: string };

/** A key of a thing as a row: `mark` says a value that is not typed (`default`, `formula`,
 *  `source`), or null. */
export type KeyRow = { key: string; text: string; mark: string | null };

/** The significant digits on the screen. */
const DIGITS = 6;

/**
 * The place of the key of `thing` in the text: the place whose path is the key of the thing
 * and whose piece is its piece (a copy of a mirrored piece has the place of the piece). Null
 * when the text has no place for it. Task 10 extends this lookup.
 */
export function placeOf(places: readonly Place[], thing: Thing): Place | null {
  const same = (
    a: readonly (string | number)[],
    b: readonly (string | number)[],
  ) => a.length === b.length && a.every((v, k) => v === b[k]);
  return (
    places.find(
      (place) => place.piece === thing.piece && same(place.path, thing.key),
    ) ?? null
  );
}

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

/** The name of a thing on the screen: a frame and a reference without their prefix. */
export function displayName(thing: string): string {
  return thing.replace(/^(frames|references)\./, "");
}

/** The facts of a frame of the scene. */
export function frameFacts(frame: SceneFrame): Fact[] {
  const plain = (name: string, text: string): Fact => ({
    name,
    text,
    full: text,
  });
  const facts = [
    plain("parent", frame.parent ?? "none"),
    plain("kind", frame.kind ?? "no joint"),
    {
      name: "pivot x, y, z (m, body axes)",
      text: frame.pivot.map((v) => formatNumber(v)).join(", "),
      full: `${frame.pivot.join(", ")} (m, body axes)`,
    },
  ];
  if (frame.axis) {
    facts.push({
      name: "axis x, y, z (body axes)",
      text: frame.axis.map((v) => formatNumber(v)).join(", "),
      full: `${frame.axis.join(", ")} (unit vector, body axes)`,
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
  if (frame.signal) facts.push(plain("signal", frame.signal));
  return facts;
}

/** The facts of a part of the scene: its kind, its frame, its flaps. */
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

/** The facts of a reference: its file, its notes, its groups with their triangles, or the
 *  message of its error. */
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
  for (const group of message.groups) {
    const layer =
      group.layer.length > 0 ? `, layer ${group.layer.join(" / ")}` : "";
    facts.push(
      plain("group", `${group.name}: ${group.count} triangles${layer}`),
    );
  }
  return facts;
}

/** The keys of a thing as rows: a default is marked `default`; a formula shows its result. */
export function keyRows(keys: readonly ThingKey[]): KeyRow[] {
  return keys.map((k) => {
    const text = k.text ?? "";
    if (k.origin === "formula" && k.result !== null) {
      return {
        key: k.key,
        text: `${text} = ${formatNumber(k.result)}`,
        mark: "formula",
      };
    }
    return { key: k.key, text, mark: k.origin === "typed" ? null : k.origin };
  });
}
