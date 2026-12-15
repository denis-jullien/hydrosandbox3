# One sample of an A121 radar: the fields of hydrosandbox.sensors.a121.A121Value, same names and
# units, then the status and the reason of the sample.
# A sample with no value (status INVALID) has NaN in distance_m and amplitude, and false in
# saturated.
builtin_interfaces/Time stamp   # the time of the measurement (t_sample_s)
float64 distance_m
float64 amplitude               # in units of one echo at normal incidence
uint8 status                    # the code of hydrosandbox.sensors Status
bool saturated
string reason                   # the name of the health kind, or ""
float64 temperature_c           # deg C; NaN: no value (the model has no temperature: None)
