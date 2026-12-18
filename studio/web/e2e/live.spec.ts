// The live desk on the record of a real tap stream (design 13 of the live desk, the row of
// live.spec.ts): the record of the MiniPOC, then `live_minipoc` (record.ts; the tap read the
// MiniPOC loop with the trim controller in real time), replayed on a routed websocket. Each
// state of 8.2 with the text after the row LIVE, its mark, the band, the foot word and the
// buttons of the time strip; a part that moved with the pose; the water plane and its switch; a
// command and its reply, and a failed reply; the old pose with less colour; the Flight card; LIVE
// with no craft. The record has no `faulted` state and no `match: "other"`: the messages of these
// are written by hand below (marked), in the shapes of protocol.ts and by the rules of the
// server (studio/server/hydrosandbox_studio/live.py), as small_stream.json of the server tests.
import { expect, test, type Page } from "@playwright/test";
import type {
  LiveDiagnosticsMessage,
  LiveLinkMessage,
  LivePoseMessage,
  LiveRunMessage,
  LiveTreeMessage,
  TreeNode,
} from "../src/lib/link/protocol.ts";
import {
  liveStep,
  recorded,
  recordedOf,
  recordedStep,
  type LiveStep,
  type Recorded,
} from "../src/lib/testing/record.ts";
import { replay, twoFrames, withLive } from "./replay.ts";

/** Open the page on the MiniPOC, wait for its parts; `to(step)` then sends the messages of
 *  `live_minipoc` up to the end of `step` (with no `live_reply`: the test answers the
 *  commands). */
async function opened(page: Page) {
  const live = withLive();
  const run = await replay(page, live.record);
  await page.goto("/?gl=webgl2");
  await run.open;
  run.send(0, live.craft);
  await page.waitForFunction(() => (window as any).__studio?.drawnParts === 9);
  let at = live.craft;
  const to = (step: LiveStep) => {
    const end = live.endOf(step);
    run.send(at, end);
    at = end;
  };
  return { ...run, to };
}

const tree = (page: Page) => page.locator('[data-panel="tree"]');
const row = (page: Page, id: string) =>
  tree(page).locator(`[data-row="${id}"]`);
/** The words of the band lines of the header. */
const bandOf = (page: Page) =>
  page.locator('[data-area="header"] .header-line .line-words');
const plantWord = (page: Page) =>
  page.locator('[data-area="foot"] [data-plant]');
const strip = (page: Page) => page.locator("[data-time-strip]");
/** The commands of the buttons of the time strip, in their order. */
const buttonsOf = (page: Page) =>
  strip(page)
    .locator("[data-command]")
    .evaluateAll((all) =>
      all.map((each) => (each as HTMLElement).dataset.command),
    );
const commandLine = (page: Page) => page.locator("[data-command-line]");
const viewCanvas = (page: Page) => page.locator("canvas.view");
/** The card of the plots of the dock (the Flight card). */
const flightCard = (page: Page) =>
  page.locator("[data-card]").filter({ has: page.locator("[data-chart]") });

type Shown = {
  /** The text after the label of the row LIVE (the note of the server). */
  after: string;
  /** The mark of the row LIVE, or null. */
  mark: string | null;
  /** The band lines of the live desk (none: []). */
  band: string[];
  /** The word of the plant in the foot line. */
  foot: string;
  /** The buttons of the time strip; null: no time strip. */
  buttons: string[] | null;
};

/** The page shows the state of the link as `shown` (8.2, the columns of the row LIVE, the
 *  band and the time strip; 8.3, the foot line). */
async function shows(page: Page, shown: Shown) {
  const live = row(page, "s/live");
  await expect(live.locator("[data-after]")).toHaveText(shown.after);
  if (shown.mark === null)
    await expect(live.locator("[data-mark]")).toHaveCount(0);
  else
    await expect(live.locator("[data-mark]")).toHaveAttribute(
      "data-mark",
      shown.mark,
    );
  await expect(bandOf(page)).toHaveText(shown.band);
  await expect(plantWord(page)).toHaveText(shown.foot);
  if (shown.buttons === null) await expect(strip(page)).toHaveCount(0);
  else await expect.poll(() => buttonsOf(page)).toEqual(shown.buttons);
}

