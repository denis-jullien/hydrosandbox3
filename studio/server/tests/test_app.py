"""The app of the studio server: the page, the websocket and the module `python -m`."""

import re
import select
import socket
import subprocess
import sys
from pathlib import Path

import httpx
from hydrosandbox_studio.__main__ import main
from hydrosandbox_studio.app import app
from hydrosandbox_studio.protocol import PROTOCOL
from starlette.testclient import TestClient

ROOT = Path(__file__).resolve().parents[3]
CAT = ROOT / "tests" / "craft" / "data" / "guide" / "cat.yaml"
ADDRESS = re.compile(r"hs studio: http://127\.0\.0\.1:(\d+)$")


def test_the_page_is_served_and_a_wrong_protocol_is_refused(tmp_path):
    (tmp_path / "index.html").write_text("<title>studio</title>")
    client = TestClient(app(CAT, page=tmp_path))
    assert "studio" in client.get("/").text
    with client.websocket_connect("/ws") as ws:
        ws.send_json({"type": "open", "protocol": 99})
        assert ws.receive_json()["type"] == "refused"


def test_no_built_page_gives_a_page_that_says_how_to_build_it(tmp_path, monkeypatch):
    # A folder with no index.html is "no built page".
    monkeypatch.setenv("HYDROSANDBOX_STUDIO_PAGE", str(tmp_path))
    assert "pixi run -e studio build-page" in TestClient(app(CAT, page=None)).get("/").text


def test_open_gives_the_session_with_the_text_of_each_file():
    with TestClient(app(CAT)).websocket_connect("/ws") as ws:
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
        assert httpx.get(f"http://127.0.0.1:{port}/", timeout=10.0).status_code == 200
        with socket.socket() as other:  # another address of the loop device
            assert other.connect_ex(("127.0.0.2", port)) != 0
    finally:
        child.terminate()
        child.wait(timeout=10.0)
