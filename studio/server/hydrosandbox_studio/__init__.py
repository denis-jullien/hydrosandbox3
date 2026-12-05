"""The local server of the hydrosandbox studio: it serves the built page and one session of a
craft file on `http://127.0.0.1:<port>`. The server process imports no module of the core
(`hydrosandbox`) and no numpy: a worker process loads the craft file and makes each message of
a picture. The core does not import this package. Start it with `python -m hydrosandbox_studio
<craft.py>` in the environment `studio` of pixi."""
