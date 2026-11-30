// The ledger of the group Mass (design 13.3 of the page redesign) as data: one row for the body
// and one for each point mass, then the totals of the craft. The rows of the tree give the
// items and their order; the scene gives the numbers. The page computes no mass, no centre of
// gravity and no inertia: the totals are the numbers of the `scene` message (`mass.total`),
// never a sum made here. A number that the message does not give (no scene, an item that the
// scene does not have, a number that is not finite) is null, and shows as `–`.
// Body axes: +x forward, +y starboard, +z down, metres. The totals are at zero joint angles.
import {
  BODY,
  GROUP,
  type Matrix3,
  type SceneMessage,
  type TreeNode,
  type Vector3,
} from "#lib/link/protocol.ts";
import { firstNode } from "./tree.ts";

/** An item of the ledger: its thing (the key in `craft.things`), the label of its row, its
 *  kind, its mass, its place (the centre of gravity of the body, the place of a point mass)
 *  and the frame that moves it. */
export type LedgerRow = {
  thing: string;
  label: string;
  kind: "body" | "point_mass";
  mass_kg: number | null;
  at_m: Vector3 | null;
  frame: string | null;
};

/** The totals of the craft, as the message gives them: the total mass, the total centre of
 *  gravity, the inertia about it, the principal axes (row `k` is the unit axis `k`) and the
 *  radius of gyration about each axis. */
export type LedgerTotal = {
  mass_kg: number | null;
  cg_m: Vector3 | null;
  inertia_cg_kgm2: Matrix3 | null;
  axes: Matrix3 | null;
  gyration_m: Vector3 | null;
};

/** The ledger: the items in the order of the tree, and the totals (null with no scene). */
export type Ledger = { items: LedgerRow[]; total: LedgerTotal | null };

/** The rows of the group Mass in the tree (the body first, then the point masses), or none. */
export function massRows(tree: readonly TreeNode[]): TreeNode[] {
  return (
    firstNode(tree, (n) => n.group === GROUP.mass && n.inside === null)
      ?.children ?? []
  );
}

/** The frame of the body: the root frame of the scene (the frame with no parent). */
function bodyFrame(scene: SceneMessage): string | null {
  return scene.frames.find((f) => f.parent === null)?.name ?? null;
}

/** The row of the point mass `name` of the scene, or null when the scene does not have it. */
function pointRow(
  scene: SceneMessage | null,
  thing: string,
  label: string,
): LedgerRow {
  const point = scene?.point_masses.find((m) => m.name === thing);
  return {
    thing,
    label,
    kind: "point_mass",
    mass_kg: point?.mass_kg ?? null,
    at_m: point?.position_m ?? null,
    frame: point?.frame ?? null,
  };
}

/**
 * The ledger of the group Mass. `rows`: the rows of the group in the tree (`massRows`). Each
 * row with a thing is an item: the body (the thing `BODY`) with the mass and the centre of
 * gravity of `scene.mass.body`, a point mass with its row of `scene.point_masses` (found by
 * name). The total is `scene.mass.total`. With no scene: the items have no number and there
 * is no total.
 */
export function ledgerOf(
  scene: SceneMessage | null,
  rows: readonly TreeNode[],
): Ledger {
  const items = rows.flatMap((row): LedgerRow[] => {
    if (row.thing === null || row.inside !== null) return [];
    if (row.thing !== BODY) return [pointRow(scene, row.thing, row.label)];
    const body = scene?.mass.body;
    return [
      {
        thing: row.thing,
        label: row.label,
        kind: "body",
        mass_kg: body?.mass_kg ?? null,
        at_m: body?.cg_m ?? null,
        frame: scene === null ? null : bodyFrame(scene),
      },
    ];
  });
  return { items, total: scene?.mass.total ?? null };
}

/** The point masses that the frame `frame` moves, in the order of the scene (the group "Mass
 *  on its frame" of the card of a part). None with no scene. */
export function massOn(scene: SceneMessage | null, frame: string): LedgerRow[] {
  return (scene?.point_masses ?? [])
    .filter((m) => m.frame === frame)
    .map((m) => pointRow(scene, m.name, m.name));
}

/** The text of no number. */
export const NO_NUMBER = "–";

/** `value` with `digits` decimals, with no sign on a zero; `–` for no number. */
function fixed(value: number | null | undefined, digits: number): string {
  if (value === null || value === undefined || !Number.isFinite(value))
    return NO_NUMBER;
  const text = value.toFixed(digits);
  return /^-0\.?0*$/.test(text) ? text.slice(1) : text;
}

/** A mass: 3 decimals and the unit (`71.100 kg`); `–` for no number. */
export function massText(value: number | null | undefined): string {
  const text = fixed(value, 3);
  return text === NO_NUMBER ? text : `${text} kg`;
}

/** A length in metres (a place, a radius) or a part of a unit vector: 4 decimals, with no
 *  unit (the label gives it); `–` for no number. */
export function metresText(value: number | null | undefined): string {
  return fixed(value, 4);
}

/** A term of an inertia in kg m2: 4 significant digits, with no unit (the label gives it);
 *  `–` for no number. */
export function inertiaText(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value))
    return NO_NUMBER;
  const text = value.toPrecision(4);
  return /^-0\.?0*$/.test(text) ? text.slice(1) : text;
}
