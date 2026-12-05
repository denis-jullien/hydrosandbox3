# The editor link: the code stays in your editor, the studio is a window beside it

Date: 2026-12-05. State: approved by Denis with his four answers of 2026-12-05 (the last
block of this file). It adds to the design
`2026-12-01-craft-in-python-design.md` (section 8, the viewer) and changes one part of it (the
code card). It is built on the branch `craft-python` (stage 5; not merged to `main`), but the
look of Denis in Zed is not done: see "Results (2026-12-05)" at the end. A throw-away spike gave
the facts on Zed; its files and its full notes are in `~/claude-scratch/2026-12-05/lsp-spike/`
(`notes.md`).

## Why

Denis, 2026-12-05: "the true inspiration should have been an ide, not a cad program, as the code
is still the main definition, and everything else is visual and run helpers"; then: "could we
integrate with vscode or zed instead of having our own editor? ... fine with separate windows";
then: "yes A language server".

The craft is a Python file. A person writes it in an editor that has all the help for Python.
The studio must not copy that editor. It must put its facts INTO that editor and follow its
cursor.

## Goals

- The errors of a craft file, the failed checks of the mesh and the warnings show on their lines
  in the editor, beside the findings of the Python tools.
- The cursor on a line of the editor selects the things of that line in the studio view.
- A click on a thing in the studio opens its line in the editor.
- It works in Zed now and in VS Code with the same server.

Not goals: an editor inside the studio; a fork of an editor; the studio page inside the editor
(a VS Code panel can come later); an edit of the craft file by the studio.

## Approaches that were looked at

1. **A language server and the studio in its own window (chosen).** One small server speaks the
   Language Server Protocol. Each editor that speaks it gets the diagnostics, the hover and the
   symbols. The view is a browser window.
2. A VS Code extension with the page as a panel: more (a true cursor event, the page docked), but
   for one editor only. It can sit on top of approach 1 later.
3. A full editor inside the page (Monaco), or a fork of an editor: an editor to maintain, and none
   of the help that the person's own editor has. Not chosen.

A panel inside Zed is not possible today: a Zed extension cannot make its own panel.

## Decisions

1. **One truth.** The language server shows what the worker of the studio made: the same load,
   the same mesh, the same checks. It does not load the craft a second time. So it is a small
   front of the studio server: a new command `hs lsp` (it reads and writes the protocol on its
   standard streams) that talks to the studio server of the craft file.
2. **Who starts what, and the button.** The editor starts `hs lsp` for a folder. When a craft
   file is open in the editor, `hs lsp` uses the studio server that runs for that file, or
   starts one with NO window: the findings on the lines need it. The WINDOW of the studio opens
   when the person asks for it, as a preview of a document does: a line that can be clicked
   above `def craft(` ("Open the studio"), and the same as a command of the editor that can
   have a key. `hs studio craft.py` by hand opens the page on the same server. A small file in
   the run folder of the user says which server serves which craft file. (A Zed extension cannot
   put a button in the tool bar of the editor; the line above the function and the command are
   what Zed gives. In Zed the lines above a function are off by default: one setting turns them
   on.)
3. **What the editor shows.** Diagnostics: the error of a load on its line; each failed check on
   the line of its part; each warning on the line of its thing; a missing drag table as a hint on
   the line of the solve. Hover on a line of a thing: its rows (the same words as the panel of
   the studio). Symbols: the things of the craft, so that the outline of the editor is the tree
   of the craft. Not in the first form: values at the end of a line, and a "show in the studio"
   line above a part (both work in Zed, both are off by default there).
4. **From the cursor to the view.** Zed asks each language server for code actions about a
   quarter of a second after the cursor stops. `hs lsp` takes the line of that request as "the
   cursor is here", answers with no action, and tells the studio server; the pages select the
   things of that line (the rule that the code card has now: any line of the call that makes
   them). A repeat for the same line is dropped.
5. **From the view to the editor.** A click on a thing in the tree or in the view sends its file
   and line to the studio server, which runs the command of the editor: `zed -e FILE:LINE:COLUMN`
   or `code -r -g FILE:LINE:COLUMN`. The editor is found from the one that started `hs lsp`, or
   given with an option.
