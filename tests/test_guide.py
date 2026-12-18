"""The guide `docs/write-a-craft.md` is true: its files, its commands and their output.

The guide marks each fenced block with the line before it:

- ``File `<path>`:`` the block is the whole file of the repository;
- ``Part of `<path>`:`` the block is a run of whole lines of that file;
- ``Run in a copy of `<folder>/`:``, optionally with `` (GPU)`` or `` (slow: <why>)`` before the
  colon: a `console` block. A line `$ hs ...` runs `hydrosandbox.cli.main` in this process; a
  line `$ python <path> [args]` runs the script by `runpy.run_path` with `sys.argv` set. The
  lines after a command are lines of its output, stdout then stderr, in order (`...` is a gap).
  A command that ends with `# exit N` gives the exit code N; else the exit code is 0.

The tag of a fence is `console`, `bash`, `json` or `python`, and each fence line starts or ends a
block. A `bash` or a `json` block is not run, and a `bash` block has no `$ ` line. Each line of a
`console` or a `bash` block that runs `hs <command>` must parse; a line that names `hs` in a form
that the test does not read (another option of `pixi run`, a command before `pixi`) fails. Each
inline span of the prose that starts with `hs <command>` names a command and its options. Each
`pixi run <word>` of the guide and of the README names a task of `pixi.toml` in its environment,
or a command of the environment. Each `json` block is a whole JSON document and parses, but for a
block that is a part of a document: its caption is ``Part of `<path>`:`` (a file of the
repository) or ``Line for `<path>`:`` / ``Lines for `<path>`:`` (lines to add to a file outside
the repository). Such a block is not parsed.

Each run block runs with the current folder at the root of a temporary folder. The root holds a
copy of the named folder, at its path in the repository, and nothing else: no symbolic link to
the repository. The output folder of the blocks is `build/` of the root, beside the copy. A
command changes no file of the copy: in the shell of the person, the copy is the repository. A
command argument that is absolute, starts with `~` or holds `..` is refused: it could write out
of the root. No file of the named folder, of `vessels/`, of `tests/baseline/` or of `src/` of the
repository changes. The test reads the guide inside each test: a missing guide fails the tests,
and it is not an error of the collection.
"""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import re
import runpy
import shlex
import shutil
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path

import pytest

import hydrosandbox as hs
from hydrosandbox.cli import _joined, _parser, _UsageError, main

ROOT = Path(__file__).parents[1]
GUIDE = ROOT / "docs" / "write-a-craft.md"
README = ROOT / "README.md"

FENCE = re.compile(r"^```(\w*)\n(.*?)^```\n", re.DOTALL | re.MULTILINE)
FENCE_LINE = re.compile(r"^\s*```", re.MULTILINE)
TAGS = ("console", "bash", "json", "python")
"""The tags of a fence. A `python` block is a quote of a file."""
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
WATCHED = ("vessels", "tests/baseline", "src")
"""The folders of the repository that a run block must not change, with its own folder."""
PIXI_VALUES = ("-e", "--environment", "--manifest-path")
"""The options of `pixi run` that the test reads: each takes a value."""
COMMANDS = ("hs", "python", "pytest")
"""The commands that the texts run with `pixi run`, apart from the tasks: the script of the package
and two programs of the default environment."""
FEATURE_COMMANDS = {"ros": ("ros2",)}
"""The programs of a feature that the texts run with `pixi run`, apart from its tasks: `ros2` of
the packages `ros-*-ros2run` and `ros-*-ros2launch` of the feature `ros` (the live desk of the
README starts the router and the loop with it)."""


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


def _fence_faults(text: str) -> list[str]:
    """The faults of the fences of a Markdown text: a tag that is not in `TAGS`, a fence line that
    starts or ends no block (an indented fence, a tag with a `-`), a `$ ` line in a `bash` block."""
    found = blocks(text)
    faults = [f"line {b.line}: tag {b.language!r}" for b in found if b.language not in TAGS]
    lines = len(FENCE_LINE.findall(text))
    if lines != 2 * len(found):
        faults.append(f"{lines} fence lines for {len(found)} blocks")
    faults += [f"line {b.line}: a `$ ` line in a bash block" for b in found
               if b.language == "bash" and re.search(r"^\$ ", b.text, re.MULTILINE)]
    return faults


