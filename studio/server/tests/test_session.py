"""The session: the held messages, the pages, the watch of the files and the loop from a change
to a picture, with a real worker process on a copy of the small craft."""

import contextlib
import hashlib
import json
import os
import shutil
import signal
import subprocess
import sys
import time
from multiprocessing.context import SpawnProcess

import anyio
import anyio.lowlevel
import pytest
from hydrosandbox_studio import session as session_module
from hydrosandbox_studio import watch
from hydrosandbox_studio.app import app
from hydrosandbox_studio.protocol import EDITOR_TYPES, PROTOCOL
from hydrosandbox_studio.session import Session
from hydrosandbox_studio.testing import SMALL, copied, during, saved, until
from hydrosandbox_studio.watch import GONE_WAIT_S
from starlette.testclient import TestClient

MASS = 'p.number("mass_kg", 12.0,'
HELD = ["picture", "error", "craft", "tree", "params", "scene", "part", "solve",
        "lattice", "reference", "source", "results", "job"]
"""The order of the held messages for a new page."""
PARTS = ["wing", "strut", "stay", "pod"]
FLAGS = "hydrosandbox_studio.testing:serve_shape_flags"
"""A worker entry whose drawn surface fails or is slow while a flag file exists."""
SLOW = "hydrosandbox_studio.testing:serve_slow"
"""A worker entry whose reference reads are slow (`testing.SLOW_S`)."""


@contextlib.contextmanager
def served(tmp_path, text=None, **options):
    """A running app on a copy of the small craft (with the text `text`), and its craft file.
    The worker process ends with the block, also when a test fails."""
    craft = copied(SMALL, tmp_path)
    if text is not None:
        craft.write_text(text)
    with TestClient(app(craft, page=tmp_path / "no page", **options)) as client:
        yield client, craft


@contextlib.contextmanager
def page(client):
    """An open page: its `open` is sent."""
    with client.websocket_connect("/ws") as ws:
        ws.send_json({"type": "open", "protocol": PROTOCOL})
        yield ws


@contextlib.contextmanager
def opened_editor(client):
    """An open editor: its `open` is sent."""
    with client.websocket_connect("/ws") as ws:
        ws.send_json({"type": "open", "protocol": PROTOCOL, "role": "editor"})
        yield ws


def state(name, number=0):
    """A condition: a `picture` with the state `name` and a number above `number`."""
    return lambda message: (message["type"] == "picture" and message["state"] == name
                            and message["picture"] > number)


def held_to(name):
    """A condition: the `part` named `name` (the last held part of a new page)."""
    return lambda message: message["type"] == "part" and message["name"] == name


def types(messages):
    return [header["type"] for header, _ in messages]


def last(messages, kind):
    return [header for header, _ in messages if header["type"] == kind][-1]


def mass_of(craft):
    texts = [row["text"] for row in craft["things"]["body"]["rows"]]
    return next(float(text.removesuffix(" kg")) for text in texts if text.endswith(" kg"))


def with_mass(text, mass):
    assert text.count(MASS) == 1
    return text.replace(MASS, f'p.number("mass_kg", {mass},')


def first_complete(ws):
    """The messages of a page to its first `complete` (the jobs of the picture ended), and the
    picture number."""
    got = until(ws, state("complete"))
    return got, got[-1][0]["picture"]


def job(name, job_state, number=0):
    """A condition: the job `name` of a picture above `number` in the state `job_state`."""
    return lambda message: (message["type"] == "job" and message["name"] == name
                            and message["state"] == job_state and message["picture"] > number)


