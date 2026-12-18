==============
Pages & Routes
==============

Dashboard (``/``)
=================

The main telemetry view with real-time data visualization.

**Layout:**

- **Left panel**: 3D boat attitude visualization (Three.js)
- **Header toolbar**: Live mode toggle, time window slider, system status
- **Stats grid**: 6 KPI cards — INS status, speed, height, pitch, roll
- **Chart grid**: Configurable plots (default 7), each with multi-series and
  multi-unit Y-axes
- **Timeline ranger**: Overview chart for time range selection

**Chart features:**

- Multi-unit support (separate Y-axes per unit: deg, m, N, etc.)
- Bands: filled regions between command and actual values
- Zoom: scroll wheel (pivot on cursor)
- Pan: middle-click drag
- All charts synchronized via shared sync key
- Max 6000 data points, buffered per animation frame

**Default plot groups:**

1. Height + speed + radar distances
2. Pitch and roll angles
3. Forces and torques
4. Servo positions (flaps)
5. Rudder positions
6. Propeller RPM and thrust
7. Servo efforts (torque)

Sidebar
-------

The sidebar provides:

- Connection status indicator (ONLINE / PARTIAL / OFFLINE)
- Navigation to all pages
- **Parameter controls**: dynamically built from the CANopen object dictionary
  — each object group is collapsible, each sub-index renders as a slider/input
- Parameter file management (save, load, delete, set default)
- Graph configuration editor (add/remove plots and series)
- Recording controls and bag management

Firmware (``/firmware``)
========================

Firmware update interface for CANopen devices.

- **File upload**: drag-drop ``.bin`` file selector
- **Flash settings**: target node ID, CAN channel, confirmation toggle
- **Progress tracking**: real-time progress bar via Server-Sent Events
- **CANopen service control**: start/stop the fcs-canopen systemd service
- **Flash log**: live event stream showing status, progress, errors, and SWID

ROS2 (``/ros``)
================

ROS2 system introspection dashboard.

- **Device diagnostics**: online/offline indicators per device with reset button
- **Overview**: node, topic, and service counts
- **Nodes explorer**: collapsible list showing topics/services per node
- **Topics table**: all advertised topics with message types
- **Services grid**: all advertised services

System (``/system``)
====================

Host system information.

- **CAN bus status**: interface state, bitrate, frame/error counts
- **Network interfaces**: IP, MAC, state, RX/TX rates
- **systemd services**: status, PID, collapsible journalctl log viewer
