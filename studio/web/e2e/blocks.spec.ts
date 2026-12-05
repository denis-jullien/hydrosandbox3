// The blocks of the page on the gallery (`/gallery`, no server): the keys of the tree and its
// focus ring, Escape on the popover and on the command list, the name of each mark, the size
// of each text, the states of a tool and of a card.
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

test("the arrow keys move the focus in the tree, and the row of the focus has a ring", async ({
  page,
}) => {
  const tree = await opened(page);
  const row = (name: string) =>
    tree.getByRole("treeitem", { name, exact: true });
  // one row is in the tab order: the selected row
  await expect(tree.locator('[role="treeitem"][tabindex="0"]')).toHaveCount(1);
  await expect(tree.locator('[role="treeitem"][tabindex="0"]')).toHaveAttribute(
    "aria-label",
    "rudder_port",
  );

  await row("SOURCES").focus();
  await page.keyboard.press("ArrowDown");
  await expect.poll(() => focused(page)).toBe("References");
  // the ring: an outline that has a width
  const ring = await row("References").evaluate((element) => {
    const style = getComputedStyle(element);
    return { width: parseFloat(style.outlineWidth), style: style.outlineStyle };
  });
  expect(ring.width).toBeGreaterThan(0);
  expect(ring.style).not.toBe("none");
  await expect(tree.locator('[role="treeitem"][tabindex="0"]')).toHaveCount(1);
  await expect(row("References")).toHaveAttribute("tabindex", "0");

  // right on an open row: its first child; left: back to the row, then the row closes
  await page.keyboard.press("ArrowRight");
  await expect.poll(() => focused(page)).toBe("lifting_surfaces");
  await page.keyboard.press("ArrowLeft");
  await expect.poll(() => focused(page)).toBe("References");
  await expect(row("References")).toHaveAttribute("aria-expanded", "true");
  await page.keyboard.press("ArrowLeft");
  await expect(row("References")).toHaveAttribute("aria-expanded", "false");
  await expect(row("lifting_surfaces")).toHaveCount(0);
  await expect.poll(() => focused(page)).toBe("References");
  await page.keyboard.press("ArrowRight");
  await expect(row("References")).toHaveAttribute("aria-expanded", "true");

  // Home and End; up from the last row
  await page.keyboard.press("End");
  await expect.poll(() => focused(page)).toBe("step_ratio");
  await page.keyboard.press("ArrowUp");
  await expect.poll(() => focused(page)).toBe("normals");
  await page.keyboard.press("Home");
  await expect.poll(() => focused(page)).toBe("SOURCES");

  // Enter on a header closes and opens it and selects nothing
  await page.keyboard.press("Enter");
  await expect(row("SOURCES")).toHaveAttribute("aria-expanded", "false");
  await expect(row("References")).toHaveCount(0);
  await expect(row("SOURCES")).not.toHaveAttribute("aria-selected");
  await page.keyboard.press("Enter");
  await expect(row("SOURCES")).toHaveAttribute("aria-expanded", "true");
  await expect(row("rudder_port")).toHaveAttribute("aria-selected", "true");

  // Enter and the space key on a row select it
  await page.keyboard.press("ArrowDown");
  await page.keyboard.press("Enter");
  await expect(row("References")).toHaveAttribute("aria-selected", "true");
  await expect(row("rudder_port")).toHaveAttribute("aria-selected", "false");
  await page.keyboard.press("ArrowDown");
  await page.keyboard.press(" ");
  await expect(row("lifting_surfaces")).toHaveAttribute(
    "aria-selected",
    "true",
  );
  await expect.poll(() => focused(page)).toBe("lifting_surfaces");
});

test("a row has its level, a group below an open row, and a hover text with its full name", async ({
  page,
}) => {
  const tree = await opened(page);
  await expect(
    tree.getByRole("treeitem", { name: "CRAFT", exact: true }),
  ).toHaveAttribute("aria-level", "1");
  const foil = tree.getByRole("treeitem", { name: "front_foil", exact: true });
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
    .getByRole("treeitem", { name: /^front_foil_planform_from/ });
  const label = long.locator(".label");
  expect(
    await label.evaluate((e) => e.scrollWidth > e.clientWidth),
    "the label does not fit",
  ).toBe(true);
  await expect(long).toHaveAttribute(
    "title",
    /^front_foil_planform_from_the_step_file_of_october\n/,
  );
});

test("Enter on an open group row selects it and leaves it open; a click selects and opens a closed row, and never closes it; the chevron opens and closes", async ({
  page,
}) => {
  const tree = await opened(page);
  const parts = tree.getByRole("treeitem", { name: "Parts", exact: true });
  await expect(parts).toHaveAttribute("aria-expanded", "true");
  await parts.focus();
  for (const key of ["Enter", " "]) {
    await page.keyboard.press(key);
    await expect(parts).toHaveAttribute("aria-selected", "true");
    await expect(parts).toHaveAttribute("aria-expanded", "true");
  }
  // a click on a closed row selects it and opens it
  const joints = tree.getByRole("treeitem", { name: "Joints", exact: true });
  await expect(joints).toHaveAttribute("aria-expanded", "false");
  await joints.click();
  await expect(joints).toHaveAttribute("aria-selected", "true");
  await expect(joints).toHaveAttribute("aria-expanded", "true");
  // a click on an open row selects it and leaves it open (ruling L7)
  await parts.click();
  await expect(parts).toHaveAttribute("aria-selected", "true");
  await expect(parts).toHaveAttribute("aria-expanded", "true");
  await parts.click(); // a second click does not close it either
  await expect(parts).toHaveAttribute("aria-expanded", "true");
  // the chevron only opens or closes
  await parts.locator(".twisty").click();
  await expect(parts).toHaveAttribute("aria-expanded", "false");
  await joints.locator(".twisty").click();
  await expect(joints).toHaveAttribute("aria-expanded", "false");
  await expect(parts).toHaveAttribute("aria-selected", "true");
  await parts.locator(".twisty").click();
  await expect(parts).toHaveAttribute("aria-expanded", "true");
  // the sample row of the states table opens too
  const sample = page
    .locator("tr", { hasText: "A row of the tree" })
    .locator("td")
    .first();
  await sample.getByRole("treeitem", { name: "Parts" }).press("ArrowRight");
  await expect(sample.getByRole("treeitem")).toHaveCount(6);
});

