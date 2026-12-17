"""The Starlette app of one session: the built page at `/` and the websocket at `/ws`."""

from __future__ import annotations

import contextlib
import json
import logging
import os
import time
from collections.abc import AsyncIterator, Callable
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import anyio
from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.requests import Request
from starlette.responses import HTMLResponse
from starlette.routing import BaseRoute, Mount, Route, WebSocketRoute
from starlette.staticfiles import StaticFiles
from starlette.types import ASGIApp, Receive, Scope
from starlette.types import Send as ASGISend
from starlette.websockets import WebSocket, WebSocketDisconnect

from hydrosandbox_studio import session as session_module
from hydrosandbox_studio.protocol import (
    RELAYED,
    TAP_LINKED,
    TapFrames,
    page_message,
    refusal,
    role,
)
from hydrosandbox_studio.session import Session
from hydrosandbox_studio.worker import DEFAULT_LIMIT, LOAD_LIMIT_S

PAGE_VARIABLE = "HYDROSANDBOX_STUDIO_PAGE"
"""The environment variable that names the folder of the built page."""

ORIGINS_VARIABLE = "HYDROSANDBOX_STUDIO_ORIGINS"
"""The environment variable with more origins that can open a session, as a comma list (for
example the dev server of the page). Empty by default."""

LOOP_HOSTS = ("127.0.0.1", "localhost")
"""The hosts of an origin that can open a session."""

DEFAULT_PORTS = {"http": 80, "https": 443}
"""The port of an origin or of a `Host` header with no port, by the scheme of the origin."""

POLICY_VIOLATION = 1008
"""The close code of a websocket whose origin is refused."""

INTERNAL_ERROR = 1011
"""The close code of a websocket on which a send failed or did not end."""

CLOSE_S = 2.0
"""The longest wait for the close of the link of a client that does not read."""

LOG = logging.getLogger("hydrosandbox_studio.app")
"""The log of the server."""

NO_PAGE = """<!doctype html>
<html lang="en">
<head><meta charset="utf-8"><title>hydrosandbox studio: no page</title></head>
<body style="font: 16px sans-serif; color: #111; background: #fff; margin: 2em">
<h1>The page of the studio is not built</h1>
<p>The server runs, but it did not find the built page.</p>
<p>Build the page with this command, then load this address again:</p>
<pre style="font-size: 16px">pixi run -e studio build-page</pre>
</body>
</html>
"""


def page_folder() -> Path | None:
    """The folder of the built page: the variable `HYDROSANDBOX_STUDIO_PAGE`, else
    `studio/web/build` beside the package. None when the folder has no `index.html`."""
    named = os.environ.get(PAGE_VARIABLE)
    folder = Path(named) if named else Path(__file__).resolve().parents[2] / "web" / "build"
    return folder if (folder / "index.html").is_file() else None


