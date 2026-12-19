# What should happen when a merging driver brakes?

**Keep the distance-based lane change.** Reserve the space early, move the
vehicle only as far as its speed allows, and release the old lane after the
rear clears. A stopped car can hold two lanes without moving sideways.
Test replacing the old zipper rule on its full corridor before claiming a
throughput gain. These small comparisons establish a motion property.

## Reproduce the measurements

Use [Driving lab](../prototypes/milestones/README.md#compare-driving-rules)
or run this from the repository root with Python 3.15.

```shell
python -B prototypes/milestones/driving_study.py --seed 42 --runs 3
```

The [study](../prototypes/milestones/driving_study.py) runs each side three
times, alternating which goes first. It compares the raw vehicle, queue and
event records at every step within each variant. A difference reports its
first step and produces a nonzero exit code. Wall time includes generating
all simulation frames. It excludes comparison, drawing, playback and trace
writes. The JSON gives all timings and their median in milliseconds. Rerun
on the target machine before making performance decisions.

## Seed 42 results

The [isolated cases](../prototypes/milestones/motion_cases.py) hold IDs,
vehicle profiles, initial positions, release rules, step horizon and speed
inputs fixed. They exercise the quarter-lane increment from the
[original incident](../prototypes/milestones/incident.py) and the
[distance rule](../prototypes/milestones/junction.py) on a common road.
One lane is 24 map units wide. Distances have no real-world calibration.

| Case and rule | Sideways travel at zero speed | Steps over budget¹ | Peak queue | Smallest gap |
| --- | ---: | ---: | ---: | ---: |
| Zipper, quarter step | 12 | 8 | 4 | 21.5 |
| Zipper, distance | 0 | 0 | 4 | 21.5 |
| Brake, quarter step | 8.25 | 4 | 1 | — |
| Brake, distance | 0 | 0 | 1 | — |

¹ Each vehicle counts once per movement step where its center displacement
exceeds its speed budget by more than 0.00000001 map units. A dash means
there was no pair to measure. The gap uses longitudinal center separation
less the two half-lengths for vehicles sharing a reserved lane. A rotated
vehicle's physical footprint determines which lanes it touches.

- **Zipper.** Four staggered drivers start at rest. A common controller
  releases lanes 2, 1, 2, 1 and waits for rear clearance. Both sides have
  160 steps. At step 1 the quarter step spends six units sideways without
  advancing. At step 7 the distance-based car straddles the divider. The
  release sequence is prescribed, so this does not validate gap selection.
- **Brake.** One car starts partway through a change. Its budget falls from
  9 to 6 to 3 to 0, stays zero through step 9 and recovers at step 10.
  Both runs last 100 steps. The two stopping positions can differ because
  the distance-based maneuver spends some travel on lateral motion.

The separate `originals` checks replay the **actual earlier demos**. The
60-tick closure produced 14 merges and 14 steps with sideways movement and
no forward travel. The 65-tick early-guidance junction driver stayed within
budget on every sampled step. Their demand, clocks and road scales differ,
so those original runs cannot measure a relative performance gain.

### Junction comparisons

The [lane engine](../prototypes/milestones/lane_flow.py) replays the same
28 car and freight requests over 90 ticks at (616, 424). Each tick has 12
steps. The lab measures progress along the chosen path, and measures gaps
relative to the stop line or exit on shared lanes. One driver at a time
reserves the box. The other rules governing yielding, stops and vehicle
clearance are [documented with the editor](../prototypes/milestones/README.md#set-lane-connections-and-priority).

| Matched pair | Correct arrivals | Misses | Peak queue | Wait in vehicle-ticks | Spillback in ticks |
| --- | ---: | ---: | ---: | ---: | ---: |
| Exit open | 28 | 0 | 9 | 272.00 | 31.58 |
| Exit initially full | 28 | 0 | 12 | 416.92 | 50.83 |
| Late advice, through only from lane 1 | 27 | 1 | 9 | 275.92 | 36.67 |
| Late advice, turn permitted from lane 1 | 28 | 0 | 9 | 274.83 | 31.92 |

Each bridge exit lane gains one space at tick 18 and fully opens at tick 23.
Drivers heading elsewhere can still cross. In the second pair, the only
rule change adds the connection from bridge lane 1 to I-280 lane 1.
All 28 vehicles leave the map in both runs, including the driver who took
the wrong exit. The minimum observed shared-lane gap was five units in
each case. [Measurement tests](../prototypes/milestones/test_driving_study.py)
cover both comparisons and deliberate replay divergence.

## External evidence and limits

Only CitiesSpire was executed. The following references document alternative
models. No external runtime, queue, gap, deterministic replay or stopped
merge result is inferred from their descriptions. Follow each link for
authors, versioned primary sources and terms.

| Reference | What the model represents | What a matched test must specify |
| --- | --- | --- |
| [Eclipse SUMO 1.24.0](comparison-sumo.md) | Instantaneous lane changes by default. Optional models include duration and sublane occupancy. | Lateral model and resolution, standing lateral speed, zipper settings, internal links and blocking rules. |
| [OpenTrafficSim 1.8.1](comparison-ots.md) | Configurable cooperation and gap acceptance, motion plans and conflict handling. | How a braking plan changes, when lane registration changes and which crossing conflicts apply. |
| [Melbourne SMARTS V1.0](comparison-smarts.md) | Discrete lane transfer and conditional checks for downstream traffic. | Step size, driving side, incentives, turn settings and whether a continuous movement comparison is meaningful. |

For a future external test, match physical geometry, arrivals, driver
classes, time units, signal and priority rules and the end of the observation
window. Record trajectories and lane occupancy directly. Animation alone
cannot establish that a driver stayed within the movement budget.
See [credits and reuse policy](../CREDITS.md#traffic-simulators).
