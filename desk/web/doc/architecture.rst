============
Architecture
============

System Context
==============

.. tikz:: System context — Flight Computer and Operator Tablet
   :libs: shapes,arrows,positioning,fit,backgrounds,calc,shadows
   :align: center
   :xscale: 80

   \tikzset{
       mod/.style = {draw, rectangle, rounded corners, minimum height=2em,
                     minimum width=5em, align=center, fill=white, thick,
                     drop shadow, font=\small},
       grp/.style = {draw, dashed, inner sep=0.8em, rounded corners, fill=gray!5},
       data/.style = {thick, ->, >=latex},
       bidir/.style = {thick, <->, >=latex}
   }

   % Flight Computer
   \node [mod, fill=blue!10] (ros) {ROS\,2 Nodes};
   \node [mod, fill=blue!10, right=2cm of ros] (fox) {Foxglove Bridge\\ws://host:8765};
   \node [mod, fill=blue!10, below=1cm of ros] (srv) {SvelteKit Server\\Bun runtime};

   % Operator Tablet
   \node [mod, fill=green!15, right=4cm of fox] (app) {SvelteKit App};
   \node [mod, fill=green!15, below=0.8cm of app, xshift=-1.5cm] (three) {3D Boat View};
   \node [mod, fill=green!15, below=0.8cm of app, xshift=1.5cm] (charts) {Live Charts};

   % Connections
   \draw [data] (ros) -- (fox) node[midway, above, font=\scriptsize] {topics + params};
   \draw [bidir] (fox) -- (app) node[midway, above, font=\scriptsize] {WebSocket CDR};
   \draw [data] (app) -- (three);
   \draw [data] (app) -- (charts);
   \draw [bidir] (app.south west) -- ++(0,-0.5) -| (srv)
       node[pos=0.25, below, font=\scriptsize] {HTTP REST};
   \draw [data] (srv) -- (ros) node[midway, left, font=\scriptsize] {systemctl};

   % Groups
   \begin{scope}[on background layer]
       \node [grp, fit=(ros) (fox) (srv),
              label=above:\textbf{Flight Computer}] {};
       \node [grp, fit=(app) (three) (charts),
              label=above:\textbf{Operator Tablet}] {};
   \end{scope}

The app runs as a SvelteKit server on the flight computer. The browser
connects via WiFi and communicates through two channels:

1. **Foxglove WebSocket** (port 8765) — real-time telemetry, parameters, services
2. **HTTP API** (SvelteKit server) — firmware flash, system info, file management

Connection Flow
===============

.. code-block:: text

   1. Browser loads → layout mounts → telemetry.connect()
   2. rosConnection opens WebSocket to ws://host:8765
   3. Foxglove handshake → receive channel advertisements
   4. Subscribe to /fcs/*, /vesc/*, /hitec/* channels
   5. CDR binary messages → decode → store in telemetry
   6. Fetch parameter descriptors via describe_parameters service
   7. Subscribe to parameter value updates
   8. Page renders with live data + charts

Auto-reconnect with exponential backoff (2s → 4s → 8s → 10s max).
