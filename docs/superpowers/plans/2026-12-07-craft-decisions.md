# Craft decisions of 2026-12-07: Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the four code changes of the craft decisions (B1, A2, C2, C1) and the text
changes (A1, B3, B2), on a branch, merged only on Denis's word.

**Architecture:** Each change is local: the MiniPOC craft file (B1), one helper for the default
kept folder used by the CLI (A2), the start command of the studio server in the language server
(C2), a guard in the two test `conftest.py` files plus `.gitignore` (C1), and documents.

**Tech Stack:** Python 3.14, pixi (environments default, studio), pytest, systemd user scopes.

**Spec:** `docs/superpowers/specs/2026-12-07-craft-decisions-design.md` (approved 2026-12-07),
with the two corrections of "Changed while planning" at its end.

## Global Constraints

- Commits: one line, facts and numbers, no co-author. Stage by path; never `-a`; never stage
  `.trail/` or `.superpowers/`. No push. The merge to `main` waits for Denis.
- Comments, docs and messages: at least 80 % ASD-STE100 (short sentences, active voice).
- Never bare `python`: `pixi run python`, `pixi run -e studio ...`.
- Tests: each task runs only the test files it touches. Whole tiers run one time at the end
  (`test-all`, `pixi run -e studio test-studio`, lint, typecheck); `test-reference` one time by
  hand (about 13 min). No new test above about 10 s.
- Heavy runs (a trim, a record, a reference tier) under
  `systemd-run --user --scope -q -p MemoryMax=16G -p MemorySwapMax=0`, one at a time.
- Do not write into `~/.config/zed/` or `$XDG_RUNTIME_DIR/hydrosandbox`; do not start `zed`.
- No test writes into the real kept folder: the tests set `HYDROSANDBOX_KEPT` (Task 2).
- A number that moves more than its change explains is reported, not tuned.
- B1 values: yaw `limits_deg=(-15, 15)` (`States.bic:39`); `limits_revps=(0, 116.7)`
  (`Propeller01.bic:15`, 7000 rpm); `wake_fraction=0.09` (`Propeller01.bic:84`, Va = 0.91 U);
  `dt_s=0.005` stays with the comment "no source".
- A2 folder: `$HYDROSANDBOX_KEPT` when set; else `$XDG_CACHE_HOME/hydrosandbox/kept`; else
  `~/.cache/hydrosandbox/kept`.
- C2 prefix: `systemd-run --user --scope -q -p MemoryMax=<cap> -p MemorySwapMax=0`; `<cap>` =
  `--memory-gb` (default 8) + 2 GB, until the measurement of Task 6 sets the server part.
- C1 guard message: the path of each file and "move it out of the repository or delete it: it
  changes the values of the craft in each test".

## Review Focus

1. `HYDROSANDBOX_KEPT` set to an empty string: the default rule must treat it as not set (not
   as the current folder). Test in Task 2.
2. A `--kept` path and `--no-kept` given together: argparse refuses (mutually exclusive). Test in
   Task 2.
3. `systemd-run` present but the user manager not reachable (no `XDG_RUNTIME_DIR`): the server
   must still start, without the prefix, with one log line. Test in Task 3.
4. A params file in a folder that the guard does not list (for example `studio/`): the guard
   lists `vessels/`, `examples/`, `tests/`, `studio/server/tests/`. Test in Task 4 with a file
   in each.
5. The MiniPOC saved project `vessels/minipoc/project/` holds the written values: after B1 it
   must hold the new values, or a test says why not. Covered in Task 1.

---

### Task 1: B1, MiniPOC values from Gomboc

**Files:**
- Modify: `vessels/minipoc/minipoc.py:48-53` (yaw), `:66-74` (wake fraction, rev/s), `:139`
  (`dt_s` comment)
- Modify: the tests that pin these values or numbers that follow from them (the failing tests
  name them); `vessels/minipoc/project/*.json` if a test compares it with the craft file
- Modify: `docs/validation/stage3.md` (a dated note at the top only)
- Test: `tests/vessels/test_minipoc_values.py` (new)

**Interfaces:**
- Produces: nothing used by other tasks.

- [ ] **Step 1: Write the failing test** `tests/vessels/test_minipoc_values.py`:

```python
def test_the_minipoc_takes_the_gomboc_values():
    craft = hs.load(MINIPOC, params={}).craft
    for side in ("port", "stbd"):
        assert craft.thing(f"yaw_{side}", hs.Joint).limits_deg == (-15, 15)
        prop = craft.thing(f"prop_{side}", hs.Propeller)
        assert prop.limits_revps == (0, 116.7)
        assert prop.open_water.wake_fraction == 0.09
```

  (Use the real names of the craft's things and attributes; read `minipoc.py` and
  `hs.Propeller`, `hs.OpenWater` first.)
- [ ] **Step 2:** run it; expect FAIL on the yaw limits.
- [ ] **Step 3:** change the three values in `minipoc.py`, each with its Gomboc source in the
  comment (Global Constraints). Replace the words "kept as in the earlier typed MiniPOC". Add
  "no source; see the open item 'MiniPOC step above 4 ms'" beside `dt_s=0.005`.
