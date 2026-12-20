# A queue in the middle of a merge

Can a driver stop halfway across a lane boundary without losing either
reservation? [Merge lab](../prototypes/milestones/README.md#follow-a-queued-merge)
checks that question on a synthetic approach. It also checks that using
the compiled leader search leaves the same evidence after every step.

## Deliberate scenario changes

The [new demand](../prototypes/milestones/loop_flow.py) puts five drivers
on a 420-unit road. Each starts at rest. Lane 3 ends at 350. A temporary
stop line at 125 applies to both lanes through step 229. The first open
step is 230. The two runs use this same recorded rule. It is the only
new motion constraint in the [shared step loop](../prototypes/milestones/choice_flow.py).
It defaults to disabled for prior studies.

| Slot | Vehicle | Request step | Entry lane | Exit step |
| --- | --- | ---: | ---: | ---: |
| 1 | Truck | 0 | 2 | 414 |
| 0 | Car | 50 | 3 | 424 |
| 2 | Car | 90 | 2 | 434 |
| 3 | Car | 91 | 2 | 444 |
| 4 | Car | 92 | 2 | 454 |

## Step order

1. Issue arrivals and admit pending trips in manifest order when the
   preceding vehicle leaves room. At most two wait outside this map.
2. Process lane decisions from front to back, breaking ties by slot. Car
   #0 must move from lane 3 to 2. Check room ahead and behind on lane 2.
   Reserve both lanes immediately when the gap is safe.
3. Move front to back. Search for the nearest leader in every held lane.
   Respect acceleration, available stopping distance and the closed line.
   Lateral movement consumes the same distance budget as forward movement.
   A stopped vehicle cannot slide sideways. Update the lookup after each
   change so the next driver sees the current reservations and positions.
4. Release the original lane when the rear clears the change distance.
   Remove a vehicle only after its rear crosses the exit. Publish the
   complete events and snapshot in stable slot order.

The queue counts stopped vehicles plus requests waiting to enter. A
vehicle occupying both lanes counts once. Braking events count the onset
of a slowdown greater than 0.025 map units per step. The display groups 12
motion steps per traffic tick. Each committed record uses the motion step
as its recording index, including step zero.

Car #0 reserves both lanes at step 80. At 158 all five vehicles are stopped.
The car has stopped partway between lanes and stays there until the line
opens. The rear clears at 266. A snapshot taken as soon as the stop line
opens would miss the remaining 36 steps of dual occupancy.

## Evidence and limits

[The comparison](../prototypes/milestones/loop_study.py) constructs separate
runs using the Python and [Rust leader searches](native-leader.md).
Both use Python for scheduling, gap acceptance, motion and accounting.
The verifier checks the ordered lookup requests and results, including empty
lanes, and compares the projected JSONL bytes for each step. It retains
the first different pair in the local `CitiesSpire/merge-differences`
directory and returns a failing status on disagreement. The window records
the Python stream using the same projection. Playback controls and clocks
are outside that stream.

For seed 42, 5,147 queries and 455 committed records agree. These counts
describe this scenario. The queue and merge cases in the
[portable reference suite](portable-cases.md) remain separate regression
checks with their original demand, topology and time scales.

This exercise tests ordering, occupancy and implementation agreement.
The closed line is a controlled input. Drivers can react to the vehicle
ahead within one step. No measured human response time, real ramp capacity
or speedup can be inferred. The [standalone Rust milestone](iterations.md#standalone-rust-core)
still requires native motion, routing and worker execution.
