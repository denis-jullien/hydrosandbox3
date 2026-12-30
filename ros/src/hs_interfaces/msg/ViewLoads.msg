# The loads of a step for the desk (live desk design 6.3). Reliable, depth 1; at most one for each
# 50 ms of sim time (20 ms with a hull in the water), and only while the topic has a reader. The
# loads of the joints and the flaps about their axes are in HingeLoads.
# P parts and S strips, in the order of SceneLattice. The frame of a part: SceneLattice.part_frames.
builtin_interfaces/Time stamp
uint32 epoch
float32[] strip_force_n         # 3 S, N: the lattice force of each strip in the axes of the body (forward, starboard, down), in the strip order of SceneLattice
# The load of each part and of each strip in the axes of the frame of the part: the lattice load plus
# the viscous load (Outputs.frame_loads of the core). No buoyancy, no weight, no inertia.
float64[] part_pose             # 12 P: the rotation (9, row by row) and the origin (3, m) of the frame of
                                # each part at the step: p_body = rotation * p_at_zero_angles + origin
float32[] part_wrench           # 6 P, N and N m: the force, and the moment about the origin of the frame.
                                # With the junction drag and the strut drag at the waterline.
float32[] strip_wrench          # 6 S, N and N m: the force with the section drag, and the moment about the
                                # quarter chord of the strip (SceneLattice.strip_points). With no
                                # junction drag and no waterline drag.
float32[] strip_cl              # S: the lift coefficient of each strip (Outputs.strip_cl); empty with no
                                # section tables
# The hulls in the water, for their waves (desk hull waves design). V values, 2 stations of a hull in
# one; empty with no hull in the water. The page already has the static pressure of the hull.
float32[] hull_lift_n           # V, N: the upward force on the hull less the weight of the water that
                                # it displaces: the mean over the time until the next message
float32[] hull_point_m          # 3 V, m: where it is, body FSD
float32[] hull_width_m          # V, m: the width that it has: the water line beam, not less than two
                                # times the length of the stations
