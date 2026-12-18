import { expect, test } from "vitest";
import { setupOf } from "./words.ts";

const MANUAL =
  "pixi run -e ros ros2 run hs_studio tap --ros-args -p craft:=<craft file>";

test("no tap with no note (6.4 bullet 1): the words of design 6.4 and the command that starts the tap by hand", () => {
  expect(setupOf("no tap", null)).toEqual({
    note: null,
    text: "No tap. Start the studio with hs studio --live <craft file>, or start the tap by hand:",
    commands: [MANUAL],
  });
});

test("no tap during the start (6.4 bullet 2): the note only", () => {
  const note = "The tap starts (log: /run/user/1000/hydrosandbox/tap-123.log)";
  expect(setupOf("no tap", note)).toEqual({ note, text: null, commands: [] });
});

test("no tap after a failed check (6.4 bullet 4): the line of the check only; it holds its remedy", () => {
  for (const note of [
    "hs studio --live: pixi is not found. Start the tap by hand: pixi run -e ros ros2 run hs_studio tap --ros-args -p craft:=/w/craft.py",
    "hs studio --live: the pixi manifest is not found at /w/pixi.toml",
    "hs studio --live: the environment ros is not installed. Run: pixi install -e ros, then pixi run -e ros build-ros, then start the studio again.",
    "hs studio --live: the ROS packages are not built. Run: pixi run -e ros build-ros, then start the studio again.",
  ])
    expect(setupOf("no tap", note)).toEqual({ note, text: null, commands: [] });
});

test("no tap after the tap ended (6.4 bullet 4): the note, then the manual command to copy", () => {
  const note =
    "the tap ended (exit code 1): Traceback (most recent call last):";
  expect(setupOf("no tap", note)).toEqual({
    note,
    text: "Start the tap by hand:",
    commands: [MANUAL],
  });
});

test("no plant (6.4 bullet 3): the note first when there is one, then the words of design 6.4 and the two commands of ros/README.md", () => {
  const plant = {
    text: "The tap is linked. No plant is on the ROS graph. Start the zenoh router and the loop:",
    commands: [
      "pixi run -e ros ros2 run rmw_zenoh_cpp rmw_zenohd",
      "pixi run -e ros ros2 launch hs_plant loop.launch.py run:=<run file>",
    ],
  };
  expect(setupOf("no plant", null)).toEqual({ note: null, ...plant });
  expect(setupOf("no plant", "a note")).toEqual({ note: "a note", ...plant });
});

test("the other states have no such words", () => {
  for (const state of ["waiting", "running", "paused", "faulted", "stale"])
    expect(setupOf(state, null)).toBe(null);
});
