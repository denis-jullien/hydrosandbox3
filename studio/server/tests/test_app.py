"""The app of the studio server: the page, the websocket and the module `python -m`."""

import json
import os
import re
import select
import shutil
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import httpx2
import pytest
import uvicorn
from hydrosandbox_studio.__main__ import main
from hydrosandbox_studio.app import app
from hydrosandbox_studio.protocol import PROTOCOL, stop_of
from hydrosandbox_studio.testing import deadline, received
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect
from websockets.sync.client import connect

import hydrosandbox as hs

ROOT = Path(__file__).resolve().parents[3]
CAT = ROOT / "tests" / "craft" / "data" / "guide" / "cat.yaml"
ADDRESS = re.compile(r"hs studio: http://127\.0\.0\.1:(\d+)$")


def test_the_page_is_served_and_a_wrong_protocol_is_refused(tmp_path):
    (tmp_path / "index.html").write_text("<title>studio</title>")
    client = TestClient(app(CAT, page=tmp_path))
    assert "studio" in client.get("/").text
    with client.websocket_connect("/ws") as ws:
        ws.send_json({"type": "open", "protocol": 3})  # a page before the pieces
        refused = ws.receive_json()
    assert refused["type"] == "refused"
    # both numbers, then the three remedies in the order of their cost
    message = refused["message"]
    assert PROTOCOL == 4
    assert "the page uses protocol 3 and the server uses protocol 4" in message
    remedies = ["load the page again", "start the server again",
                "build the page again (pixi run -e studio build-page)"]
    assert all(remedy in message for remedy in remedies)
    assert [message.index(remedy) for remedy in remedies] == sorted(
        message.index(remedy) for remedy in remedies)


def test_no_built_page_gives_a_page_that_says_how_to_build_it(tmp_path, monkeypatch):
    # A folder with no index.html is "no built page".
    monkeypatch.setenv("HYDROSANDBOX_STUDIO_PAGE", str(tmp_path))
    assert "pixi run -e studio build-page" in TestClient(app(CAT, page=None)).get("/").text


def test_open_gives_the_session_with_the_text_of_each_file(tmp_path):
    with TestClient(app(CAT, kept=tmp_path)).websocket_connect("/ws") as ws:
        ws.send_json({"type": "open", "protocol": PROTOCOL})
        session = ws.receive_json()
    assert session["type"] == "session" and session["protocol"] == PROTOCOL
    assert (session["top"], session["folder"]) == ("cat.yaml", str(CAT.parent))
    assert session["t_s"] >= 0
    files = {each["path"]: each for each in session["files"]}
    assert files["cat.yaml"] == {"path": "cat.yaml", "text": CAT.read_text(), "kind": "yaml"}
    assert files["aft.yaml"]["kind"] == "yaml"
    assert files["front_foil.stations.csv"]["kind"] == "csv"
    assert files["front_foil.stations.csv"]["text"] == (
        CAT.parent / "front_foil.stations.csv").read_text()


def test_the_kept_folder_is_beside_the_top_file_by_default(tmp_path):
    assert app(CAT).state.kept == CAT.parent / "build" / "cat" / "kept"
    assert app(CAT, kept=tmp_path).state.kept == tmp_path


def test_a_top_file_that_does_not_exist_ends_the_module_with_code_2(tmp_path, capsys):
    missing = tmp_path / "none.yaml"
    assert main([str(missing), "--no-open"]) == 2
    err = capsys.readouterr().err
    assert len(err.splitlines()) == 1 and str(missing) in err


def test_the_kept_option_of_the_module_gives_the_folder_of_the_kept_results(tmp_path, monkeypatch,
                                                                            capsys):
    configs = []

    class Server:  # the server of uvicorn, which runs no loop here
        def __init__(self, config):
            configs.append(config)

        def run(self, sockets):
            sockets[0].close()

    monkeypatch.setattr(uvicorn, "Server", Server)
    monkeypatch.chdir(tmp_path)
    assert main([str(CAT), "--no-open", "--kept", "kept"]) == 0
    assert configs[0].app.state.kept == tmp_path / "kept"  # a relative folder from the cwd
    assert main([str(CAT), "--no-open"]) == 0
    assert configs[1].app.state.kept == CAT.parent / "build" / "cat" / "kept"
    assert not (tmp_path / "kept").exists()  # the folder is made only when a result is kept
    assert capsys.readouterr().out.count("hs studio: http://127.0.0.1:") == 2


def test_the_module_prints_its_address_and_binds_the_loop_address_only():
    child = subprocess.Popen([sys.executable, "-m", "hydrosandbox_studio", str(CAT), "--no-open"],
                             stdout=subprocess.PIPE, text=True)
    try:
        assert child.stdout is not None
        ready, _, _ = select.select([child.stdout], [], [], 10.0)
        assert ready, "no output in 10 s"
        found = ADDRESS.match(child.stdout.readline().rstrip("\n"))
        assert found, "the first line is not the address"
        port = int(found[1])
        assert httpx2.get(f"http://127.0.0.1:{port}/", timeout=10.0).status_code == 200
        with socket.socket() as other:  # another address of the loop device
            assert other.connect_ex(("127.0.0.2", port)) != 0
    finally:
        child.terminate()
        child.wait(timeout=10.0)