6. **The code card of the page goes.** The editor is the place of the code. The page keeps the
   tree, the view, the panel of a thing, the parameters, the jobs and the list of what is not
   good.
7. **Zed.** A small extension registers `hs lsp` for Python files. It is built from Rust, so
   Rust must be on the machine one time. The extension is off until a project turns it on in its
   own Zed settings, so other Python projects do not change.

## What the spike showed (Zed 1.31.0)

Read in the source of Zed at the installed version, and run without an editor:
- An extension can add a second server to Python files; Zed already runs two there.
- Diagnostics, hover, symbols, values at the end of a line and lines above a line go to every
  server. The request for code actions goes to every server 250 ms after the cursor stops.
- The other candidate for the cursor (the highlight of a word) goes to one server only: not used.
- `zed FILE:LINE:COLUMN` returned in 0.23 s. With Denis's setting it opened a new window; the
  flag `-e` asks for the open window.
- The spike server answered in about 0.1 ms; the first findings of the small craft came 0.16 s
  after the file opened.

Still to see with the eye in Zed (Rust is not installed, so the extension is not built): that the
warning shows on its line and in the list of problems; that the hover shows; that one request for
each stop of the cursor comes; that the jump lands on the line in the open window.

## What it changes in the plan of stage 5

- The tasks that are done stay: the server, the worker, the watch, the two parts of a picture,
  the jobs, the stops. The parameters card, the sources, the kept results, `hs studio` and the
  measure of the times go on as planned.
- New work, after those: the two messages between the page and the server (select these things;
  open this line), `hs lsp`, the Zed extension, their tests, and the removal of the code card if
  decision 6 stands.
- The end-to-end tests of the page come after that, so that they test the page that stays.

## The answers of Denis (2026-12-05)

1. The code card: "code card can go".
2. Who starts the studio: "can we have a button like 'preview markdown' that open the studio ?":
   decision 2 has it now: the window opens on a click in the editor; the server behind the
   findings starts with the file.
3. Rust: "i'll install rust".
4. VS Code: "no vs code for now".

## Results (2026-12-05)

Built in stage 5 on `craft-python` (Tasks 17, 18a, 18b and 19 of the plan
`docs/superpowers/plans/2026-12-05-craft-python-stage5.md`; rulings S47 to S60, S64, S65), code
head `4a17607`, not merged. Each task had its review and fix rounds; the final review, the fix
wave and its re-review cover the link too. The block "Results of stage 5" of the design
`2026-12-01-craft-in-python-design.md` has the tiers, the rulings and the decisions for Denis.
**The look of Denis in Zed is NOT done.** Nothing of the link has run in a real editor.

### What exists

- **The messages `select` and `reveal`** (protocol 5). A client sends `open` with `role`
  `page` or `editor`. An editor gets `session`, then the held `picture`, `error`, `craft` and
  `solve`, then each new one and each `reveal`: no other message and no binary frame. A
  `select` of an editor (1 to 64 keys) goes to each page. A `reveal` of a page (the file name,
  the line, `code`) goes to each editor; with no editor nothing happens. Neither is held.
  `craft.code` and `error.code` hold the SHA-256 of the craft text (null for an error of the
  session). A send to an editor that takes more than 5 s forgets that editor, and the server
  closes its link within 2 s.
- **The page.** The code card is gone. The switch `Editor` is at the right end of the ribbon,
  on at each open. Each pick of a thing that has a line, in the tree or in the view, sends one
  `reveal`. A `select` selects in the craft tab with the source `editor`: no `reveal` follows,
  the active tab does not change, and a key that the craft does not have is dropped.
- **`hs lsp`** (`studio/server/hydrosandbox_studio/lsp/`; the core command replaces its process
  with `python -m hydrosandbox_studio.lsp`). It imports no core and no numpy and loads no craft.
  For it, a craft file is a Python file with a line that starts with `def craft(`. It gives:
  the error of a load on its line (an error of another file on the line of `def craft(`); a
  failed mesh as one Error `the mesh failed: <message>` on the line of the solve; each failed
  check as an Error on the line of its part; each warning on the line of its thing; a warning of
  the solve (a table that is not kept, no store folder, a stopped mesh) as a Hint on the line of
  the solve; the rows of a thing at a hover; the outline; the lens `Open the studio` with the
  command `hs.openStudio`. The cursor: each `textDocument/codeAction` is answered `[]`, and its
  line selects the things of that line (a repeat and a request with `context.only` select
  nothing). The jump: `window/showDocument` with `takeFocus: false`, or `--editor COMMAND`. It
  speaks only while the buffer is the saved text and the saved text is the text of the picture
  (in step); when the buffer comes back in step it publishes the findings again. Options:
  `--kept FOLDER`, `--editor COMMAND`, `--alone-s N` (default 10).
