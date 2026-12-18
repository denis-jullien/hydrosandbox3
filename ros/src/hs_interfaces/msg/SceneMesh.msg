# The faces of one part that move with one frame, body FSD at zero angles.
string part
string kind                     # "foil", "strut" or "pod"
string frame                    # a SceneFrame.name
float32[] points                # 3 n, m
uint32[] triangles              # 3 m, indices in points; each loft quad gives two triangles
int32[] strip                   # m: the strip of the lattice of each triangle, -1 for none
int32[] ring                    # m: the ring of the lattice of each triangle, -1 for none
