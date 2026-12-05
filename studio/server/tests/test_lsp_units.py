"""The language server of a craft file with no process: the wire, the lines of a call, the
findings, and the server with a fake link. The messages of the studio server are made here with
the lines of the small craft file."""

import hashlib
import io
import json
import subprocess
import sys
import threading

import pytest
from hydrosandbox_studio import registry
from hydrosandbox_studio.lsp import findings, lines, wire
from hydrosandbox_studio.lsp.link import Link, LinkError
from hydrosandbox_studio.lsp.server import Server
from hydrosandbox_studio.protocol import PROTOCOL
from hydrosandbox_studio.testing import SMALL, copied, saved
from websockets.sync.server import serve

TEXT = SMALL.read_text()
STAY = {"thing": "stay", "text": "strut 'stay': the last end is 0.001 m from foil 'wing': it is "
                                 "a free tip"}
WING = {"thing": "wing", "text": "foil 'wing': a second warning"}


def thing(kind, label, line, rows=(("on", "rake"),)):
    return {"kind": kind, "label": label, "line": line,
            "rows": [{"label": name, "text": text} for name, text in rows], "moves": []}


THINGS = {
    "frames.rake": thing("joint", "rake", 16, (("parent", "body"),)),
    "flaps.flap": thing("flap", "flap", 17, (("foil", "wing"),)),
    "wing": thing("foil", "wing", 18, (("on", "rake"), ("ends on", "none"), ("flaps", "flap"))),
    "stay": thing("strut", "stay", 28),
    "ballast": thing("point_mass", "ballast", 33, (("mass", "2 kg"),)),
    "body": thing("body", "body", 39, (("mass", "12 kg"),)),
    "actuators.rake": thing("actuator", "rake", 40, (("drives", "rake"),)),
    "solve": thing("solve", "solve", 45, (("step", "0.005 s"),)),
    "files.hull.stl": thing("reference", "hull.stl", None, (("kind", "reference file"),)),
}


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def craft_message(picture=1, text=TEXT, things=THINGS):
    return {"type": "craft", "picture": picture, "name": "small", "set": None,
            "code": digest(text), "things": things, "files": [], "t_s": 0.1}


def picture_message(picture, state):
    return {"type": "picture", "picture": picture, "state": state, "cause": "file", "files": [],
            "t_s": 0.1}


def solve_message(picture=1, state="current", checks=(), warnings=()):
    return {"type": "solve", "picture": picture, "display": False,
            "mesh": {"state": state, "changed": [], "message": None}, "checks": list(checks),
            "warnings": list(warnings), "tables": {"state": "none", "missing": []}, "t_s": 0.1}


def error_message(picture, code, line: int | None = 13, file="small.py"):
    return {"type": "error", "picture": picture, "kind": "InvalidDefinition",
            "message": "craft file small.py, line 13: SyntaxError: '(' was never closed",
            "file": file, "line": line, "code": code, "t_s": 0.1}


def check(name, state, thing_key, message):
    return {"name": name, "state": state, "mark": "checked", "value": 1.0, "limit": "> 0",
            "thing": thing_key, "message": message}


def without_last_paren(text, line=13):
    """`text` with the last `)` of the line `line` deleted."""
    found = text.split("\n")
    end = found[line - 1].rindex(")")
    found[line - 1] = found[line - 1][:end] + found[line - 1][end + 1:]
    return "\n".join(found)


def shifted(things, by):
    return {key: {**each, "line": None if each["line"] is None else each["line"] + by}
            for key, each in things.items()}


class FakeLink:
    def __init__(self):
        self.port = 4321
        self.sent = []
        self.closed = False

    def send(self, message):
        self.sent.append(message)

    def close(self):
        self.closed = True


class Ran:
    """A process of the replaced runner."""

    def wait(self, timeout=None):
        return 0