def _origin_closes(client, origin, url="ws://127.0.0.1:8123/ws"):
    """The close code when a websocket with `origin` opens, or None when it gets `session`."""
    headers = {} if origin is None else {"origin": origin}
    try:
        with client.websocket_connect(url, headers=headers) as ws:
            ws.send_json({"type": "open", "protocol": PROTOCOL})
            assert ws.receive_json()["type"] == "session"
    except WebSocketDisconnect as closed:
        return closed.code
    return None


def test_a_websocket_from_another_origin_is_closed_before_any_message(monkeypatch, tmp_path):
    monkeypatch.setenv("HYDROSANDBOX_STUDIO_ORIGINS", "http://127.0.0.1:5173, http://localhost:5174/")
    client = TestClient(app(CAT, kept=tmp_path))
    assert _origin_closes(client, "http://127.0.0.1:8123") is None
    assert _origin_closes(client, "http://localhost:8123", "ws://localhost:8123/ws") is None
    assert _origin_closes(client, None) is None
    assert _origin_closes(client, "http://evil.example") == 1008
    assert _origin_closes(client, "http://127.0.0.1:9999") == 1008
    assert _origin_closes(client, "http://evil.example", "ws://evil.example/ws") == 1008
    assert _origin_closes(client, "null") == 1008
    assert _origin_closes(client, "http://127.0.0.1:5173") is None
    assert _origin_closes(client, "http://localhost:5174") is None


def test_no_more_origins_by_default(monkeypatch, tmp_path):
    monkeypatch.delenv("HYDROSANDBOX_STUDIO_ORIGINS", raising=False)
    assert _origin_closes(TestClient(app(CAT, kept=tmp_path)), "http://127.0.0.1:5173") == 1008


def test_a_binary_first_frame_is_refused(tmp_path):
    with TestClient(app(CAT, kept=tmp_path)).websocket_connect("/ws") as ws:
        ws.send_bytes(b'{"type": "open", "protocol": 1}')
        refused = ws.receive_json()
    assert refused["type"] == "refused" and "binary" in refused["message"]


def test_a_top_file_removed_while_the_server_runs_is_refused_with_its_name(tmp_path):
    top = tmp_path / "cat.yaml"
    top.write_text(CAT.read_text())
    client = TestClient(app(top, kept=tmp_path / "kept"))
    top.unlink()
    with client.websocket_connect("/ws") as ws:
        ws.send_json({"type": "open", "protocol": PROTOCOL})
        refused = ws.receive_json()
    assert refused["type"] == "refused" and str(top) in refused["message"]


def _refusal_of_the_files(monkeypatch, files, kept):
    """The `refused` message when the read of the craft lists `files`."""
    monkeypatch.setattr(hs.craft, "read", lambda top: SimpleNamespace(files=tuple(files)))
    with TestClient(app(CAT, kept=kept)).websocket_connect("/ws") as ws:
        ws.send_json({"type": "open", "protocol": PROTOCOL})
        return ws.receive_json()


def test_a_file_that_goes_away_before_its_read_is_refused_with_its_name(tmp_path, monkeypatch):
    gone = tmp_path / "gone.yaml"
    refused = _refusal_of_the_files(monkeypatch, [CAT, gone], tmp_path)
    assert refused["type"] == "refused"
    assert refused["message"] == f"the file {gone} cannot be read (No such file or directory)"


def test_a_file_that_is_not_utf8_is_refused_with_its_name(tmp_path, monkeypatch):
    bad = tmp_path / "bad.csv"
    bad.write_bytes(b"x\xff\xfe\n")
    refused = _refusal_of_the_files(monkeypatch, [CAT, bad], tmp_path)
    assert refused["type"] == "refused"
    assert refused["message"] == f"the file {bad} is not UTF-8 text"


def _children(pid):
    """The process ids of the children of `pid` (Linux)."""
    return [int(each) for each in Path(f"/proc/{pid}/task/{pid}/children").read_text().split()]