/** The loft point 0 of `part` where the view draws it now, body axes. */
const pointOf = (page: Page, part: string): Promise<number[]> =>
  page.evaluate((p) => (window as any).__studio.pointOf(p, 0), part);

/** Wait until the view drew the pose of `step` (the measure hook `posed`). */
async function drawnStep(page: Page, epoch: number, step: number) {
  await expect
    .poll(() =>
      page.evaluate(() => {
        const posed = (window as any).__studio.posed;
        return posed === null ? null : [posed.epoch, posed.step];
      }),
    )
    .toEqual([epoch, step]);
}

// ---- Messages written by hand (no real run gave them) ----

/** A row of LIVE in the shape of `_node` of live.py. */
function node(
  id: string,
  label: string,
  state: TreeNode["state"],
  extra: Partial<TreeNode> & Pick<TreeNode, "icon">,
): TreeNode {
  return {
    id,
    label,
    state,
    note: null,
    count: null,
    thing: null,
    mark: null,
    inside: null,
    group: null,
    gate: null,
    built: false,
    shows: null,
    children: [],
    ...extra,
  } as TreeNode;
}

/** HAND-WRITTEN: the plant faults after the state running of the record. The statuses of the
 *  server form `small_stream.json` (`hs_plant: not_a_number`, the line `FAULT_LINE` of the
 *  reference step; `hs_plant: notes` "faulted") join the statuses of the record; the link
 *  note is that line; the tree follows `Live.tree` of live.py (WORDS "faulted", STATE_OF
 *  "error", MARK_OF "fault", LEVEL_MARK, the count of the statuses with a mark: level error). */
function faulted(): Recorded[] {
  const line = "fault, not a number in gamma";
  const held = recordedOf(
    "live_minipoc",
    "live_diagnostics",
    liveStep("running"),
  );
  const byName = new Map(held.statuses.map((s) => [s.name, s]));
  const stamp_s = 3.04;
  byName.set("hs_plant: notes", {
    name: "hs_plant: notes",
    hardware_id: "hs_plant",
    level: "warn",
    message: "faulted",
    values: [],
    stamp_s,
  });
  byName.set("hs_plant: not_a_number", {
    name: "hs_plant: not_a_number",
    hardware_id: "hs_plant",
    level: "error",
    message: line,
    values: [],
    stamp_s,
  });
  const statuses = [...byName.values()];
  const diagnostics: LiveDiagnosticsMessage = {
    type: "live_diagnostics",
    statuses,
    t_s: 0,
  };
  const link: LiveLinkMessage = {
    type: "live_link",
    state: "faulted",
    note: line,
    since_s: 0,
    source: "plant",
    t_s: 0,
  };
  const levelState = { ok: "good", warn: "good", error: "error", stale: "old" };
  const statusRows = statuses.map((s) =>
    node(`live/diagnostics/${s.name}`, s.name, levelState[s.level] as never, {
      icon: "diagnostic",
      note: s.message || null,
      thing: `live.diagnostics.${s.name}`,
      mark: s.level === "error" ? "fault" : null,
    }),
  );
  const marked = statuses.filter((s) => s.level === "error").length;
  const rows = [
    node("live/plant", "Plant", "error", {
      icon: "plant",
      note: "faulted",
      thing: "live.plant",
      mark: "fault",
    }),
    node("live/diagnostics", "Diagnostics", "good", {
      icon: "diagnostic",
      count: marked || null,
      mark: "fault",
      children: statusRows,
    }),
    node("live/plots", "Plots", "good", {
      icon: "plot",
      children: [
        node("live/plots/flight", "Flight", "good", {
          icon: "plot",
          thing: "live.plots.flight",
        }),
      ],
    }),
  ];
  const liveTree: LiveTreeMessage = {
    type: "live_tree",
    nodes: [
      node("s/live", "LIVE", "good", {
        icon: "section",
        note: "faulted",
        mark: "fault",
        children: rows,
      }),
    ],
    t_s: 0,
  };
  return [diagnostics, link, liveTree].map((message) => ({
    message: message as Recorded["message"],
    frames: [],
  }));
}