class Editor:
    """The editor side of a `Server` with a fake link: it keeps what the server writes."""

    def __init__(self, tmp_path, **options):
        self.written = []
        self.links = []
        self.files = []
        self.opened = []
        self.ran = []
        self.fail: str | None = None
        self.craft = copied(SMALL, tmp_path)
        self.uri = self.craft.as_uri()
        self.server = Server(self.written.append, self.attach, open_page=self.opened.append,
                             run=self.run, background=lambda job: job(), **options)
        self.number = 0

    def attach(self, file):
        if self.fail is not None:
            raise LinkError(self.fail)
        self.files.append(file)
        self.links.append(FakeLink())
        return self.links[-1]

    def run(self, command, **options):
        self.ran.append(command)
        return Ran()

    @property
    def link(self):
        return self.links[-1]

    def take(self):
        found, self.written[:] = list(self.written), []
        return found

    def request(self, method, params=None):
        self.number += 1
        assert self.server.handle({"jsonrpc": "2.0", "id": self.number, "method": method,
                                   "params": params or {}})
        answers = [each for each in self.written if each.get("id") == self.number]
        assert len(answers) == 1, self.written
        self.written.remove(answers[0])
        return answers[0]

    def notify(self, method, params):
        return self.server.handle({"jsonrpc": "2.0", "method": method, "params": params})

    def initialize(self, show=True):
        window = {"showDocument": {"support": True}} if show else {}
        answer = self.request("initialize", {"processId": None, "capabilities": {
            "window": window}, "rootUri": None})
        self.notify("initialized", {})
        return answer

    def open(self, text=TEXT, uri=None):
        self.notify("textDocument/didOpen", {"textDocument": {
            "uri": uri or self.uri, "languageId": "python", "version": 1, "text": text}})

    def change(self, text, version):
        self.notify("textDocument/didChange", {
            "textDocument": {"uri": self.uri, "version": version},
            "contentChanges": [{"text": text}]})

    def save(self, uri=None):
        self.notify("textDocument/didSave", {"textDocument": {"uri": uri or self.uri}})

    def studio(self, message):
        self.server.studio(self.files[-1], message)

    def cursor(self, index):
        point = {"line": index, "character": 4}
        return self.request("textDocument/codeAction", {
            "textDocument": {"uri": self.uri}, "range": {"start": point, "end": point},
            "context": {"diagnostics": []}})["result"]

    def hover(self, index):
        return self.request("textDocument/hover", {
            "textDocument": {"uri": self.uri}, "position": {"line": index, "character": 6}})[
            "result"]

    def symbols(self):
        return self.request("textDocument/documentSymbol", {
            "textDocument": {"uri": self.uri}})["result"]

    def published(self):
        """The lists of the findings that the server published since the last `take`, each as
        (severity, line index, message)."""
        return [[(each["severity"], each["range"]["start"]["line"], each["message"])
                 for each in message["params"]["diagnostics"]]
                for message in self.take()
                if message.get("method") == "textDocument/publishDiagnostics"]


def methods(written):
    return [each.get("method") for each in written]


def test_the_wire_reads_and_writes_whole_messages():
    stream = io.BytesIO()
    first = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}
    second = {"jsonrpc": "2.0", "method": "window/logMessage",
              "params": {"type": 3, "message": "the café"}}
    wire.write_message(stream, first)
    wire.write_message(stream, second)
    stream.seek(0)
    assert wire.read_message(stream) == first
    assert wire.read_message(stream) == second
    assert wire.read_message(stream) is None
    one = io.BytesIO()
    wire.write_message(one, {"text": "é"})
    head, body = one.getvalue().split(b"\r\n\r\n", 1)
    assert head == b"Content-Length: %d" % len(body)
    assert "é".encode() in body and len(body) != len(body.decode())
    with pytest.raises(ValueError):
        wire.read_message(io.BytesIO(b"Content-Type: text\r\n\r\n{}"))


def test_the_lines_of_a_call_find_its_things():
    assert lines.lines_around(TEXT, 20) == [20, 18]
    assert lines.lines_around(TEXT, 29) == [29, 28]
    assert lines.lines_around(TEXT, 40) == [40, 35]
    assert lines.lines_around(TEXT, 5) == [5]
    assert lines.lines_around("def craft(:\n    x = (\n", 2) == [2]
    for line in (18, 20, 23):
        assert lines.things_at(THINGS, TEXT, line) == ["wing"]
    assert lines.things_at(THINGS, TEXT, 29) == ["stay"]
    assert lines.things_at(THINGS, TEXT, 40) == ["actuators.rake"]
    assert lines.things_at(THINGS, TEXT, 17) == ["flaps.flap"]
    assert lines.things_at(THINGS, TEXT, 13) == []
    assert lines.things_at(THINGS, TEXT, 36) == []
    assert lines.call_end(TEXT, 18) == 23
    assert lines.call_end(TEXT, 28) == 29
    assert lines.call_end(TEXT, 16) == 16
    assert lines.is_craft_file(TEXT)
    assert lines.is_craft_file(without_last_paren(TEXT))
    assert not lines.is_craft_file("import os\n")
    assert not lines.is_craft_file("class Boat:\n    def craft(p):\n        pass\n")
    assert lines.craft_line(TEXT) == 12
    assert lines.craft_line("import os\n") is None


