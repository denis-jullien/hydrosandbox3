"""The guide `docs/write-a-craft.md` is true: its files, its commands, its error texts and its key
reference. The README section "A craft in text files" quotes a file too.

The guide marks each fenced block with the line before it:

- ``File `<path>`:`` the block is the whole file of the repository;
- ``Part of `<path>`:`` the block is a run of whole lines of that file;
- ``Run in a copy of `<folder>/`:`` (optionally ``, without `<name>`, `<name>` `` and
  `` (slow: ...)``) a `console` block: each line that starts with `$ hs ` is a command, the lines
  after it are lines of its output, in order (`...` is a gap). A command ends with
  `# exit <code>` when its exit code is not 0;
- ``The command writes `<name>`:`` the block is the file that the commands of the block before
  wrote in their copy.

Each command runs in a copy of its folder in `tmp_path`, at the same place under the root as in
the repository, so that a path to `vessels/` works (`vessels` is a link to the repository). No
test writes in the repository.
"""

from __future__ import annotations

import contextlib
import io
import re
import shlex
import shutil
from dataclasses import dataclass
from pathlib import Path

import pytest

from hydrosandbox.cli import main
from scripts.craft_keys import BEGIN, END, reference

ROOT = Path(__file__).parents[1]
GUIDE = ROOT / "docs" / "write-a-craft.md"
README = ROOT / "README.md"

FENCE = re.compile(r"^```(\w*)\n(.*?)^```\n", re.DOTALL | re.MULTILINE)
FILE = re.compile(r"^File `([^`]+)`:$")
PART = re.compile(r"^Part of `([^`]+)`:$")
RUN = re.compile(r"^Run in a copy of `([^`]+)/`(?:, without (.+?))?( \(slow: [^)]+\))?:$")
WRITTEN = re.compile(r"^The command writes `([^`]+)`:$")
EXIT = re.compile(r"\s+# exit (\d+)$")


@dataclass(frozen=True)
class Block:
    """A fenced block: the line before it, its language, its text, its line in the file."""

    caption: str
    language: str
    text: str
    line: int


def blocks(path: Path) -> list[Block]:
    text = path.read_text()
    found = []
    for match in FENCE.finditer(text):
        before = text[:match.start()].rstrip("\n").rsplit("\n", 1)[-1]
        found.append(Block(before.strip(), match[1], match[2], text.count("\n", 0, match.start())
                           + 1))
    return found


GUIDE_BLOCKS = blocks(GUIDE)
RUNS = [b for b in GUIDE_BLOCKS if RUN.match(b.caption)]


def _id(block: Block) -> str:
    return f"line{block.line}"


def test_the_guide_has_each_kind_of_block():
    kinds = [next((name for name, form in (("file", FILE), ("part", PART), ("run", RUN),
                                            ("written", WRITTEN)) if form.match(b.caption)), None)
             for b in GUIDE_BLOCKS]
    assert {"file", "part", "run", "written"} <= set(kinds)
    for block, kind in zip(GUIDE_BLOCKS, kinds, strict=True):
        if block.language == "console":  # each command block says where it runs
            assert kind == "run", block.line
        if kind == "written":  # it follows a command block
            assert GUIDE_BLOCKS[GUIDE_BLOCKS.index(block) - 1] in RUNS, block.line


@pytest.mark.parametrize("path", [GUIDE, README], ids=["guide", "readme"])
def test_each_quoted_file_is_the_file_on_disk(path):
    quoted = 0
    for block in blocks(path):
        if whole := FILE.match(block.caption):
            assert block.text == (ROOT / whole[1]).read_text(), (path.name, block.line)
            quoted += 1
        elif part := PART.match(block.caption):
            lines = (ROOT / part[1]).read_text().splitlines(keepends=True)
            want = block.text.splitlines(keepends=True)
            starts = [k for k in range(len(lines)) if lines[k:k + len(want)] == want]
            assert starts, (path.name, block.line, part[1])
            quoted += 1
    assert quoted


def _copy(tmp_path: Path, folder: str, without: str | None) -> Path:
    """A copy of `folder` of the repository at the same place under `tmp_path`, with a link to
    `vessels/`, and without the files that the caption names."""
    copy = tmp_path / folder
    shutil.copytree(ROOT / folder, copy, ignore=shutil.ignore_patterns("build", "__pycache__"))
    (tmp_path / "vessels").symlink_to(ROOT / "vessels")
    for name in re.findall(r"`([^`]+)`", without or ""):
        (copy / name).unlink()
    return copy


def _run(line: str, copy: Path) -> tuple[int, list[str]]:
    """Run one command line of the guide in `copy`: the exit code and the lines of the output
    (stdout and stderr), with the path of the copy taken out."""
    argv = shlex.split(line)
    target = None
    if ">" in argv:
        argv, target = argv[:argv.index(">")], argv[argv.index(">") + 1]
    assert argv[0] == "hs"
    out, err = io.StringIO(), io.StringIO()
    with contextlib.chdir(copy), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = main(argv[1:])
    text = out.getvalue()
    if target is not None:
        (copy / target).write_text(text)
        text = ""
    text = (text + err.getvalue()).replace(f"{copy}/", "").replace(str(copy), ".")
    return code, [each.rstrip() for each in text.splitlines()]


