"""The guide `docs/write-a-craft.md` is true: its files, its commands and their output.

The guide marks each fenced block with the line before it:

- ``File `<path>`:`` the block is the whole file of the repository;
- ``Part of `<path>`:`` the block is a run of whole lines of that file;
- ``Run in a copy of `<folder>/`:``, optionally with `` (GPU)`` or `` (slow: <why>)`` before the
  colon: a `console` block. A line `$ hs ...` runs `hydrosandbox.cli.main` in this process; a
  line `$ python <path> [args]` runs the script by `runpy.run_path` with `sys.argv` set. The
  lines after a command are lines of its output, stdout then stderr, in order (`...` is a gap).
  A command that ends with `# exit N` gives the exit code N; else the exit code is 0.

A `bash` or a `json` block is not run. Each line of a `console` or a `bash` block that runs
`hs <command>` must parse. Each `json` block is a whole JSON document and parses, but for a block
that is a part of a document: its caption is ``Part of `<path>`:`` (a file of the repository) or
``Line for `<path>`:`` / ``Lines for `<path>`:`` (lines to add to a file outside the repository).
Such a block is not parsed.

Each run block runs with the current folder at the root of a temporary folder. The root holds a
copy of the named folder, at its path in the repository, and nothing else: no symbolic link to
the repository. The test reads the guide inside each test: a missing guide fails the tests, and
it is not an error of the collection.
"""

from __future__ import annotations

import contextlib
import io
import json
import re
import runpy
import shlex
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path

import pytest

import hydrosandbox as hs
from hydrosandbox.cli import _joined, _parser, _UsageError, main

ROOT = Path(__file__).parents[1]
GUIDE = ROOT / "docs" / "write-a-craft.md"
README = ROOT / "README.md"

FENCE = re.compile(r"^```(\w*)\n(.*?)^```\n", re.DOTALL | re.MULTILINE)
FILE = re.compile(r"^File `([^`]+)`:$")
PART = re.compile(r"^Part of `([^`]+)`:$")
LINES = re.compile(r"^Lines? for `([^`]+)`:$")
RUN = re.compile(r"^Run in a copy of `([^`]+)/`( \(GPU\)| \(slow: [^)]+\))?:$")
EXIT = re.compile(r"\s+# exit (\d+)$")

HS_NAME = re.compile(r"(?<![\w.])hs\.([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*)")
HEX_RUN = re.compile(r"[0-9a-f]{12,}", re.IGNORECASE)
CLOCK = re.compile(r"\b\d{1,2}:\d{2}:\d{2}\b|\b\d{4}-\d{2}-\d{2}\b")
NUMBER = re.compile(r"(?<![\w.])-?(\d+(?:\.\d+)?)(?:[eE][-+]?\d+)?(?![\w])")
RULING_ID = re.compile(r"\b[A-Z]{1,2}\d{1,3}\b")
ALLOWED_IDS = {"A121"}
"""The words of the form of a ruling id that the guide may hold: `A121` is the name of the radar
of the MiniPOC, in a comment of its craft file."""

LINK = re.compile(r"\]\(([^)\s]*)#([^)\s]+)\)")
FILE_LINK = re.compile(r"\]\(([^)\s#]+)(?:#[^)\s]*)?\)")
PYTHON = ("python", "py", "")
"""The tags of a fence of Python code: each such block is a quote of a file."""


@dataclass(frozen=True)
class Block:
    """A fenced block: the line before it, its language, its text, its line in the file."""

    caption: str
    language: str
    text: str
    line: int


def blocks(text: str) -> list[Block]:
    """The fenced blocks of a Markdown text, in order."""
    found: list[Block] = []
    for match in FENCE.finditer(text):
        before = text[:match.start()].rstrip("\n").rsplit("\n", 1)[-1]
        found.append(Block(before.strip(), match[1], match[2],
                           text.count("\n", 0, match.start()) + 1))
    return found


def _guide() -> str:
    assert GUIDE.is_file(), f"no guide: {GUIDE}"
    return GUIDE.read_text()


