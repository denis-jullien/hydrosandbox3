# The state of the actuators of the plant, each plant step (spec 5.2).
builtin_interfaces/Time stamp
uint32 epoch
string[] names                  # "<thing>.angle" or "<thing>.speed"
float64[] values                # rad or rev/s
