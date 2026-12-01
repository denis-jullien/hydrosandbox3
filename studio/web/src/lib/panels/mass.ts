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
  type PieceScene,
  type SceneMessage,
  type Thing,
  type TreeNode,
  type Vector3,
} from "#lib/link/protocol.ts";
import { rootFrame } from "#lib/view/sets.ts";
import { firstNode } from "./tree.ts";

/** An item of the ledger: the id of its row in the tree (null for a row of `massOn`, which
 *  comes from the scene), its thing (the key in `craft.things`), the label of its row, its
 *  kind (the icon of its row, as the server sends it), its mass, its place (the centre of
 *  gravity of the body, the place of a point mass) and the frame that moves it. */
export type LedgerRow = {
  id: string | null;
  thing: string;
  label: string;
  kind: string;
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

/** The words of a point mass in the cards of the body, of a point mass and of the group Mass
 *  (design 13.3). */
export const POINT_MASS_NOTE = "A point mass has no inertia of its own.";

/** The item of the ledger for the thing `thing` with its numbers from the point mass of that
 *  name in the scene. With no scene, or a scene that does not have it, the item has no
 *  number. */
function pointRow(
  scene: SceneMessage | null,
  id: string | null,
  thing: string,
  label: string,
  kind: string,
): LedgerRow {
  const point = scene?.point_masses.find((m) => m.name === thing);
  return {
    id,
    thing,
    label,
    kind,
    mass_kg: point?.mass_kg ?? null,
    at_m: point?.position_m ?? null,
    frame: point?.frame ?? null,
  };
}

/**
 * The ledger of the group Mass. `rows`: the rows of the group in the tree (`massRows`). Each
 * row with a thing is an item, with the icon of its row as its kind: the body (the thing
 * `BODY`) with the mass and the centre of gravity of `scene.mass.body`, another item with its
 * row of `scene.point_masses` (found by name). The total is `scene.mass.total`. With no
 * scene: the items have no number and there is no total.
 */
export function ledgerOf(
  scene: SceneMessage | null,
  rows: readonly TreeNode[],
): Ledger {
  const items = rows.flatMap((row): LedgerRow[] => {
    if (row.thing === null || row.inside !== null) return [];
    if (row.thing !== BODY)
      return [pointRow(scene, row.id, row.thing, row.label, row.icon)];
    const body = scene?.mass.body;
    return [
      {
        id: row.id,
        thing: row.thing,
        label: row.label,
        kind: row.icon,
        mass_kg: body?.mass_kg ?? null,
        at_m: body?.cg_m ?? null,
        frame: scene === null ? null : rootFrame(scene),
      },
    ];
  });
  return { items, total: scene?.mass.total ?? null };
}

/**
 * The ledger of the group Mass of a piece tab: one item for each point mass of the rows of the
 * group (`massRows` of the tree of the piece), with its numbers from the point mass of the
 * scene of the piece (`scene.pieces[use]`, in the axes of the piece) whose name is the written
 * name of its thing (`things[...].written`). No total: the totals are those of the craft.
 */
export function pieceLedger(
  scene: Pick<PieceScene, "point_masses"> | null,
  rows: readonly TreeNode[],
  things: Readonly<Record<string, Pick<Thing, "written">>>,
): Ledger {
  const items = rows.flatMap((row): LedgerRow[] => {
    if (row.thing === null || row.inside !== null) return [];
    const written = things[row.thing]?.written ?? null;
    const point = scene?.point_masses.find((m) => m.name === written);
    return [
      {
        id: row.id,
        thing: row.thing,
        label: row.label,
        kind: row.icon,
        mass_kg: point?.mass_kg ?? null,
        at_m: point?.position_m ?? null,
        frame: point?.frame ?? null,
      },
    ];
  });
  return { items, total: null };
}

/** True when the ledger has one point mass or more: the card of Mass then says
 *  `POINT_MASS_NOTE`. */
export function hasPointMass(ledger: Ledger): boolean {
  return ledger.items.some((row) => row.kind === "point_mass");
}

/** The totals of the craft for the card of the thing `thing`, an item of the ledger: the
 *  totals (null with no scene), and true when the item is a point mass (its card then says
 *  `POINT_MASS_NOTE`). Null when `thing` is not an item of the ledger. */
export function thingTotals(
  ledger: Ledger,
  thing: string,
): { total: LedgerTotal | null; point: boolean } | null {
  const item = ledger.items.find((row) => row.thing === thing);
  return item === undefined
    ? null
    : { total: ledger.total, point: item.kind === "point_mass" };
}

/** The point masses that the frame `frame` moves, in the order of the scene (the group "Mass
 *  on its frame" of the card of a part). None with no scene. */
export function massOn(scene: SceneMessage | null, frame: string): LedgerRow[] {
  return (scene?.point_masses ?? [])
    .filter((m) => m.frame === frame)
    .map((m) => pointRow(scene, null, m.name, m.name, "point_mass"));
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

/** The decimals that give `value` four significant digits: none for 1000 or more. */
function decimalsOf(value: number): number {
  if (value === 0) return 0;
  return Math.max(0, 3 - Math.floor(Math.log10(Math.abs(value))));
}

/** The scale of an inertia for the format of its terms: its largest term without its sign
 *  (0 when no term is finite); null with no inertia. It is not a number of the mass: no
 *  label shows it. */
export function inertiaScale(
  inertia: Matrix3 | null | undefined,
): number | null {
  if (inertia === null || inertia === undefined) return null;
  return Math.max(
    0,
    ...inertia.flat().map((v) => (Number.isFinite(v) ? Math.abs(v) : 0)),
  );
}

/** A term of an inertia in kg m2, with no unit (the label gives it): 4 significant digits in
 *  plain digits, never with an exponent. `scale`: the largest term of the matrix
 *  (`inertiaScale`); a term has at most two decimals more than the scale has with its 4
 *  digits, so a term that is zero within the precision of the matrix (the noise of a sum, such
 *  as 1e-17) shows as `0`. `–` for no number. */
export function inertiaText(
  value: number | null | undefined,
  scale: number | null | undefined,
): string {
  if (value === null || value === undefined || !Number.isFinite(value))
    return NO_NUMBER;
  if (scale === null || scale === undefined || !Number.isFinite(scale))
    return NO_NUMBER;
  const rounded = Number(value.toPrecision(4));
  const digits = Math.min(decimalsOf(rounded), decimalsOf(scale) + 2, 100);
  // toFixed gives an exponent from 1e21
  const text =
    Math.abs(rounded) >= 1e21
      ? BigInt(rounded).toString()
      : rounded.toFixed(digits);
  return /^-?0\.?0*$/.test(text) ? "0" : text;
}

/** The name of a row of the ledger for a screen reader: the item, then each number with its
 *  label (the heads of the columns are not read with a row). */
export function rowName(row: LedgerRow): string {
  const mass =
    row.mass_kg === null ? "no mass" : `mass ${massText(row.mass_kg)}`;
  const place =
    row.at_m === null
      ? "no place"
      : `place ${["x", "y", "z"].map((axis, k) => `${axis} ${metresText(row.at_m![k])}`).join(", ")} m`;
  const frame = row.frame === null ? "no frame" : `frame ${row.frame}`;
  return `${row.label}: ${mass}, ${place}, ${frame}`;
}
