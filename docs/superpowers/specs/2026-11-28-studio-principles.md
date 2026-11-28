# The studio: principles

Status: approved by Denis on 2026-11-28; P16, saved scenes (P7) and decision 9 added the same day
with his approval.

This document gives the rules that each part of the studio follows. It is short on purpose. The
design of each slice of the studio (the workbench, the editing in the 3-D view, the results)
is its own document and cites the rules here by number.

## 1. Intent and the reason

The studio is the place where a person defines a craft and makes sure that the simulator built
what the person meant. The words of Denis for the first use: "vessels and geometry definition,
and debugging, making sure it does what i think it does".

The reason: a craft is now text files (`docs/write-a-craft.md`). The loader refuses what it can
refuse. It cannot see that a part is at the wrong place, on the wrong side, or that a joint
turns the wrong way. A person sees these faults in a picture, against a reference, in seconds.

The test of the studio: Denis defines the POC himself, with no agent, and trusts the result.

## 2. Decisions of Denis (2026-11-28)

1. The studio creates the files of a craft and adds elements by import from different sources.
2. A part comes from a CAD import or is redrawn. Redrawn means: edit the stations in the 3-D
   view, or trace over a mesh. The studio proposes the stations and the person corrects them.
3. The kept recipe is one of the top features of STAR-CCM+ and the studio has it.
4. The description is text files that a person edits (built: YAML, CSV tables, formulas).
5. The text is edited in an editor pane inside the studio.
6. The two first checks: the geometry against a CAD reference, and the actuators moved by
   hand.
7. The reference can be a CAD of the whole craft. A Rhino model is a wanted source.
8. The goal is a desktop program (a shell around a page). For now the studio is a local server
   and a browser page.
9. Files of an older format need not load while the work is in active change. Compatibility
   with old formats starts when the studio is released to a wider audience.

## 3. The principles

Each principle has its rule, its reason, and what it forbids.

**P1. The files are the truth.** The craft is what the text files say. The studio holds no
other copy of it. *Reason:* the files are read by the loader, by `hs`, by git and by a person;
a second store drifts. *Forbids:* a studio project file or database that changes the craft; a
setting of the craft that exists only in the studio. The state of the view (camera, layout,
shown layers) is kept apart; to delete it loses nothing of the craft.

**P2. One text, two views.** The editor pane and the 3-D view show the same text. An edit in
the 3-D view is an edit of the text: one cell or one key changes, the change is shown in the
text, and one undo history holds both. *Reason:* the person must see what a drag wrote.
*Forbids:* an edit in the view that writes many lines with no display of them; two undo
histories.

**P3. The core computes; the page shows.** Each rule of geometry is in the Python core, one
time: the loft, the sections, the mirror, the motion of the frames, the proposed stations, the
distance to a source. The page draws what the core sends. A fast preview in the page (a pick,
a snap, a live cut of a mesh) is drawn as a preview and the answer of the core replaces it.
*Reason:* the picture must be what the simulator uses. *Forbids:* a second loft, a second
mirror rule or a second kinematics in the page.

**P4. Each tool is a kept step.** What a tool makes is either written in the files with its
inputs named (a station table, a key), or it is derived and made again when an input changes.
After a change, only what depends on it runs again; a result is kept under the identity of its
inputs. *Reason:* the pipeline of STAR-CCM+: an operation runs again after a change upstream,
and a direct repair is lost. *Forbids:* a tool whose result is lost or silently stale when a
source file, a value or an earlier step changes.

**P5. All that is seen has an address.** A thing in the 3-D view, its node in the tree and its
place in the text (file, line, field) are one thing: a pick in one selects it in the others.
Each error and each check is a link to its place. *Reason:* the time to find "which line makes
this" is the cost of debugging. *Forbids:* a message with no place; an object in the view that
no line of the text explains.

**P6. The origin of each number is visible.** A number is typed, computed by a formula, read
from a source file, or a default. The studio shows which. A typed number can be dragged. A
computed number is locked and names its inputs. *Reason:* a person must know what a drag can
change. *Forbids:* a drag that replaces a formula by a number with no question; a solver that
changes several numbers to satisfy a relation. Relations are formulas in one direction.