- **The registry** (`registry.py`). The run folder: `HYDROSANDBOX_STUDIO_RUN`, else
  `$XDG_RUNTIME_DIR/hydrosandbox`, else `<temporary folder>/hydrosandbox-<uid>` (mode 0700, owner
  checked). Each studio server writes `studio-<pid>.json` (the craft path, the port, the pid)
  after it listens and removes it at its end. A stale entry is removed; of two live servers of one
  craft file the newest entry wins. `start.lock` makes two language servers start one server
  (a wait of at most 30 s). `hs studio <craft.py>` with no option opens the page of the server
  that runs for that file.
- **The life of a server that the editor starts.** `hs lsp` starts `python -m
  hydrosandbox_studio <craft.py> --no-open --alone-s N` in a session of its own, with its
  stderr in `studio-<12 hex>.log` of the run folder (made new at each start). The server ends
  N seconds after its last page and its last editor; each HTTP request of a page starts that
  clock again. When the link is lost, `hs lsp` clears its findings and attaches again only at
  the next save: no start in a loop. With no `--kept` the server has a store in memory.
- **The Zed extension** (`editors/zed/`): the extension `hydrosandbox` with the language server
  `hs-lsp` for Python, opt-in; `zed_extension_api` 0.7.0. The build at the close: `cargo build
  --target wasm32-wasip2 --release`, no error, 0 warnings, 8.7 s.
- **`.zed/`** in the repository: `settings.json` (`lsp.hs-lsp.binary` with the path
  `.pixi/envs/studio/bin/hs` and the arguments `["lsp"]`; `"hs-lsp"` after `"..."` in the servers
  of Python; `document_symbols: "on"`) and `tasks.json` (the task `hs: open the studio`: `hs
  studio $ZED_FILE` from the root of the project).
- **The README** section "The editor link": the install, the settings, "When nothing shows",
  the options and the limits.

### The decisions, one by one

| Decision | State |
|---|---|
| 1. One truth | Met. `hs lsp` holds messages of the studio server only. |
| 2. Who starts what, and the button | Met. The server that runs, else a start with no window. The lens `Open the studio` and the task `hs: open the studio` (a key is a line of the keymap of the user). `code_lens` must be on in the settings of the user. |
| 3. What the editor shows | Met. A failed mesh was missing; the fix wave added it. Not built (as the decision says): values at the end of a line, a line above a part. |
| 4. From the cursor to the view | Met by the code and the tests; not seen in Zed. |
| 5. From the view to the editor | Changed by S49 and S58. The studio server runs no command of the editor. It sends `reveal` to each editor client; `hs lsp` asks the editor by `window/showDocument`, or runs `--editor COMMAND` (`zed -e`). With no editor client a click does nothing. The editor is not searched in the parent process. |
| 6. The code card goes | Met. No code card, no CodeMirror, no key F8, no `code` message. |
| 7. Zed | Met as files, opt-in; the build passed. Not looked at in Zed. |

The answers of Denis: 1 met. 2 met by the lens and the task (a Zed extension cannot put a
button in the tool bar). 3: he installed Rust (`rustc` 1.100.1); the controller added the
target `wasm32-wasip2`. 4: nothing is built or tested for VS Code; the server has no part that
is only for Zed.

### What the spike facts of Zed 1.31.0 mean for the settings

- The request for code actions goes to each server about 250 ms after the cursor stops: it is
  the cursor signal (S57). The highlight request goes to one server only: not used.
