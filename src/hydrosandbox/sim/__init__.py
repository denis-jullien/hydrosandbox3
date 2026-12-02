"""The simulator: `hs.build` joins a vessel, its mesh and its solve settings, and runs the cases.

The solve settings are `hydrosandbox.mesh.solve.Solve`. `hydrosandbox.sim.simulator` has the
simulator, `hydrosandbox.sim.engines` its two engines: the GPU engine
(`hydrosandbox.solver.device`, the default) and the fp64 NumPy reference
(`hydrosandbox.solver.reference`). Import the modules by their full path.
"""
