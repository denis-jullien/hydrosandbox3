"""The states of the link that the tap computes (design 8.2 of the live desk), from plain
records with no ROS."""

from __future__ import annotations

from hydrosandbox_studio.tap.state import (
    LOCKSTEP_HOLD_S,
    NO_TRUTH,
    RESUMED,
    RUNNING_S,
    STALE_S,
    LinkState,
)


def truth(epoch: int, step: int) -> dict:
    return {"epoch": epoch, "step": step}


def run(paused: bool = False) -> dict:
    return {"paused": paused, "epoch": 0}


def test_the_constants_are_those_of_the_design():
    assert (STALE_S, RUNNING_S, LOCKSTEP_HOLD_S) == (3.0, 0.5, 1.0)


def test_no_publisher_of_the_truth_is_no_plant():
    link = LinkState()
    assert link.update(0.0, publishers=0, run=None, truth=None, notes=[],
                       any_message=False) == ("no plant", None)
    # messages that come with no publisher on the graph do not change it
    assert link.update(0.1, publishers=0, run=run(), truth=truth(0, 3), notes=[],
                       any_message=True)[0] == "no plant"


def test_the_note_of_the_first_command_is_waiting_with_that_note():
    link = LinkState()
    assert link.update(0.0, publishers=1, run=run(), truth=truth(0, 0),
                       notes=["waits for the first command"], any_message=True) == (
        "waiting", "waits for the first command")


def test_a_step_count_that_rose_in_the_last_half_second_is_running():
    link = LinkState()
    link.update(0.0, publishers=1, run=run(), truth=truth(0, 10), notes=[], any_message=True)
    assert link.update(0.1, publishers=1, run=run(), truth=truth(0, 11), notes=[],
                       any_message=True) == ("running", None)
    assert link.update(0.6, publishers=1, run=run(), truth=truth(0, 11), notes=[],
                       any_message=True)[0] == "running"
    # no rise for more than 0.5 s and no note: the state stays (no flicker), see below
    assert link.update(0.61, publishers=1, run=run(), truth=truth(0, 11), notes=[],
                       any_message=True)[0] == "running"


def test_a_plant_with_no_truth_yet_waits_for_the_first_truth():
    link = LinkState()
    assert link.update(0.0, publishers=1, run=None, truth=None, notes=[],
                       any_message=False) == ("waiting", NO_TRUTH)
    # a truth with no rise and no note: the tap knows no reason, so no note
    assert link.update(0.1, publishers=1, run=None, truth=truth(0, 7), notes=[],
                       any_message=True) == ("waiting", None)


def test_a_resume_with_no_step_yet_says_so_until_the_step_rises():
    link = LinkState()
    link.update(0.0, publishers=1, run=run(paused=True), truth=truth(0, 40), notes=[],
                any_message=True)
    assert link.update(1.0, publishers=1, run=run(), truth=truth(0, 40), notes=[],
                       any_message=True) == ("waiting", RESUMED)
    assert link.update(1.5, publishers=1, run=run(), truth=truth(0, 40), notes=[],
                       any_message=True) == ("waiting", RESUMED)
    assert link.update(1.6, publishers=1, run=run(), truth=truth(0, 44), notes=[],
                       any_message=True) == ("running", None)


def test_paused_comes_from_the_run_record():
    link = LinkState()
    link.update(0.0, publishers=1, run=run(), truth=truth(0, 10), notes=[], any_message=True)
    assert link.update(0.1, publishers=1, run=run(paused=True), truth=truth(0, 11),
                       notes=["command stale"], any_message=True) == ("paused", "command stale")


def test_faulted_gives_the_health_line_as_the_note():
    link = LinkState()
    assert link.update(0.0, publishers=1, run=run(), truth=truth(0, 4), notes=["faulted"],
                       any_message=True, fault="water left the foil") == (
        "faulted", "water left the foil")
    assert link.update(0.1, publishers=1, run=run(), truth=truth(0, 4), notes=["faulted"],
                       any_message=True) == ("faulted", "faulted")


def test_stale_at_3_s_with_no_message_and_the_note_counts_the_seconds():
    link = LinkState()
    link.update(10.0, publishers=1, run=run(), truth=truth(0, 4), notes=[], any_message=True)
    assert link.update(12.99, publishers=1, run=run(), truth=truth(0, 4), notes=[],
                       any_message=False)[0] != "stale"
    assert link.update(13.0, publishers=1, run=run(), truth=truth(0, 4), notes=[],
                       any_message=False) == ("stale", "no message for 3 s")
    assert link.update(14.2, publishers=1, run=run(), truth=truth(0, 4), notes=[],
                       any_message=False) == ("stale", "no message for 4 s")
    # one message of any topic (also the 1 Hz diagnostics) ends it
    assert link.update(14.3, publishers=1, run=run(), truth=truth(0, 4), notes=[],
                       any_message=True)[0] != "stale"


