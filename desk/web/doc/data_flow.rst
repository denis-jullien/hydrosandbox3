=========
Data Flow
=========

Telemetry Pipeline
==================

.. tikz:: Telemetry pipeline — ROS2 topics to UI components
   :libs: shapes,arrows,positioning,fit,backgrounds,calc,shadows
   :align: center
   :xscale: 75

   \tikzset{
       mod/.style = {draw, rectangle, rounded corners, minimum height=1.8em,
                     minimum width=5em, align=center, fill=white, thick,
                     drop shadow, font=\small},
       grp/.style = {draw, dashed, inner sep=0.6em, rounded corners, fill=gray!5},
       data/.style = {thick, ->, >=latex}
   }

   % ROS2 topics
   \node [mod, fill=blue!10] (t1) {/fcs/pose};
   \node [mod, fill=blue!10, below=0.3cm of t1] (t2) {/fcs/servos/joint\_states};
   \node [mod, fill=blue!10, below=0.3cm of t2] (t3) {/fcs/radar/port};
   \node [mod, fill=blue!10, below=0.3cm of t3] (t4) {/vesc/joint\_states};
   \node [mod, fill=blue!10, below=0.3cm of t4] (t5) {/hitec/joint\_states};
   \node [mod, fill=blue!10, below=0.3cm of t5] (p) {Parameter values};

   % Decoders
   \node [mod, fill=yellow!15, right=2.5cm of t1, yshift=-0.2cm] (d1) {PoseStamped};
   \node [mod, fill=yellow!15, below=0.3cm of d1] (d2) {JointState};
   \node [mod, fill=yellow!15, below=0.3cm of d2] (d3) {Range};
   \node [mod, fill=yellow!15, below=0.3cm of d3] (d4) {Float32};
   \node [mod, fill=yellow!15, below=0.3cm of d4] (d5) {DiagnosticArray};

   % Store
   \node [mod, fill=green!10, right=2.5cm of d2] (data) {data:\\Map<string, number[]>};
   \node [mod, fill=green!10, below=0.5cm of data] (curr) {current:\\Record<string, number>};

   % Components
   \node [mod, fill=orange!15, right=2.5cm of data] (charts) {uPlot Charts};
   \node [mod, fill=orange!15, below=0.4cm of charts] (stats) {Stat Cards};
   \node [mod, fill=orange!15, below=0.4cm of stats] (boat) {3D Boat Model};

   % Connections
   \draw [data] (t1) -- (d1);
   \draw [data] (t2) -- (d2);
   \draw [data] (t3.east) -- ++(0.5,0) |- (d3.west);
   \draw [data] (t4.east) -- ++(0.5,0) |- (d4.west);
   \draw [data] (t5.east) -- ++(0.5,0) |- (d5.west);

   \draw [data] (d1.east) -- ++(0.5,0) |- (data.west);
   \draw [data] (d3.east) -- ++(0.5,0) |- (data.west);
   \draw [data] (d2.east) -- ++(0.5,0) |- (curr.west);
   \draw [data] (d5.east) -- ++(0.5,0) |- (curr.west);
   \draw [data] (p.east) -- ++(2,0) |- (curr.west);

   \draw [data] (data) -- (charts);
   \draw [data] (curr) -- (stats);
   \draw [data] (curr.east) -- ++(0.5,0) |- (boat.west);

   % Groups
   \begin{scope}[on background layer]
       \node [grp, fit=(t1) (t2) (t3) (t4) (t5) (p),
              label=above:\textbf{ROS\,2 (via Foxglove WS)}] {};
       \node [grp, fit=(d1) (d2) (d3) (d4) (d5),
              label=above:\textbf{Message Decoders}] {};
       \node [grp, fit=(data) (curr),
              label=above:\textbf{telemetry store}] {};
       \node [grp, fit=(charts) (stats) (boat),
              label=above:\textbf{Components}] {};
   \end{scope}

Message Decoders
================

Each ROS2 message type has a dedicated decoder that extracts named fields:

.. list-table::
   :header-rows: 1
   :widths: 25 30 45

   * - Message Type
     - Source Topics
     - Extracted Fields
   * - PoseStamped
     - ``/fcs/pose``, ``/fcs/cmd_pose``
     - ``pose_x``, ``pose_y``, ``pose_z``, ``pose_roll``, ``pose_pitch``, ``pose_yaw``
   * - TwistStamped
     - ``/fcs/velocity``
     - ``velocity_linear_x/y/z``, ``velocity_angular_x/y/z``
   * - WrenchStamped
     - ``/fcs/wrench``, ``/fcs/cmd_wrench``
     - ``wrench_force_x/y/z``, ``wrench_torque_x/y/z``
   * - Range
     - ``/fcs/radar/*``
     - ``radar_port_range``, ``radar_stbd_range``
   * - JointState
     - ``/fcs/servos/*``, ``/vesc/*``, ``/hitec/*``
     - ``{prefix}_position_{name}``, ``{prefix}_effort_{name}``
   * - NavSatFix
     - ``/fcs/navsat``
     - ``navsat_latitude``, ``navsat_longitude``, ``navsat_status``
   * - DiagnosticArray
     - ``*/diagnostics``
     - ``diagnostics_{device}_online`` (0 or 1)
   * - Float32
     - ``/vesc/*/voltage``, ``/vesc/*/temperature``
     - Direct value

The primary trigger topic is ``/fcs/pose`` — each received pose message
commits a new row to the time series data.

Parameter Management
====================

.. mermaid::

   sequenceDiagram
       participant GUI as Web GUI
       participant FOX as Foxglove WS
       participant ROS as fcs_canopen

       GUI->>FOX: Call describe_parameters service
       FOX->>ROS: Service request
       ROS-->>FOX: Parameter descriptors (names, types, ranges)
       FOX-->>GUI: Build configuration UI

       GUI->>FOX: Subscribe to parameter updates
       loop On parameter change
           ROS-->>FOX: Parameter value update
           FOX-->>GUI: Update sidebar controls
       end

       GUI->>FOX: Set parameter value
       FOX->>ROS: Update parameter
       ROS-->>FOX: Confirmation
       FOX-->>GUI: Reflect new value

Parameters are stored as YAML files on the server in ``params/``.
The parameter naming convention is ``obj_0x{index}_{subindex}``,
mapping directly to the CANopen object dictionary.
