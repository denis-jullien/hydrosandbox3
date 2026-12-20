# The actuator command of the controller side (the M7 stand-in) to the plant (spec 5.3). This
# message moves to the firmware later (spec section 9).
# The plant accepts it when the epoch is the current epoch, each control of the craft has one
# name, each value is finite, and the stamp is not too old. The message has no counter: a
# controller keeps no number between two commands (command order design, 2026-12-20).
builtin_interfaces/Time stamp   # sim time of the data that the command answers; in fallback,
                                # the time of the record that the M7 stand-in used (ruling P8)
uint32 epoch
int64 answers_step              # -1: none
string[] names
float64[] values                # rad or rev/s
