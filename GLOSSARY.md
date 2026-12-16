# hydrosandbox

The simulator of a foiling craft: the flow on the foils, the loads on the body, and the motion
of the craft in calm water or in a sea.

## Language

### The water

**Water of a step**:
What the water is at one flow step: where its surface is and how it moves. It is calm water
or a gust (each with a plane or with no plane), or a sea step.
_Avoid_: environment, ambient, onset (the onset is the flow velocity at a point)

**Plane**:
The flat surface of the water at one flow step, given relative to the body. In calm water it is
the calm surface; in a sea it is the plane fitted to the waves at the craft.
_Avoid_: pose (the pose is the form in which a plane is given), surface (the free surface is the
physical effect)

**Sea step**:
The sea at one flow step: the sea, the place and attitude of the body at the time of the step,
and the plane of that step.
_Avoid_: wave step, sea state (a sea state is the statistics of a sea)

**Gust**:
A given velocity of the water at each point, with no wave on the surface. A step has a gust or a
sea step, not the two.
_Avoid_: wind, current

### The craft

**Moving panel**:
A span range of a foil that turns as one piece about a pivot line.
_Avoid_: flap (a flap turns only the part of the chord behind its hinge), all-moving tail

### The health of a result

**Health line**:
One statement about the validity of a result: a limit of the model that the result is outside
of, a value that was replaced or limited, or a fault.
_Avoid_: warning, error, message, log line

**Kind**:
What a health line says, without its values: each kind has one name and one form of words.
_Avoid_: code, type, category, level

**Subject**:
What a health line is about: the part, the strips, the section or the command. Some kinds have
no subject.

**Condition**:
A kind with its subject and its origin, and if the line comes from the start-state solve of a
march. Two lines with the same condition say the same thing about the same subject, with values
that can differ from step to step.

**Origin**:
When a health line is made. A **build note** is made one time when the simulator is built. Most
build notes are true for each result. Some build notes state a limit of one type of run or of
one engine, and only the results of that type get them. A **run line** is made one time for a
case, a march, a trim or a linear model. A **step line** is made at one step.
_Avoid_: source (a source is a paper), scope

**Fault**:
A kind that says that a step or a solve gave no valid result (the step was not made, or its
loads are not a number), or that a value is known wrong (a truth check). A fault is a property
of the kind, not an origin, and it is not the same thing as a state with a fault: a call can
refuse a step and leave the state as it was.
_Avoid_: error (an error is raised; a fault is a health line), failure

### The sensors

**Sample**:
One time-stamped reading of one sensor: the time when the sensor read the value, the time when
a reader can have it, the value, and a status that tells if the value is valid. A sample that
is not valid has no value and has a reason. A step gives the samples that become available in
that step, so a late sample comes in a later step.
_Avoid_: measurement (the work of the real sensor), message (the form of a sample on a bus)

**Sensor model**:
The settings of one sensor that are given to the simulator: the part of the craft that the
sensor reads, its rate, its delay, its noise and its other errors. The part tells where the
sensor is; the sensor model tells how it reads. A sensor model is not part of the craft, so it
does not change the identity of the craft.
_Avoid_: sensor (the real unit, or the part), sensor configuration

### The controller loop

**Plant**:
The simulated craft with its sensors, as a controller sees it: it takes a command for the
controls of the craft and gives the samples of its sensors and its true state. One plant flies
one run.
_Avoid_: simulator (the tool that steps the craft), model, vehicle

**Run file**:
A Python file that tells what a plant flies: the craft with its sensor models, the trim at the
start, the sea at the start, the controller period, and the tables between the named values of
the craft and the vectors of the controller contract.
_Avoid_: configuration, launch file (a launch file starts processes), craft file (a craft file
tells what the craft is)

**Controller instant**:
A plant step at which the controller gets a state: step 0 and each step whose count is a whole
number of controller periods.
_Avoid_: controller step, tick (a tick is one period of the M7 processor)

**M7 stand-in**:
The part of the loop that does the work of the M7 processor of the boat between the plant and
the controller: it makes the state of each controller instant, takes the setpoints of the
controller and gives the command to the plant. When the setpoints are stale or not usable, it
gives the fallback command.
_Avoid_: bridge, estimator (the stand-in passes the true state through; an estimator comes
later)

**Fallback command**:
The command that the M7 stand-in gives while it has no usable setpoint: at the start, after the
setpoints stop for longer than the stale limit, and until enough fresh setpoints arrive in a row.
_Avoid_: safe mode, zero command

**Epoch**:
The count of the resets of a run. A reset starts the plant again from the trim with the next
epoch, and a command for another epoch is refused.
_Avoid_: session, run (a run is what a plant flies)

**Lockstep**:
A pacing of the plant: it steps to the next controller instant, then waits for the command that
answers that instant, so that a run gives the same result each time. The other pacing is real
time, where a wall clock paces the steps and no step waits for the controller.
_Avoid_: synchronous mode, simulated time
