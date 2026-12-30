"""The launch file of the desk (`hs_scene` `desk.launch.py`): the launch ends when the scene node
or the bridge ends (ruling R-T12a of the live desk, Task 12). No process is started: the test
performs the opaque function of the launch file and reads the event handlers it gives."""

import importlib.util
from pathlib import Path

from launch import LaunchContext
from launch.actions import OpaqueFunction, RegisterEventHandler, Shutdown
from launch.event_handlers import OnProcessExit
from launch.events.process import ProcessExited
from launch_ros.actions import Node

LAUNCH = Path(__file__).resolve().parents[1] / "src" / "hs_scene" / "launch" / "desk.launch.py"


def _actions() -> list:
    spec = importlib.util.spec_from_file_location("desk_launch", LAUNCH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    description = module.generate_launch_description()
    context = LaunchContext()
    # one URI: the launch file does not load the craft for the asset list
    context.launch_configurations.update({"craft": "/w/craft.py", "assets": "file:///w/a.stl"})
    for entity in description.entities:
        if not isinstance(entity, OpaqueFunction):
            entity.visit(context)  # the arguments and their defaults
    [opaque] = [e for e in description.entities if isinstance(e, OpaqueFunction)]
    return list(opaque.execute(context) or [])


class _Exited(ProcessExited):
    """The exit event of the process of `node` (no process: only `action` is read)."""

    def __init__(self, node: Node) -> None:
        self._node = node

    @property
    def action(self) -> Node:  # type: ignore[override]
        return self._node


def test_the_launch_ends_when_the_scene_node_or_the_bridge_ends():
    actions = _actions()
    nodes = [a for a in actions if isinstance(a, Node)]
    handlers = [a for a in actions if isinstance(a, RegisterEventHandler)]
    assert [n.node_executable for n in nodes] == ["scene", "foxglove_bridge", "sea"]
    assert len(handlers) == 2  # the desk stays when the sea node ends
    for node, handler in zip(nodes[:2], handlers, strict=True):
        event = handler.event_handler
        assert isinstance(event, OnProcessExit)
        assert event.matches(_Exited(node))
        assert not event.matches(_Exited(next(n for n in nodes if n is not node)))
        _, [shutdown] = event.describe()
        assert isinstance(shutdown, Shutdown)