def _commands(text: str) -> list[tuple[str, int, list[str]]]:
    """The commands of a console block: the line, the exit code, the lines of output shown."""
    found: list[tuple[str, int, list[str]]] = []
    for line in text.splitlines():
        if line.startswith("$ "):
            code = EXIT.search(line)
            command = EXIT.sub("", line[2:]) if code else line[2:]
            found.append((command, int(code[1]) if code else 0, []))
        else:
            assert found, f"output before the first command: {line!r}"
            found[-1][2].append(line.rstrip())
    return found


def _shown(want: list[str], got: list[str]) -> bool:
    """True when the lines `want` are lines of `got` in this order, and `...` is a gap. With no
    `...` at an end, the lines start or end there."""
    if not want:
        return True
    parts: list[list[str]] = [[]]
    for line in want:
        if line == "...":
            parts.append([])
        else:
            parts[-1].append(line)
    at = 0
    for k, part in enumerate(parts):
        if not part:
            continue
        starts = [s for s in range(at, len(got) - len(part) + 1) if got[s:s + len(part)] == part]
        if not starts or (k == 0 and starts[0] != 0):
            return False
        at = starts[0] + len(part)
    return parts[-1] == [] or at == len(got)


def _check_run(block: Block, tmp_path: Path) -> Path:
    match = RUN.match(block.caption)
    assert match is not None
    copy = _copy(tmp_path, match[1], match[2])
    commands = _commands(block.text)
    assert commands, block.line
    for line, code, want in commands:
        got_code, got = _run(line, copy)
        assert got_code == code, (block.line, line, got)
        assert _shown(want, got), (block.line, line, "\n".join(got))
    return copy


def _marks(block: Block) -> list[pytest.MarkDecorator]:
    """A block with `(slow: ...)` in its caption cuts a STEP file: marker `cad_slow`."""
    match = RUN.match(block.caption)
    return [pytest.mark.cad_slow] if match is not None and match[3] else []


def _tree(folder: Path) -> list[tuple[str, int]]:
    """Each path under `folder` with its time of change, in order."""
    return sorted((str(p.relative_to(folder)), p.stat().st_mtime_ns) for p in folder.rglob("*"))


@pytest.mark.parametrize("block", [pytest.param(b, id=_id(b), marks=_marks(b)) for b in RUNS])
def test_each_command_runs_with_the_exit_code_and_the_output_of_the_guide(block, tmp_path):
    match = RUN.match(block.caption)
    assert match is not None
    before = _tree(ROOT / match[1])
    copy = _check_run(block, tmp_path)
    after = GUIDE_BLOCKS.index(block) + 1
    written = WRITTEN.match(GUIDE_BLOCKS[after].caption) if after < len(GUIDE_BLOCKS) else None
    if written:
        assert (copy / written[1]).read_text() == GUIDE_BLOCKS[after].text
    assert _tree(ROOT / match[1]) == before  # the commands wrote in the copy only


def test_the_key_reference_of_the_guide_is_current():
    text = GUIDE.read_text()
    assert text.count(BEGIN) == 1 and text.count(END) == 1
    between = text.split(BEGIN + "\n", 1)[1].split(END, 1)[0]
    assert between == reference() + "\n", "run: pixi run python scripts/craft_keys.py"


def test_the_key_reference_names_each_key_of_the_table():
    from hydrosandbox.craft.keys import COLUMNS, KEYS
    text = reference()
    for name in KEYS.keys:
        assert f"| `{name}` |" in text, name
    for kind in COLUMNS:
        assert f"| `{kind}` |" in text, kind
    assert "| `parts.<name>.from.incidence_deg` or `parts.<name>.from.incidence_rad` |" in text
    assert "| `frames.<name>.joint.mirror_command` |" in text


def test_the_guide_quotes_the_axes_and_the_references_of_the_minipoc():
    # `test_each_quoted_file_is_the_file_on_disk` keeps the quoted lines equal to the file.
    quoted = [b.text for b in GUIDE_BLOCKS
              if (part := PART.match(b.caption)) and part[1] == "vessels/minipoc/minipoc.yaml"]
    assert any(text.startswith("axes:\n  minipoc_cad:") for text in quoted), quoted
    assert any(text.startswith("references:") and "\n  lifting_surfaces:" in text
               and "\n  hull:" in text for text in quoted), quoted


def test_shown_lines_and_gaps():
    got = ["a", "b", "c", "d"]
    assert _shown(["a", "b", "c", "d"], got)
    assert _shown(["a", "...", "d"], got)
    assert _shown(["...", "c", "..."], got)
    assert not _shown(["b", "..."], got)  # no gap before: the output starts with b
    assert not _shown(["...", "c"], got)  # no gap after: the output ends with c
    assert not _shown(["a", "...", "c", "b"], got)
    assert _commands("$ hs check a.yaml  # exit 2\nline\n$ hs schema > s.json\n") == [
        ("hs check a.yaml", 2, ["line"]), ("hs schema > s.json", 0, [])]