- [ ] **Step 4:** run the new test (PASS), then the MiniPOC test files:
  `pixi run pytest -q tests/vessels tests/project tests/test_cli.py tests/export tests/sim/test_k0.py`
  (under the memory scope). For each failure: if the number follows from the wake fraction (a
  thrust, a trim, a digest of the craft), write the new value and keep the old one in the
  commit message; if it does not, stop and report it.
- [ ] **Step 5:** add at the top of `docs/validation/stage3.md`: "Note (2026-12-07): after this
  record, the MiniPOC craft file took three Gomboc values (yaw travel 15 deg, propeller limit
  116.7 rev/s, wake fraction 0.09; design 2026-12-07-craft-decisions, B1). This record shows
  the values before that change; it is not made again."
- [ ] **Step 6:** lint, typecheck; commit: `MiniPOC Gomboc values: yaw +-15 deg, 116.7 rev/s,
  wake 0.09 (B1); <n> pinned numbers updated: <list old -> new>`.

### Task 2: A2, one default folder for kept results

**Files:**
- Create: `src/hydrosandbox/cli/kept.py`
- Modify: `src/hydrosandbox/cli/__init__.py` (each `--kept` argument: lines 248-348), and the
  commands that read `args.kept` (`cli/project.py:47`, `cli/status.py:46-62`, `cli/studio.py:63,95`)
- Modify: `tests/conftest.py`, `studio/server/tests/conftest.py` (set `HYDROSANDBOX_KEPT`)
- Test: `tests/test_cli_kept.py` (new)

**Interfaces:**
- Produces: `default_kept_folder() -> Path` and `kept_folder(args: argparse.Namespace) -> Path | None`
  in `hydrosandbox.cli.kept`; `add_kept(parser: argparse.ArgumentParser, help: str) -> None`
  adds `--kept FOLDER` and `--no-kept` as a mutually exclusive group.

- [ ] **Step 1: Write the failing tests** in `tests/test_cli_kept.py`:

```python
def test_the_default_folder_follows_the_variables(monkeypatch, tmp_path):
    monkeypatch.setenv("HYDROSANDBOX_KEPT", str(tmp_path / "k"))
    assert default_kept_folder() == tmp_path / "k"
    monkeypatch.setenv("HYDROSANDBOX_KEPT", "")            # Review Focus 1: empty = not set
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "c"))
    assert default_kept_folder() == tmp_path / "c" / "hydrosandbox" / "kept"
    monkeypatch.delenv("HYDROSANDBOX_KEPT")
    monkeypatch.delenv("XDG_CACHE_HOME")
    assert default_kept_folder() == Path.home() / ".cache" / "hydrosandbox" / "kept"

def test_kept_and_no_kept(...):
    # parse "describe x.py": kept_folder -> default; "--kept F": F; "--no-kept": None;
    # "--kept F --no-kept": SystemExit (Review Focus 2)

def test_hs_studio_and_hs_lsp_give_the_folder_to_the_server(...):
    # the server command of run_studio and run_lsp holds "--kept <default>" with no option,
    # and no "--kept" with --no-kept (patch subprocess.Popen / os.execv to record the command)
```

- [ ] **Step 2:** run; expect FAIL (no module `hydrosandbox.cli.kept`).
- [ ] **Step 3:** write `kept.py`; use `add_kept` for every `--kept` of `cli/__init__.py`; the
  commands read `kept_folder(args)` in place of `args.kept`. A command prints one line on
  stderr: `hs: kept results in <folder>` or `hs: kept results in memory (--no-kept)`; stdout
  and `--json` do not change. `hs status` keeps its messages for a folder that does not exist
  yet. The help texts say the default.
- [ ] **Step 4:** in `tests/conftest.py` (before any test) and `studio/server/tests/conftest.py`,
  set `os.environ["HYDROSANDBOX_KEPT"]` to a folder of the session's temporary directory, so the
  processes that tests start get it too. Do not set `XDG_CACHE_HOME` (Warp keeps its kernels
  under it).
- [ ] **Step 5:** run `tests/test_cli_kept.py tests/test_cli.py` and the studio CLI tests that
  start `hs studio` or `hs lsp` (`pixi run -e studio pytest -q studio/server/tests -k "cli or
  lsp or link"`). Fix only output checks that the stderr line breaks.
- [ ] **Step 6:** README: the section of the commands says the default folder, `--no-kept`,
  `HYDROSANDBOX_KEPT`, and that the folder can be deleted at any time. Lint, typecheck, commit.

### Task 3: C2, memory cap for the server that `hs lsp` starts

**Files:**
- Modify: `studio/server/hydrosandbox_studio/lsp/link.py:196-207`
- Test: `studio/server/tests/test_link_scope.py` (new)

**Interfaces:**
- Consumes: the `--memory-gb` value that the link gives the server (default 8).
- Produces: `scope_prefix(memory_gb: float) -> list[str]` in `lsp/link.py`: the `systemd-run`
  words, or `[]` when `systemd-run` is not on the path or `XDG_RUNTIME_DIR` is not set.