def test_a_plant_that_shows_on_the_graph_and_sends_nothing_is_stale_after_3_s():
    link = LinkState()
    link.update(5.0, publishers=0, run=None, truth=None, notes=[], any_message=False)
    assert link.update(6.0, publishers=1, run=None, truth=None, notes=[],
                       any_message=False)[0] == "waiting"
    assert link.update(9.0, publishers=1, run=None, truth=None, notes=[],
                       any_message=False) == ("stale", "no message for 3 s")


def test_a_paused_plant_with_its_1_hz_diagnostics_is_never_stale():
    link = LinkState()
    for second in range(30):
        state = link.update(float(second), publishers=1, run=run(paused=True),
                            truth=truth(0, 40), notes=[], any_message=True)
        assert state[0] == "paused"


def test_the_order_of_precedence():
    notes = ["faulted", "waits for the first command"]
    link = LinkState()
    link.update(0.0, publishers=1, run=run(paused=True), truth=truth(0, 1), notes=notes,
                any_message=True)
    # stale is before faulted, paused and waiting
    assert link.update(3.5, publishers=1, run=run(paused=True), truth=truth(0, 2), notes=notes,
                       any_message=False)[0] == "stale"
    # no plant is before stale
    assert link.update(3.6, publishers=0, run=run(paused=True), truth=truth(0, 2), notes=notes,
                       any_message=False)[0] == "no plant"
    link = LinkState()
    link.update(0.0, publishers=1, run=run(paused=True), truth=truth(0, 1), notes=notes,
                any_message=True)
    assert link.update(0.1, publishers=1, run=run(paused=True), truth=truth(0, 2), notes=notes,
                       any_message=True)[0] == "faulted"
    assert link.update(0.2, publishers=1, run=run(paused=True), truth=truth(0, 3),
                       notes=notes[1:], any_message=True)[0] == "paused"
    # the note of the first command is waiting only at step 0 (a reset to epoch 1 here)
    assert link.update(0.3, publishers=1, run=run(), truth=truth(0, 4), notes=notes[1:],
                       any_message=True)[0] == "running"
    assert link.update(0.4, publishers=1, run=run(), truth=truth(1, 0), notes=notes[1:],
                       any_message=True)[0] == "waiting"
    assert link.update(0.5, publishers=1, run=run(), truth=truth(1, 4), notes=[],
                       any_message=True)[0] == "running"


def test_a_lockstep_note_is_waiting_only_when_it_lasts_more_than_1_s():
    link = LinkState()
    note = "waits for the answer of step 8"
    link.update(0.0, publishers=1, run=run(), truth=truth(0, 4), notes=[], any_message=True)
    assert link.update(0.01, publishers=1, run=run(), truth=truth(0, 8), notes=[note],
                       any_message=True) == ("running", None)
    assert link.update(1.0, publishers=1, run=run(), truth=truth(0, 8), notes=[note],
                       any_message=True)[0] == "running"
    assert link.update(1.02, publishers=1, run=run(), truth=truth(0, 8), notes=[note],
                       any_message=True) == ("waiting", note)
    # the next step N is a new note: its 1 s starts again
    other = "waits for the answer of step 12"
    assert link.update(1.03, publishers=1, run=run(), truth=truth(0, 12), notes=[other],
                       any_message=True)[0] == "running"
    assert link.update(2.04, publishers=1, run=run(), truth=truth(0, 12), notes=[other],
                       any_message=True) == ("waiting", other)


def test_a_lockstep_note_that_flickers_does_not_change_the_state_or_its_note():
    link = LinkState()
    link.update(0.0, publishers=1, run=run(), truth=truth(0, 0), notes=[], any_message=True)
    seen = set()
    for k in range(1, 100):  # one controller period of 4 steps each 20 ms, a note half the time
        note = [f"waits for the answer of step {4 * k}"] if k % 2 else []
        seen.add(link.update(0.02 * k, publishers=1, run=run(), truth=truth(0, 4 * k),
                             notes=note, any_message=True))
    assert seen == {("running", None)}


def test_a_new_epoch_at_step_0_is_not_a_rise():
    link = LinkState()
    link.update(0.0, publishers=1, run=run(), truth=truth(0, 500), notes=[], any_message=True)
    link.update(0.1, publishers=1, run=run(), truth=truth(0, 501), notes=[], any_message=True)
    assert link.update(0.2, publishers=1, run=run(), truth=truth(1, 0),
                       notes=["waits for the first command"], any_message=True) == (
        "waiting", "waits for the first command")
    # the repeats of step 0 do not make it run
    assert link.update(0.8, publishers=1, run=run(), truth=truth(1, 0), notes=[],
                       any_message=True) == ("waiting", None)
    assert link.update(0.9, publishers=1, run=run(), truth=truth(1, 4), notes=[],
                       any_message=True)[0] == "running"
