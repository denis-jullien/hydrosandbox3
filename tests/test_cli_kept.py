"""The default folder of the kept results of the `hs` commands (decision A2 of 2026-12-07)."""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

import hydrosandbox as hs
from hydrosandbox.cli import _parser, _UsageError, main
from hydrosandbox.cli import studio as studio_module
from hydrosandbox.cli.kept import default_kept_folder, kept_folder


def _craft(folder: Path) -> Path:
    path = folder / "boat"
    assert main(["new-reference", str(path)]) == 0
    return path


def test_the_default_folder_follows_the_variables(monkeypatch, tmp_path):
    monkeypatch.setenv("HYDROSANDBOX_KEPT", str(tmp_path / "k"))
    assert default_kept_folder() == tmp_path / "k"
    monkeypatch.setenv("HYDROSANDBOX_KEPT", "")  # empty is not set
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "c"))
    assert default_kept_folder() == tmp_path / "c" / "hydrosandbox" / "kept"
    monkeypatch.setenv("XDG_CACHE_HOME", "")  # empty is not set
    assert default_kept_folder() == Path.home() / ".cache" / "hydrosandbox" / "kept"
    monkeypatch.delenv("HYDROSANDBOX_KEPT")
    monkeypatch.delenv("XDG_CACHE_HOME")
    assert default_kept_folder() == Path.home() / ".cache" / "hydrosandbox" / "kept"


def test_kept_and_no_kept(monkeypatch, tmp_path):
    monkeypatch.setenv("HYDROSANDBOX_KEPT", str(tmp_path / "k"))

    def folder(*options: str) -> Path | None:
        return kept_folder(_parser().parse_args(["describe", "x.py", *options]))

    assert folder() == tmp_path / "k"
    assert folder("--kept", str(tmp_path / "f")) == tmp_path / "f"
    assert folder("--no-kept") is None
    with pytest.raises(_UsageError):
        folder("--kept", str(tmp_path / "f"), "--no-kept")


def test_the_two_options_together_are_a_usage_error(tmp_path, capsys):
    code = main(["describe", "x.py", "--kept", str(tmp_path), "--no-kept"])
    captured = capsys.readouterr()
    assert code == 2 and "not allowed with" in captured.err and captured.out == ""


def test_a_command_says_where_it_keeps_and_stdout_does_not_change(monkeypatch, tmp_path, capsys):
    boat = _craft(tmp_path)
    capsys.readouterr()
    monkeypatch.setenv("HYDROSANDBOX_KEPT", str(tmp_path / "k"))
    assert main(["--json", "describe", str(boat)]) == 0
    default = capsys.readouterr()
    assert default.err == f"hs: kept results in {tmp_path / 'k'}\n"
    assert main(["--json", "describe", str(boat), "--kept", str(tmp_path / "f")]) == 0
    given = capsys.readouterr()
    assert given.err == f"hs: kept results in {tmp_path / 'f'}\n"
    assert main(["--json", "describe", str(boat), "--no-kept"]) == 0
    memory = capsys.readouterr()
    assert memory.err == "hs: kept results in memory (--no-kept)\n"
    assert json.loads(default.out) == json.loads(memory.out) == json.loads(given.out)


def test_status_has_its_messages_for_a_folder_that_does_not_exist_and_for_no_store(
        monkeypatch, tmp_path, capsys):
    boat = _craft(tmp_path)
    capsys.readouterr()
    monkeypatch.setenv("HYDROSANDBOX_KEPT", str(tmp_path / "k"))
    assert main(["--json", "status", str(boat)]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["store"] == str(tmp_path / "k") and "does not exist" in out["message"]
    assert not (tmp_path / "k").exists()  # no folder is made
    assert main(["--json", "status", str(boat), "--no-kept"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["store"] is None and "no store" in out["message"]


def _args(**options):
    return SimpleNamespace(craft=Path("craft.py"), port=0, no_open=True, kept=None, no_kept=False,
                           memory_gb=None, load_limit_s=None, editor=None, alone_s=None,
                           **options)


def _recorded(monkeypatch, run, **options):
    """The command that `run` starts (`run_studio` with a child, `run_lsp` with `os.execv`)."""
    seen: list[list[str]] = []

    class Child:
        def __init__(self, command):
            seen.append(command)

        def wait(self):
            return 0

        def poll(self):
            return 0

    def execv(_program, command):
        seen.append(command)
        raise SystemExit(0)

    monkeypatch.setattr(studio_module, "find_spec", lambda _name: object())
    monkeypatch.setattr(studio_module, "craft_fault", lambda _path: None)
    monkeypatch.setattr(studio_module.subprocess, "Popen", Child)
    monkeypatch.setattr(studio_module.os, "execv", execv)
    try:
        run(_args(**options))
    except SystemExit:
        pass
    return seen[0]


@pytest.mark.parametrize("run", [studio_module.run_studio, studio_module.run_lsp])
def test_hs_studio_and_hs_lsp_give_the_folder_to_the_server(run, monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("HYDROSANDBOX_KEPT", str(tmp_path / "k"))
    command = _recorded(monkeypatch, run)
    assert command[command.index("--kept") + 1] == str(tmp_path / "k")
    capsys.readouterr()
    command = _recorded(monkeypatch, lambda a: run(SimpleNamespace(**{**vars(a), "kept": tmp_path / "f"})))
    assert command[command.index("--kept") + 1] == str(tmp_path / "f")
    command = _recorded(monkeypatch, lambda a: run(SimpleNamespace(**{**vars(a), "no_kept": True})))
    assert "--kept" not in command


def test_hs_lsp_writes_nothing_on_stdout_and_hs_studio_says_where(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("HYDROSANDBOX_KEPT", str(tmp_path / "k"))
    _recorded(monkeypatch, studio_module.run_lsp)
    lsp = capsys.readouterr()
    assert lsp.out == "" and lsp.err == ""
    _recorded(monkeypatch, studio_module.run_studio)
    studio = capsys.readouterr()
    assert studio.out == "" and studio.err == f"hs: kept results in {tmp_path / 'k'}\n"


def test_the_python_api_has_no_default_folder():
    import inspect

    for function in (hs.mesh, hs.describe):
        assert inspect.signature(function).parameters["store"].default is None
