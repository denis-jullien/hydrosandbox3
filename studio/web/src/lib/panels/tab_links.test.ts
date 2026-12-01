import { beforeEach, expect, test } from "vitest";
import type { CraftMessage, TreeNode } from "#lib/link/protocol.ts";
import { Tabs } from "#lib/state/tabs.svelte.ts";
import type { Fault } from "#lib/text/faults.ts";
import { recordedCraft } from "#lib/testing/crafts.ts";
import { TabLinks } from "./tab_links.ts";
import { findNode } from "./tree.ts";

const { craft } = recordedCraft("cat_mass");

beforeEach(() => localStorage.clear());

/** The links on `craft` with a new `Tabs`; `settle` waits for nothing. */
function made(message: CraftMessage = craft) {
  const tabs = new Tabs();
  tabs.take(message);
  const tree: TreeNode[] = message.tree;
  const links = new TabLinks({
    tabs: () => tabs,
    craft: () => message,
    craftTree: () => tree,
    settle: () => Promise.resolve(),
  });
  return { tabs, links, home: tabs.list[0] };
}

/** Wait for the acts that come after `settle`. */
const settled = () => new Promise((done) => setTimeout(done, 0));

/** A fault of the text in `file`. */
const faultIn = (file: string): Fault => ({
  error: {
    kind: "yaml",
    message: "a test error",
    file,
    line: 2,
    column: 1,
    path: [],
    group: null,
  },
  file,
  line: 2,
  offset: 0,
});

test("openPiece: a new tab takes the selected thing of its piece under its written name, with the rows above it open; an open tab keeps its own selection", () => {
  const { tabs, links, home } = made();
  home.selection.select(["rudder_port"], "tree");
  links.openPiece("aft");
  const aft = tabs.active;
  expect(aft.use).toBe("aft");
  expect(aft.selection.things).toEqual(["piece.aft.rudder"]);
  expect(aft.treeOpen.open.has("piece/aft/parts")).toBe(true);
  // the tab is open: a new selection of the craft tab does not go into it
  aft.selection.select(["piece.aft.elevator"], "tree");
  tabs.go("craft");
  links.openPiece("aft");
  expect(tabs.active).toBe(aft);
  expect(aft.selection.things).toEqual(["piece.aft.elevator"]);
  // a thing of the top file opens the tab with nothing selected; a piece that is not there:
  // nothing
  tabs.go("craft");
  home.selection.select(["front_foil"], "tree");
  links.openPiece("front_strut");
  expect(tabs.active.selection.things).toEqual([]);
  links.openPiece("gone");
  expect(tabs.active.use).toBe("front_strut");
});

test("openRow: a piece row of the craft tab opens its tab; another row and a piece tab do nothing", () => {
  const { tabs, links } = made();
  links.openRow("parts/front_foil");
  expect(tabs.active.use).toBe(null);
  links.openRow("parts/aft");
  expect(tabs.active.use).toBe("aft");
  links.openRow("parts/front_strut"); // the active tab is a piece tab
  expect(tabs.active.use).toBe("aft");
});

test("showInCraft and goRow: the tab is entered and its row is selected there, with the rows above it open", async () => {
  const { tabs, links, home } = made();
  links.openPiece("aft");
  links.showInCraft("rudder_stbd");
  expect(tabs.active).toBe(home);
  await settled();
  expect(home.selection.things).toEqual(["rudder_stbd"]);
  expect(home.clicked).toBe("parts/aft/rudder_stbd");
  expect(home.treeOpen.open.has("parts/aft")).toBe(true);
  // a row of the tree of a piece tab
  links.goRow("piece:aft", "piece/aft/parts/elevator");
  await settled();
  expect(tabs.active.use).toBe("aft");
  expect(tabs.active.selection.things).toEqual(["piece.aft.elevator"]);
});

test("toTop: the craft tab opens its text card at the line; a value selects its row; a key of use selects the piece row with the selection cleared", async () => {
  const { tabs, links, home } = made();
  home.selection.select(["front_foil"], "tree");
  links.openPiece("aft");
  links.toTop("cat.yaml", 41, null, "aft");
  await settled();
  expect(tabs.active).toBe(home);
  expect(home.selection.empty).toBe(true);
  expect(home.clicked).toBe("parts/aft");
  expect(home.clickedActs).toBe(home.selection.acts);
  expect(home.text.line).toEqual({ file: "cat.yaml", line: 41 });
  links.toTop("cat.yaml", 12, "z_foil_m", "front_strut");
  await settled();
  expect(home.selection.group).toBe("values");
  expect(home.selection.inside).toBe("z_foil_m");
  expect(home.text.line).toEqual({ file: "cat.yaml", line: 12 });
});

