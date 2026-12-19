# Live desk follow-ups: five small items (short design)

Date: 2026-12-19. Status: APPROVED by Denis 2026-12-19 ("yes" to the table of five items).
Source: open points 4, 7, 8, 10 and 17 of `2026-12-18-live-desk-design.md` section 14.5.
Item 14 of that list (109 ms setpoint gap, no fallback) is "later" (Denis). Item 1 (the host
read of the drag check) is measured after this plan.

## Intent

Remove five small faults that a person meets in the first use of the live desk: no boat on a
page that connects during a pause, a controller that does not stop, a status card that tells
nothing, a large environment, and no way to open the bridge to another machine.

## Approaches

One short plan with five tasks, each with its own test, on a branch from `main` (chosen). The
other ways: one task per item in separate branches (more merges for no gain), or fold the items
into slice 2 (keeps known faults in the desk for longer).

## The five changes

| Item | Change | Test |
|---|---|---|
| 8 | While the plant is paused, it sends its newest `map` to `base_link` again about each 1 s of wall time (no source; the same rate as the repeat of the scene node, R-T8), stamp unchanged | a client that connects during a pause gets the pose |
| 7 | Find why the trim controller stays after one SIGTERM to the launch group, then fix it at the cause | one SIGTERM ends every process of the loop group in 5 s |
| 4 | The INS card shows the HS sample status (`Status`: MEASURED, COASTING, ACQUIRING, OK, INVALID) as text, with a colour: MEASURED and OK green, COASTING and ACQUIRING amber, INVALID red (the colour rule has no source; it follows the names) | a page test for each value |
| 10 | The environment `desk` does not take the default feature (`no-default-feature = true`) | `test-desk`, `check-desk`, `build-desk` still pass; size before and after in the record |
| 17 | `hs desk --bridge-address <address>` (default 127.0.0.1) goes to `desk.launch.py bridge_address:=`; the port check uses that address; a not-loopback address prints one warning line (the bridge checks no Origin and lets a client publish: design 14.5 item 18) | command-line test; warning test |

## Constraints

As the live desk design: body FSD in the core, ROS axes only at the edge; numbers with an origin
or "no source"; refactors delete the old surface; one-line commits with no co-author;
ASD-STE100; every started process ends; the whole tier one time at the end.

## Left to the builder

The place of the repeat timer in the plant node; the form of the card colour (a class); the
cause of item 7.
