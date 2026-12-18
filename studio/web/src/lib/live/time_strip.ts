// The rules of the time strip of the live desk (design 8.2, the column "The time strip", and
// 8.4): which button shows in which state of the link, the step choices, the typed count, and
// the words of the time. The page computes no state: the state is that of `live_link`, the
// services and the periods are those of `live_run`, the time is that of the newest `live_pose`.
import type {
  LiveLinkState,
  LivePoseMessage,
  LiveRunMessage,
} from "#lib/link/protocol.ts";
import { MOST_STEPS, isSteps, type CommandState } from "./command.svelte.ts";

export { MOST_STEPS };

/** The third step choice (design 8.4: 200 steps, 1 s at 5 ms). */
export const MANY_STEPS = 200;

/** Which buttons the strip shows. */
export type StripButtons = {
  pause: boolean;
  resume: boolean;
  step: boolean;
  reset: boolean;
};

/** The buttons of the state `state` (design 8.2): waiting Reset (and Pause), running Pause and
 *  Reset, paused Resume, Step N and Reset, faulted Reset; none in the other states. A button
 *  shows only when the tap sees its service on the graph (design 8.4, `live_run.services`:
 *  Pause and Resume both call `/fcs/plant/pause`). */
export function buttonsOf(
  state: LiveLinkState,
  run: LiveRunMessage | null,
): StripButtons {
  const services = run?.services ?? { reset: false, pause: false, step: false };
  const known =
    state === "waiting" ||
    state === "running" ||
    state === "paused" ||
    state === "faulted";
  return {
    pause: services.pause && (state === "waiting" || state === "running"),
    resume: services.pause && state === "paused",
    step: services.step && state === "paused",
    reset: services.reset && known,
  };
}

/** True when the strip shows: in the states waiting, running, paused and faulted (design 8.2),
 *  and while a command is pending or its result shows (the reply "the link to the plant ended"
 *  comes with the state `no tap`; the failure of a command at the loss of the link to the
 *  server shows too). While the link to the server is lost it shows only that line: no command
 *  can go and the live state is old (the component shows no button then). */
export function stripShown(
  state: LiveLinkState,
  command: CommandState,
  lost: boolean,
): boolean {
  if (command !== "idle") return true;
  if (lost) return false;
  return (
    state === "waiting" ||
    state === "running" ||
    state === "paused" ||
    state === "faulted"
  );
}

/** The steps of one controller period (`controller_period_s / dt_s`, design 8.4: 4 at 20 ms and
 *  5 ms), or null when it is not a count that a step command takes. */
export function periodSteps(run: LiveRunMessage | null): number | null {
  if (run === null || !(run.dt_s > 0)) return null;
  const steps = Math.round(run.controller_period_s / run.dt_s);
  return isSteps(steps) ? steps : null;
}

/** The step choices (design 8.4): 1 step, one controller period, 200 steps; each count once. */
export function stepChoices(run: LiveRunMessage | null): number[] {
  return [...new Set([1, periodSteps(run), MANY_STEPS])].filter(
    (steps): steps is number => steps !== null,
  );
}

/** The count of a typed text: a whole number from 1 to 2000, else null. */
export function stepsOf(text: string): number | null {
  const trimmed = text.trim();
  if (!/^\d+$/.test(trimmed)) return null;
  const steps = Number(trimmed);
  return isSteps(steps) ? steps : null;
}

/** The words of the time in the strip (the mockup of design 8.3: `t 12.060 s  epoch 0  RT
 *  0.98`): the sim time and the epoch of the newest pose, and the real-time factor that the
 *  tap measured, while running only (a paused plant makes no sim time). Null with no pose. */
export function timeWords(
  pose: LivePoseMessage | null,
  state: LiveLinkState,
): { time: string; epoch: string; realtime: string | null } | null {
  if (pose === null) return null;
  return {
    time: `t ${pose.time_s.toFixed(3)} s`,
    epoch: `epoch ${pose.epoch}`,
    realtime:
      state === "running" && pose.realtime_measured !== null
        ? `RT ${pose.realtime_measured.toFixed(2)}`
        : null,
  };
}