/** HAND-WRITTEN: the run and the pose of a plant whose craft does not match the craft file
 *  (`match` "other" or "unknown"): the last run and the last pose of the state running of
 *  the record with that match, and the pose with no frame (the tap sends no frame then:
 *  `tap/core.py`); its water and its truth stay. */
function matched(match: "other" | "unknown", reason: string): Recorded[] {
  const upTo = recorded("live_minipoc", liveStep("running"));
  const run = [...upTo].reverse().find((r) => r.message.type === "live_run")!
    .message as LiveRunMessage;
  const pose = [...upTo].reverse().find((r) => r.message.type === "live_pose")!;
  const message = pose.message as LivePoseMessage;
  return [
    {
      message: { ...run, match, match_reason: reason },
      frames: [],
    },
    {
      message: {
        ...message,
        frames: [],
        arrays: [
          { name: "frame_rotations", dtype: "f4", shape: [0, 3, 3] },
          { name: "frame_positions", dtype: "f4", shape: [0, 3] },
          message.arrays[2],
        ],
      } as LivePoseMessage,
      frames: [new ArrayBuffer(0), new ArrayBuffer(0), pose.frames[2]],
    },
  ];
}

// ---- The tests ----

test("each state of the link of the record (8.2): the row LIVE, its mark, the band, the foot word and the buttons of the time strip", async ({
  page,
}) => {
  const live = await opened(page);
  await test.step("no tap (the end of the record of the craft)", async () => {
    await expect(row(page, "s/live").locator("[data-after]")).toHaveText(
      "No link to a plant",
    );
    await expect(row(page, "live/plant")).toHaveAttribute(
      "aria-label",
      "No link to a plant",
    );
    await shows(page, {
      after: "No link to a plant",
      mark: null,
      band: [],
      foot: "no tap",
      buttons: null,
    });
  });
  const states: [LiveStep, Shown][] = [
    [
      "no plant",
      {
        after: "Waits for a plant",
        mark: null,
        band: [],
        foot: "no plant",
        buttons: null,
      },
    ],
    [
      "waiting",
      {
        after: "waits for the first command",
        mark: "busy",
        band: [],
        foot: "plant waiting",
        buttons: ["pause", "reset"],
      },
    ],
    [
      "running",
      {
        after: "running",
        mark: null,
        band: [],
        foot: "plant running",
        buttons: ["pause", "reset"],
      },
    ],
    [
      "paused",
      {
        after: "paused at t = 3.045 s",
        mark: null,
        band: [],
        foot: "plant paused",
        buttons: ["resume", "step", "reset"],
      },
    ],
    [
      "step 4",
      {
        after: "paused at t = 3.065 s",
        mark: null,
        band: [],
        foot: "plant paused",
        buttons: ["resume", "step", "reset"],
      },
    ],
    [
      "resumed",
      {
        after: "resumed, no step yet",
        mark: "busy",
        band: [],
        foot: "plant waiting",
        buttons: ["pause", "reset"],
      },
    ],
    [
      "running again",
      {
        after: "running",
        mark: null,
        band: [],
        foot: "plant running",
        buttons: ["pause", "reset"],
      },
    ],
    [
      "waiting in epoch 1",
      {
        after: "waits for the first command",
        mark: "busy",
        band: [],
        foot: "plant waiting",
        buttons: ["pause", "reset"],
      },
    ],
    [
      "running in epoch 1",
      {
        after: "running",
        mark: null,
        band: [],
        foot: "plant running",
        buttons: ["pause", "reset"],
      },
    ],
    [
      "stale",
      {
        after: "no message for 5 s",
        mark: "fault",
        band: ["No message from the plant for 5 s."],
        foot: "plant stale",
        buttons: null,
      },
    ],
    [
      "no tap",
      {
        after: "No link to a plant",
        mark: null,
        band: [],
        foot: "no tap",
        buttons: null,
      },
    ],
  ];
  for (const [step, shown] of states)
    await test.step(step, async () => {
      live.to(step); // with the steps before it that the list skips ("reset": no new state)
      await shows(page, shown);
      if (step === "running") {
        // the time and the measured real-time factor of running (8.2), sim time of the pose
        await expect(strip(page).locator("[data-time]")).toContainText(
          "t 3.040 s",
        );
        await expect(strip(page).locator("[data-time]")).toContainText(
          "epoch 0",
        );
        await expect(strip(page).locator("[data-time]")).toContainText("RT ");
        await expect(strip(page).locator('[data-command="step"]')).toHaveCount(
          0,
        );
      }
      if (step === "paused")
        // one controller period of the run (20 ms / 5 ms), 8.4
        await expect(strip(page).locator('[data-command="step"]')).toHaveText(
          "Step 4",
        );
      if (step === "stale" || step === "no tap")
        // the row Plant of a stale link has the fault mark; at no tap it is one row again
        await expect(
          row(page, "live/plant").locator("[data-mark]"),
        ).toHaveCount(step === "stale" ? 1 : 0);
      if (step === "stale")
        await expect(plantWord(page)).toHaveClass(/foot-fault/);
    });
});

