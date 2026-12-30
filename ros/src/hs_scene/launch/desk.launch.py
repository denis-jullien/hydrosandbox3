"""The live desk on the ROS side (live desk design 6.1, 6.4 and 7.4): the scene node, the sea node
and `foxglove_bridge`, each in its own process.

    ros2 launch hs_scene desk.launch.py craft:=<craft file> [params:=<set name>]
        [bridge_port:=8865] [bridge_address:=127.0.0.1] [assets:=<file URI>,<file URI>]

Arguments:

- `craft`: the path of the craft file (necessary); `params`: the set of its params file
  (default empty; `hs_scene.scene_node`).
- `bridge_port`: the port of the websocket of the bridge. Default 8865: the default URL of the
  page (fcs-webgui `url.ts:6`).
- `bridge_address`: the address that the bridge listens on. Default 127.0.0.1 (no source: this
  machine only, because the bridge lets a client publish, for example actuator commands; give
  0.0.0.0 for a page on another machine).
- `assets`: the file URIs that a client can get through the `assets` capability of the bridge
  (the display meshes, design 7.5), separated by commas. Default empty: the URIs of the display
  meshes of the craft file (`hs.load(craft).craft.display`, the URIs of `SceneDisplay`). The
  bridge 3.6 takes them as the parameter `asset_uri_allowlist`: a list of regular expressions;
  each URI becomes the expression of that URI only. With no URI the list is one expression that
  matches nothing: an empty list does not go through the launch frontend
  (`foxglove_bridge_launch.xml` of the bridge) and the default of the bridge allows `package://`.

When the scene node or the bridge ends, the launch ends (`OnProcessExit` -> `Shutdown`, ruling
R-T12a): so `hs desk` sees its child end and gives one line with the reason, and it does not
serve a page that waits for a node that is gone. When the sea node ends, the desk stays: the page
then has no controls for the sea.

The other parameters of the bridge keep their defaults (the capabilities of the default include
client publish, parameters, services and assets: design 6.4). The launch file starts no zenoh
router: start one before it (ros/README.md). The plant is not started here: start it with
`hs_plant loop.launch.py`.
"""

import re

from launch import LaunchContext, LaunchDescription
from launch.actions import DeclareLaunchArgument, OpaqueFunction, RegisterEventHandler, Shutdown
from launch.event_handlers import OnProcessExit
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node

NEVER = "(?!)"
"""A regular expression that matches no URI."""


def _assets(context: LaunchContext, craft: str, params: str) -> list[str]:
    """The `asset_uri_allowlist` of the bridge (module docstring)."""
    given = LaunchConfiguration("assets").perform(context)
    if given:
        uris = [uri.strip() for uri in given.split(",") if uri.strip()]
    else:
        import hydrosandbox as hs

        loaded = hs.load(craft, params=params or None)
        uris = ["file://" + display.located for display in loaded.craft.display]
    return [f"^{re.escape(uri)}$" for uri in uris] or [NEVER]


def _nodes(context: LaunchContext) -> list[Node | RegisterEventHandler]:
    craft = LaunchConfiguration("craft").perform(context)
    params = LaunchConfiguration("params").perform(context)
    scene = Node(package="hs_scene", executable="scene", name="hs_scene", output="screen",
                 parameters=[{"craft": craft, "params": params}])
    bridge = Node(package="foxglove_bridge", executable="foxglove_bridge", name="foxglove_bridge",
                  output="screen",
                  parameters=[{
                      "port": int(LaunchConfiguration("bridge_port").perform(context)),
                      "address": LaunchConfiguration("bridge_address").perform(context),
                      "asset_uri_allowlist": _assets(context, craft, params),
                  }])
    sea = Node(package="hs_scene", executable="sea", name="hs_sea", output="screen")
    return [scene, bridge, sea, *(_end_with(node, name) for node, name in
                             ((scene, "the scene node hs_scene"), (bridge, "foxglove_bridge")))]


def _end_with(node: Node, name: str) -> RegisterEventHandler:
    """End the launch when `node` ends (module docstring)."""
    return RegisterEventHandler(OnProcessExit(
        target_action=node, on_exit=[Shutdown(reason=f"{name} ended: the desk stops")]))


def generate_launch_description() -> LaunchDescription:
    return LaunchDescription([
        DeclareLaunchArgument("craft", description="the path of the craft file"),
        DeclareLaunchArgument("params", default_value="",
                              description="the set of the params file (empty: the set in use)"),
        DeclareLaunchArgument("bridge_port", default_value="8865",
                              description="the websocket port of foxglove_bridge"),
        DeclareLaunchArgument("bridge_address", default_value="127.0.0.1",
                              description="the address that foxglove_bridge listens on"),
        DeclareLaunchArgument("assets", default_value="",
                              description="file URIs that the bridge serves, separated by "
                                          "commas (empty: the display meshes of the craft)"),
        OpaqueFunction(function=_nodes),
    ])
