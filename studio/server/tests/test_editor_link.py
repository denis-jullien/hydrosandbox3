"""The files that link the editor Zed to `hs lsp`: the extension, the settings and the task of
the project, and section 14 of the guide `docs/write-a-craft.md`. The tests read files only: no
build and no process."""

import json
import tomllib
from pathlib import Path

ROOT = Path(__file__).parents[3]
EXTENSION = ROOT / "editors" / "zed"
HS = ".pixi/envs/studio/bin/hs"


def test_the_extension_registers_the_language_server_for_python_on_request():
    manifest = tomllib.loads((EXTENSION / "extension.toml").read_text())
    assert manifest["id"] == "hydrosandbox"
    servers = manifest["language_servers"]
    assert list(servers) == ["hs-lsp"]
    assert servers["hs-lsp"]["languages"] == ["Python"]
    assert servers["hs-lsp"]["opt_in_languages"] == ["Python"]
    cargo = tomllib.loads((EXTENSION / "Cargo.toml").read_text())
    assert cargo["dependencies"]["zed_extension_api"] == "0.7.0"
    assert cargo["lib"]["crate-type"] == ["cdylib"]
    code = (EXTENSION / "src" / "lib.rs").read_text()
    assert '"hs-lsp"' in code and '"lsp"' in code


def test_the_project_settings_start_hs_lsp_of_the_studio_environment():
    settings = json.loads((ROOT / ".zed" / "settings.json").read_text())
    assert settings["lsp"]["hs-lsp"]["binary"] == {"path": HS, "arguments": ["lsp"]}
    python = settings["languages"]["Python"]
    assert python["language_servers"] == ["...", "hs-lsp"]
    assert python["document_symbols"] == "on"


def test_the_project_task_opens_the_studio_of_the_file():
    tasks = json.loads((ROOT / ".zed" / "tasks.json").read_text())
    assert len(tasks) == 1
    task = tasks[0]
    assert task["label"] == "hs: open the studio"
    assert task["command"] == HS
    assert task["args"] == ["studio", "$ZED_FILE"]
    assert task["cwd"] == "$ZED_WORKTREE_ROOT"
    assert task["hide"] == "on_success"
    assert task["allow_concurrent_runs"] is True


def test_the_guide_says_how_to_install_the_editor_link():
    text = (ROOT / "docs" / "write-a-craft.md").read_text()
    start = text.index("\n## 14. Follow the craft in Zed\n")
    assert start > text.index("\n## 13. See the craft in the studio\n")
    section = text[start:text.index("\n## ", start + 1)]
    for words in ("hs lsp", "zed: install dev extension", "editors/zed", "wasm32-wasip2",
                  '"code_lens": "on"', "hs: open the studio"):
        assert words in section, words
    assert "```python" not in section