test("faulted (written by hand): the fault mark on LIVE and on its status row, the band with the first health line, Reset alone in the time strip", async ({
  page,
}) => {
  const live = await opened(page);
  live.to("running");
  await shows(page, {
    after: "running",
    mark: null,
    band: [],
    foot: "plant running",
    buttons: ["pause", "reset"],
  });
  live.sendMade(faulted());
  await shows(page, {
    after: "faulted",
    mark: "fault",
    band: [
      "The plant faulted at t = 3.040 s: fault, not a number in gamma. Reset the plant.",
    ],
    foot: "plant faulted",
    buttons: ["reset"],
  });
  await expect(plantWord(page)).toHaveClass(/foot-fault/);
  await expect(
    row(page, "live/diagnostics/hs_plant: not_a_number").locator("[data-mark]"),
  ).toHaveAttribute("data-mark", "fault");
  // the last pose stays (8.2: "the last pose"), with its full colour
  await expect(viewCanvas(page)).not.toHaveClass(/\bold\b/);
});

test("a part that moved: the live pose puts a point of the raked elevator where the core puts it; a part of the body does not move", async ({
  page,
}) => {
  const live = await opened(page);
  await twoFrames(page);
  // at zero joint angles (no pose): the point of the arrays of the part
  const zero = await pointOf(page, "elevator_stbd");
  zero.forEach((v, k) =>
    expect(v).toBeCloseTo([0.065464, 0.237341, 0.278971][k], 5),
  );
  const foil = await pointOf(page, "front_foil");
  live.to("running");
  await drawnStep(page, 0, 608);
  // the core (hs.export.frame_motion of vessels/minipoc/minipoc.py at the angles of the pose of
  // step 608, rake_stbd.angle 0.0496338 rad, R @ x0 + p in float64): the value that
  // src/lib/view/live_pose.test.ts pins
  const posed = await pointOf(page, "elevator_stbd");
  posed.forEach((v, k) =>
    expect(v).toBeCloseTo(
      [0.08261774274849251, 0.2373410016298294, 0.2794971004467997][k],
      5,
    ),
  );
  expect(posed[0] - zero[0]).toBeGreaterThan(0.017); // the point moved 17 mm forward
  expect(await pointOf(page, "front_foil")).toEqual(foil);
});