def test_an_open_gets_session_then_the_held_messages_in_their_order(tmp_path):
    with served(tmp_path) as (client, craft):
        with page(client) as first:
            first_complete(first)
        with page(client) as second:
            session = second.receive_json()
            got = until(second, lambda m: m["type"] == "job" and m["name"] == "sources")
    assert session == {"type": "session", "protocol": 5, "file": "small.py",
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
        # page gets the held messages: the same types in another order
        got = until(ws, lambda m: m["type"] == "params")
        got += during(ws, 0.3)
        assert set(types(got)) == {"picture", "error", "params"}
        assert last(got, "picture")["state"] == "failed"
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


def test_a_late_ready_after_the_time_out_gives_the_picture_and_the_band_goes(
        tmp_path, monkeypatch):
    monkeypatch.setattr(session_module, "READY_WAIT_S", 0.3)
    with served(tmp_path, entry="hydrosandbox_studio.testing:late_script") as (client, _), \
            page(client) as ws:
        assert ws.receive_json()["params_file"] is None
        error = ws.receive_json()
        assert error["kind"] == "WorkerNotReady"
        got = until(ws, state("shape"))
        # the page clears a band at a `shape` with a higher number
        assert error["picture"] < got[-1][0]["picture"]
        with page(client) as second:
            assert second.receive_json()["params_file"] == "small.params.json"
            held = until(second, held_to(PARTS[-1]))
        assert "error" not in types(held)


def test_a_worker_that_cannot_start_gives_session_and_one_band(tmp_path, monkeypatch):
    def refuse(self):
        raise OSError(24, "Too many open files")

    ends = []
    real = Session._ended

    async def ended(self, info):
        ends.append(info["message"])
        await real(self, info)

    monkeypatch.setattr(Session, "_ended", ended)
    monkeypatch.setattr(SpawnProcess, "start", refuse)
    with served(tmp_path) as (client, craft), page(client) as ws:
        session = ws.receive_json()
        assert session["type"] == "session" and session["params_file"] is None
        got = until(ws, state("failed"))
        got += during(ws, 0.5)
        errors = [header for header, _ in got if header["type"] == "error"]
        assert len(errors) == 1 and "could not start" in errors[0]["message"]
        assert [header["state"] for header, _ in got if header["type"] == "picture"] == [
            "failed"]
        assert len(ends) == 1  # the open asks for no second start
        monkeypatch.undo()
        saved(craft, with_mass(craft.read_text(), 13.0))
        assert mass_of(last(until(ws, state("shape")), "craft")) == 13.0


def test_a_worker_that_is_never_ready_gives_session_and_the_band(tmp_path, monkeypatch):
    monkeypatch.setattr(session_module, "READY_WAIT_S", 0.3)
    with served(tmp_path, entry="hydrosandbox_studio.testing:hang_script") as (client, _), \
            page(client) as ws:
        session = ws.receive_json()
        assert session["type"] == "session" and session["params_file"] is None
        error = ws.receive_json()
        assert (error["type"], error["kind"]) == ("error", "WorkerNotReady")
        assert "the log of the server" in error["message"]


def test_a_killed_worker_gives_the_band_and_no_picture_until_a_save(tmp_path):
    with served(tmp_path) as (client, craft), page(client) as ws:
        _, number = first_complete(ws)
        session = client.app.state.session  # type: ignore[attr-defined]
        os.kill(session.worker_pid, signal.SIGKILL)
        got = until(ws, state("failed", number - 1))
        error = last(got, "error")
        assert error["kind"] == "WorkerEnded" and "SIGKILL" in error["message"]
        assert error["code"] is None  # the session made it: no text of the craft file
        assert got[-1][0]["picture"] == number
        assert "picture" not in types(during(ws, 1.0))
        saved(craft, with_mass(craft.read_text(), 13.0))
        got = until(ws, state("shape", number))
        # the new process sends each part again: their digests did not change, so the page
        # gets none of them
        assert types(got) == ["picture", "craft", "tree", "params", "scene", "picture"]


def test_a_craft_over_the_memory_limit_gives_one_error(tmp_path):
    text = SMALL.read_text().replace("    mass_kg = p.number(",
                                     "    bytearray(16 * 2**30)\n    mass_kg = p.number(", 1)
    with served(tmp_path, text) as (client, _), page(client) as ws:
        got = until(ws, state("failed"))
        got += during(ws, 0.3)
    errors = [header for header, _ in got if header["type"] == "error"]
    assert [each["kind"] for each in errors] == ["MemoryError"]
    assert "--memory-gb" in errors[0]["message"] and errors[0]["line"] is not None


class Fake:
    """A worker that keeps its commands."""

    def __init__(self):
        self.commands = []
        self.pid = None

    def picture(self, number, **options):
        self.commands.append(("picture", number, options))

    def skip(self, job, name):
        self.commands.append(("skip", job, name))

    def end(self, cause):
        self.commands.append(("end", cause))

    def platform(self, info):
        self.commands.append(("platform", info))


class NoWorker(Fake):
    """A worker that never sends an event."""

    def __init__(self, *args, **options):
        super().__init__()

    async def events(self):
        await anyio.sleep_forever()
        yield  # pragma: no cover

    def close(self):
        pass


def test_by_default_a_session_never_calls_back_alone(monkeypatch):
    monkeypatch.setattr(session_module, "Worker", NoWorker)
    calls = []

    async def story():
        with anyio.move_on_after(0.2):  # no client for 4 polls of the alone clock
            await Session(SMALL, on_alone=lambda: calls.append(1)).run()

    anyio.run(story)
    assert calls == []


def test_a_stop_skips_a_waiting_job_and_ends_the_process_of_a_running_job():
    sent = []

    async def send(header, frames):
        sent.append(header)

    async def story():
        session = Session(SMALL)
        fake = session._worker = Fake()  # type: ignore[assignment]
        session._params_file = SMALL.with_name("small.params.json")
        session._settled_event().set()
        job = {"type": "job", "picture": 1, "fraction": None, "message": None,
               "thing": "wing", "things": ["wing"]}
        await session._take({"type": "picture", "picture": 1, "state": "loading",
                             "cause": "open", "files": []}, [])
        await session._take({**job, "id": 1001, "name": "cut wing", "state": "waiting"}, [])
        await session._take({**job, "id": 1002, "name": "cut pod", "state": "running"}, [])
        await session._take({**job, "id": 1003, "name": "cut stay", "state": "waiting"}, [])
        await session.open(send)
        session.receive({"type": "stop", "job": 1001})
        session.receive({"type": "stop", "job": 1002})
        session.receive({"type": "stop", "job": 7})  # not a job of the session: no change
        assert fake.commands == [("skip", 1001, "cut wing"), ("end", "stopped")]
        await session._ended({"cause": "stopped", "message": "the worker process was ended"})
        return fake

    fake = anyio.run(story)
    jobs = [(each["id"], each["state"], each["message"]) for each in sent if each["type"] == "job"]
    # the jobs that the person stopped, and a job that runs again in the next process
    assert jobs[-3:] == [(1001, "stopped", "the job was stopped"),
                         (1002, "stopped", "the job was stopped"),
                         (1003, "stopped", "not made: the cut of pod was stopped")]
    assert "error" not in [each["type"] for each in sent]
    assert fake.commands[-1] == ("picture", 1, {"cause": "stop", "files": [],
                                                "skip": ["cut wing", "cut pod"], "write": None,
                                                "platform": None})


def held_session():
    """A session with a fake worker, a held picture 1 and a running job 1002, and the list
    of the messages that its page gets."""
    session = Session(SMALL)
    session._worker = Fake()  # type: ignore[assignment]
    session._params_file = SMALL.with_name("small.params.json")
    session._settled_event().set()  # as after the first `ready`
    return session


async def hold_a_running_job(session):
    await session._take({"type": "picture", "picture": 1, "state": "loading", "cause": "open",
                         "files": []}, [])
    await session._take({"type": "job", "id": 1002, "picture": 1, "name": "cut pod",
                         "state": "running", "fraction": None, "message": None,
                         "thing": "pod", "things": ["pod"]}, [])


def test_a_skipped_job_that_starts_all_the_same_ends_the_process():
    # the skip by number came after the job started: the session ends the process
    async def story():
        session = held_session()
        fake = session._worker = Fake()  # type: ignore[assignment]
        await session._take({"type": "picture", "picture": 1, "state": "loading",
                             "cause": "open", "files": []}, [])
        job = {"type": "job", "id": 1002, "picture": 1, "name": "reference hull",
               "state": "waiting", "fraction": None, "message": None,
               "thing": "references.hull", "things": ["references.hull"]}
        await session._take(job, [])
        session.receive({"type": "stop", "job": 1002})
        assert fake.commands == [("skip", 1002, "reference hull")]
        await session._take({**job, "state": "running"}, [])
        assert fake.commands[-1] == ("end", "stopped")
        await session._ended({"cause": "stopped", "message": "the worker process was ended"})
        return fake

    assert anyio.run(story).commands[-1] == ("picture", 1, {
        "cause": "stop", "files": [], "skip": ["reference hull"], "write": None,
        "platform": None})


def test_the_stopped_names_last_until_their_file_changes(tmp_path):
    hull, step = tmp_path / "hull.stl", tmp_path / "wing.step"
    files = [{"path": str(hull), "shown": "hull.stl", "sha256": "a", "kind": "reference",
              "parts": [], "references": ["hull"]},
             {"path": str(step), "shown": "wing.step", "sha256": "b", "kind": "solid_file",
              "parts": ["wing"], "references": []}]

    async def story():
        session = held_session()
        session._watch = session_module.watch.Watch([session.craft_file])
        fake = session._worker = Fake()  # type: ignore[assignment]
        await session._handle("files", (1, files))  # the outside files of a load
        session._stopped = {"reference hull": hull, "cut wing": step, "mesh": None}
        await session._take({"type": "picture", "picture": 2, "state": "loading",
                             "cause": "stop", "files": []}, [])
        assert list(session._stopped) == ["reference hull", "cut wing", "mesh"]  # kept
        session._changed([SMALL.with_name("small.params.json")])  # the params file
        session._changed([step])  # the solid file releases the cut
        session._changed([session.craft_file])
        session._changed([hull])
        return [command[2]["skip"] for command in fake.commands]

    assert anyio.run(story) == [["reference hull", "cut wing"], ["reference hull"],
                                ["reference hull"], []]


def test_a_stopped_sources_job_is_skipped_in_the_picture_of_the_stop_only(tmp_path):
    # the maker keeps each source that a stopped job did not make until its digest changes;
    # a new process knows no digest: the picture of the stop skips the job
    hull = tmp_path / "hull.stl"
    files = [{"path": str(hull), "shown": "hull.stl", "sha256": "a", "kind": "reference",
              "parts": [], "references": ["hull"], "source": "d"}]
    job = {"type": "job", "fraction": None, "message": None, "thing": None,
           "things": ["files.hull.stl"], "name": "sources"}

    async def story():
        session = held_session()
        session._watch = session_module.watch.Watch([session.craft_file])
        fake = session._worker = Fake()  # type: ignore[assignment]
        await session._handle("files", (1, files))
        # a stop of the job while it waits: the skip goes to the process now
        await session._take({**job, "id": 1003, "picture": 1, "state": "waiting"}, [])
        session.receive({"type": "stop", "job": 1003})
        session._changed([session.craft_file])  # a change: the maker decides by the digests
        # a stop of the running job: the process ends, and the next process gets the picture
        # of the stop with the skip
        await session._take({"type": "picture", "picture": 2, "state": "loading",
                             "cause": "file", "files": []}, [])
        await session._take({**job, "id": 2003, "picture": 2, "state": "running"}, [])
        session.receive({"type": "stop", "job": 2003})
        await session._ended({"cause": "stopped", "message": "the worker process was ended"})
        await session._handle("files", (3, files))  # the load of the picture of the stop
        session._changed([hull])
        return [command[1:] if command[0] in ("skip", "end") else command[2]["skip"]
                for command in fake.commands]

    assert anyio.run(story) == [(1003, "sources"), [], ("stopped",), ["sources"], []]


def stopped_source(digest):
    return {"type": "source", "file": "hull.stl", "digest": digest,
            "error": {"kind": "Stopped", "message": "stopped"}}


def made_source(digest):
    return {"type": "source", "file": "hull.stl", "digest": digest, "kind": "reference",
            "origin_m": [0.0, 0.0, 0.0], "axes": [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0],
                                                  [0.0, 0.0, 1.0]],
            "unit": "m", "parts": [], "references": ["hull"], "elements": [], "sections": [],
            "note": None, "arrays": []}


