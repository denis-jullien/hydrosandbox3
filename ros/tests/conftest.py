# ros/tests/conftest.py
"""Settings of the ROS tests (`pixi run -e ros test-ros`)."""


def pytest_configure(config):
    # The generated message modules import rosidl_parser, which imports lark; lark imports the
    # modules sre_parse and sre_constants, which Python 3.14 marks as deprecated. Not our code.
    config.addinivalue_line(
        "filterwarnings",
        r"ignore:module 'sre_(parse|constants)' is deprecated:DeprecationWarning:lark\.utils")
