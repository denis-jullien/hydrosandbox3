"""The closed loop (ROS node design 5): the plant node, the M7 stand-in node and the trim
controller, each in its own process, with one run file.

    ros2 launch hs_plant loop.launch.py run:=<run file> [mode:=lockstep] [realtime_factor:=2.0]
        [controller:=none|direct]

Arguments: `run` (the path of the run file; necessary; each node loads it), `mode` (`realtime` or
`lockstep`; default `realtime`) and `realtime_factor` (default 1.0) of the plant node, and
`controller` (ROS controller design 5.6): `trim` (default; the trim controller), `none` (no
controller node: a controller of its own process takes its place) or `direct` (the plant node
only: no stand-in and no trim controller; a controller node writes `/fcs/actuators/command`
itself). Any other value of `controller` stops the launch with the reason, before a node
starts. The launch file starts no
zenoh router: start one before it (ros/README.md).
"""

from launch import LaunchContext, LaunchDescription
from launch.actions import DeclareLaunchArgument, OpaqueFunction
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node
from launch_ros.parameter_descriptions import ParameterValue

CONTROLLERS = ("trim", "none", "direct")
"""The values of the argument `controller`."""


def _nodes(context: LaunchContext) -> list[Node]:
    """The nodes of the loop for the value of `controller` (module docstring)."""
    controller = LaunchConfiguration("controller").perform(context)
    if controller not in CONTROLLERS:
        raise ValueError(f"controller={controller!r}: give trim (the trim controller), none "
                         "(no controller node) or direct (the plant node only)")
    run = ParameterValue(LaunchConfiguration("run"), value_type=str)
    nodes = [
        Node(package="hs_plant", executable="plant", name="hs_plant", output="screen",
             parameters=[{
                 "run": run,
                 "mode": ParameterValue(LaunchConfiguration("mode"), value_type=str),
                 "realtime_factor": ParameterValue(LaunchConfiguration("realtime_factor"),
                                                   value_type=float),
             }]),
    ]
    if controller == "direct":
        return nodes
    nodes.append(Node(package="hs_plant", executable="standin", name="hs_m7_standin",
                      output="screen", parameters=[{"run": run}]))
    if controller == "trim":
        nodes.append(Node(package="hs_plant", executable="trim_controller",
                          name="hs_trim_controller", output="screen", parameters=[{"run": run}]))
    return nodes


def generate_launch_description() -> LaunchDescription:
    return LaunchDescription([
        DeclareLaunchArgument("run", description="the path of the run file"),
        DeclareLaunchArgument("mode", default_value="realtime",
                              description="the pacing of the plant: realtime or lockstep"),
        DeclareLaunchArgument("realtime_factor", default_value="1.0",
                              description="sim time per wall time of the plant in realtime"),
        DeclareLaunchArgument("controller", default_value="trim",
                              description="trim (the trim controller), none (no controller "
                                          "node) or direct (the plant node only)"),
        OpaqueFunction(function=_nodes),
    ])
