// The blocks of the page on the gallery (`/gallery`, no server): the keys of the tree and its
// focus ring, the levels, the hover texts and the eyes of its rows, the clicks and the scroll of
// the tree; Escape on the popover and on the command list, the name of each mark, the size of
// each text, the contrast of an input; the states of a tool and of a card; the parameters card
// and the tabs of the files.
import { expect, test, type Locator, type Page } from "@playwright/test";

async function opened(page: Page): Promise<Locator> {
  await page.goto("/gallery");
  const tree = page.locator('[data-tree="as recorded"]').getByRole("tree");
  await expect(tree).toBeVisible();
  return tree;
}

/** The name of the element that has the focus. */
const focused = (page: Page): Promise<string | null> =>
  page.evaluate(() => document.activeElement?.getAttribute("aria-label") ?? "");

/** The least font size, in CSS pixels, of the text nodes that show. */
const leastText = (page: Page): Promise<number> =>
  page.evaluate(() => {
    let least = Infinity;
    const walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    for (let node = walk.nextNode(); node; node = walk.nextNode()) {
      const parent = node.parentElement;
      if (!node.textContent?.trim() || !parent?.getClientRects().length)
        continue;
      least = Math.min(least, parseFloat(getComputedStyle(parent).fontSize));
    }
    return least;
  });

const FRONT = "assets/front_251017_v4.foil";
const AFT = "assets/aft_251017_v5_5cm.foil";

