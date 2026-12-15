"""The ament_python package of the plant node, the M7 stand-in node and the trim controller (the
form of the old node of the `ros-sim` branch of fcs-sandbox2). `ros2 run hs_plant plant --ros-args
-p run:=<run file>` starts the plant node; `ros2 launch hs_plant loop.launch.py run:=<run file>`
starts the three nodes."""

from setuptools import find_packages, setup

setup(
    name="hs_plant", version="0.1.0", packages=find_packages(),
    data_files=[
        ("share/ament_index/resource_index/packages", ["resource/hs_plant"]),
        ("share/hs_plant", ["package.xml"]),
        ("share/hs_plant/launch", ["launch/loop.launch.py"]),
    ],
    install_requires=["setuptools"], zip_safe=True,
    maintainer="Denis", maintainer_email="7610482+denis-jullien@users.noreply.github.com",
    description="The plant node, the M7 stand-in node and the trim controller of hydrosandbox3",
    license="Not stated",
    entry_points={"console_scripts": [
        "plant = hs_plant.plant_node:main",
        "standin = hs_plant.standin_node:main",
        "trim_controller = hs_plant.trim_controller:main",
    ]},
)