def test_a_made_source_takes_the_place_of_a_stopped_one_of_the_same_digest():
    # a new process makes a source that the old process stopped: the page must get it; a
    # stopped form of the digest of a made source is not true: it is not sent
    sent = []

    async def send(header, frames):
        sent.append(header)

    async def story():
        session = held_session()
        await session.open(send)
        sent.clear()
        await session._take(stopped_source("d"), [])
        await session._take(made_source("d"), [])
        await session._take(stopped_source("d"), [])
        await session._take(made_source("d"), [])
        return session

    session = anyio.run(story)
    assert [("error" in header, header["digest"]) for header in sent] == [
        (True, "d"), (False, "d")]
    assert "error" not in session._held[("source", "hull.stl")][0]


def test_a_stopped_sources_job_sends_the_stopped_form_also_to_a_late_page(tmp_path):
    craft = copied(SMALL, tmp_path)
    with TestClient(app(craft, page=tmp_path / "no page", entry=SLOW)) as client, \
            page(client) as ws:
        got = until(ws, job("reference hull", "running"))
        waits = next(header for header, _ in got
                     if header["type"] == "job" and header["name"] == "sources")
        ws.send_json({"type": "stop", "job": waits["id"]})
        got += until(ws, state("complete"))
        files = {each["shown"]: each["source"] for each in last(got, "craft")["files"]}
        stopped = [header for header, _ in got if header["type"] == "source"]
        assert [(each["file"], each["digest"], each["error"]["kind"]) for each in stopped] == [
            ("hull.stl", files["hull.stl"], "Stopped")]
        with page(client) as late:
            late.receive_json()
            held = until(late, lambda m: m["type"] == "source")
        assert held[-1][0]["error"]["kind"] == "Stopped"