test("the keys of the tree: the focus and its ring, open and close, Home and End, Enter and the space key select, V turns the eye; the levels, the hover texts and the group rows", async ({
  page,
}) => {
  const tree = await opened(page);
  const row = (name: string) =>
    tree.getByRole("treeitem", { name, exact: true });

  await test.step("one row is in the tab order: the selected row", async () => {
    await expect(tree.locator('[role="treeitem"][tabindex="0"]')).toHaveCount(
      1,
    );
    await expect(
      tree.locator('[role="treeitem"][tabindex="0"]'),
    ).toHaveAttribute("aria-label", "rudder_port");
  });

  await test.step("the arrow keys move the focus; the row of the focus has a ring", async () => {
    await row("SOURCES").focus();
    await page.keyboard.press("ArrowDown");
    await expect.poll(() => focused(page)).toBe(FRONT);
    const ring = await row(FRONT).evaluate((element) => {
      const style = getComputedStyle(element);
      return {
        width: parseFloat(style.outlineWidth),
        style: style.outlineStyle,
      };
    });
    expect(ring.width).toBeGreaterThan(0);
    expect(ring.style).not.toBe("none");
    await expect(tree.locator('[role="treeitem"][tabindex="0"]')).toHaveCount(
      1,
    );
    await expect(row(FRONT)).toHaveAttribute("tabindex", "0");
  });

  await test.step("right on an open row: its first child; left: back to the row, then the row closes", async () => {
    await row("Struts").focus();
    await page.keyboard.press("ArrowRight");
    await expect.poll(() => focused(page)).toBe("front_strut_port");
    await page.keyboard.press("ArrowLeft");
    await expect.poll(() => focused(page)).toBe("Struts");
    await expect(row("Struts")).toHaveAttribute("aria-expanded", "true");
    await page.keyboard.press("ArrowLeft");
    await expect(row("Struts")).toHaveAttribute("aria-expanded", "false");
    await expect(row("front_strut_port")).toHaveCount(0);
    await expect.poll(() => focused(page)).toBe("Struts");
    await page.keyboard.press("ArrowRight");
    await expect(row("Struts")).toHaveAttribute("aria-expanded", "true");
  });

  await test.step("Home and End; up from the last row", async () => {
    await page.keyboard.press("End");
    await expect.poll(() => focused(page)).toBe("Kept results");
    await page.keyboard.press("ArrowUp");
    await expect.poll(() => focused(page)).toBe("RESULTS");
    await page.keyboard.press("Home");
    await expect.poll(() => focused(page)).toBe("SOURCES");
  });

  await test.step("Enter on a header closes and opens it and selects nothing", async () => {
    await page.keyboard.press("Enter");
    await expect(row("SOURCES")).toHaveAttribute("aria-expanded", "false");
    await expect(row(FRONT)).toHaveCount(0);
    await expect(row("SOURCES")).not.toHaveAttribute("aria-selected");
    await page.keyboard.press("Enter");
    await expect(row("SOURCES")).toHaveAttribute("aria-expanded", "true");
    await expect(row("rudder_port")).toHaveAttribute("aria-selected", "true");
  });

  await test.step("Enter and the space key on a row select it; V turns its eye and selects nothing", async () => {
    await page.keyboard.press("ArrowDown");
    await page.keyboard.press("Enter");
    await expect(row(FRONT)).toHaveAttribute("aria-selected", "true");
    await expect(row("rudder_port")).toHaveAttribute("aria-selected", "false");
    await page.keyboard.press("ArrowDown");
    await page.keyboard.press(" ");
    await expect(row(AFT)).toHaveAttribute("aria-selected", "true");
    await expect.poll(() => focused(page)).toBe(AFT);
    const eye = row(AFT).locator("[data-eye]");
    await expect(eye).toHaveAttribute(
      "aria-label",
      `${AFT}: shown in the view`,
    );
    await expect(row(AFT)).toHaveAttribute("aria-keyshortcuts", "V O");
    await page.keyboard.press("v");
    await expect(eye).toHaveAttribute(
      "aria-label",
      `${AFT}: hidden in the view`,
    );
    await expect(row(AFT)).toHaveAttribute("aria-selected", "true");
    // a file that a part is built from has the mark; a reference file has none
    await expect(row(AFT).locator("[data-built]")).toHaveText("▣");
    await expect(
      row("assets/MINIPOC_2m_cut.stl").locator("[data-built]"),
    ).toHaveCount(0);
  });

  await test.step("a row has its level, a group below an open row, and a hover text with its full name", async () => {
    await expect(row("CRAFT")).toHaveAttribute("aria-level", "1");
    const foil = row("front_foil");
    await expect(foil).toHaveAttribute("aria-level", "3");
    // no mark, no note and no count: the hover text is the label
    await expect(foil).toHaveAttribute("title", "front_foil");
    // the group of its children (its two flaps) is the element that it owns
    const owned = await foil.getAttribute("aria-owns");
    const group = page.locator(`[id="${owned}"]`);
    await expect(group).toHaveAttribute("role", "group");
    await expect(group.getByRole("treeitem")).toHaveCount(2);
    // a row is one row high
    const height = await foil.evaluate((e) => e.getBoundingClientRect().height);
    expect(height).toBe(28);
    // a long name is cut with an ellipsis; the hover text has all of it
    const long = page
      .locator('[data-tree="narrow"]')
      .getByRole("treeitem", { name: /^assets\/front_foil_planform_from/ });
    expect(
      await long
        .locator(".label")
        .evaluate((e) => e.scrollWidth > e.clientWidth),
      "the label does not fit",
    ).toBe(true);
    await expect(long).toHaveAttribute(
      "title",
      /^assets\/front_foil_planform_from_the_step_file_of_october\.stp\n/,
    );
  });

  await test.step("a group row draws no icon: its name starts at the place of an icon and is a heading", async () => {
    const foils = row("Foils");
    const foil = row("front_foil");
    await expect(foils.locator("[data-icon]")).toHaveCount(0);
    await expect(foil.locator("[data-icon]")).toHaveCount(1);
    const left = async (part: Locator) => (await part.boundingBox())!.x;
    // the row of the foil is one level deeper: one step of 16 px to the right
    expect(await left(foils.locator(".label"))).toBe(
      (await left(foil.locator("[data-icon]"))) - 16,
    );
    const weight = (each: Locator) =>
      each.locator(".label").evaluate((e) => getComputedStyle(e).fontWeight);
    expect(await weight(foils)).toBe("500");
    expect(await weight(foil)).toBe("400");
  });
});

