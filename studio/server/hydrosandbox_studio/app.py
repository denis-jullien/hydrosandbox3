"""The Starlette app of one session: the built page at `/` and the websocket at `/ws`."""

from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Any

from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import HTMLResponse
from starlette.routing import BaseRoute, Mount, Route, WebSocketRoute
from starlette.staticfiles import StaticFiles
from starlette.websockets import WebSocket, WebSocketDisconnect

import hydrosandbox as hs
from hydrosandbox.errors import HsError
from hydrosandbox_studio.protocol import PROTOCOL, refusal

PAGE_VARIABLE = "HYDROSANDBOX_STUDIO_PAGE"
"""The environment variable that names the folder of the built page."""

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
    file); the app only stores it in `state.kept`.
    """
    top = Path(top).resolve()
    folder = page_folder() if page is None else page
    start = time.monotonic()

    async def session(websocket: WebSocket) -> None:
        await websocket.accept()
        try:
            reason = refusal(await websocket.receive_text())
            message: dict[str, Any] | None = None
            if reason is None:
                try:
                    message = await run_in_threadpool(session_message, top)
                except HsError as error:
                    reason = f"the top file cannot be read: {error}"
            if message is None:
                await websocket.send_json(
                    {"type": "refused", "message": reason, "t_s": time.monotonic() - start})
                await websocket.close()
                return
            await websocket.send_json({**message, "t_s": time.monotonic() - start})
            while True:  # the messages of a session come in a later step
                await websocket.receive_text()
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


async def no_page(request: Request) -> HTMLResponse:
    """The page that says that the page is not built and how to build it."""
    return HTMLResponse(NO_PAGE)


def session_message(top: Path) -> dict[str, Any]:
    """The `session` message of the top file `top` (resolved), with no `t_s`: the top file
    and each YAML and CSV file that the craft reads, as paths from the folder of the top file,
    with its text. It raises `HsError` when the top file cannot be read."""
    folder = top.parent
    files = [{"path": Path(os.path.relpath(path, folder)).as_posix(),
              "text": path.read_text(encoding="utf-8"), "kind": KINDS[path.suffix.lower()]}
             for path in hs.craft.read(top).files if path.suffix.lower() in KINDS]
    return {"type": "session", "protocol": PROTOCOL, "top": top.name, "folder": str(folder),
            "files": files}
