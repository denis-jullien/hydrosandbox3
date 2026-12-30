# The loads of a step for the desk (live desk design 6.3). Reliable, depth 1; at most one for each
# 50 ms of sim time (20 ms with a hull in the water), and only while the topic has a reader. The other fields of the design (part
# wrenches, hinge moments, joint loads) come with slice 2.
builtin_interfaces/Time stamp
uint32 epoch
float32[] strip_force_n         # 3 S, N: the lattice force of each strip in the axes of the body (forward, starboard, down), in the strip order of SceneLattice
# The hulls in the water, for their waves (desk hull waves design). V values, 2 stations of a hull in
# one; empty with no hull in the water. The page already has the static pressure of the hull.
float32[] hull_lift_n           # V, N: the upward force on the hull less the weight of the water that
                                # it displaces: the mean over the time until the next message
float32[] hull_point_m          # 3 V, m: where it is, body FSD
float32[] hull_width_m          # V, m: the width that it has: the water line beam, not less than two
                                # times the length of the stations