test("the clicks of the tree: Enter on an open group row leaves it open, a click selects and opens and never closes, the chevron opens and closes; the selected row stays in view and a scroll of the person stays", async ({
  page,
}) => {
  const tree = await opened(page);
  const row = (name: string) =>
    tree.getByRole("treeitem", { name, exact: true });

  await test.step("Enter, a click and the chevron on a group row", async () => {
    const foils = row("Foils");
    await expect(foils).toHaveAttribute("aria-expanded", "true");
    await foils.focus();
    for (const key of ["Enter", " "]) {
      await page.keyboard.press(key);
      await expect(foils).toHaveAttribute("aria-selected", "true");
      await expect(foils).toHaveAttribute("aria-expanded", "true");
    }
    // a click on a closed row selects it and opens it
    const joints = row("Joints");
    await expect(joints).toHaveAttribute("aria-expanded", "false");
    await joints.click();
    await expect(joints).toHaveAttribute("aria-selected", "true");
    await expect(joints).toHaveAttribute("aria-expanded", "true");
    // a click on an open row selects it and leaves it open
    await foils.click();
    await expect(foils).toHaveAttribute("aria-selected", "true");
    await expect(foils).toHaveAttribute("aria-expanded", "true");
    await foils.click(); // a second click does not close it either
    await expect(foils).toHaveAttribute("aria-expanded", "true");
    // the chevron only opens or closes
    await foils.locator(".twisty").click();
    await expect(foils).toHaveAttribute("aria-expanded", "false");
    await joints.locator(".twisty").click();
    await expect(joints).toHaveAttribute("aria-expanded", "false");
    await expect(foils).toHaveAttribute("aria-selected", "true");
    await foils.locator(".twisty").click();
    await expect(foils).toHaveAttribute("aria-expanded", "true");
    // the sample row of the states table opens too
    const sample = page
      .locator("tr", { hasText: "A row of the tree" })
      .locator("td")
      .first();
    await sample.getByRole("treeitem", { name: "Foils" }).press("ArrowRight");
    await expect(sample.getByRole("treeitem")).toHaveCount(4);
  });

  await test.step("the selected row stays in view when rows come above it, and a scroll of the person stays", async () => {
    const body = page.locator('[data-tree="as recorded"] [data-card] .body');
    /** True when all of the row is inside the body of the card. */
    const shows = (name: string) =>
      row(name).evaluate((element) => {
        const at = element.getBoundingClientRect();
        const view = element.closest(".body")!.getBoundingClientRect();
        return at.top >= view.top - 1 && at.bottom <= view.bottom + 1;
      });
    const scrollTop = () => body.evaluate((element) => element.scrollTop);
    // Drag tables is selected and in view; the 8 rows of Actuators open above it
    await row("Drag tables").click();
    await expect.poll(() => shows("Drag tables")).toBe(true);
    await row("Actuators").locator(".twisty").click();
    await expect(tree.locator('[data-row="actuators/yaw_port"]')).toBeVisible();
    await expect.poll(() => shows("Drag tables")).toBe(true);
    // the person scrolls to the top: Drag tables is out of view; rows that open do not bring
    // it back
    await body.evaluate((element) => (element.scrollTop = 0));
    await expect.poll(() => shows("Drag tables")).toBe(false);
    await row("Mass").locator(".twisty").click();
    await expect(row("body")).toBeVisible();
    await expect.poll(scrollTop).toBe(0);
    await expect.poll(() => shows("Drag tables")).toBe(false);
    // a new selection comes into view
    await page.keyboard.press("End");
    await page.keyboard.press("Enter");
    await expect(row("Kept results")).toHaveAttribute("aria-selected", "true");
    await expect.poll(() => shows("Kept results")).toBe(true);
  });
});

