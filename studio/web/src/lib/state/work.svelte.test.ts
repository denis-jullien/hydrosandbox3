import { flushSync } from "svelte";
import { expect, test } from "vitest";
import type { ErrorMessage } from "#lib/link/protocol.ts";
import { recordedOf } from "#lib/testing/record.ts";
import { Work, watchActs } from "./work.svelte.ts";

const craft = recordedOf("small", "craft");
const tree = recordedOf("small", "tree").nodes;

test("a new picture keeps the selection and the isolation of what it still has, and opens the rows of its tree", () => {
  const work = new Work();
  work.selection.select(["wing", "gone"], "tree");
  work.layers.isolate(["wing", "gone"]);
  work.take(craft, tree);
  expect(work.selection.things).toEqual(["wing"]);
  expect(work.layers.isolated).toEqual(["wing"]);
  expect(work.treeOpen.open.has("s/craft")).toBe(true);
  expect(work.treeOpen.open.has("foils")).toBe(true);
});

test("a selection that the next picture still has is kept as it is", () => {
  const work = new Work();
  work.take(craft, tree);
  work.selection.select(["wing"], "view");
  const things = work.selection.things;
  const acts = work.selection.acts;
  work.take(craft, tree);
  expect(work.selection.things).toBe(things);
  expect(work.selection.from).toBe("view");
  expect(work.selection.acts).toBe(acts);
});

test("a selection of a thing that the picture loses is cleared, and that is not an act of the person", () => {
  const work = new Work();
  work.selection.select(["gone"], "view");
  const acts = work.selection.acts;
  work.take(craft, tree);
  expect(work.selection.things).toEqual([]);
  expect(work.selection.empty).toBe(true);
  expect(work.selection.from).toBe(null);
  expect(work.selection.acts).toBe(acts);
});

test("watchActs calls its act at each select and each clear, not at the start and not for a new picture", () => {
  const work = new Work();
  const acts: string[][] = [];
  const stop = $effect.root(() => {
    watchActs(
      () => work.selection,
      (selection) => acts.push([...selection.things]),
    );
  });
  flushSync();
  expect(acts).toEqual([]);
  work.selection.select(["wing", "gone"], "view");
  flushSync();
  work.take(craft, tree); // drops `gone`: not an act
  flushSync();
  work.selection.clear();
  flushSync();
  expect(acts).toEqual([["wing", "gone"], []]);
  stop();
});

const failed = recordedOf("small", "error", 3);
const failedCode = recordedOf("small", "code", 3);
const picture = recordedOf("small", "picture", 3);

test("the code card is closed at the start; show opens it whole and asks for the line of the selection; close closes it", () => {
  const work = new Work();
  expect(work.code.open).toBe(false);
  expect(work.code.small).toBe(false);
  const asked = work.code.asked;
  work.code.small = true;
  work.code.show();
  expect(work.code.open).toBe(true);
  expect(work.code.small).toBe(false);
  expect(work.code.asked).toBe(asked + 1);
  expect(work.code.to).toBe("selection");
  work.code.close();
  expect(work.code.open).toBe(false);
});

test("an error on a line of the craft file opens the code card at the error one time: closed by the person, it stays closed for the same error", () => {
  const work = new Work();
  work.code.takeError(failed, failedCode);
  expect(work.code.open).toBe(true);
  expect(work.code.to).toBe("error");
  const asked = work.code.asked;
  work.code.close();
  // the same error in a later picture (the same save again): the card stays closed
  work.code.takeError({ ...failed, picture: failed.picture + 1 }, failedCode);
  expect(work.code.open).toBe(false);
  expect(work.code.asked).toBe(asked);
  // another error opens it again
  const other: ErrorMessage = { ...failed, line: 17, message: "another" };
  work.code.takeError(other, failedCode);
  expect(work.code.open).toBe(true);
  work.code.close();
  // a good picture after the error (its shape), then the error again: it opens the card again
  work.code.takeError(null, failedCode);
  work.code.takePicture({
    ...picture,
    picture: other.picture + 1,
    state: "shape",
  });
  expect(work.code.open).toBe(false);
  work.code.takeError({ ...other, picture: other.picture + 2 }, failedCode);
  expect(work.code.open).toBe(true);
});

test("a new link does not open again the code card that the person closed: the same error comes again with the held picture", () => {
  const work = new Work();
  work.code.takePicture({
    ...picture,
    picture: failed.picture,
    state: "failed",
  });
  work.code.takeError(failed, failedCode);
  expect(work.code.open).toBe(true);
  work.code.close();
  // the new link: the session message clears the error of the page, then the held messages
  // come again: the code, the failed picture, the same error
  work.code.takeError(null, failedCode);
  work.code.takePicture({
    ...picture,
    picture: failed.picture,
    state: "failed",
  });
  work.code.takeError(failed, failedCode);
  expect(work.code.open).toBe(false);
  // a picture that is not later, or that has no shape, keeps the error known
  work.code.takePicture({
    ...picture,
    picture: failed.picture,
    state: "complete",
  });
  work.code.takePicture({
    ...picture,
    picture: failed.picture + 1,
    state: "loading",
  });
  work.code.takeError(failed, failedCode);
  expect(work.code.open).toBe(false);
});

test("an error with no line in the craft file does not open the code card", () => {
  const work = new Work();
  const ended: ErrorMessage = {
    ...failed,
    kind: "WorkerEnded",
    file: null,
    line: null,
  };
  work.code.takeError(ended, failedCode);
  work.code.takeError({ ...failed, file: "other.py" }, failedCode);
  expect(work.code.open).toBe(false);
});
