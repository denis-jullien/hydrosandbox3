# The signals of the drive of the plant, each plant step, only for a run with a drive. A reader
# can ignore it; the controller does not need it.
# Units are SI: Pa, m3/s, m3, m, W, N m. The "load.<thing>" values are in N m.
# The values are samples at the end of the plant step. A pressure that moves faster than half of
# the step rate is aliased (the rakes of the POC model have an oscillation at 82 Hz with a step
# of 10 ms).
builtin_interfaces/Time stamp   # the stamp of the PlantTruth of the same step
uint32 epoch                    # the epoch of the PlantTruth of the same step
string[] names                  # the outputs of the drive, then "load.<thing>"
float64[] values                # in the order of names