**P7. The built craft is shown against something.** The picture of what the simulator built
lies over a reference: the CAD of the whole craft, the source of a part, or the craft at zero
joint angles. A scene is a mix of layers on the same parts: reference, loft, lattice, section
outlines, frames and axes, points, distance as colours. A measure says what it measured: the
colour scale shows its range, what is off the scale, and where the reference has no surface to
compare with. A scene is saved under a name and applied again (a scene for the check against
the reference, a scene for the check of the joints). *Reason:* a correct-looking shape alone proves nothing; the first use is the
comparison. *Forbids:* a distance or a colour computed against the file that the part was cut
from when the question is the place of the part in the craft, with no word that says so; a
colour for a point that has no counterpart.

**P8. The craft moves as the simulator moves it.** The person moves a command, and the parts
move through the frame tree of the core, with the mirror rule of the files. The pivot, the
axis and the limits are drawn. *Reason:* the second check of Denis; a sign or an axis fault
shows at once. *Forbids:* a slider for each side of a mirrored pair that goes around the
mirror rule.

**P9. The checks are always in view.** The gates and the errors of the loader are listed with
their counts, and each leads to its object. When the text is wrong, the last good picture
stays and is marked as old. *Reason:* a fault that is one click away is not seen. *Forbids:* a
picture that is old with no mark; a check that runs only on request.

**P10. A reload does not lose your place.** The camera, the shown layers, the open file and
the selection stay when the text changes. Things are kept by name. *Reason:* the loop is edit,
look, edit. *Forbids:* a view that resets on each change.

**P11. Only what applies is shown.** A form shows the keys that the kind of the thing takes,
from the key table of the loader. The one table gives the checks, the messages, the schema of
the editor and the forms. *Reason:* a key that does not apply is noise or a fault. *Forbids:*
a list of keys typed a second time in the page.

**P12. Each action has a text form.** What the studio does to a craft, a person can do with
the files and the `hs` commands, and a script or an agent can do the same. The studio is not
needed to load, check or run a craft. Each action of the studio is a named command with its
inputs declared, in one list; the buttons, the help and an agent use the same list. *Reason:*
automation, review in git, and no lock-in. *Forbids:* a function of the craft that exists only
behind a button; a second list of commands typed by hand.

**P13. The numbers on the screen are the numbers of the files.** Positions are shown in the
axes of the file that holds them (body axes: x forward, y starboard, z down), with the unit of
the field. The picture is drawn with z up, as the export of the core, and a marker shows the
axes. *Reason:* a person compares the screen with the text and with the CAD. *Forbids:* a
number on the screen in display axes; a unit that the file does not use.

**P14. The page can be wrapped.** The studio is a page and a local server. No part of it needs
a public network, and no part stops a desktop shell from holding it later. *Reason:* decision
8. *Forbids:* a function that works only in a browser tab (for example a file dialog with no
other path).

**P15. A long job is honest.** A job that takes more than a moment (a cut of a CAD solid, a
distance on a large mesh) shows that it runs, shows a fraction only when the fraction is
measured, can be stopped, and leaves nothing half done. *Reason:* a cut takes 24 s today; the
person must be able to keep typing. *Forbids:* a page that waits with no sign; a progress bar
that is a guess; a stop that leaves a part of a result.

**P16. The path is visible.** The studio shows the steps from the sources to a checked craft
(sources and references, values, parts, frames and joints, mesh plan, checks), where the person
is on that path, and what is missing. Each action on a thing is one step from the thing.
*Reason:* in STAR-CCM+ the work was behind right-click actions and deep in a tree, and people
kept notebooks to remember the order of the steps; the kept recipe must be a path that a person
sees. *Forbids:* an action that exists only in a context menu or only deep in the tree; a step
of the path that the screen does not show.

## 4. Goals, non-goals, anti-goals

Goals: the two checks of decision 6 with no agent; the text edited with the picture live; the
stations of a part proposed from a CAD or a mesh and corrected by hand; the recipe kept.

Non-goals (not now): to run and show simulations (results, loads, wake); a CAD modeller (no
sketcher, no boolean, no fillet); a repair of meshes; several users at one time; a remote
server; the load of files of an older format (decision 9).

