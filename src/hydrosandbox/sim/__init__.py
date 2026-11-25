"""The simulator: `hs.build` joins a vessel, its mesh and a configuration, and runs the cases.

`hydrosandbox.sim.config` has the configuration, `hydrosandbox.sim.simulator` the simulator,
`hydrosandbox.sim.engines` its two engines: the GPU engine (`hydrosandbox.solver.device`, the
default) and the fp64 NumPy reference (`hydrosandbox.solver.reference`). Import the modules by
their full path.
"""