def test_a_stopped_name_goes_when_its_thing_goes_or_has_another_file(tmp_path):
    hull, step, other = tmp_path / "hull.stl", tmp_path / "wing.step", tmp_path / "other.stl"
    hull_file = {"path": str(hull), "shown": "hull.stl", "sha256": "a", "kind": "reference",
                 "parts": [], "references": ["hull"]}
    step_file = {"path": str(step), "shown": "wing.step", "sha256": "b", "kind": "solid_file",
                 "parts": ["wing"], "references": []}
    job = {"type": "job", "picture": 1, "state": "waiting", "fraction": None, "message": None,
           "thing": None, "things": []}

    async def story():
        session = held_session()
        session._watch = session_module.watch.Watch([session.craft_file])
        await session._handle("files", (1, [hull_file, step_file]))
        await session._take({**job, "id": 1001, "name": "cut wing"}, [])
        await session._take({**job, "id": 1002, "name": "reference hull"}, [])
        session.receive({"type": "stop", "job": 1001})
        session.receive({"type": "stop", "job": 1002})
        kept = list(session._stopped)
        await session._handle("files", (2, [hull_file, step_file]))  # the same files: kept
        again = list(session._stopped)
        # the reference hull has another file; the wing is no longer cut from a solid file
        await session._handle("files", (3, [{**hull_file, "path": str(other),
                                              "shown": "other.stl"}]))
        return kept, again, list(session._stopped)

    assert anyio.run(story) == (["cut wing", "reference hull"],
                                ["cut wing", "reference hull"], [])


def test_a_stop_while_the_end_is_sent_starts_no_load():
    async def story():
        session = held_session()
        await hold_a_running_job(session)
        gate = anyio.Event()

        async def slow(header, frames):
            if header["type"] == "error":
                await gate.wait()

        await session.open(slow)
        async with anyio.create_task_group() as group:
            group.start_soon(session._ended, {"cause": "killed", "message": "ended"})
            await anyio.sleep(0.05)  # the end waits in the send of its error
            session.receive({"type": "stop", "job": 1002})
            gate.set()
        return session._worker.commands  # type: ignore[union-attr]

    assert anyio.run(story) == []


def test_a_message_that_is_not_json_is_not_held_and_gives_a_band():
    sent = []

    async def send(header, frames):
        sent.append(header)

    async def story():
        session = held_session()
        await session.open(send)
        await session._take({"type": "results", "picture": 1, "value": float("nan")}, [])
        return session

    session = anyio.run(story)
    assert [each["type"] for each in sent] == ["session", "error"]
    assert sent[1]["kind"] == "InternalError" and "results" in sent[1]["message"]
    assert ("results", "") not in session._held


