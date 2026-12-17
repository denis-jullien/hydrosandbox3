"""The ROS-free logic of the tap: the process that reads the topics of a running plant and
sends thinned, posed messages to the studio server (design 6.2 of the live desk,
`docs/superpowers/specs/2026-12-16-studio-live-design.md`).

- `state`: the states of the link (design 8.2).
- `thin`: the pose gate, the batches of the plot channels and the count of lost steps (6.3).
- `posing`: the frames of the craft file at the angles of the plant, the calm-water plane, the
  match of the two crafts (6.2, 7.1, 8.3).
- `core`: the class `Tap` (plain records in, protocol messages out) and `PlantSource` (the
  topics, their QoS and the services of the plant).

Only the tap process imports this package (`ros/src/hs_studio/hs_studio/tap_node.py`). The
server process never imports it: `posing` and `core` import the core (`hydrosandbox`) and numpy.
No module here imports `rclpy`, `warp` or `hydrosandbox.solver.device`.
"""
