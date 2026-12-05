import { flushSync } from "svelte";
import { expect, test } from "vitest";
import { Link } from "#lib/link/client.ts";
import type { TreeNode } from "#lib/link/protocol.ts";
import { Session } from "#lib/link/session.svelte.ts";
import { recorded, recordedOf, recordedStep } from "#lib/testing/record.ts";
import { fakeSockets } from "#lib/testing/socket.ts";
import { Tabs } from "./tabs.svelte.ts";
import { takePictures } from "./work.svelte.ts";

const FRONT = "assets/front_251017_v4.foil";
const HULL = "assets/MINIPOC_2m_cut.stl";
const craft = recordedOf("minipoc", "craft");
const tree = recordedOf("minipoc", "tree").nodes;

test("open makes one tab for a file and makes it active; its work starts on the file and shows only the things of the file", () => {
  const tabs = new Tabs();
  tabs.take(craft, tree);
  expect(tabs.active).toBe(null);
  expect(tabs.work).toBe(tabs.craft);
  tabs.open(FRONT);
  tabs.open(FRONT);
  expect(tabs.sources.map((tab) => tab.file)).toEqual([FRONT]);
  expect(tabs.active).toBe(FRONT);
  const work = tabs.sources[0].work;
  expect(tabs.work).toBe(work);
  expect(work.file).toBe(FRONT);
  expect(work.selection.things).toEqual([`files.${FRONT}`]);
  expect(work.layers.only).toEqual([
    "front_foil",
    "front_strut_port",
    "front_strut_stbd",
  ]);
  expect(tabs.craft.layers.only).toBe(null);
  tabs.open(HULL);
  expect(tabs.sources.map((tab) => tab.file)).toEqual([FRONT, HULL]);
  expect(tabs.work.layers.only).toEqual(["references.MINIPOC_2m_cut"]);
  // a file that the craft does not have: no tab
  tabs.open("assets/none.foil");
  expect(tabs.sources.length).toBe(2);
  expect(tabs.active).toBe(HULL);
});

test("close gives the craft tab back with its selection; a choice of a tab keeps the work of each", () => {
  const tabs = new Tabs();
  tabs.take(craft, tree);
  tabs.craft.selection.select(["rudder_port"], "view");
  tabs.craft.layers.eye("files/assets/aft_251017_v5_5cm.foil", false);
  tabs.open(FRONT);
  tabs.work.selection.select(["front_foil"], "view");
  tabs.go(null);
  expect(tabs.work).toBe(tabs.craft);
  tabs.go(FRONT);
  expect(tabs.work.selection.things).toEqual(["front_foil"]);
  tabs.close(FRONT);
  expect(tabs.active).toBe(null);
  expect(tabs.sources).toEqual([]);
  expect(tabs.work.selection.things).toEqual(["rudder_port"]);
  expect(tabs.work.layers.eyeOf("files/assets/aft_251017_v5_5cm.foil")).toBe(
    false,
  );
  // the close of a tab that is not active keeps the active tab
  tabs.open(FRONT);
  tabs.open(HULL);
  tabs.close(FRONT);
  expect(tabs.active).toBe(HULL);
});

test("with an error the tabs stay; a good picture that does not have the file closes its tab", () => {
  const sockets = fakeSockets();
  const session = new Session();
  session.connect(new Link("ws://127.0.0.1:8791/ws", sockets.make));
  sockets.made[0].open();
  const tabs = new Tabs();
  const stop = $effect.root(() => takePictures(session, tabs));
  sockets.made[0].play(recorded("small", 2));
  flushSync();
  tabs.open("hull.stl");
  tabs.work.selection.select(["references.hull"], "view");
  // the save with the error: no craft, no tree
  sockets.made[0].play(recordedStep("small", 3));
  flushSync();
  expect(session.error).not.toBe(null);
  expect(tabs.active).toBe("hull.stl");
  expect(tabs.work.selection.things).toEqual(["references.hull"]);
  // the good text again: the tab stays, its work takes the new picture
  sockets.made[0].play(recordedStep("small", 4));
  flushSync();
  expect(tabs.active).toBe("hull.stl");
  expect(tabs.work.layers.only).toEqual(["references.hull"]);
  stop();
  // a craft with no hull.stl: its tab closes
  const small = recordedOf("small", "craft");
  const smallTree = recordedOf("small", "tree").nodes;
  const without = (nodes: TreeNode[]): TreeNode[] =>
    nodes
      .filter((node) => node.id !== "files/hull.stl")
      .map((node) => ({ ...node, children: without(node.children) }));
  tabs.take({ ...small, files: [] }, without(smallTree));
  expect(tabs.sources).toEqual([]);
  expect(tabs.active).toBe(null);
});