def test_an_editor_that_does_not_read_is_forgotten_and_the_pages_go_on(monkeypatch):
    monkeypatch.setattr(session_module, "EDITOR_SEND_S", 0.1)
    page_got, editor_got = [], []

    async def page_send(header, frames):
        page_got.append(header["type"])

    def stuck_at(kind):
        """The send of an editor that stops at the first message of the type `kind`."""
        async def send(header, frames):
            editor_got.append(header["type"])
            if header["type"] == kind:
                await anyio.sleep_forever()
        return send

    error = {"type": "error", "picture": 1, "kind": "InvalidDefinition", "message": "m",
             "file": "small.py", "line": 3, "code": None}
    reveal = {"type": "reveal", "file": "small.py", "line": 3, "code": "ab"}

    forgotten = []

    async def story():
        session = held_session()
        with anyio.fail_after(2.0):  # a send with no time limit stops the test here
            await session.open(page_send, forget=lambda: forgotten.append("page"))
            await session.open(stuck_at("error"), "editor", forget=lambda: forgotten.append(1))
            await session.open(stuck_at("reveal"), "editor",
                               forget=lambda: forgotten.append(2))
            start = time.monotonic()
            await session._take(error, [])  # the first editor does not end this send
            await session.relay(reveal, "page")  # the second editor does not end this send
            spent = time.monotonic() - start
            await session._take({"type": "picture", "picture": 2, "state": "loading",
                                 "cause": "file", "files": []}, [])
            with pytest.raises(TimeoutError):  # an editor that does not read at its open
                await session.open(stuck_at("session"), "editor",
                                   forget=lambda: forgotten.append(3))
        return session, spent

    session, spent = anyio.run(story)
    assert 0.2 <= spent < 1.0
    # each editor that did not read is told one time; the one of the open gets the error
    assert forgotten == [1, 2]
    assert session._editors == [] and session._opening == []
    assert not session._lock.locked()
    assert page_got == ["session", "error", "picture"]
    assert editor_got == ["session", "session", "error", "error", "reveal", "session"]


def test_an_event_of_a_wrong_shape_gives_a_band_and_the_session_goes_on():
    sent = []

    async def send(header, frames):
        sent.append(header)

    async def story():
        session = held_session()
        await session.open(send)
        await session._handle("message", ({"type": "scene"}, []))  # no parts
        await session._handle("strange", None)
        await session._handle("message", ({"type": "picture", "picture": 2, "state": "loading",
                                           "cause": "file", "files": []}, []))

    anyio.run(story)
    assert [(each["type"], each.get("kind")) for each in sent] == [
        ("session", None), ("error", "InternalError"), ("error", "InternalError"),
        ("picture", None)]


def test_the_server_side_imports_no_core_and_no_numpy():
    code = ("import sys, hydrosandbox_studio.app, hydrosandbox_studio.session, "
            "hydrosandbox_studio.watch, hydrosandbox_studio.protocol, "
            "hydrosandbox_studio.worker, hydrosandbox_studio.__main__; "
            "print(sorted(n for n in ('hydrosandbox', 'numpy', 'warp') if n in sys.modules))")
    found = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                           check=True, timeout=20.0)
    assert found.stdout.strip() == "[]"


def test_a_new_part_drops_the_held_lattice_of_its_old_loft():
    sent = []

    async def send(header, frames):
        sent.append(header)

    async def story():
        session = held_session()
        part = {"type": "part", "name": "wing", "digest": "a", "arrays": []}
        lattice = {"type": "lattice", "name": "wing", "digest": "l", "arrays": []}
        await session._take(part, [])
        await session._take(lattice, [])
        await session._take(part, [])  # a new worker sends the same part: it is not new
        assert ("lattice", "wing") in session._held
        await session._take({**part, "digest": "b"}, [])
        assert ("lattice", "wing") not in session._held
        await session.open(send)

    anyio.run(story)
    assert [(each["type"], each.get("digest")) for each in sent] == [
        ("session", None), ("part", "b")]


def test_a_save_while_a_reference_is_read_gives_the_read_then_the_new_picture(tmp_path):
    # the job that runs goes to its end; no message of the first picture comes after the
    # `loading` of the picture of the save, and the first picture is not `complete`
    with served(tmp_path, entry=SLOW) as (client, craft), page(client) as ws:
        got = until(ws, job("reference hull", "running"))
        saved(craft, with_mass(craft.read_text(), 13.0))
        got += until(ws, state("shape", 1))
        got += until(ws, state("complete"))
    kinds = types(got)
    loading = next(k for k, (header, _) in enumerate(got) if header["type"] == "picture"
                   and header["state"] == "loading" and header["picture"] > 1)
    assert "reference" in kinds[:loading] and "complete" not in [
        header.get("state") for header, _ in got[:loading]]
    assert all(header.get("picture", 2) > 1 for header, _ in got[loading:])
    assert mass_of(last(got, "craft")) == 13.0
    assert [header["mesh"]["state"] for header, _ in got[loading:]
            if header["type"] == "solve"] == ["current"]


def test_a_stop_of_a_waiting_job_and_of_the_running_job(tmp_path):
    text = SMALL.read_text().replace(
        'references=[hs.Reference("hull.stl", measure=False)]',
        'references=[hs.Reference("hull.stl", measure=False), '
        'hs.Reference("hull2.stl", measure=False)]')
    craft = copied(SMALL, tmp_path)
    shutil.copy(craft.with_name("hull.stl"), craft.with_name("hull2.stl"))
    craft.write_text(text)
    with TestClient(app(craft, page=tmp_path / "no page", entry=SLOW)) as client, \
            page(client) as ws:
        number = 1
        got = until(ws, job("reference hull", "running"))
        waits = next(header for header, _ in got
                     if header["type"] == "job" and header["name"] == "reference hull2")
        ws.send_json({"type": "stop", "job": waits["id"]})
        got = until(ws, state("complete", number - 1))
        jobs = {(header["name"], header["state"]) for header, _ in got if header["type"] == "job"}
        assert {("reference hull", "done"), ("reference hull2", "stopped")} <= jobs
        stopped = [header for header, _ in got if header["type"] == "reference"
                   and header["name"] == "hull2"]
        assert [each["error"]["kind"] for each in stopped] == ["Stopped"]
        hull = craft.with_name("hull.stl")
        saved(hull, hull.read_text() + "\n")  # a new file: the read runs again
        running = until(ws, job("reference hull", "running", number))[-1][0]
        start = time.monotonic()
        ws.send_json({"type": "stop", "job": running["id"]})
        until(ws, lambda m: m["type"] == "job" and m["id"] == running["id"]
              and m["state"] == "stopped")
        assert time.monotonic() - start < 2.0
        with page(client) as second:
            second.receive_json()
            held = until(second, held_to(PARTS[-1]))
        assert last(held, "scene")["picture"] == running["picture"]
        got = until(ws, lambda m: m["type"] == "picture" and m["cause"] == "stop"
                    and m["state"] == "complete")
    assert [(header["name"], header["state"]) for header, _ in got if header["type"] == "job"
            and header["name"] == "reference hull"][-1] == ("reference hull", "stopped")


