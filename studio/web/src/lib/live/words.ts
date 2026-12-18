// The words of the Plant panel before a plant is linked (design 6.4 of the live desk, "What the
// person sees"), verbatim: with no tap, how to start one; with a tap and no plant, how to start
// the plant. Each command is a text that the person copies; the page runs nothing. The places
// `<craft file>` and `<run file>` stay as the design gives them, as in the note of the server
// when pixi is not found (`tap_start.py` `NO_PIXI`): the panel and the note show one form of
// the command.
//
// The note of `live_link` (the server gives it in `no tap`) comes first, in the text colour, and
// the general words of 6.4 bullet 1 do not show with it. The cases of 6.4, bullet by bullet:
// 1. no note (no `--live`): the words of `NO_TAP` and the manual command;
// 2. the start ("The tap starts (log: <path>)"): the note only;
// 3. `no plant`: the note (when the tap gives one), then the words and the two commands;
// 4. a failed check: the note only (its line of the table of 6.4 holds its remedy and its
//    command); a tap that ended: the note, then "Start the tap by hand:" (the words of the line
//    `NO_PIXI` of that table) and the manual command, because the server does not start the tap
//    again.
// The page tells an ended tap from the other notes by the start of its note (`ENDED_START`); the
// test of the server `test_tap_start.py` pins it against `tap_start.ENDED`.

/** The start of the note of a tap that ended (`tap_start.py`, `ENDED`: "the tap ended ({how}):
 *  {line}"). */
export const ENDED_START = "the tap ended (";

/** What the Plant panel shows in a state with no plant linked: the note first (or null), then
 *  the words of 6.4 (or null) and the commands to copy. */
export type Setup = {
  note: string | null;
  text: string | null;
  commands: readonly string[];
};

/** The manual command of 6.4 ("The manual way"). */
const MANUAL =
  "pixi run -e ros ros2 run hs_studio tap --ros-args -p craft:=<craft file>";

const NO_TAP =
  "No tap. Start the studio with hs studio --live <craft file>, or start the tap by hand:";

/** The words before the manual command after the note of a tap that ended. */
const BY_HAND = "Start the tap by hand:";

const NO_PLANT =
  "The tap is linked. No plant is on the ROS graph. Start the zenoh router and the loop:";

/** The two commands of `ros/README.md`. */
const PLANT_COMMANDS = [
  "pixi run -e ros ros2 run rmw_zenoh_cpp rmw_zenohd",
  "pixi run -e ros ros2 launch hs_plant loop.launch.py run:=<run file>",
];

/** What the Plant panel shows in the state `state` with the note `note` of `live_link` (null:
 *  none): `no tap` and `no plant` have it, the other states have none (the file comment gives
 *  the cases). */
export function setupOf(state: string, note: string | null): Setup | null {
  if (state === "no tap") {
    if (note === null) return { note, text: NO_TAP, commands: [MANUAL] };
    if (note.startsWith(ENDED_START))
      return { note, text: BY_HAND, commands: [MANUAL] };
    return { note, text: null, commands: [] };
  }
  if (state === "no plant")
    return { note, text: NO_PLANT, commands: PLANT_COMMANDS };
  return null;
}