def test_the_findings_have_their_line_their_kind_and_their_words():
    error = error_message(2, digest(TEXT))
    line13 = TEXT.split("\n")[12]
    assert findings.error_finding(error, TEXT) == {
        "range": {"start": {"line": 12, "character": 4},
                  "end": {"line": 12, "character": len(line13)}},
        "severity": 1, "source": "hs", "message": error["message"]}
    wide = TEXT.replace(line13, line13 + "  # 😀 é")
    found = findings.error_finding(error, wide)
    assert found["range"]["end"]["character"] == len(line13 + "  # 😀 é") + 1  # UTF-16 units
    params = error_message(2, digest(TEXT), line=None, file="small.params.json")
    found = findings.error_finding(params, TEXT)
    assert found["range"] == {"start": {"line": 11, "character": 0},
                              "end": {"line": 11, "character": len(TEXT.split("\n")[11])}}
    solve = solve_message(checks=[check("normals", "good", "wing", "the normals are good"),
                                  check("loft_volume_positive", "error", "wing",
                                        "loft volume -0.1 m3")],
                          warnings=[STAY, {"thing": "solve", "text": "no drag table"},
                                    {"thing": "files.hull.stl", "text": "a file warning"}])
    found = findings.check_findings(craft_message(), solve, TEXT)
    assert [(each["severity"], each["range"]["start"]["line"], each["message"])
            for each in found] == [
        (1, 17, "loft_volume_positive: loft volume -0.1 m3"), (2, 27, STAY["text"]),
        (4, 44, "no drag table"), (2, 11, "a file warning")]
    assert {each["source"] for each in found} == {"hs"}
    shown = findings.hover(craft_message(), TEXT, 20)
    assert shown is not None and shown["contents"]["kind"] == "markdown"
    value = shown["contents"]["value"]
    assert value.startswith("**foil wing**")
    assert [each for each in value.split("\n") if each.startswith("- ")] == [
        "- on: rake", "- ends on: none", "- flaps: flap"]
    twins = {**THINGS, "twin": thing("foil", "twin", 18)}
    shown = findings.hover(craft_message(things=twins), TEXT, 18)
    assert shown is not None
    value = shown["contents"]["value"]
    assert value.split("\n\n---\n\n")[1].startswith("**foil twin**")
    assert findings.hover(craft_message(), TEXT, 5) is None
    found = findings.symbols(craft_message(), TEXT)
    assert [each["name"] for each in found] == [
        "joint rake", "flap flap", "foil wing", "strut stay", "point mass ballast",
        "body body", "actuator rake", "solve solve"]
    assert {each["kind"] for each in found} == {19}
    wing = found[2]
    assert (wing["range"]["start"]["line"], wing["range"]["end"]["line"]) == (17, 22)
    assert (wing["selectionRange"]["start"]["line"],
            wing["selectionRange"]["end"]["line"]) == (17, 17)
    uri = "file:///boat/small.py"
    assert findings.lens(uri, TEXT) == [{
        "range": {"start": {"line": 11, "character": 0}, "end": {"line": 11, "character": 0}},
        "command": {"title": "Open the studio", "command": "hs.openStudio",
                    "arguments": [uri]}}]
    assert findings.lens(uri, "import os\n") == []


def test_a_file_that_is_not_a_craft_file_costs_nothing(tmp_path):
    editor = Editor(tmp_path)
    editor.initialize()
    editor.take()
    other = tmp_path / "other.py"
    other.write_text("import os\n")
    uri = other.as_uri()
    editor.open("import os\n", uri=uri)
    editor.save(uri=uri)
    assert editor.links == [] and editor.written == []
    where = {"textDocument": {"uri": uri}}
    point = {"line": 0, "character": 0}
    assert editor.request("textDocument/hover", {**where, "position": point})["result"] is None
    assert editor.request("textDocument/codeAction", {
        **where, "range": {"start": point, "end": point}, "context": {}})["result"] == []
    assert editor.request("textDocument/documentSymbol", where)["result"] == []
    assert editor.request("textDocument/codeLens", where)["result"] == []
    assert editor.written == []


