"""The closed loop (ROS node design 5): the plant node, the M7 stand-in node and the trim
controller, each in its own process, with one run file.

    ros2 launch hs_plant loop.launch.py run:=<run file> [mode:=lockstep] [realtime_factor:=2.0]

Arguments: `run` (the path of the run file; necessary; all three nodes load it), `mode`
(`realtime` or `lockstep`; default `realtime`) and `realtime_factor` (default 1.0) of the plant
node. The launch file starts no zenoh router: start one before it (ros/README.md).
"""

from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node
from launch_ros.parameter_descriptions import ParameterValue


def generate_launch_description() -> LaunchDescription:
    run = ParameterValue(LaunchConfiguration("run"), value_type=str)
    return LaunchDescription([
        DeclareLaunchArgument("run", description="the path of the run file"),
        DeclareLaunchArgument("mode", default_value="realtime",
                              description="the pacing of the plant: realtime or lockstep"),
        DeclareLaunchArgument("realtime_factor", default_value="1.0",
                              description="sim time per wall time of the plant in realtime"),
        Node(package="hs_plant", executable="plant", name="hs_plant", output="screen",
             parameters=[{
                 "run": run,
                 "mode": ParameterValue(LaunchConfiguration("mode"), value_type=str),
                 "realtime_factor": ParameterValue(LaunchConfiguration("realtime_factor"),
                                                   value_type=float),
             }]),
        Node(package="hs_plant", executable="standin", name="hs_m7_standin", output="screen",
             parameters=[{"run": run}]),
        Node(package="hs_plant", executable="trim_controller", name="hs_trim_controller",
             output="screen", parameters=[{"run": run}]),
    ])
