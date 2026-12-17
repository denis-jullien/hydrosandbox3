# The setpoints of a tracking controller. Controller side only: the M7 contract (MpcState,
# MpcSetpoint) does not carry them. The order is the order of the offsets of the solver export
# (height, turn rate, speed; layout of v16-rossim, lines 41-43).
float64 height_m        # height of the body origin above calm water, m (= -down of the body origin)
float64 turn_rate_rads  # yaw rate r of the body, rad/s; positive: the bow turns to starboard
float64 surge_ms        # body forward velocity u of the body origin, m/s
