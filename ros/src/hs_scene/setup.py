"""The ament_python package of the scene of a craft for the web desk (live desk design 6.1).
`hs_scene.build` makes the scene from a craft file with the core and no ROS package;
`hs_scene.convert` makes the ROS messages."""

from setuptools import find_packages, setup

setup(
    name="hs_scene", version="0.1.0", packages=find_packages(),
    data_files=[
        ("share/ament_index/resource_index/packages", ["resource/hs_scene"]),
        ("share/hs_scene", ["package.xml"]),
    ],
    install_requires=["setuptools"], zip_safe=True,
    maintainer="Denis", maintainer_email="7610482+denis-jullien@users.noreply.github.com",
    description="The scene of a craft for the web desk of hydrosandbox3",
    license="Not stated",
)
