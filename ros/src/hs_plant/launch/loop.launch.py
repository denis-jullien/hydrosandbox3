"""The plant side of the closed loop (ROS node design 5.2): the plant node, in its own process.

    ros2 launch hs_plant loop.launch.py run:=<run file> [mode:=lockstep] [realtime_factor:=2.0]
        [ventilation:=on] [cavitation:=on]

Arguments: `run` (the path of the run file; necessary), `mode` (`realtime` or `lockstep`; default
`realtime`), `realtime_factor` (default 1.0), `ventilation` and `cavitation` (`on` or `off`; with no
value the run file decides) of the plant node. The launch file starts no
controller: the plant waits at step 0 until a controller node writes `/fcs/actuators/command`. It
starts no zenoh router: start one before it (ros/README.md).
"""

from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node
from launch_ros.parameter_descriptions import ParameterValue


def generate_launch_description() -> LaunchDescription:
    return LaunchDescription([
        DeclareLaunchArgument("run", description="the path of the run file"),
        DeclareLaunchArgument("mode", default_value="realtime",
                              description="the pacing of the plant: realtime or lockstep"),
        DeclareLaunchArgument("realtime_factor", default_value="1.0",
                              description="sim time per wall time of the plant in realtime"),
        DeclareLaunchArgument("ventilation", default_value="",
                              description="air on struts and foils: on or off; no value: "
                                          "the run file decides"),
        DeclareLaunchArgument("cavitation", default_value="",
                              description="the cavitation warning: on or off; no value: "
                                          "the run file decides"),
        Node(package="hs_plant", executable="plant", name="hs_plant", output="screen",
             parameters=[{
                 "run": ParameterValue(LaunchConfiguration("run"), value_type=str),
                 "mode": ParameterValue(LaunchConfiguration("mode"), value_type=str),
                 "realtime_factor": ParameterValue(LaunchConfiguration("realtime_factor"),
                                                   value_type=float),
                 "ventilation": ParameterValue(LaunchConfiguration("ventilation"),
                                               value_type=str),
                 "cavitation": ParameterValue(LaunchConfiguration("cavitation"),
                                              value_type=str),
             }]),
    ])
