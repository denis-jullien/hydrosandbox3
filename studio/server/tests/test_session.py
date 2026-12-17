"""The session: the held messages, the pages and the editors, the watch of the files and the
loop from a change to a picture, a load error and a failed shape, with a real worker process
on a copy of the small craft."""

import contextlib
import hashlib
import json
import time

from hydrosandbox_studio.protocol import EDITOR_TYPES, PROTOCOL
from hydrosandbox_studio.testing import SMALL, during, saved, until
from hydrosandbox_studio.watch import GONE_WAIT_S
from session_helpers import (
    FLAGS,
    HELD,
    PARTS,
    first_complete,
    held_to,
    last,
    mass_of,
    opened_editor,
    page,
    served,
    state,
    types,
    with_mass,
)


def test_an_open_gets_session_then_the_held_messages_in_their_order(tmp_path):
    with served(tmp_path) as (client, craft):
        with page(client) as first:
            first_complete(first)
        with page(client) as second:
            session = second.receive_json()
            got = until(second, lambda m: m["type"] == "job" and m["name"] == "sources")
    assert session == {"type": "session", "protocol": 6, "file": "small.py",
                       "folder": str(craft.parent), "params_file": "small.params.json",
                       "kept": None, "memory_gb": 8.0, "load_limit_s": 10.0,
                       "t_s": session["t_s"]}
    assert session["t_s"] > 0
    assert types(got) == ["picture", "craft", "tree", "params", "scene", *["part"] * 4,
                          "solve", *["lattice"] * 3, "reference", "source", "results", "job",
                          "job", "job"]
    assert sorted(types(got), key=HELD.index) == types(got)
    assert [header["name"] for header, _ in got[5:9]] == PARTS
    assert [len(frames) for _, frames in got[5:9]] == [5] * 4
    assert [header["name"] for header, _ in got[10:13]] == PARTS[:3]
    assert (got[0][0]["state"], got[0][0]["cause"]) == ("complete", "open")
    assert [(header["name"], header["state"]) for header, _ in got[-3:]] == [
        ("mesh", "done"), ("reference hull", "done"), ("sources", "done")]
    assert all(header["t_s"] >= 0 for header, _ in got)


def test_a_save_gives_a_picture_and_the_same_bytes_give_none(tmp_path):
    with served(tmp_path) as (client, craft), page(client) as ws:
        _, number = first_complete(ws)
        text = craft.read_text()
        start = time.monotonic()
        saved(craft, with_mass(text, 13.0))
        got = until(ws, state("shape", number))
        assert time.monotonic() - start < 2.0
        assert (got[-1][0]["cause"], got[-1][0]["files"]) == ("file", [])
        assert mass_of(last(got, "craft")) == 13.0
        until(ws, state("complete", number))
        saved(craft, with_mass(text, 13.0))  # the same bytes, a new modification time
        assert "picture" not in types(during(ws, 0.5))
        hull = craft.with_name("hull.stl")
        saved(hull, hull.read_text() + "\n")
        got = until(ws, state("shape", got[-1][0]["picture"]))
        assert [header["files"] for header, _ in got if header["type"] == "picture"] == [
            ["hull.stl"], ["hull.stl"]]


def test_three_fast_saves_end_on_the_last_one_and_no_older_picture_comes_after(tmp_path):
    with served(tmp_path) as (client, craft), page(client) as ws:
        first_complete(ws)
        text = craft.read_text()
        for mass in (13.0, 14.0, 15.0):
            saved(craft, with_mass(text, mass))
            time.sleep(0.02)
        got = until(ws, lambda m: m["type"] == "craft" and mass_of(m) == 15.0)
        got += until(ws, state("shape"))
        got += during(ws, 0.5)
    in_order(got)


def in_order(got):
    """The last `craft` holds 15, no 13 or 14 comes after the first 15, and the numbers of the
    `picture` and `craft` messages never go down."""
    crafts = [mass_of(header) for header, _ in got if header["type"] == "craft"]
    # a second craft with 15 can come (a save between a poll and the read of the worker)
    assert crafts[-1] == 15.0 and set(crafts[crafts.index(15.0):]) == {15.0}
    for kind in ("picture", "craft"):
        numbers = [header["picture"] for header, _ in got if header["type"] == kind]
        assert numbers == sorted(numbers), kind


