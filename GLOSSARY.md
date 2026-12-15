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
