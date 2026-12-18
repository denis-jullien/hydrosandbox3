"""`hs studio` in the environment `studio`: the child server ends with the command. With
`--live` (design 6.4 of the live desk) the server starts the tap (a fake `pixi`), stops it at its
end, and the reuse path starts it with the port of the server that runs."""

import contextlib
import json
import os
import re
import select
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

from hydrosandbox_studio.protocol import PROTOCOL
from hydrosandbox_studio.testing import SMALL, copied
from test_tap_start import alive, fake_pixi, kill_left, project, records, wait
from websockets.sync.client import connect

ADDRESS = re.compile(r"hs studio: http://127\.0\.0\.1:(\d+)$")
HS = "import sys; from hydrosandbox.cli import main; sys.exit(main())"


def _children(pid):
    """The process ids of the children of `pid` (Linux)."""
    text = Path(f"/proc/{pid}/task/{pid}/children").read_text()
    return [int(each) for each in text.split()]


def _parent(pid):
    """The parent process id of `pid`, or None when it does not exist (Linux)."""
    try:
        return int(Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[1])
    except (FileNotFoundError, ProcessLookupError):
        return None


def _gone(pid, limit_s):
    """True when the process `pid` does not exist (it was reaped) within `limit_s`."""
    end = time.monotonic() + limit_s
    while time.monotonic() < end:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
        time.sleep(0.05)
    return False


def test_sigterm_to_hs_studio_ends_the_server_and_its_worker(tmp_path):
    craft = copied(SMALL, tmp_path)
    parent = subprocess.Popen([sys.executable, "-c", HS, "studio", str(craft), "--no-open"],
                              stdout=subprocess.PIPE, text=True)
    children: list[int] = []
    try:
        assert parent.stdout is not None
        ready, _, _ = select.select([parent.stdout], [], [], 10.0)
        assert ready, "no output in 10 s"
        found = ADDRESS.match(parent.stdout.readline().rstrip("\n"))
        assert found, "the first line is not the address"
        port = int(found[1])
        children = _children(parent.pid)
        assert len(children) == 1, children
        end = time.monotonic() + 10.0
        while not _children(children[0]) and time.monotonic() < end:
            time.sleep(0.05)  # the server starts its worker process after it printed
        children += _children(children[0])  # the worker (and the resource tracker of Python)
        assert len(children) >= 2, children
        parent.send_signal(signal.SIGTERM)
        assert parent.wait(timeout=10.0) == 128 + signal.SIGTERM
        assert all(_gone(pid, 10.0) for pid in children), "a process of the server is alive"
        with socket.socket() as probe:
            assert probe.connect_ex(("127.0.0.1", port)) != 0, "the port answers"
    finally:
        # only a process that is alive and whose parent is a process of this test: a pid can
        # go to another process after its reap
        ours = {parent.pid, *children[:1]}
        for pid in reversed(children):
            if _parent(pid) in ours:
                os.kill(pid, signal.SIGKILL)
        parent.kill()
        parent.wait(timeout=10.0)


def test_hs_studio_waits_for_the_server_longer_than_the_server_waits_for_its_worker():
    # The worst case of the close of the server (`worker._halt`): STOP_S after SIGTERM, STOP_S
    # after the kill, and STOP_S for the reap.
    from hydrosandbox_studio.worker import STOP_S

    from hydrosandbox.cli.studio import END_WAIT_S

    assert END_WAIT_S > 3 * STOP_S


# hs studio --live (design 6.4): a fake pixi plays the tap


def live_env(tmp_path, *, ros=True, **plan):
    """The environment of `hs studio --live` with the fake `pixi` and a project with or
    without `.pixi/envs/ros`; give it and the record file of the fake."""
    record = tmp_path / "record.jsonl"
    root = project(tmp_path / "project", ros=ros)
    env = {**os.environ, "PIXI_EXE": str(fake_pixi(tmp_path / "bin")),
           "PIXI_PROJECT_MANIFEST": str(root / "pixi.toml"),
           "FAKE_PIXI_PLAN": json.dumps({"record": str(record), **plan})}
    return env, record


@contextlib.contextmanager
def hs_studio(craft, env, *more):
    """`hs studio <craft> --no-open *more` with `env`; give the process and its port. At the
    end each process of it that is alive is killed."""
    parent = subprocess.Popen([sys.executable, "-c", HS, "studio", str(craft), "--no-open",
                               *more], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              text=True, env=env)
    children: list[int] = []
    try:
        assert parent.stdout is not None
        ready, _, _ = select.select([parent.stdout], [], [], 10.0)
        assert ready, "no output in 10 s"
        line = parent.stdout.readline().rstrip("\n")
        found = ADDRESS.match(line) or re.match(
            r"hs studio: http://127\.0\.0\.1:(\d+) \(the server that runs already\)$", line)
        assert found, f"the first line is not the address: {line!r}"
        children = _children(parent.pid)
        yield parent, int(found[1])
    finally:
        for pid in children:  # only a server that is still a child of this `hs studio`
            if _parent(pid) == parent.pid:
                os.kill(pid, signal.SIGKILL)
        parent.kill()
        parent.communicate(timeout=10.0)