def test_the_findings_are_of_the_saved_text(tmp_path):
    editor = Editor(tmp_path)
    editor.initialize()
    editor.open()
    assert len(editor.links) == 1 and editor.files == [editor.craft]
    for message in (picture_message(1, "loading"), craft_message(), picture_message(1, "shape"),
                    solve_message(state="waiting")):
        editor.studio(message)
    assert editor.published() == []
    editor.studio(solve_message(warnings=[STAY]))
    assert editor.published() == [[(2, 27, STAY["text"])]]
    editor.studio(solve_message(warnings=[STAY]))
    assert editor.published() == []
    editor.studio(picture_message(2, "loading"))
    editor.studio(error_message(2, digest(TEXT)))
    assert editor.published() == [[(1, 12, error_message(2, "")["message"])]]
    editor.studio(picture_message(3, "shape"))
    assert editor.published() == [[]]
    editor.studio(craft_message(3))
    editor.studio(solve_message(3, warnings=[STAY]))
    assert editor.published() == [[(2, 27, STAY["text"])]]
    editor.studio(error_message(4, digest("another text")))
    assert editor.published() == []
    editor.notify("textDocument/didClose", {"textDocument": {"uri": editor.uri}})
    assert editor.published() == [[]]
    assert editor.link.closed


def test_an_error_of_another_file_is_on_the_line_of_the_craft_function(tmp_path):
    editor = Editor(tmp_path)
    editor.initialize()
    editor.open()
    editor.studio(error_message(1, digest(TEXT), line=2, file="helper.py"))
    assert [(severity, index) for severity, index, _ in editor.published()[0]] == [(1, 11)]
    beyond = {**error_message(1, None, line=200), "message": "line 200: a fault"}
    editor.studio(beyond)  # a line that the text does not have
    assert [(severity, index) for severity, index, _ in editor.published()[0]] == [(1, 11)]


def test_a_buffer_with_changes_is_silent(tmp_path):
    editor = Editor(tmp_path)
    editor.initialize()
    editor.open()
    editor.studio(craft_message())
    editor.studio(solve_message(warnings=[STAY]))
    assert editor.published() == [[(2, 27, STAY["text"])]]
    editor.change("# one more line\n" + TEXT, 2)
    assert editor.hover(17) is None and editor.hover(18) is None
    assert editor.symbols() == []
    assert editor.cursor(18) == []
    assert editor.link.sent == []
    editor.studio({"type": "reveal", "file": "small.py", "line": 18, "code": digest(TEXT),
                   "t_s": 0.1})
    assert methods(editor.written) == ["window/logMessage"]
    editor.take()
    editor.studio(solve_message(warnings=[STAY, WING]))
    editor.save()
    assert editor.published() == []
    editor.change(TEXT, 3)
    assert editor.hover(17) is not None
    assert editor.published() == [[(2, 27, STAY["text"]), (2, 17, WING["text"])]]


def test_a_cursor_line_sends_one_select(tmp_path):
    editor = Editor(tmp_path)
    editor.initialize()
    editor.open()
    editor.studio(craft_message())
    assert editor.cursor(19) == []
    assert editor.link.sent == [{"type": "select", "things": ["wing"]}]
    editor.cursor(19)
    assert len(editor.link.sent) == 1
    editor.cursor(28)
    assert editor.link.sent[-1] == {"type": "select", "things": ["stay"]}
    editor.cursor(4)
    assert len(editor.link.sent) == 2


def test_a_cursor_line_waits_for_the_picture_of_the_saved_text(tmp_path):
    editor = Editor(tmp_path)
    editor.initialize()
    editor.open()
    editor.studio(craft_message())
    new = "# a new first line\n" + TEXT
    saved(editor.craft, new)
    editor.change(new, 2)
    editor.save()
    editor.cursor(16)  # the joint now; the flap in the held craft
    assert editor.link.sent == []
    editor.studio(picture_message(2, "loading"))
    editor.studio(craft_message(2, new, shifted(THINGS, 1)))
    editor.studio(solve_message(2))
    assert editor.link.sent == [{"type": "select", "things": ["frames.rake"]}]
    assert not any("flaps.flap" in each["things"] for each in editor.link.sent)