def test_saves_while_a_slow_load_runs_end_on_the_last_one(tmp_path):
    slow = SMALL.read_text().replace("    mass_kg = p.number(",
                                     "    import time\n    time.sleep(0.3)\n"
                                     "    mass_kg = p.number(", 1)
    with served(tmp_path, slow) as (client, craft), page(client) as ws:
        got, number = first_complete(ws)
        text = craft.read_text()
        saved(craft, with_mass(text, 13.0))
        got += until(ws, state("loading", number))  # the load of 13 runs now
        saved(craft, with_mass(text, 14.0))
        time.sleep(0.1)
        saved(craft, with_mass(text, 15.0))
        got += until(ws, lambda m: m["type"] == "craft" and mass_of(m) == 15.0)
        got += until(ws, state("shape"))
        got += during(ws, 0.8)
    in_order(got)


def test_an_error_keeps_the_last_good_picture_for_a_new_page(tmp_path):
    with served(tmp_path) as (client, craft), page(client) as ws:
        _, number = first_complete(ws)
        good = craft.read_text()
        bad = good + "\nx = (\n"
        saved(craft, bad)
        got = until(ws, state("failed"))
        error = last(got, "error")
        assert error["kind"] == "InvalidDefinition" and error["file"] == "small.py"
        with page(client) as second:
            assert second.receive_json()["type"] == "session"
            held = until(second, held_to(PARTS[-1]))
        assert types(held) == ["picture", "error", "craft", "tree", "params", "scene",
                               *["part"] * 4]
        assert held[1][0] == {**error, "t_s": held[1][0]["t_s"]}
        assert error["code"] == hashlib.sha256(bad.encode()).hexdigest()
        assert held[0][0]["state"] == "failed" and mass_of(held[2][0]) == 12.0
        # a late editor gets the held error in its place, and no frame
        with opened_editor(client) as late:
            assert late.receive_json()["type"] == "session"
            held = until(late, lambda m: m["type"] == "solve")
        assert types(held) == ["picture", "error", "craft", "solve"]
        assert all("arrays" not in header and frames == [] for header, frames in held)
        saved(craft, good)
        until(ws, state("shape", number))
        with page(client) as third:
            third.receive_json()
            held = until(third, held_to(PARTS[-1]))
        assert "error" not in types(held)


def test_a_syntax_error_from_the_start_gives_the_band_and_a_good_save_gives_the_shape(tmp_path):
    good = SMALL.read_text()
    with served(tmp_path, good + "\nx = (\n") as (client, craft), page(client) as ws:
        assert ws.receive_json()["type"] == "session"
        # a page that opens during the first picture gets the messages of the worker, a later
        # page gets the held messages: the same types in another order (and each page gets the
        # live link and the live tree at its open)
        got = until(ws, lambda m: m["type"] == "params")
        got += during(ws, 0.3)
        assert set(types(got)) == {"picture", "error", "params", "live_link", "live_tree"}
        assert last(got, "picture")["state"] == "failed"
        # no load passed: the card has no parameter
        assert last(got, "params")["parameters"] == []
        saved(craft, good)
        got = until(ws, state("shape"))
        assert "craft" in types(got)


def test_an_endless_load_gives_the_load_limit_and_a_good_save_gives_the_shape(tmp_path):
    good = SMALL.read_text()
    endless = good.replace("    mass_kg = p.number(", "    while True:\n        pass\n"
                           "    mass_kg = p.number(", 1)
    start = time.monotonic()
    with served(tmp_path, endless, load_limit_s=1.0) as (client, craft), page(client) as ws:
        got = until(ws, state("failed"))
        assert time.monotonic() - start < 4.0
        error = last(got, "error")
        assert error["kind"] == "LoadLimit" and "--load-limit-s" in error["message"]
        assert "the craft file ran for more than 1 s" in error["message"]
        saved(craft, good)
        got = until(ws, state("shape"))
        assert mass_of(last(got, "craft")) == 12.0