def app(craft_file: Path, page: Path | None = None, *, kept: Path | None = None,
        memory_limit_bytes: int = DEFAULT_LIMIT, load_limit_s: float = LOAD_LIMIT_S,
        entry: str = "hydrosandbox_studio.maker:serve", alone_s: float | None = None,
        on_alone: Callable[[], None] | None = None) -> Starlette:
    """The app of the session of the craft file `craft_file` (`Session`, with the keywords
    `kept`, `memory_limit_bytes`, `load_limit_s`, `entry`, `alone_s` and `on_alone`;
    `app.state.session`).

    `page` is the folder of the built page (None: `page_folder()`). A folder with no
    `index.html` is no built page: `/` then gives a page that says how to build it. The
    origins of the variable `HYDROSANDBOX_STUDIO_ORIGINS` are read here (`origin_allowed`).
    The lifespan of the app runs the session (`Session.run`: the worker process, the watch of
    the files) and ends the worker process at its end. With no lifespan (a test client that is
    not used as a context manager) no worker runs, and an `open` waits.
    """
    folder = page_folder() if page is None else page
    more = frozenset(each.strip().rstrip("/")
                     for each in os.environ.get(ORIGINS_VARIABLE, "").split(",") if each.strip())
    one = Session(craft_file, kept=kept, memory_limit_bytes=memory_limit_bytes,
                  load_limit_s=load_limit_s, entry=entry, alone_s=alone_s, on_alone=on_alone)

    async def connect(websocket: WebSocket) -> None:
        if not origin_allowed(websocket.headers.get("origin"), websocket.headers.get("host"),
                              more):
            await websocket.close(code=POLICY_VIOLATION)  # before accept: no message
            return
        await websocket.accept()
        writing = anyio.Lock()

        async def send(message: dict[str, Any], frames: list[bytes]) -> None:
            # Two tasks send on this link: the session (the messages of the craft) and the send
            # task of the queue of the client (the live messages, `serve`). A message and its
            # binary frames go as one unit under the lock of the link. A send that fails closes
            # the link: the page then says so and connects again. A link that stays open after
            # a failed send gets no more messages. A send that is cancelled (its time limit)
            # can stop inside a unit: the session then forgets the client and closes the link.
            try:
                async with writing:
                    await websocket.send_text(json.dumps(message, allow_nan=False))
                    for frame in frames:
                        await websocket.send_bytes(frame)
            except Exception:
                with contextlib.suppress(Exception):
                    await websocket.close(code=INTERNAL_ERROR)
                raise

        try:
            first = await websocket.receive()
            if first["type"] == "websocket.disconnect":
                return
            reason = refusal(first.get("text"))
            if reason is not None:
                await send({"type": "refused", "message": reason,
                            "t_s": time.monotonic() - one.start}, [])
                await websocket.close()
                return
            kind = role(first["text"])
            forgotten = anyio.Event()
            try:
                linked = await one.open(send, kind, forget=forgotten.set)
            except TimeoutError:  # a client that does not read: no traceback in the log
                LOG.warning("a client (%s) did not read its first messages in %g s: its link "
                            "is closed", kind, session_module.send_limit_s(kind))
                await close_late(websocket)
                return
            if not linked:  # a second tap
                await send({"type": "refused", "message": TAP_LINKED,
                            "t_s": time.monotonic() - one.start}, [])
                await websocket.close()
                return
            joined = TapFrames()
            async with anyio.create_task_group() as group:

                async def end_when_forgotten() -> None:
                    await forgotten.wait()
                    group.cancel_scope.cancel()

                group.start_soon(end_when_forgotten)
                group.start_soon(one.serve, send)  # the live queue of a page or of the tap
                while (message := await websocket.receive())["type"] != "websocket.disconnect":
                    if kind == "tap":  # a tap sends only the messages of LIVE_TYPES
                        whole = joined.take(message.get("text"), message.get("bytes"))
                        if whole is not None:
                            one.live_take(*whole)
                        continue
                    found = page_message(message.get("text"), kind)
                    if found is not None and found["type"] in RELAYED:
                        await one.relay(found, kind)
                    elif found is not None and found["type"] == "live_command":
                        one.live_command(send, found)
                    elif found is not None:
                        one.receive(found, kind)
                group.cancel_scope.cancel()
            if forgotten.is_set():
                await close_late(websocket)
        except WebSocketDisconnect:
            return
        finally:
            one.close(send)

    routes: list[BaseRoute] = [WebSocketRoute("/ws", connect)]
    if folder is not None and (folder / "index.html").is_file():
        routes.append(Mount("/", StaticFiles(directory=folder, html=True)))
    else:
        routes.append(Route("/", no_page))

    @contextlib.asynccontextmanager
    async def lifespan(_: Starlette) -> AsyncIterator[None]:
        # The session runs while the server runs; at its end the worker process ends
        # (`Session.run`), also after Ctrl-C.
        async with anyio.create_task_group() as group:
            group.start_soon(one.run)
            yield
            group.cancel_scope.cancel()

    application = Starlette(routes=routes, lifespan=lifespan,
                            middleware=[Middleware(Touch, session=one)])
    application.state.session = one
    return application


class Touch:
    """Each HTTP request (the page and its files) starts the alone clock of the session again
    (`Session.touch`): a server does not end alone between the load of a page and its link."""

    def __init__(self, app: ASGIApp, session: Session) -> None:
        self.app = app
        self.session = session

    async def __call__(self, scope: Scope, receive: Receive, send: ASGISend) -> None:
        if scope["type"] == "http":
            self.session.touch()
        await self.app(scope, receive, send)


async def close_late(websocket: WebSocket) -> None:
    """Close the link of a client that the session forgot (it did not read). The close waits at
    most `CLOSE_S`: a client that does not read can block it; then uvicorn closes the socket
    when the client reads again or its process ends."""
    with anyio.move_on_after(CLOSE_S), contextlib.suppress(Exception):
        await websocket.close(code=INTERNAL_ERROR)


def origin_allowed(origin: str | None, host: str | None, more: frozenset[str]) -> bool:
    """True when a websocket with the `Origin` header `origin` and the `Host` header `host` can
    open a session.

    No `Origin` header (a test client, a script): yes. An origin of `more` (with no `/` at the
    end): yes. Else the host and the port of the origin must be those of `host`, and the host
    must be `127.0.0.1` or `localhost`. So a page of another site, or of another port of this
    machine, cannot read the files of the craft.
    """
    if origin is None:
        return True
    if origin.rstrip("/") in more:
        return True
    parts = urlsplit(origin)
    if parts.scheme not in DEFAULT_PORTS or parts.hostname not in LOOP_HOSTS or host is None:
        return False
    request = urlsplit(f"//{host}")
    try:
        default = DEFAULT_PORTS[parts.scheme]
        return ((parts.hostname, parts.port or default)
                == (request.hostname, request.port or default))
    except ValueError:  # a port that is not a number
        return False


async def no_page(request: Request) -> HTMLResponse:
    """The page that says that the page is not built and how to build it."""
    return HTMLResponse(NO_PAGE)
