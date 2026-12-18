==================
Build & Deployment
==================

Development
===========

.. code-block:: bash

   npm install
   npm run dev

Opens the dev server with hot reload. By default connects to
``ws://localhost:8765`` (Foxglove bridge).

Production Build
================

.. code-block:: bash

   npm run build

Produces an optimized bundle in ``build/`` using ``svelte-adapter-bun``.

On the Yocto image, the web GUI is managed as a systemd service.

Environment Variables
=====================

.. list-table::
   :header-rows: 1
   :widths: 35 65

   * - Variable
     - Description
   * - ``FCS_SYSTEMD_USER``
     - Set to ``true`` for user-mode systemctl (development)

Connection Configuration
========================

The Foxglove WebSocket URL defaults to ``ws://{window.location.hostname}:8765``.
This means the browser automatically connects to the same host serving the
web GUI, which is the flight computer.

For development with a remote vessel, forward the port:

.. code-block:: bash

   ssh -L 8765:localhost:8765 root@fcs.local
