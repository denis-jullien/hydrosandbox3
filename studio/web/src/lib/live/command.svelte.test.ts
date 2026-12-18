// copied from fcs-webgui controller-view d4365cf, src/lib/sim/stores/simReset.test.ts
// The cases of simReset (one command at a time, the reply shown for 3 s, a failure with its
// message) for the four commands of the live desk through the studio link (design 8.4, 8.5).
// The 10 s limit is the server's (design 12.5): its failure comes as a `live_reply`.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type {
  LiveCommandMessage,
  LiveReplyMessage,
} from "#lib/link/protocol.ts";
import {
  Command,
  LINK_ENDED,
  NOT_SENT,
  RESULT_SHOWN_MS,
} from "./command.svelte.ts";

/** A command machine whose messages go to `sent`; `open` false: the link is not open. */
function made(open = true) {
  const sent: LiveCommandMessage[] = [];
  const command = new Command((message) => {
    if (!open) return false;
    sent.push(message);
    return true;
  });
  return { command, sent };
}

const reply = (
  id: number,
  success: boolean,
  message: string,
  action: LiveReplyMessage["action"] = "reset",
): LiveReplyMessage => ({
  type: "live_reply",
  id,
  action,
  success,
  message,
  t_s: 0,
});

describe("Command", () => {
  let warn: ReturnType<typeof vi.spyOn>;
  beforeEach(() => {
    vi.useFakeTimers();
    warn = vi.spyOn(console, "warn");
  });
  afterEach(() => {
    // runed says each event with no action of the state: the machine sends none
    expect(warn).not.toHaveBeenCalled();
    warn.mockRestore();
    vi.useRealTimers();
  });

  it("is idle at the start, with no message", () => {
    const { command } = made();
    expect(command.state).toBe("idle");
    expect(command.message).toBe("");
    expect(command.action).toBe(null);
  });

  it("a command goes with an id of the page; pending, then done with the reply, shown for RESULT_SHOWN_MS", () => {
    const { command, sent } = made();
    expect(command.send("reset")).toBe(true);
    expect(sent).toEqual([
      { type: "live_command", id: 1, action: "reset", steps: null },
    ]);
    expect(command.state).toBe("pending");
    expect(command.action).toBe("reset");
    command.take(
      reply(1, true, "epoch 1: the plant waits at step 0 for a command"),
    );
    expect(command.state).toBe("done");
    expect(command.message).toBe(
      "epoch 1: the plant waits at step 0 for a command",
    );
    expect(RESULT_SHOWN_MS).toBe(3000);
    vi.advanceTimersByTime(RESULT_SHOWN_MS - 1);
    expect(command.state).toBe("done");
    vi.advanceTimersByTime(1);
    expect(command.state).toBe("idle");
    expect(command.message).toBe("");
    expect(command.action).toBe(null);
  });

  it("a refusal (success false) shows as failed with its message, the 10 s limit of the server too", () => {
    const { command } = made();
    command.send("pause");
    command.take(reply(1, false, "not running", "pause"));
    expect(command.state).toBe("failed");
    expect(command.message).toBe("not running");
    vi.advanceTimersByTime(RESULT_SHOWN_MS);
    expect(command.state).toBe("idle");
    command.send("pause");
    command.take(reply(2, false, "no reply in 10 s", "pause"));
    expect(command.state).toBe("failed");
    expect(command.message).toBe("no reply in 10 s");
  });

  it("a step has its count; the other actions have none", () => {
    const { command, sent } = made();
    command.send("step", 4);
    expect(sent[0]).toEqual({
      type: "live_command",
      id: 1,
      action: "step",
      steps: 4,
    });
    expect(command.steps).toBe(4);
    command.take(reply(1, true, "4 of 4 steps", "step"));
    command.send("resume");
    expect(sent[1]).toEqual({
      type: "live_command",
      id: 2,
      action: "resume",
      steps: null,
    });
    expect(command.steps).toBe(null);
  });

  it("a step count outside 1 to 2000, or not whole, does not go (the server drops it with no reply)", () => {
    const { command, sent } = made();
    for (const steps of [0, 2001, 1.5, Number.NaN, undefined])
      expect(command.send("step", steps)).toBe(false);
    expect(command.send("reset", 4)).toBe(false);
    expect(sent).toEqual([]);
    expect(command.state).toBe("idle");
    expect(command.send("step", 2000)).toBe(true);
  });

  it("a reply with another id is ignored", () => {
    const { command } = made();
    command.send("reset");
    command.take(reply(7, true, "of another page"));
    expect(command.state).toBe("pending");
    command.take(reply(1, true, "reset"));
    expect(command.state).toBe("done");
    // a second reply of the same id while the result shows changes nothing
    command.take(reply(1, false, "again"));
    expect(command.state).toBe("done");
    expect(command.message).toBe("reset");
  });

  it("a second command while one is pending is refused", () => {
    const { command, sent } = made();
    expect(command.send("pause")).toBe(true);
    expect(command.send("reset")).toBe(false);
    expect(sent).toHaveLength(1);
    expect(command.action).toBe("pause");
  });

  it("a new command while a result shows goes, and the old result does not clear it", () => {
    const { command } = made();
    command.send("pause");
    command.take(reply(1, true, "paused", "pause"));
    vi.advanceTimersByTime(RESULT_SHOWN_MS - 10);
    expect(command.send("step", 1)).toBe(true);
    vi.advanceTimersByTime(10);
    expect(command.state).toBe("pending");
    expect(command.action).toBe("step");
  });

  it("a link that is not open: the command fails at once, with words that say why", () => {
    const { command, sent } = made(false);
    expect(command.send("reset")).toBe(false);
    expect(sent).toEqual([]);
    expect(command.state).toBe("failed");
    expect(command.message).toBe(NOT_SENT);
    vi.advanceTimersByTime(RESULT_SHOWN_MS);
    expect(command.state).toBe("idle");
  });

  it("the link to the server ends while a command is pending: it fails (no reply can come)", () => {
    const { command } = made();
    command.lost();
    expect(command.state).toBe("idle");
    command.send("reset");
    command.lost();
    expect(command.state).toBe("failed");
    expect(command.message).toBe(LINK_ENDED);
    // a late reply of the old link changes nothing
    command.take(reply(1, true, "reset"));
    expect(command.state).toBe("failed");
  });

  it("destroy clears the timer of the result", () => {
    const { command } = made();
    command.send("reset");
    command.take(reply(1, true, "reset"));
    command.destroy();
    expect(vi.getTimerCount()).toBe(0);
  });
});
