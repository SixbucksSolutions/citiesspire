# Eclipse SUMO behavior evidence

This documentation comparison uses [SUMO 1.24.0, tag v1_24_0](https://github.com/eclipse-sumo/sumo/tree/v1_24_0). We did not run SUMO or measure its performance. The [release README](https://github.com/eclipse-sumo/sumo/blob/v1_24_0/README.md) warns that the public website follows development, so the links below use tagged documentation.

## Merging, gaps and lateral motion

- A `zipper` junction makes converging lanes react symmetrically. Other junction types give the left lane priority in this case. Whether queues starting from rest alternate without stalls remains untested. See [network rules](https://github.com/eclipse-sumo/sumo/blob/v1_24_0/docs/web/docs/Networks/PlainXML.md#special-cases).
- Default lane changes are instantaneous. Optional `--lanechange.duration` gives constant lateral speed over a configured duration and accounts for maneuver time in decisions. Optional `--lateral-resolution` enables SL2015, continuous lateral positions and width-dependent occupied stripes. A vehicle can occupy its primary lane and a shadow lane. See [lateral models](https://github.com/eclipse-sumo/sumo/blob/v1_24_0/docs/web/docs/Simulation/SublaneModel.md).
- SL2015 follows vehicles on every occupied stripe and supports changing longitudinal gap acceptance during a maneuver. Lateral gap, acceleration, speed and standing-speed parameters are configurable. Braking while moving sideways therefore needs a configured test. A smooth rendered path alone does not establish occupied lanes or safe gaps. See [model details](https://github.com/eclipse-sumo/sumo/blob/v1_24_0/docs/web/docs/Simulation/SublaneModel.md#model-details).

## Junctions and full exits

Minor approaches check conflicts and brake or proceed according to priority. Internal lanes model traversal and waiting inside junctions. Disabling them makes vehicles jump across and prevents junction blocking. Turning speeds depend on radius unless overridden. See [intersection model](https://github.com/eclipse-sumo/sumo/blob/v1_24_0/docs/web/docs/Simulation/Intersections.md).

Lane-to-lane connections define available turns and can be customized. The default no-block heuristic avoids entering when downstream congestion would trap a vehicle. It excludes geometry-like nodes and can be disabled with `keepClear` settings or overridden after waiting. A full-exit comparison must retain these settings and internal links. See [connections](https://github.com/eclipse-sumo/sumo/blob/v1_24_0/docs/web/docs/Networks/PlainXML.md#connection-descriptions) and [blocking rules](https://github.com/eclipse-sumo/sumo/blob/v1_24_0/docs/web/docs/Simulation/Intersections.md#junction-blocking).

## Credit and reuse boundary

Credit Eclipse SUMO's contributors, including Daniel Krajzewicz and Jakob Erdmann, and DLR's Institute of Transportation Systems. See [authors](https://github.com/eclipse-sumo/sumo/blob/v1_24_0/AUTHORS). The release identifies EPL-2.0 and separate dependency terms in its [README](https://github.com/eclipse-sumo/sumo/blob/v1_24_0/README.md#license) and [license](https://github.com/eclipse-sumo/sumo/blob/v1_24_0/LICENSE). This original summary incorporates no upstream code, assets, datasets or dependencies. Future reuse needs a file-specific review.
