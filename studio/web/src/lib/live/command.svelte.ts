// copied from fcs-webgui controller-view d4365cf, src/lib/sim/stores/simReset.ts
// A command of the live desk (design 8.4, 8.5): reset, pause, resume or step N of the plant,
// through the studio link (`live_command`, design 12.2), not through Foxglove. One command at a
// time; its reply (`live_reply`: success, message) shows for `RESULT_SHOWN_MS`.
//
// The process of a command is a `FiniteStateMachine` of runed: idle → pending → done | failed →
// idle after `RESULT_SHOWN_MS`. A command while one is pending is refused; a command while a
// result shows goes (as simReset). The page chooses the id of a command (a count of this
// page); a reply with another id is not of this command. The 10 s limit of simReset
// (`RESET_TIMEOUT_MS`) is the server's (design 12.5): it answers "no reply in 10 s" itself, also
// when no tap is linked and when the tap leaves. The page keeps two failures that the server
// cannot send: the link to the server is not open at the send, and the link ends while the
// command is pending (the server sends no reply to a page that closed).
import { FiniteStateMachine } from "runed";
import type {
  LiveAction,
  LiveCommandMessage,
  LiveReplyMessage,
} from "#lib/link/protocol.ts";

/** How long the reply stays shown before the strip is idle again, ms (design 8.4; fcs-webgui
 *  `RESULT_SHOWN_MS` of `simReset.ts`). */
export const RESULT_SHOWN_MS = 3000;
/** The most steps of one `step` command (design 8.4: `MAX_STEPS_PER_CALL` of the plant node;
 *  the server drops a `live_command` with more, with no reply: `protocol.MOST_STEPS`). */
export const MOST_STEPS = 2000;

/** The failure of a command when the link to the server is not open (no design text). */
export const NOT_SENT =
  "the link to the studio server is not open: the command did not go";
/** The failure of a pending command when the link to the server ends (no design text). */
export const LINK_ENDED = "the link to the studio server ended: no reply came";

export type CommandState = "idle" | "pending" | "done" | "failed";
type CommandEvent = "send" | "succeed" | "fail" | "clear";

/** True when `steps` is a count of steps that the server takes: a whole number from 1 to
 *  `MOST_STEPS`. */
export function isSteps(steps: unknown): steps is number {
  return (
    Number.isInteger(steps) &&
    (steps as number) >= 1 &&
    (steps as number) <= MOST_STEPS
  );
}

export class Command {
  /** The action of the command that is pending or whose result shows, or null. */
  action = $state<LiveAction | null>(null);
  /** The steps of that command (a `step`), or null. */
  steps = $state<number | null>(null);
  /** The message of the reply or of the failure; "" while idle or pending. */
  message = $state("");
  private readonly machine: FiniteStateMachine<CommandState, CommandEvent>;
  private readonly sendMessage: (message: LiveCommandMessage) => boolean;
  /** The id of the last command of this page (the first is 1). */
  private last = 0;
  private timer: ReturnType<typeof setTimeout> | null = null;

  /** `sendMessage`: sends a message to the server; false when the link is not open. */
  constructor(sendMessage: (message: LiveCommandMessage) => boolean) {
    this.sendMessage = sendMessage;
    const nothing = () => {};
    const shown = {
      _enter: () => this.arm(),
      _exit: () => this.disarm(),
      send: "pending",
      clear: "idle",
      succeed: nothing,
      fail: nothing,
    } as const;
    this.machine = new FiniteStateMachine<CommandState, CommandEvent>("idle", {
      idle: {
        send: "pending",
        succeed: nothing,
        fail: nothing,
        clear: nothing,
      },
      pending: {
        succeed: "done",
        fail: "failed",
        send: nothing,
        clear: nothing,
      },
      done: shown,
      failed: shown,
    });
  }

  /** The state of the command. */
  get state(): CommandState {
    return this.machine.current;
  }

  /** Send the command `action` (`steps` for `step`: 1 to `MOST_STEPS`). False when it did not
   *  go: a command is pending, `steps` is not right for the action, or the link is not open
   *  (then the command failed, with the words of `NOT_SENT`). */
  send(action: LiveAction, steps?: number): boolean {
    if (this.state === "pending") return false;
    if (action === "step" ? !isSteps(steps) : steps !== undefined) return false;
    const id = (this.last += 1);
    this.action = action;
    this.steps = action === "step" ? (steps as number) : null;
    this.message = "";
    this.machine.send("send");
    const sent = this.sendMessage({
      type: "live_command",
      id,
      action,
      steps: this.steps,
    });
    if (!sent) this.settle(false, NOT_SENT);
    return sent;
  }

  /** Take a reply of the server: the reply of the pending command ends it. */
  take(reply: LiveReplyMessage): void {
    if (this.state !== "pending" || reply.id !== this.last) return;
    this.settle(reply.success, reply.message);
  }

  /** The link to the server ended: a pending command gets no reply. */
  lost(): void {
    if (this.state === "pending") this.settle(false, LINK_ENDED);
  }

  /** Clear the timer of the result. */
  destroy(): void {
    this.disarm();
  }

  private settle(success: boolean, message: string): void {
    this.message = message;
    this.machine.send(success ? "succeed" : "fail");
  }

  private arm(): void {
    this.disarm();
    this.timer = setTimeout(() => {
      this.timer = null;
      this.machine.send("clear");
      this.action = null;
      this.steps = null;
      this.message = "";
    }, RESULT_SHOWN_MS);
  }

  private disarm(): void {
    if (this.timer !== null) clearTimeout(this.timer);
    this.timer = null;
  }
}