def with_two_references(tmp_path):
    """A copy of the small craft with a second reference `hull2.stl`, and its craft file."""
    text = SMALL.read_text().replace(
        'references=[hs.Reference("hull.stl", measure=False)]',
        'references=[hs.Reference("hull.stl", measure=False), '
        'hs.Reference("hull2.stl", measure=False)]')
    craft = copied(SMALL, tmp_path)
    shutil.copy(craft.with_name("hull.stl"), craft.with_name("hull2.stl"))
    craft.write_text(text)
    return craft


def jobs_in(got):
    return [(header["name"], header["state"]) for header, _ in got if header["type"] == "job"]


def test_two_stopped_reads_stay_stopped_until_the_file_of_one_changes(tmp_path):
    craft = with_two_references(tmp_path)
    with TestClient(app(craft, page=tmp_path / "no page", entry=SLOW)) as client, \
            page(client) as ws:
        running = until(ws, job("reference hull", "running"))[-1][0]
        ws.send_json({"type": "stop", "job": running["id"]})
        # the next process does not read hull; stop hull2 while it runs there
        running = until(ws, job("reference hull2", "running", running["picture"]))[-1][0]
        ws.send_json({"type": "stop", "job": running["id"]})
        got = until(ws, lambda m: m["type"] == "picture" and m["state"] == "complete"
                    and m["picture"] > running["picture"])
        assert got[-1][0]["cause"] == "stop"
        assert ("reference hull", "stopped") in jobs_in(got)
        assert ("reference hull2", "stopped") in jobs_in(got)
        number = got[-1][0]["picture"]
        # a save of the craft file and a write of the params file: no read, a fast complete
        for change in (lambda: saved(craft, with_mass(craft.read_text(), 13.0)),
                       lambda: saved(craft.with_name("small.params.json"), json.dumps(
                           {"use": "heavy", "sets": {"heavy": {"mass_kg": 14.0}}}))):
            change()
            got = until(ws, state("complete", number))
            assert [name for name, _ in jobs_in(got)] == []
            assert "reference" not in types(got)
            number = got[-1][0]["picture"]
        with page(client) as late:  # a page that opens late gets both stops
            late.receive_json()
            held = until(late, lambda m: m["type"] == "reference" and m["name"] == "hull2")
        assert [(header["name"], header["error"]["kind"]) for header, _ in held
                if header["type"] == "reference"] == [("hull", "Stopped"), ("hull2", "Stopped")]
        hull = craft.with_name("hull.stl")
        saved(hull, hull.read_text() + "\n")  # its file changed: only that read runs again
        got = until(ws, state("complete", number))
    # the digest of the source of hull.stl changed too
    assert jobs_in(got) == [("reference hull", "waiting"), ("sources", "waiting"),
                            ("reference hull", "running"), ("reference hull", "done"),
                            ("sources", "running"), ("sources", "done")]
    assert [header["name"] for header, _ in got if header["type"] == "reference"] == ["hull"]


def test_a_stop_of_a_running_cut_lasts_until_the_craft_file_changes(tmp_path):
    # `testing.serve_shape_flags`: `wing.step` makes the wing a solid part; its cut runs while
    # `cut.slow` exists
    craft = copied(SMALL, tmp_path)
    step = craft.with_name("wing.step")
    step.write_text("a solid\n")
    with TestClient(app(craft, page=tmp_path / "no page", entry=FLAGS)) as client, \
            page(client) as ws:
        _, number = first_complete(ws)
        craft.with_name("cut.slow").write_text("")
        saved(step, "another solid\n")
        running = until(ws, job("cut wing", "running", number))[-1][0]
        ws.send_json({"type": "stop", "job": running["id"]})
        got = until(ws, state("failed", running["picture"]))
        assert got[-1][0]["cause"] == "stop"
        assert types(got)[-5:] == ["picture", "job", "error", "params", "picture"]
        assert jobs_in(got)[-1] == ("cut wing", "stopped")
        error = last(got, "error")
        assert (error["kind"], error["file"]) == ("CutStopped", None)
        assert error["message"].startswith("the cut of wing was stopped")
        with page(client) as late:  # the last good picture, and the band
            late.receive_json()
            held = until(late, held_to(PARTS[-1]))
        assert last(held, "scene")["picture"] == number
        assert last(held, "error")["kind"] == "CutStopped"
        number = got[-1][0]["picture"]
        saved(craft.with_name("small.params.json"), json.dumps(
            {"use": "heavy", "sets": {"heavy": {"mass_kg": 14.0}}}))
        got = until(ws, state("failed", number))
        assert jobs_in(got) == [("cut wing", "stopped")]
        assert last(got, "error")["kind"] == "CutStopped"
        craft.with_name("cut.slow").unlink()
        saved(craft, with_mass(craft.read_text(), 13.0))  # the craft file: it cuts again
        got = until(ws, state("complete", got[-1][0]["picture"]))
    assert ("cut wing", "done") in jobs_in(got) and "error" not in types(got)


