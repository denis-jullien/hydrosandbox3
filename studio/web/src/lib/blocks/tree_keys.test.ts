import { expect, test } from "vitest";
import { moveOf, type Move, type Row } from "./tree_keys.ts";

const row = (id: string, children: Row[] = [], header = false): Row => ({
  id,
  label: id,
  icon: header ? "section" : "group",
  mark: null,
  hover: null,
  header,
  eye: null,
  built: false,
  children,
});

// two sections; the group `parts` has two rows; the row `aft` has two children
const ROWS: Row[] = [
  row("sources", [row("references")], true),
  row(
    "craft",
    [
      row("parts", [
        row("front_foil"),
        row("aft", [row("rudder_port"), row("rudder_stbd")]),
      ]),
      row("mesh"),
    ],
    true,
  ),
];
const ALL = new Set(["sources", "craft", "parts", "aft"]);
/** The sections and `parts` are open; `aft` is closed. */
const SOME = new Set(["sources", "craft", "parts"]);

const NONE: Move = {
  focus: null,
  toggle: null,
  select: null,
  eye: null,
  open: null,
};

test("ArrowDown from no focus goes to the first row", () => {
  expect(moveOf(ROWS, ALL, null, "ArrowDown")).toEqual({
    ...NONE,
    focus: "sources",
  });
});

test("ArrowDown and ArrowUp go through the visible rows", () => {
  expect(moveOf(ROWS, SOME, "front_foil", "ArrowDown").focus).toBe("aft");
  // `aft` is closed: its children are not visible
  expect(moveOf(ROWS, SOME, "aft", "ArrowDown").focus).toBe("mesh");
  expect(moveOf(ROWS, ALL, "aft", "ArrowDown").focus).toBe("rudder_port");
  expect(moveOf(ROWS, SOME, "mesh", "ArrowUp").focus).toBe("aft");
  expect(moveOf(ROWS, ALL, "mesh", "ArrowUp").focus).toBe("rudder_stbd");
  // a closed section hides all rows below it
  expect(moveOf(ROWS, new Set(), "sources", "ArrowDown").focus).toBe("craft");
});

test("ArrowDown on the last row and ArrowUp on the first keep the focus", () => {
  expect(moveOf(ROWS, ALL, "mesh", "ArrowDown")).toEqual({
    ...NONE,
    focus: "mesh",
  });
  expect(moveOf(ROWS, ALL, "sources", "ArrowUp")).toEqual({
    ...NONE,
    focus: "sources",
  });
});

test("ArrowRight opens a closed row and keeps the focus", () => {
  expect(moveOf(ROWS, SOME, "aft", "ArrowRight")).toEqual({
    ...NONE,
    focus: "aft",
    toggle: { id: "aft", open: true },
  });
});

test("ArrowRight on an open row goes to its first child", () => {
  expect(moveOf(ROWS, ALL, "aft", "ArrowRight")).toEqual({
    ...NONE,
    focus: "rudder_port",
  });
});

test("ArrowRight on a row with no child keeps the focus", () => {
  expect(moveOf(ROWS, ALL, "mesh", "ArrowRight")).toEqual({
    ...NONE,
    focus: "mesh",
  });
});

test("ArrowLeft on a child goes to its parent", () => {
  expect(moveOf(ROWS, ALL, "rudder_stbd", "ArrowLeft")).toEqual({
    ...NONE,
    focus: "aft",
  });
  // a closed row with children is a child too
  expect(moveOf(ROWS, SOME, "aft", "ArrowLeft").focus).toBe("parts");
});

test("ArrowLeft on an open row closes it and keeps the focus", () => {
  expect(moveOf(ROWS, ALL, "aft", "ArrowLeft")).toEqual({
    ...NONE,
    focus: "aft",
    toggle: { id: "aft", open: false },
  });
});

test("ArrowLeft on a closed row with no parent keeps the focus", () => {
  expect(moveOf(ROWS, new Set(), "craft", "ArrowLeft")).toEqual({
    ...NONE,
    focus: "craft",
  });
});

test("Home goes to the first row, End to the last visible row", () => {
  expect(moveOf(ROWS, ALL, "aft", "Home").focus).toBe("sources");
  expect(moveOf(ROWS, ALL, "sources", "End").focus).toBe("mesh");
  expect(moveOf(ROWS, new Set(["sources"]), "sources", "End").focus).toBe(
    "craft",
  );
  // the last row is a child of an open row
  const deep = [row("craft", [row("parts", [row("aft")])], true)];
  expect(moveOf(deep, new Set(["craft", "parts"]), "craft", "End").focus).toBe(
    "aft",
  );
  expect(moveOf(deep, new Set(["craft"]), "craft", "End").focus).toBe("parts");
});

