// The block Tree, mounted: the quiet text after the name of a row (`Row.after`).
import { flushSync, mount, unmount } from "svelte";
import { afterEach, expect, test } from "vitest";
import Tree, { type Row } from "./Tree.svelte";

let tree: ReturnType<typeof mount> | null = null;
afterEach(() => {
  if (tree !== null) unmount(tree);
  tree = null;
  document.body.innerHTML = "";
});

const row = (id: string, label: string, more: Partial<Row> = {}): Row => ({
  id,
  label,
  icon: "plant",
  mark: null,
  hover: null,
  header: false,
  eye: null,
  built: false,
  children: [],
  ...more,
});

test("a row with a text after its name shows it after the label, hidden from a screen reader; a row with none is as before", () => {
  const rows = [
    row("s/live", "LIVE", {
      header: true,
      icon: "section",
      after: "running",
      hover: "running",
      children: [
        row("live/plant", "Plant", { after: "stale", mark: "fault" }),
        row("other", "Other"),
      ],
    }),
  ];
  tree = mount(Tree, {
    target: document.body,
    props: {
      rows,
      open: new Set(["s/live"]),
      selected: null,
      label: "The tree",
      ontoggle: () => {},
      onselect: () => {},
    },
  });
  flushSync();
  const at = (id: string) =>
    document.querySelector<HTMLElement>(`[data-row="${id}"]`)!;
  const plant = at("live/plant");
  const after = plant.querySelector("[data-after]")!;
  expect(after.textContent).toBe("stale");
  expect(after.getAttribute("aria-hidden")).toBe("true");
  // the order: the label, the text, the mark
  const parts = [...plant.children].map((each) => each.className.split(" ")[0]);
  expect(parts.indexOf("label")).toBeLessThan(parts.indexOf("after"));
  expect(parts.indexOf("after")).toBeLessThan(parts.indexOf("state"));
  // the name of the row for a screen reader does not change
  expect(plant.getAttribute("aria-label")).toBe("Plant");
  expect(at("s/live").querySelector("[data-after]")?.textContent).toBe(
    "running",
  );
  expect(at("other").querySelector("[data-after]")).toBe(null);
});
