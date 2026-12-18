"""The scene of a craft for the web desk (live desk design 6.1 and 6.2).

- `build`: the scene of a craft file, made by the core (`SceneData`), and the poses of its
  frames and moving surfaces for a set of angles. It imports no ROS package and no Warp.
- `convert`: the scene and the poses as ROS messages (`CraftScene`, `TransformStamped`).
- `thin`: the pose gate by sim time and wall time, the batches of the plot channels and the
  count of lost steps.

This file imports no module of the package, so `import hs_scene.build` loads no `rclpy`.
"""
