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
