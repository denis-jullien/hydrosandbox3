"""Settings of the tests of hydrosandbox-cfd."""


def pytest_configure(config):
    config.addinivalue_line(
        "markers", "openfoam: the test runs OpenFOAM (tier test-cfd-run, by hand, about 3 min)"
    )
