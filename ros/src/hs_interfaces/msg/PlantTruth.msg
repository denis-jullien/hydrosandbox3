# The true state of the plant, each plant step (spec 5.3). Body axes forward, starboard, down;
# world NED.
builtin_interfaces/Time stamp
uint32 epoch
uint64 step
bool command_active
float64[3] position_ned_m
float64[4] quaternion_wxyz      # body to NED, scalar first
float64[3] velocity_body_ms
float64[3] rate_body_rads
string[] command_names          # the controls of the craft, in the order of the craft
float64[] command_values        # the command of the step that made this record: rad or rev/s
