"""The ament_python package of the scene of a craft for the web desk (live desk design 6.1).
`hs_scene.build` makes the scene from a craft file with the core and no ROS package;
`hs_scene.convert` makes the ROS messages. `ros2 run hs_scene scene --ros-args -p craft:=<craft
file>` starts the scene node; `ros2 launch hs_scene desk.launch.py craft:=<craft file>` starts it
with `foxglove_bridge`."""

from setuptools import find_packages, setup

setup(
    name="hs_scene", version="0.1.0", packages=find_packages(),
    data_files=[
        ("share/ament_index/resource_index/packages", ["resource/hs_scene"]),
        ("share/hs_scene", ["package.xml"]),
        ("share/hs_scene/launch", ["launch/desk.launch.py"]),
    ],
    install_requires=["setuptools"], zip_safe=True,
    maintainer="Denis", maintainer_email="7610482+denis-jullien@users.noreply.github.com",
    description="The scene of a craft for the web desk of hydrosandbox3",
    license="Not stated",
    entry_points={"console_scripts": ["scene = hs_scene.scene_node:main",
                                      "sea = hs_scene.sea_node:main"]},
)
