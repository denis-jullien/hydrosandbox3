// The shell of the page with two tabs, mounted with no 3-D view: each card shows the state of
// the active tab, also after a change of tab and back. A reader that kept the state of the first
// tab (a reference taken at the mount) fails here, and so does a text card that is not made
// again for each tab (the `{#key tab}` of Workbench.svelte).
import { flushSync, mount, unmount } from "svelte";
import { afterEach, expect, test, vi } from "vitest";
import type { CraftMessage, SessionMessage } from "#lib/link/protocol.ts";
import { Session } from "#lib/link/session.svelte.ts";
import { Tabs } from "#lib/state/tabs.svelte.ts";
import { recorded } from "#lib/testing/record.ts";
import Workbench from "./Workbench.svelte";

const messages = recorded().map((r) => r.message);
const sessionMessage = messages.find(
  (m): m is SessionMessage => m.type === "session",
)!;
const craft = messages.filter((m): m is CraftMessage => m.type === "craft")[0];

let shell: ReturnType<typeof mount> | null = null;
afterEach(() => {
  if (shell !== null) unmount(shell);
  shell = null;
  document.body.innerHTML = "";
});

/** What the cards show now: the words of the panel card, the text of the tree filter, and
 *  the open file of the text card (null: no text card). */
function shown(): {
  panel: string;
  filter: string;
  file: string | null;
} {
  const panel = document.querySelector('[data-panel="selection"]');
  const filter = document.querySelector<HTMLInputElement>(
    'input[aria-label="Filter the tree"]',
  );
  const card = document.querySelector('[data-panel="text"]');
  const file = card?.querySelector('[role="tab"][aria-selected="true"]');
  return {
    panel: panel?.textContent ?? "",
    filter: filter?.value ?? "",
    file: card === null ? null : (file?.textContent?.trim() ?? ""),
  };
}

test("each card shows the active tab: the panel, the tree filter and the open file of the text card follow a change of tab and back", async () => {
  const session = new Session();
  session.receive(sessionMessage, {});
  session.receive(craft, {});
  const tabs = new Tabs();
  tabs.take(craft);
  shell = mount(Workbench, {
    target: document.body,
    props: {
      session,
      tabs,
      ortho: false,
      cardsShown: true,
      grid: null,
      onfit: () => {},
      onpreset: () => {},
      oncamera: () => {},
      onfitthings: () => {},
      ontext: () => {},
      oncards: () => {},
    },
  });
  // the craft tab: rudder_port (in aft.yaml), a filter, the text card open
  const first = tabs.active;
  first.selection.select(["rudder_port"], "tree");
  first.filter = "rud";
  first.text.goToSelected();
  flushSync();
  await vi.waitFor(() => expect(shown().file).toBe("aft.yaml"));
  expect(shown().panel).toContain("rudder_port");
  expect(shown().filter).toBe("rud");
  // a second tab: front_foil (in cat.yaml), no filter, its own text card
  const second = tabs.open("aft");
  second.selection.select(["front_foil"], "tree");
  second.text.goToSelected();
  flushSync();
  await vi.waitFor(() => expect(shown().file).toBe("cat.yaml"));
  expect(shown().panel).toContain("front_foil");
  expect(shown().panel).not.toContain("rudder_port");
  expect(shown().filter).toBe("");
  // back to the craft tab, and again to the second
  tabs.go("craft");
  flushSync();
  await vi.waitFor(() => expect(shown().file).toBe("aft.yaml"));
  expect(shown().panel).toContain("rudder_port");
  expect(shown().filter).toBe("rud");
  tabs.go("piece:aft");
  flushSync();
  await vi.waitFor(() => expect(shown().file).toBe("cat.yaml"));
  expect(shown().panel).toContain("front_foil");
  // a tab with its text card closed shows no text card
  second.text.close();
  flushSync();
  expect(shown().file).toBe(null);
  tabs.go("craft");
  flushSync();
  await vi.waitFor(() => expect(shown().file).toBe("aft.yaml"));
});
