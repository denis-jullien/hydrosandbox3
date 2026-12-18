"""The two ROS-free modules of the old tap that the live desk uses again (design D9 and 10.1 of
`docs/superpowers/specs/2026-12-18-live-desk-design.md`). The studio live layer is removed; a
later task of the live desk plan moves these modules and deletes this package.

- `thin`: the pose gate, the batches of the plot channels and the count of lost steps.
- `posing`: the frames of the craft file at the angles of the plant, the calm-water plane, the
  match of the two crafts.

No module here imports `rclpy`, `warp` or `hydrosandbox.solver.device`.
"""