def test_a_good_save_during_an_endless_load_gives_the_shape_after_the_limit(tmp_path):
    # The person sees the endless loop and saves a fix while it runs: no second save is needed.
    good = SMALL.read_text()
    endless = good.replace("    mass_kg = p.number(", "    while True:\n        pass\n"
                           "    mass_kg = p.number(", 1)
    with served(tmp_path, endless, load_limit_s=1.0) as (client, craft), page(client) as ws:
        got = until(ws, state("loading"))
        time.sleep(0.2)
        saved(craft, good)
        got += until(ws, state("shape"))
    assert [header["kind"] for header, _ in got if header["type"] == "error"] == ["LoadLimit"]
    assert mass_of(last(got, "craft")) == 12.0


def test_an_outside_file_written_in_two_steps_or_removed_for_a_time(tmp_path):
    with served(tmp_path) as (client, craft), page(client) as ws:
        _, number = first_complete(ws)
        hull = craft.with_name("hull.stl")
        text = hull.read_text()
        hull.write_text("")  # an export tool: the file is made empty, then written
        time.sleep(0.1)
        hull.write_text(text + "\n")
        got = until(ws, state("complete", number))
        got += during(ws, GONE_WAIT_S + 0.2)
        assert "error" not in types(got)
        pictures = [header for header, _ in got if header["type"] == "picture"]
        assert [(each["state"], each["files"]) for each in pictures] == [
            ("loading", ["hull.stl"]), ("shape", ["hull.stl"]), ("complete", ["hull.stl"])]
        number = pictures[-1]["picture"]
        hull.unlink()
        start = time.monotonic()
        got = until(ws, state("failed"))
        assert time.monotonic() - start >= GONE_WAIT_S
        assert "hull.stl" in last(got, "error")["message"]
        with page(client) as second:
            second.receive_json()
            held = until(second, held_to(PARTS[-1]))
        assert "scene" in types(held) and "error" in types(held)
        hull.write_text(text)
        got = until(ws, state("shape", number))
        assert "error" not in types(got)


def test_two_pages_get_one_picture_and_a_part_is_sent_only_when_it_changed(tmp_path):
    with served(tmp_path) as (client, craft), page(client) as one, page(client) as two:
        _, number = first_complete(one)
        first_complete(two)
        text = craft.read_text()
        twisted = text.replace('p.number("twist_deg", 0.0,', 'p.number("twist_deg", 1.0,')
        assert twisted != text
        saved(craft, twisted)
        for ws in (one, two):
            got = until(ws, state("shape", number))
            assert [header["name"] for header, _ in got if header["type"] == "part"] == ["wing"]
        number = got[-1][0]["picture"]
        no_pod = twisted.replace("[wing, strut, stay, pod, prop,", "[wing, strut, stay, prop,")
        assert no_pod != twisted
        saved(craft, no_pod)
        got = until(one, state("shape", number))
        assert [part["name"] for part in last(got, "scene")["parts"]] == PARTS[:3]
        with page(client) as three:
            three.receive_json()
            held = until(three, held_to(PARTS[2]))
            held += during(three, 0.2)
        assert [header["name"] for header, _ in held if header["type"] == "part"] == PARTS[:3]


def test_an_editor_gets_its_messages_and_the_session_passes_select_and_reveal(tmp_path):
    reveal = {"type": "reveal", "file": "small.py", "line": 18, "code": "ab"}
    with served(tmp_path) as (client, craft), contextlib.ExitStack() as editor_link:
        editor = editor_link.enter_context(client.websocket_connect("/ws"))
        editor.send_json({"type": "open", "protocol": PROTOCOL, "role": "editor"})
        assert editor.receive_json()["type"] == "session"
        with page(client) as one, page(client) as two:
            got = until(editor, state("complete"))
            assert {header["type"] for header, _ in got} <= set(EDITOR_TYPES)
            assert {"picture", "craft", "solve"} <= {header["type"] for header, _ in got}
            assert all("arrays" not in header and frames == [] for header, frames in got)
            _, number = first_complete(one)
            first_complete(two)
            # an editor that opens after the picture gets the held messages of its types in
            # their order, with no frame
            late = editor_link.enter_context(opened_editor(client))
            assert late.receive_json()["type"] == "session"
            got = until(late, lambda m: m["type"] == "solve")
            assert types(got) == ["picture", "craft", "solve"]
            assert got[0][0]["state"] == "complete"
            assert all("arrays" not in header and frames == [] for header, frames in got)
            # a select of the editor goes to each page, with t_s
            editor.send_json({"type": "select", "things": ["wing"]})
            for ws in (one, two):
                got = until(ws, lambda m: m["type"] == "select")
                assert [header for header, _ in got] == [
                    {"type": "select", "things": ["wing"], "t_s": got[0][0]["t_s"]}]
            # a reveal of a page goes to each editor; the late editor got no other held
            # message before it
            one.send_json(reveal)
            for each in (editor, late):
                got = until(each, lambda m: m["type"] == "reveal")
                assert [header for header, _ in got] == [{**reveal, "t_s": got[0][0]["t_s"]}]
            # not passed: a select of a page, a reveal of the editor, a set_param of the
            # editor; the select of the editor and the reveal do not come back
            one.send_json({"type": "select", "things": ["wing"]})
            editor.send_json(reveal)
            editor.send_json({"type": "set_param", "name": "mass_kg", "value": 13.0,
                              "set": None})
            assert during(editor, 0.3) + during(late, 0) + during(one, 0) + during(two, 0) == []
            assert not craft.with_name("small.params.json").exists()
            # with no editor a reveal does nothing, and a save gives its picture to the pages
            editor_link.close()
            one.send_json(reveal)
            saved(craft, with_mass(craft.read_text(), 13.0))
            for ws in (one, two):
                assert mass_of(last(until(ws, state("shape", number)), "craft")) == 13.0


