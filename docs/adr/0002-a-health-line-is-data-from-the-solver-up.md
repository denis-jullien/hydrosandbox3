# A health line is data from the solver up

A health line is a record (its kind, its text, its subject, at most one number, its origin and
its step) from the place where the condition is found, in the two solvers also. The text of a
result is made from the records at one place (`hydrosandbox/health.py`). We decided this (Denis,
2026-12-14) because the main reader of health text was the solver march itself: it made a text
for each step and then parsed its own texts to group them, and the device engine already gives
flags and counts that one host function turned into text. Records made only at the engine
wrappers would keep that parser.

This is not the depth of ADR 0001. The water of a step stops at the wrappers because the
reference solver takes any gust function and its tests use that. A health line has no such user
below the wrappers: the tests that give a text to a solver function give it to the grouping of
the march (`health_lines`) or call the text function of the device step (`step_health`), and
this change replaces the first and changes the output of the second.

## Considered options

- The records start at the wrappers of `sim/engines.py`, made from the solver texts: no solver
  output and no solver test changes form; refused, because the wrappers would parse the texts
  (the fault that this change removes) and the grouping in the march would stay a second rule.
- The records start on the host only (`sim/`), with the engine lines kept as text: refused for
  the same reason, and a test could not ask an engine step "is this kind present".

## Consequences

- The solver outputs (`StepOutput`, `MarchOutput`, the device outputs) hold records; their tests
  that compare a text change form one time.
- The solvers import one top-level module of the package (`hydrosandbox.health`, standard
  library only), as they import `hydrosandbox.errors` today.
- A march of a solver gives the lines of each step, not grouped. The grouping is one function
  that a march result, a trim and a logger of a flight call.
- A twin text of the two engines has one kind, so "the two engines give the same line" is a
  comparison of records.
