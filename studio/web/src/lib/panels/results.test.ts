import { expect, test } from "vitest";
import type {
  CraftMessage,
  ResultsMessage,
  StatusLine,
} from "#lib/link/protocol.ts";
import {
  isResultsGroup,
  lineOf,
  panelRows,
  resultRows,
  resultsOf,
} from "./results.ts";

const TRIM: StatusLine = {
  kind: "trim",
  label: "trim 6 m/s",
  key: "0123456789abcdef",
  state: "out of date",
  changed: ["mass", "platform"],
  older: 2,
  made_at: "2026-12-05T10:00:00Z",
};

const CURRENT: StatusLine = {
  ...TRIM,
  kind: "linear_model",
  label: "linear model of trim 6 m/s",
  state: "current",
  changed: [],
  older: 0,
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
    "results/1",
  );
  expect(rows.length).toBe(6);
  expect(rows.at(-1)).toEqual({ label: "no device", text: "no CUDA device" });
  expect(panelRows(results(3), "results/1")).toEqual(resultRows(TRIM));
});

test("a row of RESULTS selects the line of its index; another group or a list that is not there has no line", () => {
  expect(isResultsGroup("results/0")).toBe(true);
  expect(isResultsGroup("results")).toBe(false);
  expect(isResultsGroup("mesh")).toBe(false);
  expect(lineOf(results(3), "results/0")).toEqual(CURRENT);
  expect(lineOf(results(3), "results/2")).toBeNull();
  expect(lineOf(results(3), "results/x")).toBeNull();
  expect(lineOf(results(3), "mesh")).toBeNull();
  expect(lineOf(null, "results/0")).toBeNull();
  expect(
    lineOf(results(3, { state: "failed", lines: [] }), "results/0"),
  ).toBeNull();
  expect(panelRows(null, "results/0")).toEqual([]);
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
