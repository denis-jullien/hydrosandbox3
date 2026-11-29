"""The Starlette app of one session: the built page at `/` and the websocket at `/ws`."""

from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import HTMLResponse
from starlette.routing import BaseRoute, Mount, Route, WebSocketRoute
from starlette.staticfiles import StaticFiles
from starlette.websockets import WebSocket, WebSocketDisconnect

import hydrosandbox as hs
from hydrosandbox.errors import InvalidCraft
from hydrosandbox_studio.protocol import PROTOCOL, refusal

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

KINDS = {".yaml": "yaml", ".yml": "yaml", ".csv": "csv"}
"""The kind of a file of the session, by its suffix. The session sends only these files."""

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


def app(top: Path, page: Path | None = None, kept: Path | None = None) -> Starlette:
    """The app of the session of the top file `top`.

    `page` is the folder of the built page (None: `page_folder()`). A folder with no
    `index.html` is no built page: `/` then gives a page that says how to build it. `kept` is
    the folder of the kept results (None: `build/<stem of the top file>/kept/` beside the top
    file); the app only stores it in `state.kept`. The origins of the variable
    `HYDROSANDBOX_STUDIO_ORIGINS` are read here (`origin_allowed`).
    """
    top = Path(top).resolve()
    folder = page_folder() if page is None else page
    more = frozenset(each.strip().rstrip("/")
                     for each in os.environ.get(ORIGINS_VARIABLE, "").split(",") if each.strip())
    start = time.monotonic()

    async def session(websocket: WebSocket) -> None:
        if not origin_allowed(websocket.headers.get("origin"), websocket.headers.get("host"),
                              more):
            await websocket.close(code=POLICY_VIOLATION)  # before accept: no message
            return
        await websocket.accept()
        try:
            first = await websocket.receive()
            if first["type"] == "websocket.disconnect":
                return
            reason = refusal(first.get("text"))
            message: dict[str, Any] | None = None
            if reason is None:
                try:
                    message = await run_in_threadpool(session_message, top)
                except NotReadable as error:
                    reason = str(error)
            if message is None:
                await websocket.send_json(
                    {"type": "refused", "message": reason, "t_s": time.monotonic() - start})
                await websocket.close()
                return
            await websocket.send_json({**message, "t_s": time.monotonic() - start})
            # The messages of a session come in a later step: until then, read and drop them.
            while (await websocket.receive())["type"] != "websocket.disconnect":
                pass
        except WebSocketDisconnect:
            return

    routes: list[BaseRoute] = [WebSocketRoute("/ws", session)]
    if folder is not None and (folder / "index.html").is_file():
        routes.append(Mount("/", StaticFiles(directory=folder, html=True)))
    else:
        routes.append(Route("/", no_page))
    application = Starlette(routes=routes)
    application.state.top = top
    application.state.kept = top.parent / "build" / top.stem / "kept" if kept is None else kept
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


class NotReadable(Exception):
    """A file of the session cannot be read. The text of the error names the file."""


def session_message(top: Path) -> dict[str, Any]:
    """The `session` message of the top file `top` (resolved), with no `t_s`: the top file
    and each YAML and CSV file that the craft reads, as paths from the folder of the top file,
    with its text.

    It raises `NotReadable` when `hs.craft.read` cannot read the top file (`InvalidCraft`: the
    file does not exist, cannot be read or is not text), or when a file of the craft cannot be
    read (`OSError`) or is not UTF-8 text (`UnicodeDecodeError`) at the time of this read. A
    text error of the craft (a YAML syntax error, a missing piece) is not raised.
    """
    folder = top.parent
    try:
        listed = hs.craft.read(top).files
    except InvalidCraft as error:
        errors = error.data.get("errors")
        reason = errors[0]["message"] if isinstance(errors, list) and errors else error.message
        raise NotReadable(f"the top file {top} cannot be read: {reason}") from error
    files: list[dict[str, str]] = []
    for path in listed:
        if path.suffix.lower() not in KINDS:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except OSError as error:
            raise NotReadable(f"the file {path} cannot be read ({error.strerror})") from error
        except UnicodeDecodeError as error:
            raise NotReadable(f"the file {path} is not UTF-8 text") from error
        files.append({"path": Path(os.path.relpath(path, folder)).as_posix(), "text": text,
                      "kind": KINDS[path.suffix.lower()]})
    return {"type": "session", "protocol": PROTOCOL, "top": top.name, "folder": str(folder),
            "files": files}