def test_ctrl_c_of_the_server_during_a_job_ends_the_worker_process(tmp_path):
    folder = tmp_path / "guide"  # a copy: the store of the session is in its build/ folder
    shutil.copytree(CAT.parent, folder, ignore=shutil.ignore_patterns("build"))
    aft = folder / "aft.yaml"
    aft.write_text(aft.read_text().replace("../../../../vessels", str(ROOT / "vessels")))
    child = subprocess.Popen([sys.executable, "-m", "hydrosandbox_studio", str(folder / "cat.yaml"),
                              "--no-open"], stdout=subprocess.PIPE, text=True)
    try:
        assert child.stdout is not None
        ready, _, _ = select.select([child.stdout], [], [], 10.0)
        assert ready, "no output in 10 s"
        found = ADDRESS.match(child.stdout.readline().rstrip("\n"))
        assert found, "the first line is not the address"
        with connect(f"ws://127.0.0.1:{found[1]}/ws", open_timeout=10.0) as ws:
            ws.send(json.dumps({"type": "open", "protocol": PROTOCOL}))
            while True:
                message = ws.recv(timeout=30.0)
                if isinstance(message, str) and json.loads(message).get("state") == "running":
                    break
            children = _children(child.pid)
            assert children, "no worker process"
            child.send_signal(signal.SIGINT)
            assert child.wait(timeout=20.0) == 0
    finally:
        child.kill()
        child.wait(timeout=10.0)
    assert all(_gone(pid, 10.0) for pid in children), "a child of the server is alive"
    assert (folder / "build" / ".gitignore").is_file()  # kept_folder made build/ in the copy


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


def test_a_stop_message_names_its_job_and_other_messages_are_dropped():
    assert stop_of('{"type": "stop", "job": 3}') == 3
    for text in (None, "not json", '{"type": "stop", "job": "3"}', '{"type": "stop", "job": true}',
                 '{"type": "buffer", "job": 3}', "[1]"):
        assert stop_of(text) is None


def test_the_memory_option_of_the_module_gives_the_limit_of_the_worker(monkeypatch, capsys):
    configs = []

    class Server:  # the server of uvicorn, which runs no loop here
        def __init__(self, config):
            configs.append(config)

        def run(self, sockets):
            sockets[0].close()

    monkeypatch.setattr(uvicorn, "Server", Server)
    assert main([str(CAT), "--no-open", "--memory-gb", "12.5"]) == 0
    assert configs[0].app.state.session.memory_limit_bytes == int(12.5 * 2**30)
    assert main([str(CAT), "--no-open"]) == 0
    assert configs[1].app.state.session.memory_limit_bytes == 8 * 2**30
    capsys.readouterr()
    for wrong in ("0", "-2", "eight", "nan", "inf"):
        assert main([str(CAT), "--no-open", "--memory-gb", wrong]) == 2
        err = capsys.readouterr().err
        assert err == f"hs studio: --memory-gb {wrong} is not a positive number\n"
    assert len(configs) == 2


def test_a_kept_option_that_is_a_file_or_cannot_be_written_ends_with_code_2(tmp_path, capsys):
    file = tmp_path / "file"
    file.write_text("x")
    assert main([str(CAT), "--no-open", "--kept", str(file)]) == 2
    assert capsys.readouterr().err == f"hs studio: the kept folder {file} is not a folder\n"
    assert main([str(CAT), "--no-open", "--kept", str(file / "under")]) == 2
    err = capsys.readouterr().err
    assert len(err.splitlines()) == 1 and "cannot be made" in err
    locked = tmp_path / "locked"
    locked.mkdir(mode=0o500)
    try:
        assert main([str(CAT), "--no-open", "--kept", str(locked / "kept")]) == 2
        err = capsys.readouterr().err
        assert len(err.splitlines()) == 1 and "cannot be written" in err
    finally:
        locked.chmod(0o700)


def test_the_websocket_of_the_module_offers_no_compression():
    child = subprocess.Popen([sys.executable, "-m", "hydrosandbox_studio", str(CAT), "--no-open"],
                             stdout=subprocess.PIPE, text=True)
    try:
        assert child.stdout is not None
        ready, _, _ = select.select([child.stdout], [], [], 10.0)
        assert ready, "no output in 10 s"
        found = ADDRESS.match(child.stdout.readline().rstrip("\n"))
        assert found, "the first line is not the address"
        with socket.create_connection(("127.0.0.1", int(found[1])), timeout=10.0) as raw:
            raw.sendall(b"GET /ws HTTP/1.1\r\nHost: 127.0.0.1\r\nUpgrade: websocket\r\n"
                        b"Connection: Upgrade\r\nSec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==\r\n"
                        b"Sec-WebSocket-Version: 13\r\n"
                        b"Sec-WebSocket-Extensions: permessage-deflate; client_max_window_bits\r\n"
                        b"\r\n")
            answer = b""
            while b"\r\n\r\n" not in answer:
                answer += raw.recv(4096)
        head = answer.split(b"\r\n\r\n")[0].decode().lower()
        assert head.startswith("http/1.1 101") and "permessage-deflate" not in head
    finally:
        child.terminate()
        child.wait(timeout=10.0)


def test_a_send_that_fails_closes_the_websocket(tmp_path):
    with TestClient(app(CAT, kept=tmp_path)) as client, client.websocket_connect("/ws") as ws:
        ws.send_json({"type": "open", "protocol": PROTOCOL})
        received(ws)
        session = client.app.state.session  # type: ignore[attr-defined]
        assert client.portal is not None
        client.portal.call(session._broadcast, {"type": "job", "value": float("nan")}, [])
        with pytest.raises(WebSocketDisconnect) as closed, deadline(30.0, "a close"):
            while True:
                ws.receive_json()
    assert closed.value.code == 1011
