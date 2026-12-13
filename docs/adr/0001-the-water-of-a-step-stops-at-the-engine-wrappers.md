# The water of a step stops at the engine wrappers

The water of a step (calm water or a gust, each with a plane or with no plane, or a sea step) is
one value at the engine seam of `sim/engines.py` only. The two solvers below keep their separate
arguments (the gust, the pose, the sea step) and their own checks of the two rules ("a gust and a
sea in one step", "a pose that is not the plane of the sea step"), so these rules are written in
three places. We decided this (Denis, 2026-12-13) because the reference solver takes any function
`gust(points, time_s)`: seven tests of `tests/solver/` use a function that is not a sine gust, and
two of them prove that a sea is a gust of its water velocity. To put the value into the solver
step would delete that test tool and change the form of about 98 test calls.

## Considered options

- The value down to the solver step (`StepInput`, `DeviceEngine.start` and `step`): one home for
  the rules; refused for the reason above.
- The value down to the two solver marches also: 69 more test calls; refused with the option
  above.