def test_the_guide_has_each_kind_of_block():
    found = blocks(_guide())
    assert not _fence_faults(_guide()), _fence_faults(_guide())
    kinds = [next((name for name, form in (("file", FILE), ("part", PART), ("run", RUN))
                   if form.match(b.caption)), None) for b in found]
    assert {"file", "part", "run"} <= set(kinds), f"no block of each kind: {set(kinds)}"
    for block, kind in zip(found, kinds, strict=True):
        if block.language == "console":  # each command block says where it runs
            assert kind == "run", block.line
        if block.language == "python":  # no free code: each is a quote of a file
            assert kind in ("file", "part"), block.line
    # The check can fail: an unknown tag, an indented fence, a `$ ` line in a bash block.
    made = "```sh\n$ hs check a.py\n```\n\n```bash\n$ hs check a.py\n```\n\n  ```console\n```\n"
    assert _fence_faults(made) == ["line 1: tag 'sh'", "6 fence lines for 2 blocks",
                                   "line 5: a `$ ` line in a bash block"]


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


def _outside(argument: str) -> bool:
    """True for an argument that can name a path out of the current folder: absolute, from `~`,
    or with a `..` part (also as the value of `--option=value`)."""
    value = argument.split("=", 1)[-1]
    return Path(value).is_absolute() or value.startswith("~") or ".." in Path(value).parts


def _run(line: str, root: Path) -> tuple[int, list[str]]:
    """Run one command line of the guide in the current folder `root`: the exit code and the
    lines of the output (stdout, then stderr), with the path of the root taken out. An argument
    that can name a path out of the root is refused."""
    argv = shlex.split(line)
    assert not [each for each in argv[1:] if _outside(each)], f"a path out of the root: {line!r}"
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        if argv[0] == "hs":
            code = main(argv[1:])
        else:
            assert argv[0] == "python", f"a command is `hs ...` or `python ...`: {line!r}"
            code = _script(argv[1:])
    text = (out.getvalue() + err.getvalue()).replace(f"{root}/", "").replace(str(root), ".")
    # The line that says where the results are kept (decision A2) names a folder of this machine:
    # the guide does not show it.
    return code, [each.rstrip() for each in text.splitlines()
                  if not each.startswith("hs: kept results ")]


def _files(folder: Path) -> list[tuple[str, int]]:
    """Each file under `folder` (not under `__pycache__`), its path from `folder` and its time of
    change, in order."""
    return sorted((str(p.relative_to(folder)), p.stat().st_mtime_ns) for p in folder.rglob("*")
                  if p.is_file() and "__pycache__" not in p.parts)


