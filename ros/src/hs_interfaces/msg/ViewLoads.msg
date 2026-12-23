# The loads of a step for the desk (live desk design 6.3). Reliable, depth 1; at most one for each
# 50 ms of sim time, and only while the topic has a reader. The other fields of the design (part
# wrenches, hinge moments, joint loads) come with slice 2.
builtin_interfaces/Time stamp
uint32 epoch
float32[] strip_force_n         # 3 S, N: the lattice force of each strip in the axes of the body (forward, starboard, down), in the strip order of SceneLattice
