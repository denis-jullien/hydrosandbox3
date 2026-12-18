==============
API Reference
==============

The SvelteKit server exposes REST endpoints for operations that require
server-side access (filesystem, systemctl, firmware flashing).

Firmware
========

.. list-table::
   :header-rows: 1
   :widths: 10 40 50

   * - Method
     - Endpoint
     - Description
   * - GET
     - ``/api/firmware/canopen``
     - Get fcs-canopen systemd service status
   * - POST
     - ``/api/firmware/canopen``
     - Start or stop service (body: ``{action: "start"|"stop"}``)
   * - POST
     - ``/api/firmware/upload``
     - Upload ``.bin`` firmware file (multipart)
   * - POST
     - ``/api/firmware/flash``
     - Flash firmware to node (SSE stream with progress events)


Parameters
==========

.. list-table::
   :header-rows: 1
   :widths: 10 40 50

   * - Method
     - Endpoint
     - Description
   * - GET
     - ``/api/params``
     - List saved parameter files (with metadata)
   * - POST
     - ``/api/params``
     - Save current parameters to new YAML file
   * - GET
     - ``/api/params/[filename]``
     - Read parameter file contents
   * - POST
     - ``/api/params/[filename]/load``
     - Load and apply parameters from file
   * - PUT
     - ``/api/params/[filename]/default``
     - Set file as default (loaded at startup)
   * - PATCH
     - ``/api/params/[filename]``
     - Update file metadata (name, description)
   * - DELETE
     - ``/api/params/[filename]``
     - Delete parameter file

Bags (Rosbag)
=============

.. list-table::
   :header-rows: 1
   :widths: 10 40 50

   * - Method
     - Endpoint
     - Description
   * - GET
     - ``/api/bags``
     - List rosbag files (with disk usage info)
   * - GET
     - ``/api/bags/[bagname]``
     - Get bag metadata (size, duration, topics)
   * - GET
     - ``/api/bags/[bagname]/download``
     - Download bag file
   * - DELETE
     - ``/api/bags/[bagname]``
     - Delete bag file

System
======

.. list-table::
   :header-rows: 1
   :widths: 10 40 50

   * - Method
     - Endpoint
     - Description
   * - GET
     - ``/api/system``
     - OS info: hostname, uptime, network, CAN, systemd
   * - GET
     - ``/api/system/journal``
     - Journalctl logs (query: ``?service=fcs-canopen``)

ROS2 Introspection
===================

.. list-table::
   :header-rows: 1
   :widths: 10 40 50

   * - Method
     - Endpoint
     - Description
   * - GET
     - ``/api/ros``
     - ROS2 node/topic/service listing
