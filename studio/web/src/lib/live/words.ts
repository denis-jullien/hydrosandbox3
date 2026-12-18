// The words of the Plant panel before a plant is linked (design 6.4 of the live desk, "What the
// person sees"), verbatim: with no tap, how to start one; with a tap and no plant, how to start
// the plant. Each command is a text that the person copies; the page runs nothing. The places
// `<craft file>` and `<run file>` stay as the design gives them, as in the note of the server
// when pixi is not found (`tap_start.py` `NO_PIXI`): the panel and the note show one form of
// the command. The note of `live_link` (the start of the tap with its log, a failed check, the
// end of a tap) shows below these words.

/** The words and the commands of the Plant panel in a state with no plant linked. */
export type Setup = { text: string; commands: readonly string[] };

const NO_TAP: Setup = {
  text: "No tap. Start the studio with hs studio --live <craft file>, or start the tap by hand:",
  commands: [
    "pixi run -e ros ros2 run hs_studio tap --ros-args -p craft:=<craft file>",
  ],
};

/** The two commands are those of `ros/README.md`. */
const NO_PLANT: Setup = {
  text: "The tap is linked. No plant is on the ROS graph. Start the zenoh router and the loop:",
  commands: [
    "pixi run -e ros ros2 run rmw_zenoh_cpp rmw_zenohd",
    "pixi run -e ros ros2 launch hs_plant loop.launch.py run:=<run file>",
  ],
};

/** The words of the Plant panel in the state `state`: `no tap` and `no plant` have them, the
 *  other states have none. */
export function setupOf(state: string): Setup | null {
  if (state === "no tap") return NO_TAP;
  if (state === "no plant") return NO_PLANT;
  return null;
}