test("a group row draws no icon: its name starts at the place of an icon and is a heading", async ({
  page,
}) => {
  const tree = await opened(page);
  const parts = tree.getByRole("treeitem", { name: "Parts", exact: true });
  const foil = tree.getByRole("treeitem", { name: "front_foil", exact: true });
  await expect(parts.locator("[data-icon]")).toHaveCount(0);
  await expect(foil.locator("[data-icon]")).toHaveCount(1);
  const left = async (part: Locator) => (await part.boundingBox())!.x;
  // the row of the foil is one level deeper: one step of 16 px to the right
  expect(await left(parts.locator(".label"))).toBe(
    (await left(foil.locator("[data-icon]"))) - 16,
  );
  const weight = (row: Locator) =>
    row.locator(".label").evaluate((e) => getComputedStyle(e).fontWeight);
  expect(await weight(parts)).toBe("500");
  expect(await weight(foil)).toBe("400");
});

test("the selected row stays in view when rows come above it, and a scroll of the person stays", async ({
  page,
}) => {
  const tree = await opened(page);
  const card = page.locator('[data-tree="as recorded"] [data-card]');
  const body = card.locator(".body");
  const row = (name: string) =>
    tree.getByRole("treeitem", { name, exact: true });
  /** True when all of the row is inside the body of the card. */
  const shows = (name: string) =>
    row(name).evaluate((element) => {
      const at = element.getBoundingClientRect();
      const view = element.closest(".body")!.getBoundingClientRect();
      return at.top >= view.top - 1 && at.bottom <= view.bottom + 1;
    });
  const scrollTop = () => body.evaluate((element) => element.scrollTop);

  // Sensors is selected and in view; the 21 rows of Values open above it and push it out
  await row("Sensors").click();
  await expect.poll(() => shows("Sensors")).toBe(true);
  await row("Values").locator(".twisty").click();
  await expect(row("x_ref_lcb_m")).toBeVisible();
  await expect.poll(() => shows("Sensors")).toBe(true);

  // the person scrolls to the top: Sensors is out of view; rows that open do not bring it back
  await body.evaluate((element) => (element.scrollTop = 0));
  await expect.poll(() => shows("Sensors")).toBe(false);
  await row("Source files").locator(".twisty").click();
  await expect(row("front")).toBeVisible();
  await expect.poll(scrollTop).toBe(0);
  await expect.poll(() => shows("Sensors")).toBe(false);

  // a new selection comes into view
  await page.keyboard.press("End");
  await page.keyboard.press("Enter");
  await expect(row("step_ratio")).toHaveAttribute("aria-selected", "true");
  await expect.poll(() => shows("step_ratio")).toBe(true);
});

test("Escape closes the open popover and the command list", async ({
  page,
}) => {
  await opened(page);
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

  // Enter runs the first item that holds the text, and the list closes
  await page.getByRole("button", { name: "Quick find" }).click();
  await page.keyboard.type("elevator_port");
  await page.keyboard.press("Enter");
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(page.getByText("Last: parts/aft/elevator_port.")).toBeVisible();
});

test("each mark has a name, and the four marks have four shapes", async ({
  page,
}) => {
  await opened(page);
  const marks = page.locator("[data-mark]");
  const names = await marks.evaluateAll((all) =>
    all.map((mark) => ({
      role: mark.getAttribute("role"),
      name: mark.getAttribute("aria-label"),
    })),
  );
  expect(names.length).toBeGreaterThan(20);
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

test("the ring of a busy mark does not turn with reduced motion", async ({
  page,
}) => {
  await opened(page);
  const turn = page.locator('[data-mark="busy"] .turn').first();
  expect(
    await turn.evaluate((e) => getComputedStyle(e).animationName),
  ).not.toBe("none");
  await page.emulateMedia({ reducedMotion: "reduce" });
  expect(await turn.evaluate((e) => getComputedStyle(e).animationName)).toBe(
    "none",
  );
});

test("each text of the gallery is 13 px or more", async ({ page }) => {
  await opened(page);
  await page.evaluate(() => document.fonts.ready);
  expect(await leastText(page)).toBeGreaterThanOrEqual(13);
});

test("the typed text of a text input has a contrast of 4.5:1 or more on its ground", async ({
  page,
}) => {
  await opened(page);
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

test("a tool that is a switch says its state; an action has no state", async ({
  page,
}) => {
  await opened(page);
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
});

test("a card is made small and full again with its title; its close button calls", async ({
  page,
}) => {
  await opened(page);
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