def test_the_outside_files_of_a_load_are_watched_also_with_no_shape(tmp_path):
    # `testing.serve_shape_flags`: the drawn surface fails while `shape.fault` exists;
    # `wing.step` makes the wing a solid part whose cut runs while `cut.slow` exists. No
    # `craft` comes before the end: the files of each load that passed are watched all the same.
    craft = copied(SMALL, tmp_path)
    fault, step, slow = (craft.with_name(name) for name in ("shape.fault", "wing.step",
                                                            "cut.slow"))
    fault.write_text("")
    with TestClient(app(craft, page=tmp_path / "no page", entry=FLAGS)) as client, \
            page(client) as ws:
        got = until(ws, state("failed"))
        assert "craft" not in types(got)
        hull = craft.with_name("hull.stl")
        saved(hull, hull.read_text() + "\n")  # an outside file: a new picture
        got = until(ws, state("failed", got[-1][0]["picture"]), limit_s=5.0)
        assert last(got, "picture")["files"] == ["hull.stl"]
        step.write_text("a solid\n")
        slow.write_text("")
        fault.unlink()
        saved(craft, with_mass(craft.read_text(), 13.0))
        running = until(ws, job("cut wing", "running", got[-1][0]["picture"]))[-1][0]
        ws.send_json({"type": "stop", "job": running["id"]})
        got = until(ws, state("failed", running["picture"]))
        assert last(got, "error")["kind"] == "CutStopped" and "craft" not in types(got)
        slow.unlink()
        saved(step, "another solid\n")  # the solid file: the cut starts again
        got = until(ws, state("complete", got[-1][0]["picture"]), limit_s=5.0)
    assert ("cut wing", "done") in jobs_in(got) and "craft" in types(got)


def params_of(craft):
    return json.loads(craft.with_name("small.params.json").read_text())


def test_a_change_of_a_parameter_gives_one_picture_to_each_page(tmp_path):
    with served(tmp_path) as (client, craft), page(client) as one, page(client) as two:
        _, number = first_complete(one)
        first_complete(two)
        one.send_json({"type": "set_param", "name": "mass_kg", "value": 13.0, "set": None})
        got = until(two, state("shape", number))
        assert mass_of(last(got, "craft")) == 13.0
        params = last(got, "params")
        assert (params["use"], params["exists"]) == ("default", True)
        assert [each["value"] for each in params["parameters"]] == [13.0, 0.0]
        assert last(got, "picture")["cause"] == "param"
        # the poll does not load again for the file that the worker wrote
        got += during(two, 1.0)
        loading = [header for header, _ in got
                   if header["type"] == "picture" and header["state"] == "loading"]
        assert len(loading) == 1
        assert params_of(craft) == {"use": "default", "sets": {"default": {"mass_kg": 13.0}}}
        # a choice of a set: the cause `set`; the written values
        one.send_json({"type": "use_set", "set": None})
        got = until(two, state("shape", got[-1][0]["picture"]))
        assert (last(got, "picture")["cause"], mass_of(last(got, "craft"))) == ("set", 12.0)


def test_a_fast_drag_ends_on_the_last_value(tmp_path):
    # Review Focus 2: 20 changes with no wait; the last value wins, in the file and on the page
    with served(tmp_path) as (client, craft), page(client) as ws:
        got, _ = first_complete(ws)
        masses = [9.0 + 0.5 * k for k in range(20)]
        for value in masses:
            ws.send_json({"type": "set_param", "name": "mass_kg", "value": value, "set": None})
        got += until(ws, lambda m: m["type"] == "craft" and mass_of(m) == 18.5)
        got += until(ws, state("shape"))
        got += during(ws, 0.5)
        assert params_of(craft)["sets"]["default"]["mass_kg"] == 18.5
    crafts = [mass_of(header) for header, _ in got if header["type"] == "craft"]
    assert crafts[-1] == 18.5 and set(crafts[crafts.index(18.5):]) == {18.5}
    for kind in ("picture", "craft", "params"):
        numbers = [header["picture"] for header, _ in got if header["type"] == kind]
        assert numbers == sorted(numbers), kind


def test_the_poll_holds_back_the_params_file_that_the_worker_writes(tmp_path):
    # only the params file changed while a write waits: no second picture. Its `params` gives
    # the digest to the watch; an end of the process before it ends the hold too.
    async def story():
        session = held_session()
        fake = session._worker = Fake()  # type: ignore[assignment]
        params = session._params_file = tmp_path / "small.params.json"
        session._watch = watch.Watch([session.craft_file, params])
        session.receive({"type": "set_param", "name": "mass_kg", "value": 13.0, "set": None})
        session.receive({"type": "use_set", "set": "light"})
        assert fake.commands == [
            ("picture", 1, {"cause": "param", "files": [], "skip": [],
                            "write": {"name": "mass_kg", "value": 13.0, "set": None},
                            "platform": None}),
            ("picture", 2, {"cause": "set", "files": [], "skip": [],
                            "write": {"use": "light"}, "platform": None})]
        params.write_text("13")  # the worker writes
        polled(session)
        await session._take(params_message(1, "13"), [])
        polled(session)
        params.write_text("light")
        polled(session)
        assert len(fake.commands) == 2
        await session._take(params_message(2, "light"), [])
        params.write_text("by hand")  # an editor
        polled(session)
        assert fake.commands[-1] == ("picture", 3, {"cause": "file", "files": [], "skip": [],
                                                    "write": None, "platform": None})
        # the process ends after it wrote the file and before its `params`: the hold ends, and
        # no picture starts by itself
        session.receive({"type": "set_param", "name": "mass_kg", "value": 14.0, "set": None})
        params.write_text("14")
        await session._ended({"cause": "killed", "message": "the worker process ended"})
        polled(session)
        assert len(fake.commands) == 4
        params.write_text("by hand again")
        polled(session)
        assert len(fake.commands) == 5
        return fake

    anyio.run(story)


