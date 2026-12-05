import { expect, test } from "vitest";
import type {
  CraftMessage,
  ResultLine,
  ResultsMessage,
  TreeNode,
} from "#lib/link/protocol.ts";
import {
  isResultsGroup,
  lineOf,
  panelRows,
  resultRows,
  resultsOf,
  resultsRowOf,
} from "./results.ts";

const TRIM: ResultLine = {
  kind: "trim",
  label: "trim 6 m/s",
  key: "0123456789abcdef",
  state: "out of date",
  changed: ["mass", "platform"],
  older: 2,
  made_at: "2026-12-05T10:00:00Z",
  row: "results/aaaaaaaaaaaa",
};

const CURRENT: ResultLine = {
  ...TRIM,
  kind: "linear_model",
  label: "linear model of trim 6 m/s",
  state: "current",
  changed: [],
  older: 0,
  row: "results/bbbbbbbbbbbb",
};

function results(
  picture: number,
  given: Partial<ResultsMessage> = {},
): ResultsMessage {
  return {
    type: "results",
    picture,
    state: "listed",
    message: null,
    store: "/kept",
    code: "c",
    no_device: null,
    lines: [CURRENT, TRIM],
    t_s: 0,
    ...given,
  };
}

const craft = (picture: number) => ({ picture }) as CraftMessage;

test("the rows of a line give the kind, the label, the state with the names that changed, the time and the count of older results", () => {
  expect(resultRows(TRIM)).toEqual([
    { label: "kind", text: "trim" },
    { label: "label", text: "trim 6 m/s" },
    { label: "state", text: "out of date: mass, platform" },
    { label: "made (UTC)", text: "2026-12-05 10:00:00" },
    { label: "older results", text: "2" },
  ]);
  expect(resultRows(CURRENT).slice(0, 3)).toEqual([
    { label: "kind", text: "linear model" },
    { label: "label", text: "linear model of trim 6 m/s" },
    { label: "state", text: "current" },
  ]);
});

test("a results with no device gives one more row with its text", () => {
  const rows = panelRows(
    results(3, { no_device: "no CUDA device" }),
    "results/aaaaaaaaaaaa",
  );
  expect(rows.length).toBe(6);
  expect(rows.at(-1)).toEqual({ label: "no device", text: "no CUDA device" });
  expect(panelRows(results(3), "results/aaaaaaaaaaaa")).toEqual(
    resultRows(TRIM),
  );
});

test("a row of RESULTS selects the line of its key; another group or a list that is not there has no line", () => {
  expect(isResultsGroup("results/bbbbbbbbbbbb")).toBe(true);
  expect(isResultsGroup("results")).toBe(false);
  expect(isResultsGroup("mesh")).toBe(false);
  expect(lineOf(results(3), "results/bbbbbbbbbbbb")).toEqual(CURRENT);
  // a new result first in the list: the key still gives the same line
  expect(
    lineOf(
      results(3, {
        lines: [{ ...TRIM, row: "results/cccccccccccc" }, CURRENT],
      }),
      "results/bbbbbbbbbbbb",
    ),
  ).toEqual(CURRENT);
  expect(lineOf(results(3), "results/cccccccccccc")).toBeNull();
  expect(lineOf(results(3), "mesh")).toBeNull();
  expect(lineOf(null, "results/bbbbbbbbbbbb")).toBeNull();
  expect(
    lineOf(results(3, { state: "failed", lines: [] }), "results/bbbbbbbbbbbb"),
  ).toBeNull();
  expect(panelRows(null, "results/bbbbbbbbbbbb")).toEqual([]);
});

test("the results of an earlier picture or of an earlier link are not of the craft shown", () => {
  const now = results(3);
  expect(resultsOf({ craft: craft(3), craftOfThisLink: true }, now)).toBe(now);
  // the job of the picture shown did not end: the lines of picture 2 are not shown
  expect(
    resultsOf({ craft: craft(3), craftOfThisLink: true }, results(2)),
  ).toBeNull();
  expect(
    resultsOf({ craft: craft(3), craftOfThisLink: false }, now),
  ).toBeNull();
  expect(resultsOf({ craft: null, craftOfThisLink: false }, now)).toBeNull();
  expect(
    resultsOf({ craft: craft(3), craftOfThisLink: true }, null),
  ).toBeNull();
});

const treeNode = (
  id: string,
  group: string | null,
  note: string,
): TreeNode => ({
  id,
  label: id,
  state: "missing",
  count: null,
  note,
  thing: null,
  icon: "results",
  mark: "unchecked",
  inside: null,
  group,
  gate: null,
  built: false,
  shows: null,
  children: [],
});

test("a RESULTS selection with no row gets the row that says why there is no line", () => {
  const listed = [
    treeNode("s/results", null, ""),
    treeNode("results/aaaaaaaaaaaa", "results/aaaaaaaaaaaa", "current"),
  ];
  expect(resultsRowOf(listed, "results/aaaaaaaaaaaa")?.note).toBe("current");
  const stopped = [treeNode("results", null, "the job results was stopped")];
  expect(resultsRowOf(stopped, "results/aaaaaaaaaaaa")?.note).toBe(
    "the job results was stopped",
  );
  expect(resultsRowOf(stopped, "mesh")).toBeNull();
  expect(resultsRowOf(stopped, null)).toBeNull();
});
