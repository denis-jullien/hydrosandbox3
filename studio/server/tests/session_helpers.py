"""The helpers of the tests of the session (test_session.py, test_session_jobs.py): a running
app on a copy of the small craft, a page and an editor on it, and the conditions of a wait."""

import contextlib

from hydrosandbox_studio.app import app
from hydrosandbox_studio.protocol import PROTOCOL
from hydrosandbox_studio.testing import SMALL, copied, until
from starlette.testclient import TestClient

MASS = 'p.number("mass_kg", 12.0,'
HELD = ["picture", "error", "craft", "tree", "params", "scene", "part", "solve",
        "lattice", "reference", "source", "results", "job"]
"""The order of the held messages for a new page."""
PARTS = ["wing", "strut", "stay", "pod"]
FLAGS = "hydrosandbox_studio.testing:serve_shape_flags"
"""A worker entry whose drawn surface fails or is slow while a flag file exists."""
SLOW = "hydrosandbox_studio.testing:serve_slow"
"""A worker entry whose reference reads are slow (`testing.SLOW_S`)."""


@contextlib.contextmanager
def served(tmp_path, text=None, **options):
    """A running app on a copy of the small craft (with the text `text`), and its craft file.
    The worker process ends with the block, also when a test fails."""
    craft = copied(SMALL, tmp_path)
    if text is not None:
        craft.write_text(text)
    with TestClient(app(craft, page=tmp_path / "no page", **options)) as client:
        yield client, craft


@contextlib.contextmanager
def page(client):
    """An open page: its `open` is sent."""
    with client.websocket_connect("/ws") as ws:
        ws.send_json({"type": "open", "protocol": PROTOCOL})
        yield ws


@contextlib.contextmanager
def opened_editor(client):
    """An open editor: its `open` is sent."""
    with client.websocket_connect("/ws") as ws:
        ws.send_json({"type": "open", "protocol": PROTOCOL, "role": "editor"})
        yield ws


def state(name, number=0):
    """A condition: a `picture` with the state `name` and a number above `number`."""
    return lambda message: (message["type"] == "picture" and message["state"] == name
                            and message["picture"] > number)


def held_to(name):
    """A condition: the `part` named `name` (the last held part of a new page)."""
    return lambda message: message["type"] == "part" and message["name"] == name


def types(messages):
    return [header["type"] for header, _ in messages]


def last(messages, kind):
    return [header for header, _ in messages if header["type"] == kind][-1]


def mass_of(craft):
    texts = [row["text"] for row in craft["things"]["body"]["rows"]]
    return next(float(text.removesuffix(" kg")) for text in texts if text.endswith(" kg"))


def with_mass(text, mass):
    assert text.count(MASS) == 1
    return text.replace(MASS, f'p.number("mass_kg", {mass},')


def first_complete(ws):
    """The messages of a page to its first `complete` (the jobs of the picture ended), and the
    picture number."""
    got = until(ws, state("complete"))
    return got, got[-1][0]["picture"]


def job(name, job_state, number=0):
    """A condition: the job `name` of a picture above `number` in the state `job_state`."""
    return lambda message: (message["type"] == "job" and message["name"] == name
                            and message["state"] == job_state and message["picture"] > number)