def test_a_reveal_shows_the_line_and_its_echo_selects_nothing(tmp_path):
    editor = Editor(tmp_path)
    editor.initialize()
    editor.open()
    editor.studio(craft_message())
    editor.take()
    reveal = {"type": "reveal", "file": "small.py", "line": 18, "code": digest(TEXT), "t_s": 0.1}
    editor.studio(reveal)
    asked = editor.take()
    assert methods(asked) == ["window/showDocument"]
    assert str(asked[0]["id"]).startswith("hs-")
    assert asked[0]["params"] == {
        "uri": editor.uri, "takeFocus": False,
        "selection": {"start": {"line": 17, "character": 4},
                      "end": {"line": 17, "character": 4}}}
    editor.cursor(17)
    assert editor.link.sent == []
    editor.cursor(27)
    assert editor.link.sent == [{"type": "select", "things": ["stay"]}]
    editor.studio({**reveal, "code": digest("another text")})
    assert "window/showDocument" not in methods(editor.take())
    editor.server.handle({"jsonrpc": "2.0", "id": asked[0]["id"],
                          "result": {"success": False}})
    assert methods(editor.take()) == ["window/logMessage"]
    other = Editor(tmp_path / "other", editor=["zed", "-e"])
    other.initialize()
    other.open()
    other.studio(craft_message())
    other.take()
    other.studio(reveal)
    assert other.ran == [["zed", "-e", f"{other.craft}:18:5"]]
    assert "window/showDocument" not in methods(other.take())
    bare = Editor(tmp_path / "bare")
    bare.initialize(show=False)
    bare.open()
    bare.studio(craft_message())
    bare.take()
    bare.studio(reveal)
    assert methods(bare.take()) == ["window/logMessage"]


def test_open_the_studio_opens_the_address_of_the_link(tmp_path):
    editor = Editor(tmp_path)
    editor.initialize()
    editor.open()
    answer = editor.request("workspace/executeCommand", {"command": "hs.openStudio",
                                                         "arguments": [editor.uri]})
    assert answer["result"] is None and "error" not in answer
    assert editor.opened == ["http://127.0.0.1:4321"]


def test_a_lost_link_clears_the_findings_and_the_next_save_attaches_again(tmp_path):
    editor = Editor(tmp_path)
    editor.initialize()
    editor.open()
    editor.studio(craft_message())
    editor.studio(solve_message(warnings=[STAY]))
    editor.take()
    editor.server.lost(editor.craft)
    assert editor.published() == [[]]
    editor.change(TEXT, 2)
    editor.cursor(19)
    assert len(editor.links) == 1
    editor.save()
    assert len(editor.links) == 2


def test_a_link_lost_during_its_attach_is_not_kept(tmp_path):
    editor = Editor(tmp_path)
    editor.initialize()
    real, losses = editor.attach, [1]

    def attach(file):
        link = real(file)
        if losses:  # the socket closes before the attach gives the link
            losses.pop()
            editor.server.studio(file, craft_message())
            editor.server.lost(file)
        return link

    editor.server = Server(editor.written.append, attach, open_page=editor.opened.append,
                           run=editor.run, background=lambda job: job())
    editor.open()
    assert editor.link.closed and editor.published() == [[]]
    assert editor.hover(17) is None
    editor.save()
    assert len(editor.links) == 2 and not editor.link.closed


def test_a_link_that_cannot_attach_says_so_one_time(tmp_path):
    editor = Editor(tmp_path)
    editor.initialize()
    editor.take()
    editor.fail = "the studio server of small.py did not start: hs studio: a fault"
    editor.open()
    shown = editor.take()
    assert methods(shown) == ["window/showMessage"]
    assert shown[0]["params"]["type"] == 1 and editor.fail in shown[0]["params"]["message"]
    editor.save()
    assert methods(editor.take()) == ["window/logMessage"]
    editor.fail = None
    editor.save()
    assert len(editor.links) == 1


def test_a_save_that_makes_or_ends_a_craft_file(tmp_path):
    editor = Editor(tmp_path)
    editor.initialize()
    other = tmp_path / "boat.py"
    other.write_text("import os\n")
    editor.open("import os\n", uri=other.as_uri())
    saved(other, TEXT)
    editor.save(uri=other.as_uri())
    assert editor.files == [other]
    editor.take()
    saved(other, "import os\n")
    editor.notify("textDocument/didChange", {
        "textDocument": {"uri": other.as_uri(), "version": 2},
        "contentChanges": [{"text": "import os\n"}]})
    editor.save(uri=other.as_uri())
    assert editor.published() == [[]] and editor.link.closed


