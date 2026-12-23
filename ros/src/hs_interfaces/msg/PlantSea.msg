# The sea of the plant (live desk design 7.4). Reliable, depth 1, transient local: at the end of
# the start, after each accepted /fcs/sea and after each reset; not for each step. The sea at the
# sim time t is (1 - f) times `before` plus f times `after`, with
# f = (t - fade_start_s) / fade_length_s held in 0 to 1 (1 when fade_length_s is 0).
builtin_interfaces/Time stamp   # the sim time of the plant at the message
uint32 epoch
SeaTable before                 # empty arrays: calm
SeaTable after                  # empty arrays: calm
float64 fade_start_s            # below 0 for a fade that ended before the start
float64 fade_length_s