test("Enter and the space key select a row", () => {
  for (const key of ["Enter", " "])
    expect(moveOf(ROWS, ALL, "front_foil", key)).toEqual({
      focus: "front_foil",
      toggle: null,
      select: "front_foil",
      eye: null,
      open: null,
    });
  // a row with children is selected too; the arrow keys open and close it
  expect(moveOf(ROWS, SOME, "aft", "Enter")).toEqual({
    focus: "aft",
    toggle: null,
    select: "aft",
    eye: null,
    open: null,
  });
});

test("Enter and the space key on a header open or close it and select nothing", () => {
  for (const key of ["Enter", " "]) {
    expect(moveOf(ROWS, ALL, "craft", key)).toEqual({
      focus: "craft",
      toggle: { id: "craft", open: false },
      select: null,
      eye: null,
      open: null,
    });
    expect(moveOf(ROWS, new Set(), "craft", key)).toEqual({
      focus: "craft",
      toggle: { id: "craft", open: true },
      select: null,
      eye: null,
      open: null,
    });
  }
});

test("a key that is not in the list gives a move with all fields null", () => {
  for (const key of ["a", "Tab", "Escape", "PageDown", "F9"])
    expect(moveOf(ROWS, ALL, "aft", key)).toEqual(NONE);
});

test("on a row with an eye, the key V shows or hides its things and the key O opens its file; on a row with no eye they do nothing", () => {
  const file = (eye: boolean): Row => ({ ...row("files/a.foil"), eye });
  const rows = (eye: boolean): Row[] => [
    row("sources", [file(eye)], true),
    ...ROWS.slice(1),
  ];
  for (const key of ["v", "V"]) {
    expect(moveOf(rows(true), ALL, "files/a.foil", key)).toEqual({
      ...NONE,
      focus: "files/a.foil",
      eye: { id: "files/a.foil", on: false },
    });
    expect(moveOf(rows(false), ALL, "files/a.foil", key).eye).toEqual({
      id: "files/a.foil",
      on: true,
    });
  }
  for (const key of ["o", "O"])
    expect(moveOf(rows(true), ALL, "files/a.foil", key)).toEqual({
      ...NONE,
      focus: "files/a.foil",
      open: "files/a.foil",
    });
  // Enter and the space key still select the row
  expect(moveOf(rows(true), ALL, "files/a.foil", "Enter").select).toBe(
    "files/a.foil",
  );
  for (const key of ["v", "o"])
    expect(moveOf(rows(true), ALL, "front_foil", key)).toEqual(NONE);
});

test("a held V or O does its action one time: a repeat keeps the focus and changes nothing; a held arrow moves the focus", () => {
  const rows: Row[] = [
    row("sources", [{ ...row("files/a.foil"), eye: true }], true),
    ...ROWS.slice(1),
  ];
  for (const key of ["v", "V", "o", "O"])
    expect(moveOf(rows, ALL, "files/a.foil", key, true)).toEqual({
      ...NONE,
      focus: "files/a.foil",
    });
  expect(moveOf(rows, ALL, "files/a.foil", "v", false).eye).toEqual({
    id: "files/a.foil",
    on: false,
  });
  expect(moveOf(rows, ALL, "files/a.foil", "o", false).open).toBe(
    "files/a.foil",
  );
  expect(moveOf(rows, ALL, "files/a.foil", "ArrowDown", true).focus).toBe(
    "craft",
  );
  expect(moveOf(ROWS, SOME, "mesh", "ArrowUp", true).focus).toBe("aft");
});

test("a focus that is not a visible row counts as no focus", () => {
  // `rudder_port` is below the closed row `aft`
  expect(moveOf(ROWS, SOME, "rudder_port", "ArrowDown").focus).toBe("sources");
  expect(moveOf(ROWS, SOME, "no such row", "ArrowUp").focus).toBe("mesh");
  expect(moveOf(ROWS, SOME, null, "End").focus).toBe("mesh");
  expect(moveOf(ROWS, SOME, null, "Home").focus).toBe("sources");
  // the other keys need a row
  for (const key of ["ArrowRight", "ArrowLeft", "Enter", " "])
    expect(moveOf(ROWS, SOME, null, key)).toEqual(NONE);
});

test("no row gives no move", () => {
  expect(moveOf([], new Set(), null, "ArrowDown")).toEqual(NONE);
  expect(moveOf([], new Set(), null, "End")).toEqual(NONE);
});