- [ ] **Step 1: Write the failing tests:**

```python
def test_the_prefix_caps_the_server(monkeypatch, tmp_path):
    # a fake systemd-run on PATH and XDG_RUNTIME_DIR set
    assert scope_prefix(8) == ["systemd-run", "--user", "--scope", "-q",
                               "-p", "MemoryMax=10G", "-p", "MemorySwapMax=0"]

def test_no_systemd_run_gives_no_prefix(monkeypatch, tmp_path):
    # PATH without systemd-run -> [];  XDG_RUNTIME_DIR unset -> []  (Review Focus 3)

def test_the_link_starts_the_server_with_the_prefix(monkeypatch, tmp_path):
    # patch subprocess.Popen in link: the command starts with scope_prefix(...), then the
    # Python server command; with no prefix, the log gets one line
    # "hs lsp: no memory cap: systemd-run is not available"
```

- [ ] **Step 2:** run; expect FAIL.
- [ ] **Step 3:** write `scope_prefix`; the cap is `memory_gb + SERVER_GB` with
  `SERVER_GB = 2` (a constant with the comment "until measured, Task 6"), as whole GB rounded
  up. `start` puts the prefix before the command. `child.pid` stays the server's pid
  (`systemd-run --scope` runs the command in place).
- [ ] **Step 4:** run the new test file and the existing link tests
  (`pixi run -e studio pytest -q studio/server/tests -k link`). Lint, typecheck, commit.

### Task 4: C1, params files

**Files:**
- Modify: `.gitignore` (add `*.params.json`)
- Modify: `src/hydrosandbox/project/params.py` (add `params_files_in`)
- Modify: `tests/conftest.py`, `studio/server/tests/conftest.py` (a `pytest_sessionstart` guard)
- Test: `tests/project/test_params_guard.py` (new)

**Interfaces:**
- Produces: `params_files_in(root: Path, folders: Sequence[str] = GUARDED) -> list[Path]` with
  `GUARDED = ("vessels", "examples", "tests", "studio/server/tests")`, sorted.

- [ ] **Step 1: Write the failing test:** a made-up tree with one `x.params.json` in each
  guarded folder and one in `other/`: `params_files_in(tmp_path)` gives the four guarded ones
  (Review Focus 4); `git check-ignore -q vessels/minipoc/minipoc.params.json` exits 0.
- [ ] **Step 2:** run; expect FAIL.
- [ ] **Step 3:** write `params_files_in`; add the `.gitignore` line; in both `conftest.py`
  files, `pytest_sessionstart` calls it on the repository root and, when the list is not
  empty, calls `pytest.exit` with the message of Global Constraints and exit code 2.
- [ ] **Step 4:** run the new test file; check by hand: put an empty
  `vessels/minipoc/minipoc.params.json`, run `pixi run pytest -q tests/project/test_params_guard.py`,
  see the stop and the message, delete the file. Lint, typecheck, commit.

### Task 5: text changes (A1, B3, B2, the decided block)

**Files:**
- Modify: `docs/superpowers/specs/2026-12-01-craft-in-python-design.md` (section 7.5; a block
  "Decided by Denis (2026-12-07)" at the end)
- Modify: `README.md` (the strip rule; the captive wake)

- [ ] **Step 1:** section 7.5: a saved project holds the path and the SHA-256 of each `.foil`
  file and does not load without them; no command writes a saved project (call 12 not built).
- [ ] **Step 2:** the decided block: the table of section 2 of the spec of 2026-12-07, and "the
  other 46 open decisions stay as built; list:
  `~/claude-scratch/2026-12-07/craft-decisions/digest.md`".
- [ ] **Step 3:** README, where the strip rule is described: "The default strip rule is not
  converged: the lift of the typed MiniPOC moves 14.5 N (1.28 %) from the default rule to 64
  strips; the front-strut junction strips are the worst (stage 3 record)." Where captive cases
  are described: "The straight wake of a captive case follows the body origin, so a captive
  case with rotation rates depends on where the origin is."
- [ ] **Step 4:** `pixi run pytest -q tests/test_readme.py tests/test_guide.py`; commit.

### Task 6 (controller): measure, tiers, results

- [ ] **Step 1:** C2 measurement: start `hs studio --no-open` for the MiniPOC and for the
  kitefoil inside `systemd-run --user --scope --unit=<name> -p MemoryMax=16G`, open the page
  headless once (the studio session recorder or one page load), wait for the first shape, and
  read `systemctl --user show <name> -p MemoryPeak`. Set `SERVER_GB` from the larger peak minus
  the worker part, rounded up; state the numbers in the spec's Results.
- [ ] **Step 2:** A2 check: open the kitefoil twice through the studio with the default folder;
  the second first shape in less than 2 s.
- [ ] **Step 3:** whole tiers one time; `test-reference` one time by hand.
- [ ] **Step 4:** Results block in the spec; report; merge only on Denis's word.
