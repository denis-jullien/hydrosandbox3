"""The language server of a craft file (`python -m hydrosandbox_studio.lsp`, or `hs lsp`).

It is a front of the studio server of the craft file: it loads no craft. It reads and writes
the Language Server Protocol on its standard streams (`wire`). For each craft file that the
editor opens (`lines.is_craft_file`), it attaches to the studio server of that file as a client
with the role `editor` (`link.Link`; it starts a server with no window when none runs). From the
messages of that server it gives the editor the findings on their lines, the hover of a thing,
the outline and the line `Open the studio` (`findings`). From the cursor of the editor it tells
the studio which things to select, and a pick in the studio shows its line in the editor
(`server.Server`). Each answer is of the saved text that the studio server read, or there is no
answer.

The package imports the standard library, `websockets`, `hydrosandbox_studio.registry` and
`hydrosandbox_studio.protocol`: no module of the core, no numpy, no Starlette, no uvicorn.
"""
