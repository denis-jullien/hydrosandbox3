# The load of each joint, flap and moving panel about its axis, for the desk (live desk design 6.3).
# Reliable, depth 1; at most one for each 50 ms of sim time, and only while the topic has a reader.
# A load is positive toward a positive angle. The actuator applies minus the load.
builtin_interfaces/Time stamp
uint32 epoch
string[] names                  # the names of /joint_states
float64[] load_nm               # N m. A joint: the water, the buoyancy, the weight and the inertia of
                                # all that it carries. A flap: the water, from the section tables,
                                # quasi-steady. NaN with no such value (a moving panel, a craft with no
                                # section tables). A drive gets the same value (load.<thing>).
float64[] lattice_nm            # N m. A flap or a moving panel: the check value of the lattice, with no
                                # friction. NaN for a joint, and at low speed.