test("Escape closes the open popover and the command list; each mark has a name and the four marks have four shapes; the ring of a busy mark does not turn with reduced motion; each text is 13 px or more; the typed text of an input has a contrast of 4.5:1 or more", async ({
  page,
}) => {
  await opened(page);

  await test.step("each text of the gallery is 13 px or more", async () => {
    await page.evaluate(() => document.fonts.ready);
    expect(await leastText(page)).toBeGreaterThanOrEqual(13);
  });

  await test.step("Escape closes the open popover and the command list", async () => {
    const layers = page.getByRole("button", { name: "Layers" });
    await layers.click();
    const inside = page.getByRole("switch", { name: "Section outlines" });
    await expect(inside).toBeVisible();
    await expect(layers).toHaveAttribute("aria-expanded", "true");
    expect(await leastText(page)).toBeGreaterThanOrEqual(13);
    await page.keyboard.press("Escape");
    await expect(inside).toHaveCount(0);
    await expect(layers).toHaveAttribute("aria-expanded", "false");
    await expect(layers).toBeFocused();

    await page.getByRole("button", { name: "Quick find" }).click();
    const list = page.getByRole("dialog");
    await expect(list).toBeVisible();
    // the items that hold the typed text, and no other (`front_strut_stbd` has the letters
    // r, u and d in this order)
    await page.keyboard.type("rud");
    await expect(list.getByRole("option")).toHaveText([
      /rudder_stbd/,
      /rudder_port/,
    ]);
    expect(await leastText(page)).toBeGreaterThanOrEqual(13);
    await page.keyboard.press("Escape");
    await expect(list).toHaveCount(0);

    // the switch of the editor is a tool with no key
    await page.getByRole("button", { name: "Quick find" }).click();
    await page.keyboard.type("editor");
    await expect(page.getByRole("dialog").getByRole("option")).toHaveText([
      /^Follow in the editor\s*tool\s*$/,
    ]);
    await page.keyboard.press("Escape");

    // Enter runs the first item that holds the text, and the list closes
    await page.getByRole("button", { name: "Quick find" }).click();
    await page.keyboard.type("elevator_port");
    await page.keyboard.press("Enter");
    await expect(page.getByRole("dialog")).toHaveCount(0);
    await expect(page.getByText("Last: foils/elevator_port.")).toBeVisible();
  });

  await test.step("each mark has a name, and the four marks have four shapes", async () => {
    const names = await page.locator("[data-mark]").evaluateAll((all) =>
      all.map((mark) => ({
        role: mark.getAttribute("role"),
        name: mark.getAttribute("aria-label"),
      })),
    );
    // the marks of the trees, of the list of marks, of a card and of the parameters card
    expect(names.length).toBeGreaterThanOrEqual(10);
    for (const { role, name } of names) {
      expect(role).toBe("img");
      expect(name?.trim()).toBeTruthy();
    }
    // the drawing of each mark differs: the colour is not the only signal
    const shapes = await page.evaluate(() =>
      ["checked", "fault", "busy", "unchecked"].map((mark) =>
        [...document.querySelector(`[data-mark="${mark}"] svg`)!.children]
          .map((shape) => `${shape.tagName}.${shape.getAttribute("class")}`)
          .join(" "),
      ),
    );
    expect(new Set(shapes).size).toBe(4);
    // the mark of a row describes the row for a screen reader
    const fault = page
      .locator('[data-tree="each mark"]')
      .getByRole("treeitem", { name: "front_foil", exact: true });
    const described = await fault.getAttribute("aria-describedby");
    await expect(
      page.locator(`[id="${described}"] [data-mark="fault"]`),
    ).toHaveAttribute(
      "aria-label",
      "fault · sample: a check of this part failed",
    );
  });

  await test.step("the ring of a busy mark does not turn with reduced motion", async () => {
    const turn = page.locator('[data-mark="busy"] .turn').first();
    expect(
      await turn.evaluate((e) => getComputedStyle(e).animationName),
    ).not.toBe("none");
    await page.emulateMedia({ reducedMotion: "reduce" });
    expect(await turn.evaluate((e) => getComputedStyle(e).animationName)).toBe(
      "none",
    );
  });

  await test.step("the typed text of a text input has a contrast of 4.5:1 or more on its ground", async () => {
    const input = page
      .getByRole("searchbox", { name: "Filter the tree" })
      .first();
    await input.fill("rudder");
    await expect(input).toHaveValue("rudder");
    // the colour of the text, and the first ground behind it that is not clear
    const { text, ground } = await input.evaluate((element) => {
      const text = getComputedStyle(element).color;
      for (let box: Element | null = element; box; box = box.parentElement) {
        const ground = getComputedStyle(box).backgroundColor;
        if (!/^rgba\(.*, 0\)$|^transparent$/.test(ground))
          return { text, ground };
      }
      return { text, ground: "rgb(255, 255, 255)" };
    });
    /** The relative luminance of `rgb(r, g, b)` (WCAG 2). */
    const luminance = (colour: string): number => {
      const parts = /^rgb\((\d+), (\d+), (\d+)\)$/.exec(colour);
      expect(parts, `${colour} is rgb(r, g, b)`).not.toBeNull();
      const [r, g, b] = parts!.slice(1).map((part) => {
        const c = Number(part) / 255;
        return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
      });
      return 0.2126 * r + 0.7152 * g + 0.0722 * b;
    };
    const [low, high] = [luminance(text), luminance(ground)].sort(
      (a, b) => a - b,
    );
    expect(
      (high + 0.05) / (low + 0.05),
      `${text} on ${ground}`,
    ).toBeGreaterThanOrEqual(4.5);
  });
});

