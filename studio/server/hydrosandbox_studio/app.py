"""The Starlette app of one session: the built page at `/` and the websocket at `/ws`."""

from __future__ import annotations

import contextlib
import json
import os
import time
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import anyio
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import HTMLResponse
from starlette.routing import BaseRoute, Mount, Route, WebSocketRoute
from starlette.staticfiles import StaticFiles
from starlette.websockets import WebSocket, WebSocketDisconnect

from hydrosandbox.craft.output import KEPT_FOLDER, build_folder
from hydrosandbox_studio.picture import NotReadable
from hydrosandbox_studio.protocol import refusal, stop_of
from hydrosandbox_studio.session import Session
from hydrosandbox_studio.worker import DEFAULT_LIMIT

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
"""The close code of a websocket on which a send failed."""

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


def app(top: Path, page: Path | None = None, kept: Path | None = None,
        memory_limit_bytes: int = DEFAULT_LIMIT) -> Starlette:
    """The app of the session of the top file `top` (`Session`).

    `page` is the folder of the built page (None: `page_folder()`). A folder with no
    `index.html` is no built page: `/` then gives a page that says how to build it. `kept` is
    the folder of the kept results (None: `build/<stem of the top file>/kept/` beside the top
    file, `state.kept`). `memory_limit_bytes` is the memory limit of the worker process. The
    origins of the variable `HYDROSANDBOX_STUDIO_ORIGINS` are read here
    (`origin_allowed`). The lifespan of the app runs the jobs of the session (`Session.run`)
    and ends the worker process at its end; a message `{type: "stop", job}` of the page stops a
    job. With no lifespan (a test client that is not used as a context manager) no job runs.
    """
    top = Path(top).resolve()
    folder = page_folder() if page is None else page
    more = frozenset(each.strip().rstrip("/")
                     for each in os.environ.get(ORIGINS_VARIABLE, "").split(",") if each.strip())
    one = Session(top, kept, memory_limit_bytes)

    async def connect(websocket: WebSocket) -> None:
        if not origin_allowed(websocket.headers.get("origin"), websocket.headers.get("host"),
                              more):
            await websocket.close(code=POLICY_VIOLATION)  # before accept: no message
            return
        await websocket.accept()

        async def send(message: dict[str, Any], frames: list[bytes]) -> None:
            # A send that fails closes the link: the page then says so and connects again. A
            # link that stays open after a failed send gets no more messages.
            try:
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
            if reason is None:
                try:
                    await one.open(send)
                except NotReadable as error:
                    reason = str(error)
            if reason is not None:
                await send({"type": "refused", "message": reason,
                            "t_s": time.monotonic() - one.start}, [])
                await websocket.close()
                return
            while (message := await websocket.receive())["type"] != "websocket.disconnect":
                job = stop_of(message.get("text"))
                if job is not None:
                    one.stop(job)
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
        # The jobs of the session run while the server runs; at its end the worker process
        # ends (`Session.run`), also after Ctrl-C.
        async with anyio.create_task_group() as group:
            group.start_soon(one.run)
            yield
            group.cancel_scope.cancel()

    application = Starlette(routes=routes, lifespan=lifespan)
    application.state.top = top
    application.state.session = one
    application.state.kept = build_folder(top) / KEPT_FOLDER if kept is None else kept
    return application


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
