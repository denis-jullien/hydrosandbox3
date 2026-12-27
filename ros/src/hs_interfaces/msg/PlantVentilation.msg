# The ventilation of the plant (near-surface and tip ventilation design 5.2):
# /fcs/plant/ventilation. Reliable, depth 1, transient local: at the end of the start, after each
# reset, when the set of units with air changes, after a fault, when a pause starts, after each
# /fcs/plant/step and each 1 s of wall time while the plant is paused, waits or is faulted; with a
# reader, also each 50 ms of sim time. With ventilation off, `on` is false and the arrays are empty. The arrays
# from `upper_side` to `air_age_s` have the order of `units`. At step 0 and after a fault each unit
# has zeros, "" and false.
builtin_interfaces/Time stamp   # the sim time of the plant at the message
uint32 epoch                    # count of resets
bool on                         # the setting of the run (no unit)
string[] units                  # the names of the struts and the foil parts (no unit)
string[] upper_side             # the word of the upper side: "up", "down", "starboard" or "port"
string[] lower_side             # the word of the lower side, as `upper_side`
float32[] air                   # no unit, -1 to 1; above 0: the upper side; 0: no air
float32[] reach                 # no unit; above 1, air can reach the tip vortex; can be infinite
float32[] start_ratio           # no unit: the angle over its start limit; above 1 the air starts
float32[] stay_ratio            # no unit; above 1 air can stay
string[] path                   # "surface", "strut" or "": where the air can come from (no unit)
bool[] by_user                  # the user started the air of the unit (no unit)
float32[] air_age_s             # s since the start of the air; 0 with no air
int32[] strip_unit              # index in `units` of the unit of each strip, in the strip order of
                                # SceneLattice (no unit)
