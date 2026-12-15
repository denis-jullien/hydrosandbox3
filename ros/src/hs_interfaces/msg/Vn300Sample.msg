# One sample of a VN-300: one field per field of hydrosandbox.sensors.vn300.Vn300Value, same
# names, units and order of components, then the status and the reason of the sample.
# Case axes forward, starboard, down; world NED.
# quaternion_xyzw: scalar last, as the name and the value (scalar >= 0). PlantTruth has the
# scalar first.
# The two raw IMU vectors are None in the value when the model has no raw IMU: then the array
# is empty, else it has 3 components.
builtin_interfaces/Time stamp   # the time of the measurement (t_sample_s)
float64[4] quaternion_xyzw      # scalar last, body to NED (the case axes of the unit, as the value)
float64[3] omega_rad            # rad/s
float64[3] vel_ned_ms           # m/s
float64[3] vel_body_ms          # m/s
float64[3] linear_accel_ned_ms2   # m/s^2, no gravity
float64[3] linear_accel_body_ms2  # m/s^2, no gravity
uint16 ins_status
bool acceleration_valid
float64[<=3] imu_accel_body_ms2 # m/s^2, the specific force (with gravity); empty: None
float64[<=3] imu_gyro_rad       # rad/s; empty: None
uint8 status                    # the code of hydrosandbox.sensors Status
string reason                   # the name of the health kind, or ""
