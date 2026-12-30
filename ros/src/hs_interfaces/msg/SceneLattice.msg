# The vortex lattice of the craft (Layout of the core), body FSD at zero angles.
float32[] ring_corners          # 12 R, m: 4 corners of 3 values for each ring
int32[] ring_strip              # R
int32[] ring_part               # R: index in part_names
string[] part_names             # P: the lifting parts
string[] part_frames            # P: the SceneFrame.name of the frame that moves each part
float32[] strip_points          # 3 S, m: the quarter chord of each strip at the middle of its width
float32[] strip_ends            # 6 S, m: the quarter chord of each strip at its two node lines, in the
                                # order of the span: the end of a strip is the start of the next one
