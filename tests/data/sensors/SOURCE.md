# Sources of the sensor fixtures and numbers

Each number or file here has its origin. The table of section 4 of the sensors design
(`docs/superpowers/specs/2026-12-14-sensors-design.md`) is the list that the code cites. No number
here comes from fcs-sandbox2.

## VN-300 (VectorNav), origin `datasheet`

Taken from the table of the sensors design, section 4 (copied 2026-12-15). The design cites the
VN-300 user manual UM005, section 3, for the rates, and the VN-300 datasheet (product brief) for
the other values.

| Value | Number | Document |
| --- | --- | --- |
| IMU rate and navigation output rate | 400 Hz | UM005, section 3 |
| Filter rate | 200 Hz | UM005, section 3 (not used by the model) |
| Gyro noise density | 0.0035 deg/s/sqrt(Hz) | datasheet |
| Gyro bandwidth | 256 Hz | datasheet |
| Gyro bias stability | < 10 deg/h | datasheet |
| Accelerometer noise density | 0.14 mg/sqrt(Hz) | datasheet |
| Accelerometer bandwidth | 260 Hz | datasheet |
| Accelerometer bias stability | < 0.04 mg | datasheet |
| Accelerometer range | 16 g | datasheet (not used by the model: no saturation) |
| Pitch and roll accuracy (dynamic) | 0.1 deg | datasheet |
| Heading accuracy | 0.3 deg | datasheet |
| Velocity accuracy | 0.05 m/s | datasheet |

No source (settings with a default in `hs.Vn300Model`):

- the output delay (default 0 s; bench item 6 of the radar roadmap, target < 0.2 ms);
- the time constants of the attitude and velocity errors (default 10 s);
- the start value of the gyro and accelerometer bias (0; the walk starts at power on).
- the horizon of the bias walk: the 1-sigma growth of the walk in 3600 s equals the bias
  stability (sigma per sqrt(s) = stability / 60); origin: the plan (task 5), no source. The
  datasheet gives a stability, not a horizon;
- the rule that `rate_hz` is `400 / m` for a whole m: a rule of this simulator (ruling R4), no
  source. Only the 400 Hz rate comes from UM005.

Standard gravity 9.80665 m/s^2: the value of the project (`hydrosandbox.sea.spectrum.G_MS2`).
