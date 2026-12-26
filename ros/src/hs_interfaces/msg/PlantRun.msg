# The identity of the run of the plant and its pause state (studio live design 7.1). Reliable,
# depth 1, transient local: at the end of the start, after each reset and after each change of
# the pause; not for each step.
string run_file                 # the absolute path of the run file
string craft_name
string shape_id                 # CraftIds.shape of the craft of the run (16 hex digits)
string mechanism_id             # CraftIds.mechanism
string mode                     # "realtime" or "lockstep"
float64 realtime_factor
float64 dt_s                    # the plant step
float64 controller_period_s
uint32 epoch
bool paused
string[] sensor_names
float64[] sensor_periods_s      # one per sensor name
string[] control_names
string mesh_id                  # solve.mesh_id of the solve of the run
float64 density_kgm3            # solve.density_kgm3: the water density of the run
string[] radar_names            # each A121 model of the suite, in suite order (not an A212)
float64[] radar_half_angle_rad  # one per radar name: Footprint.half_angle_deg in rad (the cone of the core)
