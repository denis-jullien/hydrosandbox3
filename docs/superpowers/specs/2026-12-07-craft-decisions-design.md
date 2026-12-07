# Open decisions of the craft-in-Python design: four changes

Date: 2026-12-07. State: approved by Denis on 2026-12-07 ("yes"); built on the branch
`craft-decisions` (not merged). Plan:
`docs/superpowers/plans/2026-12-07-craft-decisions.md`.
Source: the open decisions of `2026-12-01-craft-in-python-design.md` (Results of stages 2 to 6),
collected in `~/claude-scratch/2026-12-07/craft-decisions/digest.md` (53 decisions, 12 items to
look at). Denis approved the recommendations on 2026-12-07 ("ok as recommended").

## 1. Intent

Close the open decisions of the craft-in-Python design. Four change the code (B1, A2, C2, C1).
The others are kept as built and stated where a reader needs them.

## 2. Decisions (Denis, 2026-12-07)

| Id | Decision | Kind |
|---|---|---|
| B1 | The MiniPOC craft file takes the Gomboc values for the yaw travel, the propeller limit and the wake fraction. The time step 0.005 s stays, marked "no source". | code + records |
| A2 | One default folder for the kept results of `hs`, `hs studio` and `hs lsp`, with a way to turn it off. | code |
| C2 | The studio server that `hs lsp` starts runs under `systemd-run --user --scope` with a hard memory cap. | code + measurement |
| C1 | A params file is git-ignored, and the tests refuse to run when a params file sits beside a craft file of the repository. | code |
| A1 | A saved project keeps the path and the SHA-256 of each `.foil` file (as built). Design 7.5 is amended. | text |
| B3 | The default strip rule stays. The README states the lift change of 1.28 % to 64 strips. | text |
| B2 | The straight wake of a captive case follows the body origin (as built). The README states the limit. | text |
| others | The other 46 decisions stay as built. | none |

## 3. The changes

### B1. MiniPOC numbers from Gomboc

In `vessels/minipoc/minipoc.py`:

- yaw joints: `limits_deg=(-15, 15)`, source `States.bic:39` (Helm -15 to 15);
- propellers: `limits_revps=(0, 116.7)`, source `Propeller01.bic:15` (7000 rpm);
- open-water curve: `wake_fraction=0.09`, source `Propeller01.bic:84` (Va = 0.91 U);
- `dt_s=0.005`: a comment "no source; see the open item 'MiniPOC step above 4 ms'".

Only the wake fraction changes a result in normal flight: the advance speed of the propeller
goes from U to 0.91 U, so the thrust at a given rev/s goes up and the trims move. The yaw and
rev/s limits act only at a stop. What is made again:

- the tests that pin a MiniPOC number (the failing tests show them; each new value is written
  with its old value in the commit message);
- the stage 3 record (`scripts/report_stage3.py`, `docs/validation/stage3.md` and `.json`);
- the studio record, if it holds a MiniPOC number (`scripts/record_studio_session.py`);
- the kept reference results of the test store that the MiniPOC key changes (computed again by
  `test-all`; `test-reference` one time by hand, about 13 min).

A number that moves more than the change explains (for example a trim that stops existing) is
reported, not tuned.

### A2. One default folder for kept results

- The default folder is `$XDG_CACHE_HOME/hydrosandbox/kept`, or `~/.cache/hydrosandbox/kept`
  when `XDG_CACHE_HOME` is not set. It is made at the first write (amended while building: see
  "Changed while planning", R7).
- `--kept FOLDER` gives another folder, as today. A new `--no-kept` gives the store in memory
  (the behaviour of today with no `--kept`).
- The same rule in each command that has `--kept`: `hs describe`, `check`, `mesh`, `status`,
  `references`, and the others that take it; `hs studio`; `hs lsp` (it gives the folder to the
  server it starts).
- The Python calls (`hs.load`, `hs.status`, ...) do not change: they take a store as an
  argument, with no default folder.
- Each command prints the folder it uses in its first line of output (or in `--json`).
- Tests: an autouse fixture of the root `conftest.py` and of the studio tests sets
  `XDG_CACHE_HOME` to a folder of `tmp_path`, so no test writes into the real cache.
- The folder is not cleaned by the tool. The README says where it is and that it can be deleted
  at any time.

Check: the kitefoil, opened two times by `hs lsp` with no `--kept`, gives its first shape in less
than 2 s at the second open (measured today with a kept folder: 0.73 s).

### C2. A memory cap for the server that the editor starts

- `hs lsp` starts the studio server (`lsp/link.py`) with the prefix
  `systemd-run --user --scope -q -p MemoryMax=<cap> -p MemorySwapMax=0` when `systemd-run` is
  on the path. Without it, the server starts as today and the log says so in one line.
- `<cap>` is the worker limit (`--memory-gb`, default 8 GB) plus the measured peak of the
  server process, rounded up to the next GB. The worker keeps its address-space limit.
- `systemd-run --scope` runs the server in place, so the process id that `hs lsp` reads stays
  the server's id.
- Measure after the change: the peak memory of the scope (`systemctl --user show <scope>
  -p MemoryPeak`) when the MiniPOC and the kitefoil open, are edited, and are run. The numbers
  go in the Results of this design.
- `hs studio` started by hand in a terminal does not change.

### C1. Params files

- `.gitignore` gets `*.params.json`.
- A session fixture of the root `conftest.py` and of the studio tests lists the files
  `*.params.json` under `vessels/`, `examples/` and `tests/`. When one exists, the session stops
  at its start with one message: the path of the file, and the words "move it out of the
  repository or delete it: it changes the values of the craft in each test".
