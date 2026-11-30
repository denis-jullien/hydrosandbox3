import { expect, test } from "vitest";
import { dashArray, drawnShare, RING_SIGNS } from "./gyration.ts";

test("the three rings have three colours and three dashes: a full line, equal dashes, a long dash and a dot", () => {
  expect(new Set(RING_SIGNS.map((s) => s.token)).size).toBe(3);
  const [full, dashes, dashDot] = RING_SIGNS.map((s) => s.dash);
  expect(drawnShare(full)).toBe(1);
  expect(full.arcs).toHaveLength(1);
  expect(dashes.arcs).toHaveLength(1); // one dash in each period
  expect(drawnShare(dashes)).toBeLessThan(1);
  expect(dashDot.arcs).toHaveLength(2); // a long dash and a dot in each period
  const [long, dot] = dashDot.arcs.map(([start, end]) => end - start);
  expect(long).toBeGreaterThan(3 * dot);
  for (const { dash } of RING_SIGNS)
    for (const [start, end] of dash.arcs) {
      expect(start).toBeGreaterThanOrEqual(0);
      expect(end).toBeGreaterThan(start);
      expect(end).toBeLessThanOrEqual(1);
    }
  expect(dashes.arcs[0][0]).toBe(0); // dashArray starts with a drawn part
  expect(dashDot.arcs[0][0]).toBe(0);
});

test("the dash of a sign as the dash array of an SVG line of one period", () => {
  expect(dashArray(RING_SIGNS[0].dash, 20)).toBe("none");
  expect(dashArray({ periods: 4, arcs: [[0, 0.6]] }, 10)).toBe("6 4");
  expect(
    dashArray(
      {
        periods: 4,
        arcs: [
          [0, 0.5],
          [0.7, 0.8],
        ],
      },
      20,
    ),
  ).toBe("10 4 2 4");
});
