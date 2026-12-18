import { expect, test } from "vitest";
import { setupOf } from "./words.ts";

test("no tap: the words of design 6.4 and the command that starts the tap by hand", () => {
  expect(setupOf("no tap")).toEqual({
    text: "No tap. Start the studio with hs studio --live <craft file>, or start the tap by hand:",
    commands: [
      "pixi run -e ros ros2 run hs_studio tap --ros-args -p craft:=<craft file>",
    ],
  });
});

test("no plant: the words of design 6.4 and the two commands of ros/README.md", () => {
  expect(setupOf("no plant")).toEqual({
    text: "The tap is linked. No plant is on the ROS graph. Start the zenoh router and the loop:",
    commands: [
      "pixi run -e ros ros2 run rmw_zenoh_cpp rmw_zenohd",
      "pixi run -e ros ros2 launch hs_plant loop.launch.py run:=<run file>",
    ],
  });
});

test("the other states have no such words", () => {
  for (const state of ["waiting", "running", "paused", "faulted", "stale"])
    expect(setupOf(state)).toBe(null);
});