- `zed FILE:LINE:COLUMN` opened a new window with Denis's setting `cli_default_open_behavior:
  "new_window"`. So the jump asks the editor by `window/showDocument`; `--editor "zed -e"` is
  the other way (`-e` asks for the open window).
- Read in the source (`lsp_store.rs:801-837`): when `lsp.hs-lsp.binary.path` is set, Zed
  starts that binary itself; the extension's command is not called, and the arguments are those
  of the settings or none. So the settings give `path` and `arguments` together. A path with no
  arguments starts `hs` with no command: exit code 2, no finding. The extension still registers
  the name `hs-lsp`; its own command (`hs` on the PATH with `lsp`) runs only in a project that
  names `hs-lsp` with no path.
- Zed resolves a relative `binary.path` by a function that is not in the copies of the source:
  only the look shows that it starts at the root of the project.
- `code_lens` is a setting of the user only. Zed starts no language server in a folder that is
  not trusted.
- Zed builds a dev extension with `cargo`: Zed must have `~/.cargo/bin` on its PATH. A Zed that
  was started from the desktop before the install of Rust did not find it ("Failed to install
  dev extension: compiling Rust extension"). The line "Rust is not installed" above is of the
  spike, before the install.

### The look of Denis in Zed: NOT DONE

The steps: `~/claude-scratch/2026-12-05/stage5-task19/look/STEPS.md`, looks A to H, and the
optional looks I to N. The look folder has a copy of the small craft and a `.zed/` with the
absolute path of `hs` of the worktree. Before the look: quit Zed and start it from a terminal,
so that it finds `cargo`. This ends the Claude session that runs inside Zed. Then: `"code_lens":
"on"` in the settings of the user; `zed: install dev extension` on `editors/zed`; `zed -n` on
the look folder; trust it.

What only the look can settle, and what each answer changes:

- E and M, the jump: does Zed show the line; does it come to the front; does it take the
  keyboard from the browser (`takeFocus: false`). With no jump: `takeFocus: true`, else
  `--editor "zed -e"` in the settings (S58). Also: does Zed move its cursor at a jump (if not,
  the echo guard drops one true cursor line), and does `--editor "zed -e"` open a new window.
- H and L, the outline: a wrong outline (the things two times, or a plain Python file
  changed) removes the line `document_symbols` (S59). H also shows that the relative path of
  the settings starts at the root of the project.
- A, B, C, D, F, G: the warning in the list of problems, the hover, the lens and the task, the
  cursor (0.25 s), the error at a save, the silence while the text is not saved. A "no" is a
  fault: a fix with its test.
- I: does Zed send a code action with `context.only` (a format on save) to this server.
- J and K: how Zed moves the findings after a cut and a paste back, and while the text is not
  saved (S65).
- N: the server ends 10 s after the last page and editor; its entry goes; no `hs-lsp` in
  another project.
- Also: does Zed send `didSave` for a save with no change (the words "save the file" of
  `lsp/server.py:472` and `:603`); can the keepalive of the websocket (20 s) close the link
  while the studio server is busy; the key for the task (the README example was left out until
  the look).

Each change after an answer is one commit with its test, then that step of the look again.
Task 19 stays open until the answers.

### Limits

- Only Zed has an extension and settings. Not checked in a real editor (the look).
- One studio server for each craft file: the server that runs, else one that `hs lsp` starts.
- While the text is not the saved text, the findings stay and move with the text; the hover,
  the outline, the cursor and the jump do nothing. A change of a byte and a save make the
  findings again; a save with no change starts nothing in the studio.
- A click in the studio shows the line only when the craft file is open in the editor, in a
  project whose settings name `hs-lsp`.
- With the tab of a source file active in the studio, the cursor selects in the craft tab.
- `document_symbols` changes the outline of each Python file of the project.
- A server that the editor starts ends 10 s after its last page and editor. With no `--kept` it
  has no store folder: RESULTS is empty, and it cuts each solid part again at each start (the
  kitefoil: 65 to 91 s before the first finding).
- That server runs inside the memory unit of Zed; its worker has a limit of 8 GB of address
  space. A start under a capped scope is a decision for Denis.
- The page does not show whether an editor is attached. No error line and no parameter line of
  the page shows its line in the editor; only a thing does.
- A send to a page has a time limit of 30 s (`PAGE_SEND_S`): a page that does not read holds
  each other page and each editor for at most 30 s for each such page, then the server closes
  the link of that page. An editor that attaches during the hold can give up first (`FIRST_S`,
  25 s) and asks for a save to try again.