def test_each_run_block_gives_the_exit_code_and_the_lines_of_the_guide(
        run_block: Block | None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    assert run_block is not None, "no block: the guide has no run block"
    match = RUN.match(run_block.caption)
    assert match is not None
    watched = [ROOT / match[1], *(ROOT / name for name in WATCHED)]
    before = [_files(folder) for folder in watched]
    root = tmp_path.resolve()
    copy = root / match[1]
    shutil.copytree(ROOT / match[1], copy, ignore=shutil.ignore_patterns("__pycache__", "build"))
    copied = _files(copy)
    monkeypatch.chdir(root)
    commands = _commands(run_block.text)
    assert commands, run_block.line
    for line, code, want in commands:
        got_code, got = _run(line, root)
        assert got_code == code, (run_block.line, line, "\n".join(got))
        assert _shown(want, got), (run_block.line, line, "\n".join(got))
    assert not [p for p in root.rglob("*") if p.is_symlink()]  # no link to the repository
    # The shell of the person runs the commands in the repository: a file that a command writes
    # beside its craft file is a file written into the repository.
    assert _files(copy) == copied, (run_block.line, "a command changed a file of its copy")
    assert [_files(folder) for folder in watched] == before  # nothing written there
    shutil.rmtree(root / match[1].split("/")[0])  # /tmp is memory: free the copy now


def _hs_arguments(text: str, console: bool) -> list[tuple[str, list[str]]]:
    """Each line of a block that runs `hs <command>`, with the arguments after `hs`. Take off
    `$ `, `pixi run` with its options, a `# ...` comment and a last `\\` (join the next line).
    In a console block only the command lines count. A line with an option of `pixi run` that is
    not in `PIXI_VALUES`, or with `hs` in another place, raises `ValueError`."""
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
            while tokens and tokens[0] in PIXI_VALUES:
                tokens = tokens[2:]
            if tokens and tokens[0].startswith("-"):
                raise ValueError(f"an option of pixi run that the test does not read: {line!r}")
        if tokens and tokens[0] == "hs":
            found.append((line, tokens[1:]))
        elif "hs" in tokens:
            raise ValueError(f"hs in a place that the test does not read: {line!r}")
    return found


def test_each_hs_line_of_the_guide_parses():
    checked = 0
    for block in blocks(_guide()):
        if block.language not in ("console", "bash"):
            continue
        try:
            found = _hs_arguments(block.text, block.language == "console")
        except ValueError as error:
            pytest.fail(f"line {block.line}: {error}")
        for line, args in found:
            try:
                _parser().parse_args(_joined(args))
            except _UsageError as error:
                pytest.fail(f"line {block.line}: {line!r}: {error.message}")
            checked += 1
    assert checked, "no block: the guide has no hs line"


def _commands_of(parser: argparse.ArgumentParser) -> dict[str, argparse.ArgumentParser]:
    """The sub-commands of `parser` by name; none: an empty dictionary."""
    return next((dict(action.choices) for action in parser._actions
                 if isinstance(action, argparse._SubParsersAction)), {})


def _span_faults(text: str) -> list[str]:
    """The faults of each inline span of the prose that starts with `hs <command>`: a command
    that `hs` does not have, or an option `--word` that the command does not have."""
    faults: list[str] = []
    for span in re.findall(r"`([^`]+)`", _prose(text)):
        words = span.split()
        if len(words) < 2 or words[0] != "hs" or not re.fullmatch(r"[a-z][\w-]*", words[1]):
            continue  # not a command: `hs`, `hs.load`, a printed line `hs studio: ...`
        parser, words = _parser(), words[1:]
        while (known := _commands_of(parser)) and words and not words[0].startswith(("-", "<")):
            if words[0] not in known:
                faults.append(f"{span!r}: no command {words[0]!r}")
                break
            parser, words = known[words[0]], words[1:]
        else:
            faults += [f"{span!r}: no option {word!r}" for word in words if word.startswith("--")
                       and word.split("=")[0] not in parser._option_string_actions]
    return faults


def test_each_hs_span_of_the_guide_names_a_command_and_its_options():
    assert not _span_faults(_guide()), _span_faults(_guide())
    # The check can fail: a wrong command, a wrong option, a wrong sub-command.
    made = "Run `hs chek a.py`, `hs status --keep F` or `hs cad solid x`; `hs studio: http://a`."
    assert _span_faults(made) == ["'hs chek a.py': no command 'chek'",
                                  "'hs status --keep F': no option '--keep'",
                                  "'hs cad solid x': no command 'solid'"]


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
    for line in ("pixi run --frozen hs chek a.py\n", "cd x && pixi run hs chek a.py\n"):
        with pytest.raises(ValueError, match="that the test does not read"):
            _hs_arguments(line, False)
    assert [each for each in ("/a", "~/a", "a/../b", "--out=/a", "build/a", "-x,+y,-z")
            if _outside(each)] == ["/a", "~/a", "a/../b", "--out=/a"]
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
    r"\bpixi run((?:\s+(?:(?:-e|--environment|--manifest-path)\s+\S+|--?[a-z][\w-]*))*)\s+"
    r"(?:hs\s+(?:studio|lsp|desk)\b|(?:build-page|test-studio|test-page|e2e-page)\b)")
"""A `pixi run` of a command that needs the environment `studio`, with the options before it (an
option with a value of `PIXI_VALUES`, or any other option as a flag)."""
ENVIRONMENT = re.compile(r"(?:^|\s)(?:-e|--environment)\s+(\S+)")
"""The environment that the options of a `pixi run` name."""


def _command_lines(text: str) -> list[str]:
    """Each line of each fenced block of a Markdown text (a last `\\` joins the next line) and
    each inline code span of the prose (a span can go over two lines), with the spaces made
    one."""
    lines: list[str] = []
    for block in blocks(text):
        lines += re.sub(r"\\\n", " ", block.text).splitlines()
    lines += re.findall(r"`([^`]+)`", _prose(text))
    return [" ".join(line.split()) for line in lines]


def _studio_commands(text: str) -> tuple[list[str], list[str]]:
    """The command lines of a Markdown text (`_command_lines`) that run a studio command through
    `pixi run`: those with the environment `studio`, and those with no such option (a fault)."""
    good: list[str] = []
    bad: list[str] = []
    for line in _command_lines(text):
        for match in STUDIO_TASK.finditer(line):
            studio = (found := ENVIRONMENT.search(match[1])) is not None and found[1] == "studio"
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
    assert STUDIO_TASK.search("pixi run hs desk a.py")
    assert _studio_commands("`pixi run --frozen hs studio a.py`") == (
        [], ["pixi run --frozen hs studio a.py"])