def test_the_protocol_of_the_editor(tmp_path):
    editor = Editor(tmp_path)
    answer = editor.initialize()["result"]
    assert answer["serverInfo"]["name"] == "hs lsp"
    capabilities = answer["capabilities"]
    assert capabilities["textDocumentSync"] == {"openClose": True, "change": 1,
                                                "save": {"includeText": False}}
    assert capabilities["hoverProvider"] is True
    assert capabilities["codeActionProvider"] is True
    assert capabilities["documentSymbolProvider"] is True
    assert capabilities["codeLensProvider"] == {"resolveProvider": False}
    assert capabilities["executeCommandProvider"] == {"commands": ["hs.openStudio"]}
    assert editor.request("textDocument/rename", {})["error"]["code"] == -32601
    assert editor.notify("$/unknownNotification", {}) is True
    assert editor.written == []
    assert editor.request("shutdown")["result"] is None
    assert editor.server.handle({"jsonrpc": "2.0", "method": "exit"}) is False


def test_the_language_server_imports_no_core():
    code = ("import sys, hydrosandbox_studio.lsp.__main__\n"
            "print([name for name in ('hydrosandbox', 'numpy', 'starlette', 'uvicorn')"
            " if name in sys.modules])")
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                          timeout=30.0, check=True)
    assert done.stdout.strip() == "[]"


def fake_studio(messages, opened, closes=0):
    """A websocket server of the test on a free port: it keeps the first message of each
    client; it closes the first `closes` clients at once; to the others it sends `messages` and
    closes. Give the server."""

    def handler(socket):
        opened.append(json.loads(socket.recv(timeout=5.0)))
        if len(opened) <= closes:
            return
        for message in messages:
            socket.send(json.dumps(message))

    server = serve(handler, "127.0.0.1", 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def session_of(craft):
    return {"type": "session", "protocol": PROTOCOL, "file": craft.name,
            "folder": str(craft.resolve().parent)}


def test_the_link_opens_as_an_editor_and_tells_its_loss_one_time(tmp_path):
    craft = copied(SMALL, tmp_path)
    opened, got, lost = [], [], threading.Event()
    with fake_studio([session_of(craft), picture_message(1, "loading")], opened) as server:
        registry.write(craft, server.socket.getsockname()[1])
        link = Link(craft, got.append, lost.set)
        assert lost.wait(5.0)
        assert link.port == server.socket.getsockname()[1]
    assert opened == [{"type": "open", "protocol": PROTOCOL, "role": "editor"}]
    assert [each["type"] for each in got] == ["session", "picture"]
    refused = {"type": "refused", "message": "the role is not known"}
    with fake_studio([refused], []) as server:
        registry.write(craft, server.socket.getsockname()[1])
        with pytest.raises(LinkError, match="refused the link: the role is not known"):
            Link(craft, got.append, lost.set)
    other = copied(SMALL, tmp_path / "other")
    with fake_studio([session_of(other)], []) as server:
        registry.write(craft, server.socket.getsockname()[1])
        with pytest.raises(LinkError, match="is not the studio server of"):
            Link(craft, got.append, lost.set)


def test_a_server_that_closes_before_its_first_message_gets_one_more_try(tmp_path):
    craft = copied(SMALL, tmp_path)
    opened, got, lost = [], [], threading.Event()
    with fake_studio([session_of(craft)], opened, closes=1) as server:
        registry.write(craft, server.socket.getsockname()[1])
        Link(craft, got.append, lost.set)
        assert lost.wait(5.0)
    assert len(opened) == 2 and [each["type"] for each in got] == ["session"]
    opened.clear()
    with fake_studio([session_of(craft)], opened, closes=2) as server:
        registry.write(craft, server.socket.getsockname()[1])
        with pytest.raises(LinkError, match="closed the link before its first message"):
            Link(craft, got.append, lost.set)
    assert len(opened) == 2


def test_a_link_that_is_closed_tells_no_loss(tmp_path):
    craft = copied(SMALL, tmp_path)
    lost = threading.Event()

    def handler(socket):
        socket.recv(timeout=5.0)
        socket.send(json.dumps(session_of(craft)))
        for _ in socket:  # to the close of the client
            pass

    with serve(handler, "127.0.0.1", 0) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        registry.write(craft, server.socket.getsockname()[1])
        link = Link(craft, lambda message: None, lost.set)
        link.close()
        assert not lost.wait(0.2)
