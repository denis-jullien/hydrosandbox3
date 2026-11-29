import { expect, test } from "vitest";
import { recordedCraft, textOf } from "#lib/testing/crafts.ts";
import { marksOf, tabsOf } from "./shown.ts";

const minipoc = recordedCraft("minipoc");
const { things, places } = minipoc.craft;
const files = minipoc.session.files;

test("the tabs: one for each file, the top file first, then in the order of the message; the label is the file name", () => {
  const tabs = tabsOf(files, "minipoc.yaml");
  expect(tabs.map((t) => t.id)).toEqual(files.map((f) => f.path));
  expect(tabs[0]).toEqual({
    id: "minipoc.yaml",
    label: "minipoc.yaml",
    title: "minipoc.yaml",
  });
  const curve = tabs.find(
    (t) => t.id === "assets/minipoc_propeller_cfd_curves.csv",
  )!;
  expect(curve.label).toBe("minipoc_propeller_cfd_curves.csv");
  expect(curve.title).toBe("assets/minipoc_propeller_cfd_curves.csv");
  // the top file comes first also when the message has it later
  const later = tabsOf([files[2], files[0], files[1]], "minipoc.yaml");
  expect(later.map((t) => t.id)).toEqual([
    "minipoc.yaml",
    files[2].path,
    files[1].path,
  ]);
  // two files with one name: the label is the path
  const twice = tabsOf(
    [
      { path: "a/x.csv", text: "", kind: "csv" },
      { path: "x.csv", text: "", kind: "csv" },
    ],
    "x.csv",
  );
  expect(twice.map((t) => t.label)).toEqual(["x.csv", "a/x.csv"]);
});

test("the marks of a selection: one mark for the key of a mirrored pair, in the file of the piece", () => {
  const { marks, missing } = marksOf(
    ["rudder_stbd", "rudder_port"],
    things,
    places,
    files,
  );
  expect(missing).toEqual([]);
  expect(marks).toHaveLength(1);
  const [mark] = marks;
  expect(mark).toMatchObject({ file: "aft.yaml", line: 31, endLine: 36 });
  expect(textOf(minipoc, "aft.yaml").slice(mark.from, mark.to)).toBe("rudder");
});

test("the marks keep the order of the selection; a thing with no place is listed", () => {
  const lost = {
    ...things,
    lost: { ...things.front_foil, key: ["no", "such"] },
  };
  const { marks, missing } = marksOf(
    ["front_foil", "lost", "flap_port"],
    lost,
    places,
    files,
  );
  expect(marks.map((m) => [m.file, m.line])).toEqual([
    ["minipoc.yaml", 83],
    ["minipoc.yaml", 75],
  ]);
  expect(missing).toEqual(["lost"]);
  expect(marksOf([], things, places, files)).toEqual({
    marks: [],
    missing: [],
  });
});