- The guide's warning stays.

### Text changes

- Design 2026-12-01, section 7.5: a saved project holds the path and the SHA-256 of each
  `.foil` file; it does not load without them (A1). No command writes a saved project (call 12
  is not built).
- README: the strip rule (B3: the lift of the typed MiniPOC moves 14.5 N, 1.28 %, from the
  default rule to 64 strips; the front-strut junction strips are the worst) and the captive wake
  (B2: it follows the body origin, so a captive case with rotation rates depends on where the
  origin is).
- Design 2026-12-01: a block "Decided by Denis (2026-12-07)" with the list of section 2 and a
  pointer to the digest for the 46 kept as built.

## 4. Tests

- B1: the MiniPOC tests that change, with the new values; a test that reads the three values from
  the craft file.
- A2: a test of the default folder (with `XDG_CACHE_HOME` set and not set), of `--kept`, and of
  `--no-kept`; a test that `hs lsp` gives the folder to the server command.
- C2: a test of the server command with and without `systemd-run` on the path (a fake path); no
  test starts a real scope.
- C1: a test of the guard with a params file in a made-up tree.
- At the end, one time: `test-all`, `test-studio`, lint, typecheck. `test-reference` one time by
  hand for the MiniPOC keys (about 13 min).

## 5. Not in this design

- The 46 other decisions (kept as built).
- The 12 items that need a look by Denis (the digest lists them).
- The MiniPOC time step and the open item "MiniPOC step above 4 ms".
- The studio CFD page and the other CFD work (set aside on 2026-12-07).

## Changed while planning (2026-12-07)

- A2, tests: the tests do not set `XDG_CACHE_HOME`: Warp keeps its compiled kernels under that
  folder, and a new one in each session compiles them again. The default rule reads a variable
  `HYDROSANDBOX_KEPT` first; the tests set it to a temporary folder.
- B1, the stage 3 record is not made again. It proves that the craft file equals the typed
  craft of stage 2; after B1 the two differ on purpose. It gets a dated note on the three new
  values.
- C1: the guard also lists `studio/server/tests/`.
- C2: the cap starts at the worker limit + 2 GB; the measurement of the plan's Task 6 sets the
  server part.
- A2, the printed folder (plan): one line on stderr, `hs: kept results in <folder>` (or `in memory
  (--no-kept)`); stdout and `--json` do not change. `hs lsp` prints nothing: its stdout is the
  editor link.
- A2, reuse (ruling R3 of the build): the options that the person gives decide if `hs studio`
  uses a server that runs already. The default folder does not count. `hs studio` gives the
  default to the server as `--kept-default`, which the server uses only when it starts.
- A2, the folder at start (ruling R7 of the build): `hs studio` and `hs lsp` make the default
  folder before the server starts (an error is ignored: the server then reports the folder). Else
  the first start on a new machine said "the store folder does not exist ... check the path" for
  a path that the person did not give. A folder given by `--kept` is not made.
- C1, the guard (ruling R6 of the build): the repository tracks two params files of the guide on
  purpose (`examples/guide/boat/boat.params.json`, `examples/guide/mistakes/too_heavy.params.json`).
  The guard stops a test session only for a params file that git does not track; with no git, it
  does nothing. `.gitignore` has `*.params.json` and `!/examples/guide/**/*.params.json`. A file
  that someone adds by force (`git add -f`) is not guarded.
- B1, the baseline (ruling R2 of the build): the baseline keeps frozen keys that no update may
  change. The craft `file_minipoc` is removed whole with a ruling (`tests/baseline/rulings.md`)
  and comes back as `file_minipoc_gomboc`. The frozen-key test (`FROZEN_AT` c51749a) does not see
  the new craft; the comparison test of the baseline does.

## Results (2026-12-07, branch `craft-decisions`)

All numbers are measured on this machine (RTX 5060 Ti, 62 GB RAM) unless marked.

| Item | Result |
|---|---|
| B1 values | yaw ±15 deg (`States.bic:39`), 116.7 rev/s (`Propeller01.bic:15`, 7000 rpm), wake fraction 0.09 (`Propeller01.bic:84`, Va = 0.91 U; hs uses Va = (1 - w) U, the same meaning). |
| B1 effect | Baseline MiniPOC: 1225 keys, 1184 equal, 41 changed (19 frozen: 6 limits, 13 Warp trim). Trimmed shaft 39.870 -> 36.530 rev/s; pitch, heave, thrust needed and the flap and yaw values bit-equal. |
| A2 check | Second open with a kept folder, first shape: kitefoil 0.41 s, MiniPOC 0.42 s (limit 2 s). First open of the kitefoil 67 s (the cuts of the solids); of the MiniPOC 6.9 s. |
| C2 measure | MemoryPeak of the scope of the server and its worker, open and one edit: MiniPOC 0.51 GB, kitefoil 0.66 GB. `SERVER_GB` = 1, cap 9 GB for the 8 GB worker. A run (a trim in the studio) was not measured; the worker keeps its own 8 GB address-space limit. |
| C1 check | An empty `vessels/minipoc/minipoc.params.json` stops `pytest -n 4` at its start with exit 2 and the message; no temporary kept folder is left. |

Open for Denis (the build did not decide these):

- The frozen-key test does not cover `file_minipoc_gomboc` until `FROZEN_AT` moves.
- With `systemd-run` on the path and a user manager that refuses, the editor's server does not
  start (the link error shows the reason); there is no start without the cap.
- Small text and test items that the reviews left (ledger of the build).
