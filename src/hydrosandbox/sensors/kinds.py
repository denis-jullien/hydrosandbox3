"""The health kinds of the sensors (sensors design 6.7; plan tasks 6 and 8).

Each kind is a `hydrosandbox.health.Kind`. The subject of each line is the name of the sensor.
A condition that lasts for many samples gives one line for each step and kind; the number of the
line is the count of samples of the step (design 7a, item 4). A reason of an `INVALID` sample is
one of these kinds.

Fault flags: only `LOCKED_ON_HULL_ECHO_KIND` is a fault. The design (6.7) says that the hull echo
lock is "shown as a fault": only the simulator knows it (a truth check), and the value of the
sample is wrong. The other kinds are notes: the sample has no value (or a value with a status),
and the step is valid.
"""

from hydrosandbox.health import Kind

__all__ = [
    "ACQUIRING_KIND",
    "COASTING_KIND",
    "DELAYED_KIND",
    "FRAME_FAILED_KIND",
    "HOUSING_UNDER_WATER_KIND",
    "LOCKED_ON_HULL_ECHO_KIND",
    "NO_ECHO_KIND",
    "OUT_OF_RANGE_KIND",
    "RADAR_POINTS_AWAY_KIND",
    "RECOVERY_KIND",
    "SATURATED_KIND",
]

HOUSING_UNDER_WATER_KIND = Kind("radar_housing_under_water")
"""The radar housing is below the sea surface: no echo and no value (design 6.4, item 6)."""

RADAR_POINTS_AWAY_KIND = Kind("radar_points_away")
"""No ray of the beam cone meets the water: the radar points up, to the side or at the sky, or
the craft rolled past 90 degrees (plan, Review Focus 1). No value."""

OUT_OF_RANGE_KIND = Kind("radar_out_of_range")
"""The distance is outside the range window of the firmware. No value."""

NO_ECHO_KIND = Kind("radar_no_echo")
"""All echoes are below the noise floor. No value."""

FRAME_FAILED_KIND = Kind("radar_frame_failed")
"""The radar software gave no frame (a failed measurement; in the model, a frame inside a
scheduled dropout of `A121Model.dropouts`). No value."""

RECOVERY_KIND = Kind("radar_recovery")
"""The radar is in recovery after a series of failed frames (the init of the radar software
runs again). No value."""

LOCKED_ON_HULL_ECHO_KIND = Kind("radar_locked_on_hull_echo", fault=True)
"""The tracker follows the water, hull, water echo, not the direct echo: the value is about two
times the height. Only the simulator knows it (a truth check); shown as a fault (design 6.7)."""

SATURATED_KIND = Kind("sensor_saturated")
"""The sensor is saturated (the A121: the peak amplitude is above the saturation amplitude)."""

DELAYED_KIND = Kind("sample_delayed")
"""A sample is late: its read time is before the oldest trajectory that the sensor keeps, so it
reads the oldest kept end."""

COASTING_KIND = Kind("radar_coasting")
"""The tracker coasts (firmware status 1): the value is the prediction. A note, not a fault."""

ACQUIRING_KIND = Kind("radar_acquiring")
"""The tracker acquires (firmware status 2). A note, not a fault."""
