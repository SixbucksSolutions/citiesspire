# OpenTrafficSim behavior evidence

This is a documentation comparison, with no OpenTrafficSim runs or measured
performance claims. The reference is [OpenTrafficSim v1.8.1](https://github.com/averbraeck/opentrafficsim/releases/tag/v1.8.1),
commit [8136fb3bfa97ac6fb75bcd9ff44a0d8f9601a8f9](https://github.com/averbraeck/opentrafficsim/commit/8136fb3bfa97ac6fb75bcd9ff44a0d8f9601a8f9).
All technical links below pin that tag.

Credit belongs to Delft University of Technology and contributors Hans van Lint,
Alexander Verbraeck, Peter Knoppers and Wouter Schakel, as identified in the
[release README](https://github.com/averbraeck/opentrafficsim/blob/v1.8.1/README.md).
The [release license](https://github.com/averbraeck/opentrafficsim/blob/v1.8.1/LICENSE)
is BSD 3-Clause, copyright Delft University of Technology. Redistribution requires
preserving its notices and disclaimer, with no endorsement implied. This review
imports no source, assets or dependencies and makes no upstream modifications.

- **Zipper from rest and gap acceptance.** The default LMRS uses mandatory and
  voluntary lane-change incentives. Cooperation, synchronization and gap acceptance
  are replaceable behaviors. Documented defaults are passive cooperation and
  synchronization, with informed gap acceptance. This establishes configurable
  merging behavior. Alternation from a stopped queue remains an open question.
  Zero-speed completion and zipper fairness remain untested. Record chosen
  behaviors and parameters before comparing minimum gaps.
  [LMRS manual](https://github.com/averbraeck/opentrafficsim/blob/v1.8.1/docs/06-behavior/lane-change.md)

- **Braking during lateral motion.** Operational plans combine a spatial path,
  initial speed and acceleration segments. A simple plan can specify acceleration
  together with lane-change direction. Thus the movement model represents
  lane changes. Whether a particular
  maneuver stops, stretches or replans under braking requires a configured run.
  [Operational plans](https://github.com/averbraeck/opentrafficsim/blob/v1.8.1/docs/06-behavior/tactical-planner.md#operational-plan)

- **Occupied lanes versus rendering.** The lane model permits simultaneous
  registration in multiple lanes and tracks occupancy separately from animation
  geometry. Its package contract describes front registration and rear removal,
  but does not establish exact lateral reservation timing for this scenario.
  [Network contract](https://github.com/averbraeck/opentrafficsim/blob/v1.8.1/ots-road/src/main/java/org/opentrafficsim/road/network/package-info.java)

- **Yielding and full exits.** Conflict behavior considers priority, other traffic
  and predicted conflict entry/exit events. A downstream stopped-traffic heuristic
  can leave conflicts clear even with priority. This is not proof that every turn
  into a full exit is prevented.
  [Intersection behavior](https://github.com/averbraeck/opentrafficsim/blob/v1.8.1/docs/06-behavior/tactical-planner.md#intersection-behavior)

- **Turn connections.** Lane connectivity depends on endpoint geometry and
  tolerances. Lane types govern allowed vehicle types/directions, while stripes
  determine legal lateral changes. Explicitly configure turn connections and
  route restrictions before comparing missed turns or junction clearance.
  [Lane network](https://github.com/averbraeck/opentrafficsim/blob/v1.8.1/docs/03-network/lane-level.md)
