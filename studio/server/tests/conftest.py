import re

HTTPX_MESSAGE = ("Using `httpx` with `starlette.testclient` is deprecated; install `httpx2` "
                 "instead.")


def pytest_configure(config):
    # Starlette 1.10.0 asks for httpx2 in place of httpx for its test client. The choice of the
    # package is an open question for the owner. This filter ignores that one warning only.
    config.addinivalue_line(
        "filterwarnings",
        f"ignore:{re.escape(HTTPX_MESSAGE)}:starlette.exceptions.StarletteDeprecationWarning")