def test_a_server_that_is_alone_calls_back_one_time(tmp_path):
    calls = []

    def calls_after(start, wait_s):
        time.sleep(wait_s)
        return [call - start for call in calls]

    with served(tmp_path, alone_s=0.3, on_alone=lambda: calls.append(time.monotonic())) as (
            client, _), contextlib.ExitStack() as last:
        with page(client):  # a page counts from its open, also while it waits for the worker
            assert calls_after(0.0, 0.45) == []
            last.enter_context(opened_editor(client))
        assert calls_after(0.0, 0.45) == []  # the editor is open
        last.close()
        time.sleep(0.1)
        asked = time.monotonic()
        client.get("/")  # a page that loads: its link comes a moment later
        end = asked + 1.5
        while not calls and time.monotonic() < end:
            time.sleep(0.02)
        after = calls_after(asked, 0.3)
    # the clock started again at the request of the page, not at the close of the editor
    assert len(after) == 1 and 0.3 <= after[0] <= 1.5, after


def test_a_failed_shape_keeps_the_last_good_picture_whole(tmp_path):
    # `testing.serve_shape_flags`: the drawn surface fails while `shape.fault` exists
    with served(tmp_path, entry=FLAGS) as (
            client, craft), page(client) as ws:
        _, number = first_complete(ws)
        text = craft.read_text()
        craft.with_name("shape.fault").write_text("")
        saved(craft, with_mass(text, 13.0))
        got = until(ws, state("failed"))
        assert types(got) == ["picture", "error", "params", "picture"]
        with page(client) as second:
            second.receive_json()
            held = until(second, held_to(PARTS[-1]))
        assert types(held) == ["picture", "error", "craft", "tree", "params", "scene",
                               *["part"] * 4]
        numbers = {header["type"]: header.get("picture") for header, _ in held}
        assert numbers["craft"] == numbers["tree"] == numbers["scene"] == number
        assert mass_of(held[2][0]) == 12.0
        # the parameters of the load that failed: the card can change what broke the shape
        assert numbers["params"] == numbers["picture"] == numbers["error"] > number
        craft.with_name("shape.fault").unlink()
        saved(craft, with_mass(text, 14.0))
        assert mass_of(last(until(ws, state("shape")), "craft")) == 14.0


def test_a_slow_shape_after_a_write_of_the_params_file_is_not_a_load_limit(tmp_path):
    # the load limit covers the load of the craft file only, also when its bytes did not change
    with served(tmp_path, entry=FLAGS, load_limit_s=0.5) as (client, craft), page(client) as ws:
        _, number = first_complete(ws)
        craft.with_name("shape.slow").write_text("")  # the drawn surface takes 1 s
        saved(craft.with_name("small.params.json"),
              json.dumps({"use": "heavy", "sets": {"heavy": {"mass_kg": 13.0}}}))
        got = until(ws, lambda m: m["type"] == "picture" and m["picture"] > number
                    and m["state"] in ("shape", "failed"))
    assert got[-1][0]["state"] == "shape" and "error" not in types(got)
    assert mass_of(last(got, "craft")) == 13.0
