import { expect, test } from "vitest";
import type {
  CraftError,
  ReferenceFailed,
  ReferenceMessage,
  TreeNode,
} from "#lib/link/protocol.ts";
import type { ReferenceData } from "#lib/link/session.svelte.ts";
import { findNode } from "#lib/panels/tree.ts";
import { recordedCraft, textOf } from "#lib/testing/crafts.ts";
import { faultOfNode, firstErrorOf, referenceFault } from "./faults.ts";

const mistake = recordedCraft("mistake_key");
const minipoc = recordedCraft("minipoc");

/** A copy of `nodes` with `change` on each node, at any depth. */
const mapped = (
  nodes: TreeNode[],
  change: (n: TreeNode) => TreeNode,
): TreeNode[] =>
  nodes.map((n) => change({ ...n, children: mapped(n.children, change) }));

test("the group of an error comes from the server: the record has the field", () => {
  expect(mistake.craft.errors.map((e) => e.group)).toEqual(["parts"]);
  expect(mistake.craft.errors.every((e) => !("step" in e))).toBe(true);
});

test("the first error of a group is the error at the index of its node, with its file and its offset", () => {
  const { errors, tree } = mistake.craft;
  const files = mistake.session.files;
  const parts = findNode(tree, "parts")!;
  expect(parts.error).toBe(0); // the server gives the index
  const found = firstErrorOf(parts, errors, files);
  expect(found).not.toBe(null);
  expect(found!.error.kind).toBe("UnknownKey");
  expect(found!.file).toBe("mistake_key.yaml");
  expect(found!.line).toBe(8);
  const text = textOf(mistake, "mistake_key.yaml");
  expect(text.slice(found!.offset!).startsWith("symetric: true")).toBe(true);
  // a group with no error
  const values = findNode(tree, "values")!;
  expect(values.error).toBe(null);
  expect(firstErrorOf(values, errors, files)).toBe(null);
  // a group whose mark is not a fault has no first error (the page reads the mark)
  expect(firstErrorOf({ ...parts, mark: "checked" }, errors, files)).toBe(null);
  // an index of no error: none
  expect(firstErrorOf({ ...parts, error: 1 }, errors, files)).toBe(null);
  // an error in a file that the session does not have: no offset
  const away = [{ ...errors[0], file: "gone.yaml" }];
  expect(firstErrorOf(parts, away, files)).toMatchObject({
    file: "gone.yaml",
    offset: null,
  });
});

test("a group of a piece tree gives the error that the server names on its node, and null (not another error) when it names none", () => {
  // I1 of the final review: the ids of a piece tree have the prefix `piece/<use>/`, and the
  // group of an error is an id of the craft tree; the node carries the index of its error
  const { craft, session } = mistake;
  const files = session.files;
  const whole: CraftError = { ...craft.errors[0], path: [], group: null };
  const rudder: CraftError = {
    kind: "InvalidCraft",
    message: "parts.rudder.kind: a test error",
    file: "aft.yaml",
    line: 26,
    column: 5,
    path: ["parts", "rudder", "kind"],
    group: "parts",
  };
  const errors = [whole, rudder];
  const aft = craft.pieces.find((p) => p.use === "aft")!;
  const tree = mapped(aft.tree, (n) =>
    n.id === "piece/aft/parts"
      ? { ...n, state: "error" as const, mark: "fault" as const, error: 1 }
      : n.id === "piece/aft/joints"
        ? { ...n, mark: "fault" as const, error: null } // a fault of its rows
        : n,
  );
  const at = (id: string) =>
    faultOfNode(findNode(tree, id)!, { ...craft, errors }, new Map(), files);
  const found = at("piece/aft/parts");
  expect(found).toMatchObject({ file: "aft.yaml", line: 26 });
  expect(found!.error).toBe(rudder);
  expect(found!.offset).not.toBe(null); // aft.yaml is a file of the session
  // a group whose fault is not an error of the text: none, not the error of the whole file
  expect(at("piece/aft/joints")).toBe(null);
});

/** The references of the MiniPOC with `lifting_surfaces` failed to read. */
function failed(): ReadonlyMap<string, ReferenceData> {
  const message: ReferenceFailed = {
    type: "reference",
    t_s: 0,
    name: "lifting_surfaces",
    file: "assets/minipoc_surfaces_and_points.stp",
    error: {
      kind: "ReferenceRead",
      message: "the STEP file has no shell",
      file: "assets/minipoc_surfaces_and_points.stp",
      line: null,
      column: null,
    },
    marks: { "references/lifting_surfaces": "fault", references: "fault" },
  };
  return new Map([
    ["lifting_surfaces", { message, arrays: null, current: true }],
  ]);
}

test("a reference that failed to read: its error at the line of its key", () => {
  const { things, places } = minipoc.craft;
  const files = minipoc.session.files;
  const fault = referenceFault(
    "lifting_surfaces",
    failed(),
    things,
    places,
    files,
  );
  expect(fault).toMatchObject({
    file: "minipoc.yaml",
    line: 134,
    error: {
      kind: "ReferenceRead",
      message: "the STEP file has no shell",
      path: ["references", "lifting_surfaces"],
      group: "references",
    },
  });
  const text = textOf(minipoc, "minipoc.yaml");
  expect(text.slice(fault!.offset!).startsWith("lifting_surfaces:")).toBe(true);
  // a reference that was read has no fault
  const read = new Map([
    [
      "hull",
      {
        message: { type: "reference", name: "hull" } as ReferenceMessage,
        arrays: null,
        current: true,
      },
    ],
  ]);
  expect(referenceFault("hull", read, things, places, files)).toBe(null);
  expect(referenceFault("none", failed(), things, places, files)).toBe(null);
});

test("the fault of a node: a group with an error of the craft, else of a failed reference; a failed reference node", () => {
  const { craft, session } = minipoc;
  const references = failed();
  const group = (mark: TreeNode["mark"]): TreeNode => ({
    ...findNode(craft.tree, "references")!,
    mark,
  });
  const tree = mapped(craft.tree, (n) =>
    n.id === "references" ? group("fault") : n,
  );
  const node = findNode(tree, "references")!;
  expect(node.icon).toBe("group");
  const at = (n: TreeNode, errors: CraftError[] = []) =>
    faultOfNode(n, { ...craft, errors }, references, session.files);
  // the group References: no error of the craft, so its failed reference
  expect(at(node)?.error.kind).toBe("ReferenceRead");
  // an error of the craft of that step (the server gives the node its index) comes first
  const own: CraftError = {
    kind: "MissingFile",
    message: "no file",
    file: "minipoc.yaml",
    line: 135,
    column: 11,
    path: ["references", "lifting_surfaces", "file"],
    group: "references",
  };
  expect(at({ ...node, error: 0 }, [own])?.error.kind).toBe("MissingFile");
  // the node of the failed reference (the server gives it the mark fault in the marks of its
  // reference message)
  const file: TreeNode = {
    ...findNode(tree, "references/lifting_surfaces")!,
    mark: "fault",
  };
  expect(file.icon).toBe("reference");
  expect(at(file)?.line).toBe(134);
  // a group and a node with no fault, a row that is not a reference: none
  expect(at(group("checked"))).toBe(null);
  expect(at(group(null))).toBe(null);
  expect(at({ ...file, mark: null })).toBe(null);
  const part = findNode(tree, "parts/front_foil")!;
  expect(at({ ...part, mark: "fault" }, [own])).toBe(null);
});