def _prose(text: str) -> str:
    """The text outside the fenced blocks."""
    return FENCE.sub("\n", text)


def _marks(block: Block) -> list[pytest.MarkDecorator]:
    """A caption with ` (GPU)` gives the marker `gpu`; with ` (slow: ...)`, `cad_slow`."""
    match = RUN.match(block.caption)
    if match is None or not match[2]:
        return []
    return [pytest.mark.gpu] if match[2] == " (GPU)" else [pytest.mark.cad_slow]


def pytest_generate_tests(metafunc: pytest.Metafunc) -> None:
    """One case for each run block of the guide. With no guide or no run block, one case that
    fails ("no block"): the collection reads the guide, and a missing file is not its error."""
    if "run_block" not in metafunc.fixturenames:
        return
    found = ([b for b in blocks(GUIDE.read_text()) if RUN.match(b.caption)]
             if GUIDE.is_file() else [])
    params = [pytest.param(b, id=f"line{b.line}", marks=_marks(b)) for b in found]
    metafunc.parametrize("run_block", params or [pytest.param(None, id="no-block")])


def test_the_guide_has_each_kind_of_block():
    found = blocks(_guide())
    kinds = [next((name for name, form in (("file", FILE), ("part", PART), ("run", RUN))
                   if form.match(b.caption)), None) for b in found]
    assert {"file", "part", "run"} <= set(kinds), f"no block of each kind: {set(kinds)}"
    for block, kind in zip(found, kinds, strict=True):
        if block.language == "console":  # each command block says where it runs
            assert kind == "run", block.line
        if block.language in PYTHON:  # no free code: each is a quote of a file
            assert kind in ("file", "part"), block.line


def test_each_quoted_file_is_the_file_on_disk():
    quoted = 0
    for block in blocks(_guide()):
        if whole := FILE.match(block.caption):
            assert block.text == (ROOT / whole[1]).read_text(), (block.line, whole[1])
            quoted += 1
        elif part := PART.match(block.caption):
            lines = (ROOT / part[1]).read_text().splitlines(keepends=True)
            want = block.text.splitlines(keepends=True)
            starts = [k for k in range(len(lines)) if lines[k:k + len(want)] == want]
            assert starts, (block.line, part[1])
            quoted += 1
    assert quoted, "no block: the guide quotes no file"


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


def _script(argv: list[str]) -> int:
    """Run the script `argv[0]` as `python` runs it, with `sys.argv` = `argv`: the exit code."""
    saved = sys.argv
    sys.argv = list(argv)
    try:
        runpy.run_path(argv[0], run_name="__main__")
    except SystemExit as stop:
        return stop.code if isinstance(stop.code, int) else (0 if stop.code is None else 1)
    finally:
        sys.argv = saved
    return 0


def _run(line: str, root: Path) -> tuple[int, list[str]]:
    """Run one command line of the guide in the current folder `root`: the exit code and the
    lines of the output (stdout, then stderr), with the path of the root taken out."""
    argv = shlex.split(line)
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        if argv[0] == "hs":
            code = main(argv[1:])
        else:
            assert argv[0] == "python", f"a command is `hs ...` or `python ...`: {line!r}"
            code = _script(argv[1:])
    text = (out.getvalue() + err.getvalue()).replace(f"{root}/", "").replace(str(root), ".")
    return code, [each.rstrip() for each in text.splitlines()]


def _files(folder: Path) -> list[tuple[str, int]]:
    """Each file under `folder` (not under `__pycache__`) with its time of change, in order."""
    return sorted((str(p.relative_to(ROOT)), p.stat().st_mtime_ns) for p in folder.rglob("*")
                  if p.is_file() and "__pycache__" not in p.parts)