test("the match other (written by hand): the band, the parts at zero angles, the water and the plots stay; the match unknown: no band, the parts at zero angles, the strip and the plots work", async ({
  page,
}) => {
  const live = await opened(page);
  live.to("running");
  await drawnStep(page, 0, 608);
  const charts = page.locator("[data-chart] .chart-value");
  await expect(charts).toHaveCount(4);
  live.sendMade(matched("other", "the mechanism differs"));
  await expect(bandOf(page)).toHaveText([
    "The plant flies another craft than this file (the mechanism differs): the parts do not move.",
  ]);
  await expect
    .poll(() => pointOf(page, "elevator_stbd"))
    .toEqual([
      expect.closeTo(0.065464, 5),
      expect.closeTo(0.237341, 5),
      expect.closeTo(0.278971, 5),
    ]);
  expect(await page.evaluate(() => (window as any).__studio.water)).toBe(true);
  for (const value of await charts.all())
    await expect(value).toHaveText(/^-?\d+\.\d{3}$/);
  await shows(page, {
    after: "running",
    mark: null,
    band: [
      "The plant flies another craft than this file (the mechanism differs): the parts do not move.",
    ],
    foot: "plant running",
    buttons: ["pause", "reset"],
  });
  // Review Focus 4 of the plan: a craft file with an error while the plant runs
  live.sendMade(matched("unknown", "the last picture of the craft failed"));
  await expect(bandOf(page)).toHaveText([]);
  await shows(page, {
    after: "running",
    mark: null,
    band: [],
    foot: "plant running",
    buttons: ["pause", "reset"],
  });
  await expect
    .poll(() => pointOf(page, "elevator_stbd"))
    .toEqual([
      expect.closeTo(0.065464, 5),
      expect.closeTo(0.237341, 5),
      expect.closeTo(0.278971, 5),
    ]);
  for (const value of await charts.all())
    await expect(value).toHaveText(/^-?\d+\.\d{3}$/);
});

test("the water plane: drawn with the live pose, off and on again by its switch on the row Plant; none before a pose", async ({
  page,
}) => {
  const live = await opened(page);
  const water = () => page.evaluate(() => (window as any).__studio.water);
  expect(await water()).toBe(false);
  live.to("running");
  await drawnStep(page, 0, 608);
  expect(await water()).toBe(true);
  await row(page, "live/plant").click();
  const toggle = page.getByRole("button", { name: /Water plane/ });
  await expect(toggle).toHaveAttribute("aria-pressed", "true");
  await toggle.click();
  await expect(toggle).toHaveAttribute("aria-pressed", "false");
  await expect.poll(water).toBe(false);
  await toggle.click();
  await expect(toggle).toHaveAttribute("aria-pressed", "true");
  await expect.poll(water).toBe(true);
});