test("goToSelected (F8, Show text): in a piece tab a value whose value in effect is in the top file goes to the craft tab at its line; a thing of the piece opens the text card of its tab (M8 of the final review)", async () => {
  const { tabs, links, home } = made();
  links.openPiece("front_strut");
  const strut = tabs.active;
  // the row of z_foil_m in the tree of the piece: its value in effect is in cat.yaml, line 12
  strut.selection.selectGroup("values", "tree", "z_foil_m");
  links.goToSelected();
  await settled();
  expect(tabs.active).toBe(home);
  expect(home.text.open).toBe(true);
  expect(home.text.line).toEqual({ file: "cat.yaml", line: 12 });
  expect(home.selection.group).toBe("values");
  expect(home.selection.inside).toBe("z_foil_m");
  expect(strut.text.open).toBe(false);
  // a thing of the piece (its place is in a file of the piece): the card of the piece tab
  links.openPiece("aft");
  const aft = tabs.active;
  aft.selection.select(["piece.aft.rudder"], "tree");
  const asked = aft.text.asked;
  links.goToSelected();
  expect(tabs.active).toBe(aft);
  expect(aft.text.open).toBe(true);
  expect(aft.text.asked).toBe(asked + 1);
  // the craft tab: its own card, also for a value
  tabs.go("craft");
  home.text.close();
  home.selection.selectGroup("values", "tree", "z_foil_m");
  links.goToSelected();
  expect(tabs.active).toBe(home);
  expect(home.text.open).toBe(true);
  expect(home.text.line).toBe(null);
});

test("the totals link selects Mass in the craft tab; pieceView is null for the craft tab and a piece that went", async () => {
  const { tabs, links, home } = made();
  expect(links.pieceView(null)).toBe(null);
  expect(links.pieceView("gone")).toBe(null);
  links.openPiece("aft");
  const view = links.pieceView("aft")!;
  expect(view.piece.use).toBe("aft");
  view.ontotals();
  await settled();
  expect(tabs.active).toBe(home);
  expect(home.selection.group).toBe("mass");
  expect(findNode(craft.tree, home.clicked!)?.group).toBe("mass");
});

test("faultTo: a fault of a file of the active piece goes to its tab; another fault to the craft tab, with no change of tab unless the person asked", async () => {
  const { tabs, links, home } = made();
  links.openPiece("aft");
  const aft = tabs.active;
  links.faultTo(faultIn("aft.yaml"), false);
  expect(aft.text.fault?.file).toBe("aft.yaml");
  links.faultTo(faultIn("cat.yaml"), false);
  expect(tabs.active).toBe(aft);
  expect(home.text.fault?.file).toBe("cat.yaml");
  home.text.clearFault();
  links.faultTo(faultIn("cat.yaml"), true);
  expect(tabs.active).toBe(home);
  await settled();
  expect(home.text.fault?.file).toBe("cat.yaml");
  // in the craft tab each fault stays there
  links.faultTo(faultIn("aft.yaml"), false);
  expect(home.text.fault?.file).toBe("aft.yaml");
});

test("a fault that went to the craft tab while a piece tab is active is told in the piece tab; its link shows it in the craft tab", async () => {
  const { tabs, links, home } = made();
  expect(links.faultElsewhere()).toBe(null);
  links.openPiece("aft");
  const aft = tabs.active;
  links.faultTo(faultIn("aft.yaml"), false); // a file of the piece: shown in its tab
  expect(links.faultElsewhere()).toBe(null);
  links.faultTo(faultIn("cat.yaml"), false);
  expect(links.faultElsewhere()?.file).toBe("cat.yaml");
  home.text.close(); // the person closed the card of the craft tab: the fault went with it
  expect(links.faultElsewhere()).toBe(null);
  links.faultTo(faultIn("cat.yaml"), false);
  links.showFaultInCraft();
  expect(tabs.active).toBe(home);
  await settled();
  expect(home.text.open).toBe(true);
  expect(home.text.fault?.file).toBe("cat.yaml");
  // in the craft tab nothing is told
  expect(links.faultElsewhere()).toBe(null);
  expect(aft.text.fault?.file).toBe("aft.yaml");
});
