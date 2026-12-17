"""The ament_python package of the tap of the studio live desk (studio live design 6.2).
`ros2 run hs_studio tap --ros-args -p craft:=<craft file>` starts the tap node `hs_studio_tap`."""

from setuptools import find_packages, setup

setup(
    name="hs_studio", version="0.1.0", packages=find_packages(),
    data_files=[
        ("share/ament_index/resource_index/packages", ["resource/hs_studio"]),
        ("share/hs_studio", ["package.xml"]),
    ],
    install_requires=["setuptools"], zip_safe=True,
    maintainer="Denis", maintainer_email="7610482+denis-jullien@users.noreply.github.com",
    description="The tap of the studio live desk of hydrosandbox3",
    license="Not stated",
    entry_points={"console_scripts": [
        "tap = hs_studio.tap_node:main",
    ]},
)
