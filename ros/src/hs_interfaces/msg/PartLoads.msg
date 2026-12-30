# The force of each foil and strut for the plots of the desk (live desk design 7.8, "Fz by part").
# Reliable, depth 1; at most one for each 50 ms of sim time, and only while the topic has a reader.
# The force is that of ViewLoads.part_wrench (lattice and viscous; no buoyancy, no weight, no
# inertia), here in the axes of the body: forward, starboard, down. Lift is a negative z.
builtin_interfaces/Time stamp
uint32 epoch
string[] names                  # P: SceneLattice.part_names
float64[] force_x_n             # P, N
float64[] force_y_n             # P, N
float64[] force_z_n             # P, N
