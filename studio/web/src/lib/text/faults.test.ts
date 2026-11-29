import { expect, test } from "vitest";
import type {
  CraftError,
  ReferenceFailed,
  ReferenceMessage,
  TreeNode,
} from "#lib/link/protocol.ts";
import type { ReferenceData } from "#lib/link/session.svelte.ts";
import { recordedCraft, textOf } from "#lib/testing/crafts.ts";
import { faultOfNode, firstErrorOf, referenceFault } from "./faults.ts";

const mistake = recordedCraft("mistake_key");
const minipoc = recordedCraft("minipoc");

test("the step of an error comes from the server: the record has the field", () => {
  expect(mistake.craft.errors.map((e) => e.step)).toEqual(["Parts"]);
});

test("the first error of a step gives its file and its offset", () => {
  const { errors, tree } = mistake.craft;
  const files = mistake.session.files;
  const found = firstErrorOf("parts", errors, tree, files);
  expect(found).not.toBe(null);
  expect(found!.error.kind).toBe("UnknownKey");
  expect(found!.file).toBe("mistake_key.yaml");
  expect(found!.line).toBe(8);
  const text = textOf(mistake, "mistake_key.yaml");
  expect(text.slice(found!.offset!).startsWith("symetric: true")).toBe(true);
  // a step with no error
  expect(firstErrorOf("values", errors, tree, files)).toBe(null);
  // an error of no one step (a whole file) belongs to each step in error
  const whole: CraftError[] = [{ ...errors[0], step: null }];
  expect(firstErrorOf("parts", whole, tree, files)?.line).toBe(8);
  // an error of another step is not the error of Parts
  const other: CraftError[] = [{ ...errors[0], step: "Values" }];
  expect(firstErrorOf("parts", other, tree, files)).toBe(null);
  // an error in a file that the session does not have: no offset
  const away = [{ ...errors[0], file: "gone.yaml" }];
  expect(firstErrorOf("parts", away, tree, files)).toMatchObject({
    file: "gone.yaml",
    offset: null,
  });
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
      step: "References",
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

test("the fault of a node: a step with an error of the craft, else of a failed reference; a failed reference node", () => {
  const { craft, session } = minipoc;
  const references = failed();
  const step = (state: TreeNode["state"]): TreeNode => ({
    ...craft.tree.find((n) => n.id === "references")!,
    state,
  });
  const tree = craft.tree.map((n) =>
    n.id === "references" ? step("error") : n,
  );
  const node = tree.find((n) => n.id === "references")!;
  const at = (n: TreeNode, errors: CraftError[] = []) =>
    faultOfNode(n, tree, { ...craft, errors }, references, session.files);
  // the step References: no error of the craft, so its failed reference
  expect(at(node)?.error.kind).toBe("ReferenceRead");
  // an error of the craft of that step comes first
  const own: CraftError = {
    kind: "MissingFile",
    message: "no file",
    file: "minipoc.yaml",
    line: 135,
    column: 11,
    path: ["references", "lifting_surfaces", "file"],
    step: "References",
  };
  expect(at(node, [own])?.error.kind).toBe("MissingFile");
  // the node of the failed reference (the page gives it the state error)
  const file: TreeNode = {
    id: "references/lifting_surfaces",
    label: "lifting_surfaces",
    state: "error",
    count: null,
    note: null,
    thing: "references.lifting_surfaces",
    children: [],
  };
  expect(at(file)?.line).toBe(134);
  // a good step, a good node: none
  expect(at(step("good"))).toBe(null);
  expect(at({ ...file, state: "good" })).toBe(null);
});
