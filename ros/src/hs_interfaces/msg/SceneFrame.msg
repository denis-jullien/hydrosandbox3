# A frame of the craft or a moving surface (a flap or a moving panel), body FSD at zero angles.
# Its pose is on /tf: base_link_fsd to "hs/<name>". Each such transform is the whole pose from
# base_link_fsd, not the pose relative to the frame "parent".
string name                     # the frame name, or "<part>.flaps[<k>]" for a moving surface
string parent                   # "" for body
string kind                     # "body", "joint", "mount" or "surface"
float64[3] pivot                # m: the origin of the frame, or a point of the hinge line
float64[3] axis                 # unit; zeros for a frame that does not turn
float64 lower_rad               # the travel; 0 and 0 for a frame that does not turn
float64 upper_rad
string signal                   # the name in /joint_states; "" for a frame that does not move