test("a tool that is a switch says its state, an action has none, and the switch Editor is at the right end; a card is made small and full again and its close button calls; the parameters card and the tabs of the files in their states", async ({
  page,
}) => {
  await opened(page);

  await test.step("a tool that is a switch says its state; an action has no state", async () => {
    const bar = page.getByRole("toolbar");
    const lattice = bar.getByRole("button", { name: "Lattice" });
    await expect(lattice).toHaveAttribute("aria-pressed", "false");
    await lattice.click();
    await expect(lattice).toHaveAttribute("aria-pressed", "true");
    const fit = bar.getByRole("button", { name: "Fit" });
    await expect(fit).not.toHaveAttribute("aria-pressed");
    await fit.click();
    await expect(page.getByText("Last action: Fit.")).toBeVisible();
    // the icon is above the label
    const [icon, label] = await Promise.all([
      fit.locator("[data-icon]").boundingBox(),
      fit.locator(".label").boundingBox(),
    ]);
    expect(icon!.y + icon!.height).toBeLessThanOrEqual(label!.y);
    // the switch Editor: on, at the right end, with no key in its hover text
    const editor = bar.getByRole("button", { name: "Editor" });
    await expect(editor).toHaveAttribute("aria-pressed", "true");
    await expect(editor).toHaveAttribute(
      "title",
      "Follow in the editor: on. A click on a thing shows its line in the editor",
    );
    await expect(bar.getByRole("button").last()).toHaveText("Editor");
    await editor.click();
    await expect(editor).toHaveAttribute("aria-pressed", "false");
    await expect(
      page.getByRole("button", { name: /F8|Show text/ }),
    ).toHaveCount(0);
  });

  await test.step("a card is made small and full again with its title; its close button calls; the drag edge", async () => {
    const card = page.locator("[data-card]", { hasText: "rudder_port" }).last();
    const title = card.locator("[data-card-title]");
    await expect(title).toHaveText("rudder_port");
    await expect(title).toHaveAttribute("aria-expanded", "true");
    await expect(card.getByText("from.incidence_deg")).toBeVisible();
    await title.click();
    await expect(title).toHaveAttribute("aria-expanded", "false");
    await expect(card.getByText("from.incidence_deg")).toBeHidden();
    await title.click();
    await expect(card.getByText("from.incidence_deg")).toBeVisible();
    await card.getByRole("button", { name: "Close rudder_port" }).click();
    await expect(page.getByText("closed 1 times")).toBeVisible();
    // the drag edge: the arrow keys make the card wider
    const edge = card.getByRole("separator");
    await edge.focus();
    await page.keyboard.press("ArrowRight");
    await expect(edge).toHaveAttribute("aria-valuenow", "356");
  });

  await test.step("the parameters card: the written values, a set in use, a refusal, no parameter", async () => {
    const cards = page.locator('[data-panel="params"]');
    await expect(cards).toHaveCount(4);
    const [written, set, refused, none] = [0, 1, 2, 3].map((k) => cards.nth(k));
    await expect(written.locator("[data-params-sets]")).toHaveText(
      /set:\s*\(written values\)/,
    );
    await expect(written.locator("[data-param] label")).toHaveText([
      "mass_kg",
      "incidence_deg",
    ]);
    await expect(written.getByRole("slider")).toHaveCount(2);
    await expect(set.locator("[data-params-sets]")).toHaveText(/set:\s*heavy/);
    await expect(set.locator('[data-param="mass_kg"] input')).toHaveValue(
      "70.00",
    );
    await expect(refused.locator("[data-params-refused]")).toContainText(
      "the set light is not in the params file",
    );
    await expect(
      refused.locator('[data-params-refused] [data-mark="fault"]'),
    ).toHaveCount(1);
    await expect(none.locator("[data-params-none]")).toHaveText(
      "the craft file asks for no parameter",
    );
  });

  await test.step("the tabs: the craft tab and two file tabs; a click chooses a tab, a close button closes its tab", async () => {
    const tabs = page.getByRole("tablist", { name: "Tabs of the page" });
    await expect(tabs.getByRole("tab")).toHaveText([
      /minipoc/,
      /front_251017_v4\.foil/,
      /MINIPOC_2m_cut\.stl/,
    ]);
    await expect(
      tabs.getByRole("tab", { name: /front_251017_v4/ }),
    ).toHaveAttribute("aria-selected", "true");
    await tabs.getByRole("tab", { name: /^minipoc$/ }).click();
    await expect(page.getByText("Active tab: the craft.")).toBeVisible();
    await page
      .getByRole("button", { name: "Close the tab MINIPOC_2m_cut.stl" })
      .click();
    await expect(tabs.getByRole("tab")).toHaveCount(2);
  });
});