test("the commands: each button sends its live_command with an id of the page; the reply of the same id shows in the strip; then the state of the plant changes the buttons", async ({
  page,
}) => {
  const live = await opened(page);
  live.to("running");
  await expect.poll(() => buttonsOf(page)).toEqual(["pause", "reset"]);
  // the text of each reply is the text of the real run (the record, its replies 1 to 4)
  const words = (step: LiveStep) =>
    recordedOf("live_minipoc", "live_reply", liveStep(step)).message;

  await test.step("Pause", async () => {
    await strip(page).locator('[data-command="pause"]').click();
    const pause = await live.command(1);
    expect(pause).toEqual({
      type: "live_command",
      id: 1,
      action: "pause",
      steps: null,
    });
    await expect(commandLine(page)).toHaveText("Pause: waits for the reply");
    for (const each of await strip(page).locator("[data-command]").all())
      await expect(each).toBeDisabled();
    live.reply(pause, true, words("paused"));
    await expect(commandLine(page)).toHaveText("Pause: paused");
    live.to("paused");
    await expect
      .poll(() => buttonsOf(page))
      .toEqual(["resume", "step", "reset"]);
  });
  await test.step("Step 4", async () => {
    await strip(page).locator('[data-command="step"]').click();
    const step = await live.command(2);
    expect(step).toEqual({
      type: "live_command",
      id: 2,
      action: "step",
      steps: 4,
    });
    live.reply(step, true, words("step 4"));
    await expect(commandLine(page)).toHaveText("Step 4: 4 of 4 steps");
    live.to("step 4");
    await expect(row(page, "s/live").locator("[data-after]")).toHaveText(
      "paused at t = 3.065 s",
    );
  });
  await test.step("Resume", async () => {
    await strip(page).locator('[data-command="resume"]').click();
    const resume = await live.command(3);
    expect(resume).toMatchObject({ id: 3, action: "resume", steps: null });
    live.reply(resume, true, words("resumed"));
    await expect(commandLine(page)).toHaveText("Resume: running");
    live.to("running again");
    await expect.poll(() => buttonsOf(page)).toEqual(["pause", "reset"]);
  });
  await test.step("Reset", async () => {
    await strip(page).locator('[data-command="reset"]').click();
    const reset = await live.command(4);
    expect(reset).toMatchObject({ id: 4, action: "reset", steps: null });
    live.to("reset");
    live.reply(reset, true, words("waiting in epoch 1"));
    await expect(commandLine(page)).toHaveText(
      "Reset: epoch 1: the plant waits at step 0 for a command",
    );
    live.to("waiting in epoch 1");
    await expect(strip(page).locator("[data-time]")).toContainText("epoch 1");
  });
  expect(live.commands()).toHaveLength(4);
});

test("a failed reply shows its line with the fault mark: the time limit of the server, then the end of the link to the plant (Review Focus 5); the buttons come back", async ({
  page,
}) => {
  const live = await opened(page);
  live.to("running");
  await strip(page).locator('[data-command="pause"]').click();
  const first = await live.command(1);
  live.reply(first, false, "no reply in 10 s");
  await expect(commandLine(page)).toHaveText("Pause: no reply in 10 s");
  await expect(commandLine(page)).toHaveAttribute("data-failed", "");
  await expect(commandLine(page).locator("[data-mark]")).toHaveAttribute(
    "data-mark",
    "fault",
  );
  // a new command while a result shows goes (8.4, simReset of fcs-webgui)
  await expect(strip(page).locator('[data-command="pause"]')).toBeEnabled();
  await strip(page).locator('[data-command="pause"]').click();
  const second = await live.command(2);
  expect(second.id).toBe(2);
  live.reply(second, false, "the link to the plant ended");
  await expect(commandLine(page)).toHaveText(
    "Pause: the link to the plant ended",
  );
  await expect(commandLine(page)).toHaveAttribute("data-failed", "");
  // the result line goes after 3 s (RESULT_SHOWN_MS of 8.4)
  await expect(commandLine(page)).toHaveCount(0, { timeout: 6_000 });
});

test("the old pose: stale and the held pose at no tap draw with less colour; running draws with full colour", async ({
  page,
}) => {
  const live = await opened(page);
  live.to("running in epoch 1");
  await drawnStep(page, 1, 412);
  await expect(viewCanvas(page)).not.toHaveClass(/\bold\b/);
  expect(
    await viewCanvas(page).evaluate((c) => getComputedStyle(c).filter),
  ).toBe("none");
  live.to("stale");
  await expect(viewCanvas(page)).toHaveClass(/\bold\b/);
  expect(
    await viewCanvas(page).evaluate((c) => getComputedStyle(c).filter),
  ).toMatch(/^saturate\(0\.\d+\)$/);
  // the pose stays: the parts do not go back to zero angles
  expect((await pointOf(page, "elevator_stbd"))[0]).toBeGreaterThan(0.08);
  live.to("no tap");
  await expect(viewCanvas(page)).toHaveClass(/\bold\b/);
  expect(await page.evaluate(() => (window as any).__studio.water)).toBe(true);
});

