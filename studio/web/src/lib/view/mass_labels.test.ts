import { expect, test } from "vitest";
import { BODY } from "#lib/link/protocol.ts";
import { Layers } from "#lib/state/layers.svelte.ts";
import { recordedOf } from "#lib/testing/record.ts";
import { craftScene } from "./sets.ts";
import { labelPlace, labelTexts, LABEL_GAP_PX } from "./mass_labels.ts";
import { shownOf } from "./show.ts";

// the steps before the change of the mass by the parameters card: the body has its 12 kg
const scene = craftScene(recordedOf("small", "scene", 5));

test("the label of the total is its mass in the message; a point mass has a label only when it is selected", () => {
  const layers = new Layers();
  const texts = (selected: string[], shows = {}) => [
    ...labelTexts(scene, shownOf(scene, layers, shows, selected), selected),
  ];
  // nothing is shown: no label
  expect(texts([])).toEqual([]);
  // the group Mass: the total only
  expect(texts([], { mass: true })).toEqual([[BODY, "14.000 kg"]]);
  // a selected point mass: its mass; the total does not show
  expect(texts(["ballast"])).toEqual([["ballast", "2.000 kg"]]);
  // the layer on and a point mass selected: both
  layers.set("mass", true);
  expect(texts(["ballast"])).toEqual([
    [BODY, "14.000 kg"],
    ["ballast", "2.000 kg"],
  ]);
  // the page computes no number: the label is the number of the message
  const other = {
    ...scene,
    mass: { ...scene.mass!, total: { ...scene.mass!.total, mass_kg: 5 } },
  };
  expect([...labelTexts(other, shownOf(other, layers, {}, []), [])]).toEqual([
    [BODY, "5.000 kg"],
  ]);
  // a radar and a propeller have no number beside them
  const minipoc = craftScene(recordedOf("minipoc", "scene"));
  expect([
    ...labelTexts(minipoc, shownOf(minipoc, layers, {}, ["prop_port"]), [
      "prop_port",
    ]).keys(),
  ]).toEqual([BODY]);
  expect(labelTexts(null, shownOf(null, layers), []).size).toBe(0);
});

const WINDOW = { w: 1280, h: 800 };
const SIZE = { w: 80, h: 26 };

test("a label goes right of its mark, at its height; then left, under and over where a card or the edge of the window is in the way", () => {
  const at = { x: 700, y: 400 };
  const clear = 12;
  const right = labelPlace(at, clear, SIZE, WINDOW, []);
  expect(right).toEqual({ x: 700 + clear + LABEL_GAP_PX, y: 400 - 13 });
  // a card at the right: the label goes left
  const card = { x: 750, y: 100, w: 400, h: 600 };
  expect(labelPlace(at, clear, SIZE, WINDOW, [card])).toEqual({
    x: 700 - clear - LABEL_GAP_PX - SIZE.w,
    y: 400 - 13,
  });
  // cards at the right and at the left: under the mark
  const left = { x: 0, y: 100, w: 650, h: 600 };
  expect(labelPlace(at, clear, SIZE, WINDOW, [card, left])).toEqual({
    x: 700 - SIZE.w / 2,
    y: 400 + clear + LABEL_GAP_PX,
  });
  // and a bar under it: over the mark
  const bar = { x: 0, y: 420, w: 1280, h: 380 };
  expect(labelPlace(at, clear, SIZE, WINDOW, [card, left, bar])).toEqual({
    x: 700 - SIZE.w / 2,
    y: 400 - clear - LABEL_GAP_PX - SIZE.h,
  });
  // the right edge of the window: left
  expect(labelPlace({ x: 1250, y: 400 }, clear, SIZE, WINDOW, [])).toEqual({
    x: 1250 - clear - LABEL_GAP_PX - SIZE.w,
    y: 400 - 13,
  });
});

test("a label does not lie on another mark of its thing (the hollow disc of the body beside the disc of the total); a mark that is on its own mark does not hide the label", () => {
  const at = { x: 700, y: 400 };
  const clear = 11.5;
  // the hollow disc of the body, 30 px right of the disc of the total: the label goes left
  const beside = { x: 722.5, y: 392.5, w: 15, h: 15 };
  expect(labelPlace(at, clear, SIZE, WINDOW, [], [beside])).toEqual({
    x: 700 - clear - LABEL_GAP_PX - SIZE.w,
    y: 400 - 13,
  });
  // 30 px left of it: the label stays at the right
  const left = { x: 662.5, y: 392.5, w: 15, h: 15 };
  expect(labelPlace(at, clear, SIZE, WINDOW, [], [left])).toEqual({
    x: 700 + clear + LABEL_GAP_PX,
    y: 400 - 13,
  });
  // under the disc of the total (5 px from its centre, the view is zoomed out): the label
  // shows, at the right
  const under = { x: 697.5, y: 392.5, w: 15, h: 15 };
  expect(labelPlace(at, clear, SIZE, WINDOW, [], [under])).toEqual({
    x: 700 + clear + LABEL_GAP_PX,
    y: 400 - 13,
  });
});

test("a label never lies on a card: with no free side, or with its mark under a card or out of the window, there is no label", () => {
  const at = { x: 700, y: 400 };
  const all = { x: 0, y: 0, w: 1280, h: 800 };
  expect(labelPlace(at, 12, SIZE, WINDOW, [all])).toBeNull(); // the mark is under a card
  const ring = [
    { x: 715, y: 0, w: 565, h: 800 },
    { x: 0, y: 0, w: 685, h: 800 },
    { x: 0, y: 415, w: 1280, h: 385 },
    { x: 0, y: 0, w: 1280, h: 385 },
  ];
  expect(labelPlace(at, 12, SIZE, WINDOW, ring)).toBeNull();
  expect(labelPlace({ x: -5, y: 400 }, 12, SIZE, WINDOW, [])).toBeNull();
  expect(labelPlace({ x: 700, y: 900 }, 12, SIZE, WINDOW, [])).toBeNull();
});