Anti-goals (a failure even when it works): a picture that differs from what the simulator
uses; a craft that can be opened only in the studio; an edit that the text does not show; an
old result shown as current; a second implementation of a rule of the core.

## 5. Constraints

- The core imports numpy only (and one small YAML library in one module). The server of the
  studio and its libraries are in their own package and environment; the core does not import
  them.
- The page uses the stack of the earlier GUI of Denis (Svelte 5, three.js with the WebGPU
  renderer); its dock, its UI kit and its scene setup are the start.
- Licences: SolveSpace and three.cad are GPLv3, scanruler is AGPL-3.0: ideas only, no code.
  three-mesh-bvh (MIT) is a dependency behind one module of ours; only its part that does not
  depend on the renderer. rhino3dm (MIT) and the OCP kernel are optional import libraries.
- One GPU for the simulator, the page and the desktop. The studio holds no simulator in memory
  for the first slice.
- Linux only for now.

## 6. Approaches

- **A. A local Python server and a browser page with our own scene: chosen for now.** The
  server holds the craft, watches the files, and sends the geometry by part. The page has the
  editor pane, the tree and the scene.
- **B. A desktop shell around the same page: the goal (decision 8).** It adds one icon and
  native dialogs. It wraps A with no change of A (P14).
- **C. A Python desktop program (Qt and VTK): dropped.** The earlier web GUI does not carry
  over, the text editor is weaker, and handles are hard to make.
- **D. An existing viewer in the page (three-cad-viewer): dropped.** It is WebGL only, it draws
  its own tree and toolbar, and an object that we add is outside its picking and clipping. Its
  ideas are in P3 and P10.

No constraint solver (P6): a drag of a station handle is a projection on a plane or a line,
and a relation between parts is a formula. SolveSpace itself has no named values.

## 7. What the references gave

The reports are in `~/claude-scratch/2026-11-28/studio-recon/` (`ref-*.md`).

| Reference | Taken | Rule |
|---|---|---|
| STAR-CCM+ guides (parts 2 to 4) | operations as a pipeline against direct tools; scenes with displayers; only the options that apply; error counts that lead to the place | P4, P7, P9, P11 |
| three-cad-viewer and its Python side | Python is the truth and the page a thin view; update by the path of a part; the camera kept on a new show | P3, P10 |
| SolveSpace | the kept order of operations; a text pane of links; a display of what is free | P4, P5, P6 |
| three.cad | a tool says what it needs picked and the view waits | slice designs |
| three-mesh-bvh | picking, nearest point and a live plane cut on a large mesh, in the page | P3 (preview) |
| Polygonjs | a form made from a definition; the error on the step that failed; only what changed runs again | P4, P9, P11 |
| Three UX case studies on STAR-CCM+ (J. Mariano) | the whole path named and shown in the product; no work hidden behind a right-click or deep in a tree; scenes and layouts saved and applied again; a stop for a long job | P7, P15, P16 |
| scanruler | the distance to a reference as a full instrument (range, bands, histogram, off-scale, no counterpart); the cut plane as an object with a handle and typed numbers, and no pick on the half that is cut away; a tool with slots (each input is a thing that exists or a pick); a stop of a long job that is read between passes; one command list for the buttons, the help and an agent | P7, P12, P15, slice designs |

## 8. The slices

1. **The workbench.** Open a craft; the editor pane (text, and a grid for a table) with the
   live picture; the tree; the layers; a reference under the craft (`.3dm`, STEP, IGES, STL)
   with the distance as colours and a cut plane; the command sliders; the checks.
2. **Editing in the 3-D view.** Station handles; a part traced over a mesh or a CAD shape,
   with proposed stations; the write of the files with the comments kept.
3. **The desktop shell.**
4. Later: runs and results.

Each slice has its own design.

## 9. Left to the slice designs

The text editor component; the messages between the server and the page; the store of results
by identity; the name and the keys of a reference in the vessel file (a path to the file, not
a copy of it); where the state of the view is kept; the read of a Rhino file with no stored
mesh; the method of the distance to a reference (sign, thin parts) and of the chain of a cut
into outlines, which are ours to write in the core (the reports describe how others do it).
