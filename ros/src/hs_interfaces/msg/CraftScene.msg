# The shape of a craft for the web desk (live desk design 6.1), made by the core from a craft
# file. The scene node publishes it one time: reliable, depth 1, transient local. All lengths in
# m, all angles in rad, body axes FSD (+x forward, +y starboard, +z down) at zero angles.
builtin_interfaces/Time stamp
string craft_file               # the absolute path of the craft file
string craft_name
string shape_id                 # CraftIds.shape (16 hex digits)
string mechanism_id             # CraftIds.mechanism
string mesh_id                  # solve.mesh_id of the solve of the craft file
SceneFrame[] frames             # the frames of the craft, body first, then each moving surface
SceneMesh[] meshes              # the loft of each part; each moving surface has a mesh of its own
SceneLattice lattice
SceneControl[] controls         # one per control name and thing that it moves
SceneRadar[] radars
ScenePropeller[] propellers
SceneDisplay[] displays
