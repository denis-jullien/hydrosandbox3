# The editor link: the code stays in your editor, the studio is a window beside it

Date: 2026-12-05. State: approved by Denis with his four answers of 2026-12-05 (the last
block of this file). It adds to the design
`2026-12-01-craft-in-python-design.md` (section 8, the viewer) and changes one part of it (the
code card). Nothing of it is built. A throw-away spike gave the facts on Zed; its files and its
full notes are in `~/claude-scratch/2026-12-05/lsp-spike/` (`notes.md`).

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