def test_each_run_block_gives_the_exit_code_and_the_lines_of_the_guide(
        run_block: Block | None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    assert run_block is not None, "no block: the guide has no run block"
    match = RUN.match(run_block.caption)
    assert match is not None
    source = ROOT / match[1]
    before = _files(source), _files(ROOT / "vessels")
    root = tmp_path.resolve()
    shutil.copytree(source, root / match[1],
                    ignore=shutil.ignore_patterns("__pycache__", "build"))
    monkeypatch.chdir(root)
    commands = _commands(run_block.text)
    assert commands, run_block.line
    for line, code, want in commands:
        got_code, got = _run(line, root)
        assert got_code == code, (run_block.line, line, "\n".join(got))
        assert _shown(want, got), (run_block.line, line, "\n".join(got))
    assert not [p for p in root.rglob("*") if p.is_symlink()]  # no link to the repository
    assert (_files(source), _files(ROOT / "vessels")) == before  # nothing written there
    shutil.rmtree(root / match[1].split("/")[0])  # /tmp is memory: free the copy now


def _hs_arguments(text: str, console: bool) -> list[tuple[str, list[str]]]:
    """Each line of a block that runs `hs <command>`, with the arguments after `hs`. Take off
    `$ `, `pixi run` with its options, a `# ...` comment and a last `\\` (join the next line).
    In a console block only the command lines count."""
    lines: list[str] = []
    for line in text.splitlines():
        if lines and lines[-1].endswith("\\"):
            lines[-1] = lines[-1][:-1].rstrip() + " " + line.strip()
        else:
            lines.append(line.rstrip())
    found: list[tuple[str, list[str]]] = []
    for line in lines:
        if console and not line.startswith("$ "):
            continue
        tokens = shlex.split(line.removeprefix("$ "), comments=True)
        while tokens and re.fullmatch(r"[A-Z_]+=\S*", tokens[0]):  # NAME=value before pixi
            tokens.pop(0)
        if tokens[:2] == ["pixi", "run"]:
            tokens = tokens[2:]
            while tokens and tokens[0] in ("-e", "--environment", "--manifest-path"):
                tokens = tokens[2:]
        if tokens and tokens[0] == "hs":
            found.append((line, tokens[1:]))
    return found


def test_each_hs_line_of_the_guide_parses():
    checked = 0
    for block in blocks(_guide()):
        if block.language not in ("console", "bash"):
            continue
        for line, args in _hs_arguments(block.text, block.language == "console"):
            try:
                _parser().parse_args(_joined(args))
            except _UsageError as error:
                pytest.fail(f"line {block.line}: {line!r}: {error.message}")
            checked += 1
    assert checked, "no block: the guide has no hs line"


def test_each_hs_name_of_the_guide_is_public():
    names = set(HS_NAME.findall(_guide()))
    assert names, "the guide names no hs.<name>"
    for name in sorted(names):
        value: object = hs
        for attribute in name.split("."):
            assert hasattr(value, attribute), f"hs.{name}: no {attribute!r}"
            value = getattr(value, attribute)


def _significant(number: str) -> int:
    """The count of significant digits of a number written as `123`, `0.0456` or `1.20`."""
    digits = number.replace(".", "").lstrip("0")
    return max(len(digits), 1)


def test_no_shown_line_holds_an_id_or_a_time():
    code = hs.code_id()
    runs = [b for b in blocks(_guide()) if RUN.match(b.caption)]
    assert runs, "no block: the guide has no run block"
    for block in runs:
        match = RUN.match(block.caption)
        gpu = match is not None and match[2] == " (GPU)"
        for _, _, shown in _commands(block.text):
            for line in shown:
                assert code not in line, (block.line, line)
                assert not HEX_RUN.search(line), (block.line, line)
                assert not CLOCK.search(line), (block.line, line)
                if gpu:  # the last digits of a GPU trim move with the device and the package
                    for number in NUMBER.findall(line):
                        assert _significant(number) <= 3, (block.line, line, number)


def test_the_guide_names_no_stage_and_no_ruling():
    # The whole text: the prose and the blocks (a quote of a file too).
    text = _guide()
    for form, what in ((r"\bstage \d", "a stage number"), (r"\btask \d", "a task number"),
                       (r"\bruling", "the word ruling")):
        found = [line for line in text.splitlines() if re.search(form, line, re.IGNORECASE)]
        assert not found, (what, found)
    found_ids = set(RULING_ID.findall(text)) - ALLOWED_IDS
    assert not found_ids, f"ruling ids: {sorted(found_ids)}"


def test_shown_lines_and_gaps():
    got = ["a", "b", "c", "d"]
    assert _shown(["a", "b", "c", "d"], got)
    assert _shown(["a", "...", "d"], got)
    assert _shown(["...", "c", "..."], got)
    assert not _shown(["b", "..."], got)  # no gap before: the output starts with b
    assert not _shown(["...", "c"], got)  # no gap after: the output ends with c
    assert not _shown(["a", "...", "c", "b"], got)
    assert _commands("$ hs check a.py  # exit 2\nline\n$ python t.py kept\n") == [
        ("hs check a.py", 2, ["line"]), ("python t.py kept", 0, [])]
    assert _hs_arguments("pixi run -e studio hs studio a.py \\\n    --no-open  # x\n", False) == [
        ("pixi run -e studio hs studio a.py --no-open  # x", ["studio", "a.py", "--no-open"])]
    assert _hs_arguments("$ hs check a.py\nhs check b.py\n", True) == [
        ("$ hs check a.py", ["check", "a.py"])]
    assert _significant("0.0523") == 3 and _significant("120") == 3 and _significant("1.25") == 3
    assert _significant("0") == 1 and _significant("55.54") == 4


def _units(text: str) -> set[str]:
    """Each paragraph and list item of the prose, of 20 words or more, with the spaces made one
    and the list mark taken off."""
    found: set[str] = set()
    for chunk in re.split(r"\n\s*\n", _prose(text)):
        for item in re.split(r"\n(?=\s*(?:[-*]|\d+\.) )", chunk):
            words = re.sub(r"^\s*(?:[-*]|\d+\.) ", "", item).split()
            if len(words) >= 20:
                found.add(" ".join(words))
    return found


def test_no_paragraph_is_in_the_guide_and_the_readme():
    both = _units(_guide()) & _units(README.read_text())
    assert not both, "\n\n".join(sorted(both))


def _anchors(text: str) -> set[str]:
    """The anchor of each heading of a Markdown text: lower case, spaces to `-`, other marks
    removed."""
    found: set[str] = set()
    for line in _prose(text).splitlines():
        if heading := re.match(r"^#{1,6} (.+)$", line):
            words = re.sub(r"[^\w\- ]", "", heading[1].strip().lower())
            found.add(words.replace(" ", "-"))
    return found


def test_each_readme_link_of_the_guide_names_a_heading():
    guide, readme = _guide(), README.read_text()
    guide_anchors, readme_anchors = _anchors(guide), _anchors(readme)
    for target, anchor in LINK.findall(guide):
        if target == "../README.md":
            assert anchor in readme_anchors, f"guide: ../README.md#{anchor}"
        elif target == "":
            assert anchor in guide_anchors, f"guide: #{anchor}"
    for target, anchor in LINK.findall(readme):
        if target == "docs/write-a-craft.md":
            assert anchor in guide_anchors, f"README: docs/write-a-craft.md#{anchor}"
    assert any(target == "../README.md" for target, _ in LINK.findall(guide)), "no README link"
    assert _anchors("## The `hs` command\n## A part from a `.foil` file\n## `hs.status`\n") == {
        "the-hs-command", "a-part-from-a-foil-file", "hsstatus"}


def test_each_file_link_of_the_guide_exists():
    targets = [target for target in FILE_LINK.findall(_prose(_guide()))
               if not re.match(r"[a-z]+:", target)]  # not a web address
    assert targets, "the guide links to no file"
    for target in targets:
        assert (GUIDE.parent / target).exists(), target


STUDIO_SECTIONS = {"13. See the craft in the studio": "13-see-the-craft-in-the-studio",
                   "14. Follow the craft in Zed": "14-follow-the-craft-in-zed"}
"""The two sections of the guide that hold the studio and the editor link, with their anchors."""


def _headings(text: str) -> list[str]:
    """The words of each heading of a Markdown text, outside the fenced blocks, in order."""
    return [m[1].strip() for m in re.finditer(r"^#{1,6} (.+)$", _prose(text), re.MULTILINE)]


def test_the_readme_points_to_the_studio_and_the_editor_link_of_the_guide():
    guide, readme = _guide(), README.read_text()
    headings = _headings(readme)
    assert "The studio" not in headings and "The editor link" not in headings, \
        "the README has a section of the guide"
    links = set(LINK.findall(readme))
    for heading, anchor in STUDIO_SECTIONS.items():
        assert ("docs/write-a-craft.md", anchor) in links, f"README: no link to #{anchor}"
        assert heading in _headings(guide), f"guide: no heading {heading!r}"
        assert f"- [{heading}](#{anchor})" in guide, f"guide: {heading!r} not in the contents"


STUDIO_TASK = re.compile(
    r"\bpixi run((?:\s+(?:-e|--environment|--manifest-path)\s+\S+)*)\s+"
    r"(?:hs\s+(?:studio|lsp)\b|(?:build-page|test-studio|test-page|e2e-page)\b)")
"""A `pixi run` of a command that needs the environment `studio`, with the options before it."""


def _studio_commands(text: str) -> tuple[list[str], list[str]]:
    """The command lines of a Markdown text that run a studio command through `pixi run`: those
    with the environment `studio`, and those with no such option (a fault). It reads each line of
    each fenced block (a last `\\` joins the next line) and each inline code span of the prose
    (a span can go over two lines)."""
    lines: list[str] = []
    for block in blocks(text):
        lines += re.sub(r"\\\n", " ", block.text).splitlines()
    lines += re.findall(r"`([^`]+)`", _prose(text))
    lines = [" ".join(line.split()) for line in lines]  # the spaces made one
    good: list[str] = []
    bad: list[str] = []
    for line in lines:
        for match in STUDIO_TASK.finditer(line):
            options = match[1].split()
            pairs = list(zip(options[::2], options[1::2], strict=True))
            studio = ("-e", "studio") in pairs or ("--environment", "studio") in pairs
            (good if studio else bad).append(line)
    return good, bad


def test_each_studio_command_names_the_environment_studio():
    for name, text in (("guide", _guide()), ("README", README.read_text())):
        good, bad = _studio_commands(text)
        assert not bad, (name, bad)
        assert good, f"{name}: no studio command"
    # The check can fail: a block line and an inline span with no `-e studio`.
    made = ("Run `pixi run -e studio test-page`, then `pixi run\ntest-studio`.\n\n"
            "```bash\npixi run hs studio a.py \\\n    --no-open\n```\n")
    assert _studio_commands(made) == (["pixi run -e studio test-page"], [
        "pixi run hs studio a.py --no-open", "pixi run test-studio"])
    assert STUDIO_TASK.search("pixi run --manifest-path a/pixi.toml -e studio hs studio b.py")
    assert not STUDIO_TASK.search("pixi run hs status a.py")


def _json_faults(text: str) -> tuple[int, list[str]]:
    """The count of `json` blocks of a Markdown text that are whole documents, and the fault of
    each one that does not parse. A block whose caption is `Part of` or `Line(s) for` is a part
    of a document: it is not parsed."""
    parsed = 0
    faults: list[str] = []
    for block in blocks(text):
        if block.language != "json" or PART.match(block.caption) or LINES.match(block.caption):
            continue
        parsed += 1
        try:
            json.loads(block.text)
        except ValueError as error:
            faults.append(f"line {block.line}: {error}")
    return parsed, faults


def test_each_json_block_of_the_guide_parses():
    parsed, faults = _json_faults(_guide())
    assert not faults, faults
    assert parsed, "no block: the guide has no json document"
    # The check can fail: a part of a document with no caption that says so.
    made = ('Line for `a.json`:\n\n```json\n"x": 1\n```\n\n'
            'Settings:\n\n```json\n"x": 1\n```\n\n```json\n{"x": 1}\n```\n')
    parsed, faults = _json_faults(made)
    assert parsed == 2 and len(faults) == 1 and faults[0].startswith("line 9:"), faults
