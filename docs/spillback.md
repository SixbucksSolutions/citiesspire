# When a full exit stops traffic on the bridge

For the [Bay Bridge workday](iterations.md#bay-bridge-workday-at-full-resolution),
the cost of a lane choice depends on the space beyond the bridge.
A model that retires vehicles at the deck edge would miss the delay to
drivers still behind them. This example isolates that effect on the
[eastbound crossing](native-merge.md).

## Follow one queue

Both runs reuse the same ten requests, stable IDs, driver profiles,
merge, speed limits and geometry. L_E1 continues through. L_E2 feeds a
short receiving road at the Oakland end. Run A always allows discharge.
Run B holds it until movement step 980. Only the release command changes.

In both panels, the gold line marks the split just ahead of car 5 at
peak queue. L_E2 bends away and levels out before the gate. The drawing
keeps the same stations for both bumpers. It adds no distance to a
trip and gives the queued drivers no new lane-change options.

| Step | Observation in B |
| ---: | --- |
| 424 | Car 0 stops at the gate. Two spaces remain. |
| 738 | Car 3 fills the third space. No car has stopped on the deck yet. |
| 869 | Cars 5, 7 and 9 are stopped on the deck. Car 8 continues along L_E1. |
| 980 | The gate opens. The three vehicles inside still occupy all three spaces. |
| 994 | The rear of car 0 clears the gate. The first space becomes free. |
| 998 | Car 5 crosses the entry line after accelerating from rest. |
| 1,031 | Car 9 enters last. The exit is full again with nobody queued behind it. |
| 1,134 | The last rear clears the destination. Both runs have accounted for all ten trips. |

The [Rust receiver](../crates/traffic-case/src/merge/receiver.rs) counts a
vehicle from front entry at 1,280 until its rear reaches 1,355 map units.
The three-space cap applies even with the gate open. A full exit at the
start of a step limits approaching fronts to 1,279. A release during that
step frees capacity for the following step. Ordinary following gaps
still apply. A trip finishes only when its rear reaches 1,500.

The deck queue counts stopped L_E2 fronts between 380 inclusive and
1,280 exclusive. The stopped leader is the frontmost stopped vehicle
inside the exit. Unfinished includes all scheduled trips yet to finish.
Travel includes the request step, any off-map wait and the final step.
Waiting counts stopped and off-map steps across drivers.

| Measurement | A · Open | B · Held |
| --- | ---: | ---: |
| Trips finished / scheduled | 10 / 10 | 10 / 10 |
| Peak stopped on deck | 0 | 3 |
| Total waiting steps | 0 | 1,561 |
| Total travel steps | 5,140 | 6,879 |
| Last completion step | 938 | 1,134 |

The six exit trips accumulated **1,739 extra travel steps** including
braking and acceleration. The last trip cleared **196 steps later**.
All four through trips kept their times. This is a synthetic two-lane
example. It cannot establish real exit capacity, a calibrated delay,
worker throughput or performance over 231,000 trips. Integration into
the two-way corridor remains on #0091.

## Reproduce the comparison

With stable Rust and the locked crates available, run from the project root.
Each native command emits canonical JSONL without a Python process.

```sh
cargo run --release --frozen -p traffic-case -- prototypes/milestones/fixtures/v1/merge.json --spillback open
cargo run --release --frozen -p traffic-case -- prototypes/milestones/fixtures/v1/merge.json --spillback held
```

For the [interactive walkthrough](../prototypes/milestones/README.md#watch-a-full-exit-back-traffic-onto-the-bridge)
or the independent comparison use Python 3.15.

```sh
python -B prototypes/milestones/spillback_demo.py
python -B prototypes/milestones/spillback_study.py
python -B prototypes/milestones/spillback_study.py --check PATH_TO_PAIRED_TURNS.jsonl
```

Windows and isolated Linux Rust runs matched the Python reference
byte for byte on 939 open and 1,135 held records. The window records
1,135 synchronized pairs. After A drains, its side of the recording is
null and the view keeps its final totals. **Check replay** reruns both
comparisons and checks the saved pairs. A test that changes the free
space count at step 980 preserves that step as the first difference.
This small study retains frames for seeking. [Bounded comparison](long-replay.md) (#0078)
and deferring trace writes (#0115) are separate workday requirements.
