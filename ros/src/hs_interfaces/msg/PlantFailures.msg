# The failures of the plant (failure events design, section 5): /fcs/plant/failures. Reliable,
# depth 1, transient local: at the end of the start, after each reset and when the set of the
# failures changes. `names` and `modes` have one value for each thing and each sensor that can fail;
# `active_names` and `active_modes` one value for each failure of now, in the order of the starts.
builtin_interfaces/Time stamp   # the sim time of the plant at the message
uint32 epoch                    # count of resets
string[] names                  # the things of the craft, then the sensors (no unit)
string[] modes                  # the modes of each name, with a space between two (no unit):
                                # "hold", "low", "high", "off", "silent", "frozen"
string[] active_names           # the names that have a failure (no unit)
string[] active_modes           # the mode of each failure of now (no unit)