test("the Flight card: four charts with the names and units of 8.3, the windows 10, 30 and 60 s kept by the browser, the reset mark and no sample of the old epoch after a reset (Review Focus 2)", async ({
  page,
  context,
}) => {
  const live = await opened(page);
  live.to("running");
  const card = flightCard(page);
  await expect(card.locator("[data-card-title]")).toHaveText("Flight");
  await expect(card.locator("[data-chart] .chart-label")).toHaveText([
    "down",
    "forward",
    "roll",
    "pitch",
  ]);
  await expect(card.locator("[data-chart] .chart-unit")).toHaveText([
    "m",
    "m/s",
    "rad",
    "rad",
  ]);
  // the newest values of the record at 3.040 s (3 decimals)
  await expect(card.locator("[data-chart] .chart-value")).toHaveText([
    "-0.150",
    "5.993",
    "0.005",
    "-0.050",
  ]);
  const windows = card.locator("[data-window]");
  await expect(windows).toHaveText(["10 s", "30 s", "60 s"]);
  await expect(card.locator('[data-window="30"]')).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  await card.locator('[data-window="10"]').click();
  await expect(card.locator('[data-window="10"]')).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  await expect(card.locator('[data-window="30"]')).toHaveAttribute(
    "aria-pressed",
    "false",
  );
  await expect(card.locator("[data-reset-mark]")).toHaveCount(0);

  live.to("running again");
  live.to("reset");
  await expect(card.locator("[data-reset-mark]")).toHaveText(
    "reset at epoch 1",
  );
  // the samples of epoch 0 are dropped: no value until the first batch of epoch 1
  await expect(card.locator("[data-chart] .chart-value")).toHaveText([
    "",
    "",
    "",
    "",
  ]);
  live.to("running in epoch 1");
  await expect(card.locator("[data-chart] .chart-value")).toHaveText([
    /^-?\d+\.\d{3}$/,
    /^-?\d+\.\d{3}$/,
    /^-?\d+\.\d{3}$/,
    /^-?\d+\.\d{3}$/,
  ]);
  await expect(card.locator("[data-reset-mark]")).toHaveText(
    "reset at epoch 1",
  );

  await test.step("a second page of the same browser keeps the window 10 s", async () => {
    const second = await context.newPage();
    const again = await opened(second);
    again.to("running");
    await expect(
      flightCard(second).locator('[data-window="10"]'),
    ).toHaveAttribute("aria-pressed", "true");
    await second.close();
  });
});

test("LIVE with no craft: a first load that failed, then the record of the tap; the tree card has the fault and LIVE alone; the row Plant opens its panel", async ({
  page,
}) => {
  const record = [
    recorded("small", 1)[0],
    ...recordedStep("small", 3),
    ...recorded("live_minipoc", liveStep("running")),
  ];
  const run = await replay(page, record);
  await page.goto("/?gl=webgl2");
  await run.open;
  run.send(0, record.length);
  await expect(tree(page)).toContainText("small.py has 1 error");
  await expect(
    tree(page).locator('[role="treeitem"][aria-level="1"]'),
  ).toHaveCount(1);
  await expect(row(page, "s/live").locator("[data-after]")).toHaveText(
    "running",
  );
  await row(page, "live/plant").click();
  const panel = page.locator('[data-panel="selection"]');
  await expect(panel.locator("[data-card-title]")).toHaveText("Plant");
  await expect(panel).toContainText("running");
  await expect(page.locator('[data-area="header"] [data-crumb]')).toHaveText([
    "Live",
    "Plant",
  ]);
  await expect.poll(() => buttonsOf(page)).toEqual(["pause", "reset"]);
});