PIXI_RUN = re.compile(r"\bpixi run((?:\s+(?:-e|--environment|--manifest-path)\s+\S+)*)\s+([\w.-]+)")
"""A `pixi run` with its options and the word that it runs."""


def _pixi_words() -> dict[str, set[str]]:
    """The words that `pixi run` takes in each environment of `pixi.toml`: the tasks of the
    workspace and of the features of the environment, `COMMANDS`, and the `FEATURE_COMMANDS`
    of the features of the environment."""
    manifest = tomllib.loads((ROOT / "pixi.toml").read_text())
    common: set[str] = set(manifest["tasks"]) | set(COMMANDS)
    found: dict[str, set[str]] = {"default": common}
    for name, features in manifest["environments"].items():
        names = features if isinstance(features, list) else features["features"]
        found[name] = common | {task for feature in names
                                for task in manifest["feature"][feature].get("tasks", {})} | {
            command for feature in names for command in FEATURE_COMMANDS.get(feature, ())}
    return found


def _pixi_faults(text: str) -> tuple[int, list[str]]:
    """The count of the `pixi run` of a Markdown text (`_command_lines`), and the fault of each
    one whose word is not a task or a command of its environment."""
    words = _pixi_words()
    count = 0
    faults: list[str] = []
    for line in _command_lines(text):
        for match in PIXI_RUN.finditer(line):
            count += 1
            name = found[1] if (found := ENVIRONMENT.search(match[1])) else "default"
            if match[2] not in words.get(name, set()):
                faults.append(f"{match[2]!r} is not a task of the environment {name}: {line!r}")
    return count, faults


def test_each_pixi_run_names_a_task_or_a_command():
    manifest = tomllib.loads((ROOT / "pixi.toml").read_text())
    scripts = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["scripts"]
    assert set(COMMANDS) <= {*manifest["dependencies"], *manifest["pypi-dependencies"], *scripts}
    ros = manifest["feature"]["ros"]["dependencies"]
    assert any(name.endswith("-ros2run") for name in ros), "ros2 is not of the feature ros"
    assert any(name.endswith("-ros2launch") for name in ros), "ros2 is not of the feature ros"
    for name, text in (("guide", _guide()), ("README", README.read_text())):
        count, faults = _pixi_faults(text)
        assert not faults, (name, faults)
        assert count, f"{name}: no pixi run"
    # The check can fail: a task that is not in the manifest, a task of another environment.
    # A program of a feature only in an environment of that feature.
    made = ("`pixi run -e studio lint-studio`, `pixi run make-tables a.json`, "
            "`pixi run -e tables make-tables a.json`, `pixi run ros2 run a b`, "
            "`pixi run -e ros ros2 run a b`")
    assert _pixi_faults(made) == (5, [
        "'lint-studio' is not a task of the environment studio: 'pixi run -e studio lint-studio'",
        "'make-tables' is not a task of the environment default: 'pixi run make-tables a.json'",
        "'ros2' is not a task of the environment default: 'pixi run ros2 run a b'"])


def _own_zed_faults(text: str) -> list[str]:
    """The `json` blocks of a Markdown text that hold `<repository>/` (a `.zed` file of a folder
    of your own) and do not equal the file of the repository that their caption names, `.zed/`
    and its name, when `<repository>/` is taken out."""
    faults: list[str] = []
    for block in blocks(text):
        if block.language == "json" and "<repository>/" in block.text:
            name = re.search(r"\.zed/(\w+\.json)`:$", block.caption)
            if name is None or block.text.replace("<repository>/", "") != (
                    ROOT / ".zed" / name[1]).read_text():
                faults.append(f"line {block.line}: {block.caption}")
    return faults


def test_the_zed_files_of_your_own_folder_are_those_of_the_repository():
    assert not _own_zed_faults(_guide()), _own_zed_faults(_guide())
    assert sum("<repository>/" in b.text for b in blocks(_guide()) if b.language == "json") == 2
    # The check can fail: a block that the repository file does not hold.
    made = 'The task, in `~/a/.zed/tasks.json`:\n\n```json\n["<repository>/x"]\n```\n'
    assert _own_zed_faults(made) == ["line 3: The task, in `~/a/.zed/tasks.json`:"]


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