def test_a_save_of_the_params_file_after_the_load_of_a_write_gives_a_picture(tmp_path):
    # the `params` of the write names the bytes that its load used; an editor saved the file
    # after that load: the watch knows the digest of the load, so the save gives a picture
    async def story():
        session = held_session()
        fake = session._worker = Fake()  # type: ignore[assignment]
        params = session._params_file = tmp_path / "small.params.json"
        session._watch = watch.Watch([session.craft_file, params])
        session.receive({"type": "set_param", "name": "mass_kg", "value": 13.0, "set": None})
        params.write_text("13")  # the worker writes, then loads
        polled(session)
        params.write_text("by hand")  # an editor, after the load
        polled(session)
        assert len(fake.commands) == 1
        await session._take(params_message(1, "13"), [])
        polled(session)
        assert fake.commands[1:] == [("picture", 2, {"cause": "file", "files": [], "skip": [],
                                                     "write": None, "platform": None})]

    anyio.run(story)


def test_a_load_that_read_an_outside_file_in_its_empty_moment_is_healed_at_the_next_poll(
        tmp_path):
    # an export tool writes the file again with the same bytes; a load of another cause read
    # it while it was empty. The watch gets the digest of that load: the next poll sees the
    # whole file again and asks one picture.
    hull = tmp_path / "hull.stl"
    hull.write_text("solid hull\n")
    whole = hashlib.sha256(hull.read_bytes()).hexdigest()
    entry = {"path": str(hull), "shown": "hull.stl", "sha256": whole, "kind": "reference",
             "parts": [], "references": ["hull"], "source": "d"}

    async def story():
        session = held_session()
        session._watch = watch.Watch([session.craft_file])
        fake = session._worker = Fake()  # type: ignore[assignment]
        await session._handle("files", (1, [entry]))
        polled(session)
        assert fake.commands == []
        await session._handle("files", (2, [{**entry, "sha256": watch.EMPTY}]))
        polled(session)
        polled(session)
        return fake.commands

    commands = anyio.run(story)
    assert [(command[0], command[2]["files"]) for command in commands] == [
        ("picture", ["hull.stl"])]


def params_message(number, text):
    """A `params` message of the picture `number` whose file holds `text`."""
    return {"type": "params", "picture": number, "file": "small.params.json", "exists": True,
            "digest": hashlib.sha256(text.encode()).hexdigest(), "use": None, "sets": [],
            "parameters": [], "refused": None}


def polled(session):
    """One poll of the session (as `Session._poll`): a change asks for a picture."""
    changed = session._watch.poll()
    if changed:
        session._changed(changed)


def test_the_platform_is_read_one_time_after_the_first_shape_and_only_with_a_store(
        tmp_path, monkeypatch):
    calls = []

    async def read(limit_s=30.0):
        calls.append(limit_s)
        return {"platform": "P"}

    monkeypatch.setattr(session_module.device, "read", read)

    async def story(kept):
        session = Session(SMALL, kept=kept)
        fake = session._worker = Fake()  # type: ignore[assignment]
        session._params_file = SMALL.with_name("small.params.json")
        session._settled_event().set()
        before = []
        async with anyio.create_task_group() as group:
            session._group = group
            for number in (1, 2):
                for state in ("loading", "shape", "complete"):
                    await session._take({"type": "picture", "picture": number, "state": state,
                                         "cause": "file", "files": []}, [])
                    await anyio.lowlevel.checkpoint()  # a started read runs
                    before.append(len(calls))
        session._ask("file")
        return before, fake.commands

    before, commands = anyio.run(story, tmp_path)
    # at the first shape (not at its loading, not at its complete), one time
    assert before == [0, 1, 1, 1, 1, 1] and calls == [30.0]
    assert commands[0] == ("platform", {"platform": "P"})
    assert commands[-1][2]["platform"] == {"platform": "P"}
    calls.clear()
    before, commands = anyio.run(story, None)
    assert calls == [] and [command[0] for command in commands] == ["picture"]
    assert commands[-1][2]["platform"] is None


def test_a_store_folder_that_does_not_exist_at_the_start_is_said_one_time(tmp_path, capsys):
    folder = tmp_path / "kept"
    session = Session(SMALL, kept=folder)
    assert session.kept_absent is True
    assert capsys.readouterr().err == (
        f"hs studio: the store folder {folder} does not exist: the studio makes it at its "
        "first write (a read, a cut); check the path\n")
    folder.mkdir()
    assert Session(SMALL, kept=folder).kept_absent is False
    assert Session(SMALL).kept_absent is False
    assert capsys.readouterr().err == ""
