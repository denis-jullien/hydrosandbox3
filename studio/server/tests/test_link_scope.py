"""The memory cap of the studio server that `hs lsp` starts (design C2). No test starts a
real scope."""

from __future__ import annotations

import os
import stat
from pathlib import Path
from typing import Any

import pytest
from hydrosandbox_studio.lsp import link
from hydrosandbox_studio.lsp.link import scope_prefix
from hydrosandbox_studio.worker import DEFAULT_LIMIT

PREFIX = ["systemd-run", "--user", "--scope", "-q", "-p", "MemoryMax=10G", "-p", "MemorySwapMax=0"]


def _fake_systemd_run(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    tool = bin_dir / "systemd-run"
    tool.write_text("#!/bin/sh\n")
    tool.chmod(tool.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setenv("PATH", str(bin_dir))
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))


def test_the_prefix_caps_the_server(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    _fake_systemd_run(monkeypatch, tmp_path)
    assert scope_prefix(8) == PREFIX
    assert scope_prefix(8.2)[5] == "MemoryMax=11G"  # whole GB, rounded up


def test_no_systemd_run_gives_no_prefix(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("PATH", str(tmp_path))
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    assert scope_prefix(8) == []


def test_no_runtime_dir_gives_no_prefix(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    _fake_systemd_run(monkeypatch, tmp_path)
    monkeypatch.delenv("XDG_RUNTIME_DIR")
    assert scope_prefix(8) == []


class _Stop(Exception):
    pass


def _start_command(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> list[str]:
    seen: list[list[str]] = []

    def popen(command: list[str], **_: Any) -> None:
        seen.append(command)
        raise _Stop

    monkeypatch.setattr(link.subprocess, "Popen", popen)
    monkeypatch.setattr(link.registry, "log_path", lambda _craft: tmp_path / "log")
    with pytest.raises(_Stop):
        link._start(tmp_path / "craft.py", None, 5.0)
    return seen[0]


def test_the_link_starts_the_server_with_the_prefix(monkeypatch: pytest.MonkeyPatch,
                                                    tmp_path: Path) -> None:
    _fake_systemd_run(monkeypatch, tmp_path)
    command = _start_command(monkeypatch, tmp_path)
    assert command[:len(PREFIX)] == scope_prefix(DEFAULT_LIMIT / 2**30)
    rest = command[len(PREFIX):]
    assert rest[:3] == [link.sys.executable, "-m", "hydrosandbox_studio"]
    assert not (tmp_path / "log").read_text()


def test_with_no_prefix_the_log_has_one_line(monkeypatch: pytest.MonkeyPatch,
                                             tmp_path: Path) -> None:
    monkeypatch.setenv("PATH", str(tmp_path))
    monkeypatch.delenv("XDG_RUNTIME_DIR", raising=False)
    command = _start_command(monkeypatch, tmp_path)
    assert command[0] == link.sys.executable
    assert (tmp_path / "log").read_text() == "hs lsp: no memory cap: systemd-run is not available\n"
    assert os.environ.get("XDG_RUNTIME_DIR") is None
