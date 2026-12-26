# One sample of an A212 radar: the fields of hydrosandbox.sensors.a212.A212Value, same names and
# units, then the status and the reason of the sample.
# A sample with no value (status INVALID or ACQUIRING) has NaN in the four values.
builtin_interfaces/Time stamp   # the middle of the measurement (t_sample_s)
float64 range_m                 # to the nearest water
float64 normal_along            # the direction to it: cosine along the row of the antennas (forward)
float64 normal_across           # the same across the row (starboard for a radar that looks down)
float64 closing_ms              # the speed of the radar towards the water along the boresight
uint8 status                    # the code of hydrosandbox.sensors Status
string reason                   # the name of the health kind, or ""