def page_until(port, condition, limit_s=60.0):
    """Open a page on `port` and read its messages (not the frames) until `condition(message)`
    is true; give the messages read."""
    seen = []
    end = time.monotonic() + limit_s
    # close_timeout: the close of a page waits 10 s (the default) for the close of the server,
    # with and without --live (measured; not a subject of these tests)
    with connect(f"ws://127.0.0.1:{port}/ws", max_size=None, close_timeout=1) as page:
        page.send(json.dumps({"type": "open", "protocol": PROTOCOL}))
        while True:
            assert time.monotonic() < end, f"no message in {limit_s:g} s: {seen[-5:]}"
            try:
                message = page.recv(timeout=max(0.0, end - time.monotonic()))
            except TimeoutError:
                continue
            if isinstance(message, str):
                seen.append(json.loads(message))
                if condition(seen[-1]):
                    return seen


def link_note(message):
    """The note of a `live_link`, or the text "no live_link" for another message."""
    return message["note"] if message["type"] == "live_link" else "no live_link"


def test_hs_studio_live_starts_the_tap_after_the_server_and_sigterm_leaves_no_tap(tmp_path):
    craft = copied(SMALL, tmp_path)
    env, record = live_env(tmp_path, ignore_term=True, grandchild="ignore", sleep_s=60)
    try:
        with hs_studio(craft, env, "--live") as (parent, port):
            [one] = wait(lambda: records(record), "the tap starts", 10.0)
            assert one["argv"][-8:] == ["tap", "--ros-args", "-p", f"craft:='{craft.resolve()}'",
                                        "-p", f"port:={port}", "-p", "follow:=true"]
            assert one["listening"], "the tap started before the server listened"
            assert [name for name in one["entries"] if name.startswith("studio-")] == [
                f"studio-{_children(parent.pid)[0]}.json"], "the tap started before the entry"
            assert one["sid"] == one["pid"]
            seen = page_until(port, lambda message: message["type"] == "live_link")
            server = _children(parent.pid)[0]
            log = Path(os.environ["HYDROSANDBOX_STUDIO_RUN"]) / f"tap-{server}.log"
            assert link_note(seen[-1]) == f"The tap starts (log: {log})"
            begin = time.monotonic()
            parent.send_signal(signal.SIGTERM)
            assert parent.wait(timeout=30.0) == 128 + signal.SIGTERM
            from hydrosandbox.cli.studio import END_WAIT_S
            assert time.monotonic() - begin < END_WAIT_S
            # the fake ignores SIGTERM: the kill of its group after 5 s ends it
            assert wait(lambda: not alive(one["pid"]) and not alive(one["grandchild"]),
                        "no tap process is left", 5.0)
            err = parent.stderr.read() if parent.stderr else ""
            assert f"hs studio: the tap starts (log: {log})" in err.splitlines()
    finally:
        kill_left(record)
    assert len(records(record)) == 1


def test_hs_studio_live_with_a_failed_check_opens_the_studio_and_serves_the_craft(tmp_path):
    craft = copied(SMALL, tmp_path)
    env, record = live_env(tmp_path, ros=False)
    line = ("hs studio --live: the environment ros is not installed. Run: pixi install -e ros, "
            "then pixi run -e ros build-ros, then start the studio again.")
    with hs_studio(craft, env, "--live") as (parent, port):
        seen = page_until(port, lambda message: message["type"] == "craft")
        assert [link_note(each) for each in seen if each["type"] == "live_link"] == [line]
        parent.send_signal(signal.SIGTERM)
        assert parent.wait(timeout=30.0) == 128 + signal.SIGTERM
        assert line in (parent.stderr.read() if parent.stderr else "").splitlines()
    assert records(record) == []


def test_a_tap_that_ends_early_gives_the_note_and_is_not_started_again(tmp_path):
    craft = copied(SMALL, tmp_path)
    env, record = live_env(tmp_path, tap=PROTOCOL, linked_s=1.0,
                           lines=["fake tap: the link ends"], exit=4)
    note = "the tap ended (exit code 4): fake tap: the link ends"
    try:
        with hs_studio(craft, env, "--live") as (parent, port):
            seen = page_until(port, lambda message: link_note(message) == note, 30.0)
            assert seen[-1]["state"] == "no tap"
            time.sleep(2.0)
            assert len(records(record)) == 1  # no second start
            parent.send_signal(signal.SIGTERM)
            assert parent.wait(timeout=30.0) == 128 + signal.SIGTERM
    finally:
        kill_left(record)


def test_the_reuse_path_starts_the_tap_with_the_port_of_the_running_server(tmp_path):
    craft = copied(SMALL, tmp_path)
    env, record = live_env(tmp_path, sleep_s=60)
    try:
        with hs_studio(craft, env) as (first, port):
            with hs_studio(craft, env, "--live") as (second, reused):
                assert reused == port
                assert second.wait(timeout=10.0) == 0
                [one] = wait(lambda: records(record), "the tap starts", 10.0)
                assert one["argv"][-4:] == ["-p", f"port:={port}", "-p", "follow:=true"]
                assert one["sid"] == one["pid"]
                err = second.stderr.read() if second.stderr else ""
                [log] = re.findall(r"^hs studio: the tap starts \(log: (.+)\)$", err,
                                   re.MULTILINE)
                # the log of the process that started the tap, not of the server that runs
                assert Path(log).parent == Path(os.environ["HYDROSANDBOX_STUDIO_RUN"])
                assert re.fullmatch(r"tap-\d+\.log", Path(log).name)
                assert Path(log).name != f"tap-{_children(first.pid)[0]}.log"
                assert Path(log).is_file()
                assert alive(one["pid"])  # the server that runs does not own this tap
            first.send_signal(signal.SIGTERM)
            assert first.wait(timeout=30.0) == 128 + signal.SIGTERM
    finally:
        kill_left(record)
