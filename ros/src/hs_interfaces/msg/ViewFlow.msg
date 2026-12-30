# The vortex rings of the craft and of its wake, for the vortex layer and the paint of the desk (live
# desk design 6.3). Reliable, depth 1; at most one for each 50 ms of sim time, and only while the
# topic has a reader. The plant sends it one step after the step of the stamp. R rings, S strips
# and P parts: those of SceneLattice. K rows of the wake, the newest first.
# Each array is empty at low speed, where the plant has a straight wake and no state of the rings.
builtin_interfaces/Time stamp
uint32 epoch
float32[] ring_gamma            # R, m2/s
float32[] ring_corners          # 12 R, m, body axes, at the angles of the step
float32[] wake_gamma            # K S, m2/s, row by row
# (K + 1) (S + P) 3, m, body axes: the nodes of the wake, row by row. In a row, each part in its order
# has one node more than it has strips: strip i of a part is between its nodes i and i + 1. Ring
# (k, i) has the nodes i and i + 1 of row k, then i + 1 and i of row k + 1. Empty with K 0. Row 0 is at the
# trailing edge; at a junction of two parts one node starts further aft.
float32[] wake_nodes
