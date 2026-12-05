"""The language server as a process (`python -m hydrosandbox_studio.lsp`): it finds or starts
the studio server of a craft file, and it gives an editor the findings, the hover, the outline,
the cursor and the jump. One studio server for all the tests of the file: the fixture `world`
waits for the first findings of the first editor, so each test can also run alone. The last
test ends the first editor."""

import json
import os
import queue
import signal
import socket
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

import pytest
from hydrosandbox_studio import registry
from hydrosandbox_studio.lsp import wire
from hydrosandbox_studio.lsp.link import Link, LinkError
from hydrosandbox_studio.protocol import PROTOCOL
from hydrosandbox_studio.registry import RUN_VARIABLE
from hydrosandbox_studio.testing import SMALL, copied, saved
from websockets.sync.client import connect

LIMIT_S = 10.0
"""The longest wait for a message of a language server."""
TEXT = SMALL.read_text()


class Editor:
    """An editor on the pipes of a language server: it reads the messages in a thread, and a
    test waits for one with a time limit."""

    def __init__(self, env, log):
        self.process = subprocess.Popen(
            [sys.executable, "-m", "hydrosandbox_studio.lsp", "--alone-s", "1"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log, env=env)
        assert self.process.stdin is not None and self.process.stdout is not None
        self.input, self.output = self.process.stdin, self.process.stdout
        self.got = queue.Queue()
        self.pending = []
        self.number = 0
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        while True:
            try:
                message = wire.read_message(self.output)
            except wire.BadBody:
                continue
            except (OSError, ValueError):
                message = None
            self.got.put(message)
            if message is None:
                return

    def send(self, message):
        wire.write_message(self.input, message)

    def notify(self, method, params):
        self.send({"jsonrpc": "2.0", "method": method, "params": params})

    def request(self, method, params=None):
        self.number += 1
        number = self.number
        self.send({"jsonrpc": "2.0", "id": number, "method": method, "params": params or {}})
        return self.wait(lambda message: message.get("id") == number
                         and "method" not in message)

    def wait(self, done, limit_s=LIMIT_S):
        """The first message for which `done` is true; the other messages stay."""
        for message in self.pending:
            if done(message):
                self.pending.remove(message)
                return message
        end = time.monotonic() + limit_s
        while True:
            try:
                message = self.got.get(timeout=max(end - time.monotonic(), 0.0))
            except queue.Empty:
                raise AssertionError(f"no such message in {limit_s:g} s; "
                                     f"others: {self.pending}") from None
            if message is None:
                raise AssertionError("the language server ended")
            if done(message):
                return message
            self.pending.append(message)

    def published(self, done=lambda found: True, limit_s=LIMIT_S):
        """The findings of the next publish for which `done` is true, each as (severity, line
        index)."""
        message = self.wait(lambda message: (
            message.get("method") == "textDocument/publishDiagnostics"
            and done(message["params"]["diagnostics"])), limit_s)
        return [(each["severity"], each["range"]["start"]["line"])
                for each in message["params"]["diagnostics"]]

    def quiet(self, seconds):
        """True when no publish comes in `seconds`."""
        time.sleep(seconds)
        while not self.got.empty():
            message = self.got.get()
            if message is not None:
                self.pending.append(message)
        return not any(each.get("method") == "textDocument/publishDiagnostics"
                       for each in self.pending)

    def start(self, craft, root, show):
        window = {"showDocument": {"support": True}} if show else {}
        self.request("initialize", {"processId": os.getpid(), "rootUri": root.as_uri(),
                                    "capabilities": {"window": window}})
        self.notify("initialized", {})
        self.notify("textDocument/didOpen", {"textDocument": {
            "uri": craft.as_uri(), "languageId": "python", "version": 1,
            "text": craft.read_text()}})

    def where(self, craft, index):
        point = {"line": index, "character": 4}
        return {"textDocument": {"uri": craft.as_uri()}, "position": point,
                "range": {"start": point, "end": point}, "context": {"diagnostics": []}}

    def end(self):
        assert self.request("shutdown")["result"] is None
        self.notify("exit", {})
        return self.process.wait(timeout=5.0)


@dataclass
class World:
    root: Path
    run: Path
    craft: Path
    env: dict
    stale: Path
    first: Editor
    opened_at: float
    editors: list = field(default_factory=list)
    studio_pid: int | None = None
    findings: list | None = None
    """The first findings of the first editor."""
    findings_s: float | None = None
    """The time from the open of the file to those findings."""


def free_port():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def entries(run):
    return [json.loads(path.read_text()) for path in sorted(run.glob("studio-*.json"))]


def alive(pid):
    """True when the process `pid` runs (a zombie does not)."""
    try:
        stat = Path(f"/proc/{pid}/stat").read_text()
    except OSError:
        return False
    return stat.rsplit(")", 1)[1].split()[0] != "Z"


def studio_of(pid, craft):
    """True when the process `pid` is a studio server of `craft`."""
    try:
        words = Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0")
    except OSError:
        return False
    return b"hydrosandbox_studio" in words and str(craft).encode() in words


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    root = tmp_path_factory.mktemp("lsp")
    run = root / "run"
    run.mkdir(mode=0o700)
    craft = copied(SMALL, root)
    ended = subprocess.Popen([sys.executable, "-c", "pass"])
    ended.wait(timeout=10.0)
    stale = run / f"studio-{ended.pid}.json"
    stale.write_text(json.dumps({"craft": str(craft.resolve()), "port": free_port(),
                                 "pid": ended.pid}))
    env = {**os.environ, RUN_VARIABLE: str(run)}
    project = root / "project"
    project.mkdir()
    with open(root / "lsp-1.log", "wb") as log:
        first = Editor(env, log)
    opened_at = time.monotonic()
    found = World(root, run, craft, env, stale, first, opened_at, [first])
    try:
        first.start(craft, project, show=True)
        found.findings = first.published(limit_s=8.0)
        found.findings_s = time.monotonic() - opened_at
        servers = entries(run)
        if len(servers) == 1:
            found.studio_pid = servers[0]["pid"]
        yield found
    finally:
        for editor in found.editors:
            if editor.process.poll() is None:
                editor.process.kill()
            editor.process.wait(timeout=10.0)
        pids = {each["pid"] for each in entries(run)}
        if found.studio_pid is not None:
            pids.add(found.studio_pid)
        for pid in pids:
            if alive(pid) and studio_of(pid, craft.resolve()):
                os.kill(pid, signal.SIGTERM)


def test_with_no_studio_server_the_language_server_starts_one_with_no_window(world):
    assert world.findings == [(2, 27)]
    assert world.findings_s is not None and world.findings_s < 8.0
    assert world.first.quiet(0.3)
    assert not world.stale.exists()
    found = entries(world.run)
    assert [each["craft"] for each in found] == [str(world.craft.resolve())]
    assert world.studio_pid == found[0]["pid"]
    words = Path(f"/proc/{world.studio_pid}/cmdline").read_bytes().split(b"\0")
    assert alive(world.studio_pid) and b"--no-open" in words and b"--alone-s" in words


def test_the_editor_gets_the_hover_and_the_outline(world):
    first, craft = world.first, world.craft
    first.input.write(b"Content-Length: 5\r\n\r\nnot j")  # one message that is not JSON
    first.input.flush()
    shown = first.request("textDocument/hover", first.where(craft, 19))["result"]
    assert "**foil wing**" in shown["contents"]["value"]
    found = first.request("textDocument/documentSymbol", first.where(craft, 0))["result"]
    wing = next(each for each in found if each["name"] == "foil wing")
    assert (wing["range"]["start"]["line"], wing["range"]["end"]["line"]) == (17, 22)
    lenses = first.request("textDocument/codeLens", first.where(craft, 0))["result"]
    assert [each["command"]["title"] for each in lenses] == ["Open the studio"]


def test_the_cursor_selects_in_a_page_and_a_pick_shows_the_line(world):
    first, craft = world.first, world.craft
    port = entries(world.run)[0]["port"]
    with connect(f"ws://127.0.0.1:{port}/ws", max_size=None, open_timeout=LIMIT_S) as page:
        page.send(json.dumps({"type": "open", "protocol": PROTOCOL}))

        def read(done):
            while True:
                data = page.recv(timeout=LIMIT_S)
                if isinstance(data, str) and done(message := json.loads(data)):
                    return message

        held = {}

        def complete(message):
            held[message["type"]] = message
            return "craft" in held and held.get("picture", {}).get("state") == "complete"

        read(complete)  # the held picture comes before the held craft
        shape = held["craft"]
        assert first.request("textDocument/codeAction", first.where(craft, 27))["result"] == []
        assert read(lambda message: message["type"] == "select")["things"] == ["stay"]
        page.send(json.dumps({"type": "reveal", "file": "small.py", "line": 18,
                              "code": shape["code"]}))
        asked = first.wait(lambda message: message.get("method") == "window/showDocument")
        assert asked["params"]["selection"]["start"]["line"] == 17
        assert asked["params"]["uri"] == craft.as_uri()
        first.send({"jsonrpc": "2.0", "id": asked["id"], "result": {"success": True}})
    # a second start of the studio server on the craft file finds the server that runs by its
    # entry in the run folder, and starts no other one (no browser: `--no-open`, and BROWSER)
    again = subprocess.run(
        [sys.executable, "-m", "hydrosandbox_studio", str(craft), "--no-open"],
        env={**world.env, "BROWSER": "true"}, capture_output=True, text=True, timeout=LIMIT_S,
        check=False)
    assert (again.returncode, again.stdout) == (
        0, f"hs studio: http://{registry.HOST}:{port} (the server that runs already)\n")
    assert [each["pid"] for each in entries(world.run)] == [world.studio_pid]


def test_a_second_language_server_uses_the_same_studio_server(world):
    with open(world.root / "lsp-2.log", "wb") as log:
        second = Editor(world.env, log)
    world.editors.append(second)
    second.start(world.craft, world.root / "project", show=False)
    assert second.published() == [(2, 27)]
    assert [each["pid"] for each in entries(world.run)] == [world.studio_pid]
    assert second.end() == 0
    shown = world.first.request("textDocument/hover", world.first.where(world.craft, 19))
    assert "**foil wing**" in shown["result"]["contents"]["value"]


def test_a_save_with_an_error_shows_it_on_its_line(world):
    first, craft = world.first, world.craft
    found = TEXT.split("\n")
    end = found[12].rindex(")")
    found[12] = found[12][:end] + found[12][end + 1:]
    for version, text, expected in ((2, "\n".join(found), [(1, 12)]), (3, TEXT, [(2, 27)])):
        saved(craft, text)
        first.notify("textDocument/didChange", {
            "textDocument": {"uri": craft.as_uri(), "version": version},
            "contentChanges": [{"text": text}]})
        first.notify("textDocument/didSave", {"textDocument": {"uri": craft.as_uri()}})
        assert first.published(lambda diagnostics: len(diagnostics) > 0) == expected


def test_a_studio_server_that_cannot_start_gives_its_line(tmp_path):
    boat = tmp_path / "boat.txt"
    boat.write_text("def craft(p):\n    pass\n")
    for _ in range(2):
        with pytest.raises(LinkError, match=r"did not start: hs studio: .* is not a craft file"):
            Link(boat, lambda message: None, lambda: None)
    log = registry.log_path(boat).read_text()  # one log of the craft file, new at each start
    assert log.count("is not a craft file") == 1


def test_the_studio_server_ends_when_the_last_client_leaves(world):
    assert world.first.end() == 0
    end = time.monotonic() + 5.0
    while time.monotonic() < end and (alive(world.studio_pid) or entries(world.run)):
        time.sleep(0.05)
    assert not alive(world.studio_pid)
    assert entries(world.run) == []
