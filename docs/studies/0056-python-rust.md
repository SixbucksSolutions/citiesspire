# How much faster was Rust on the same traffic?

**Early result, 20 December 2026.** The Python prototype took **44.2 times
as long as Rust with twenty workers** and **56.7 times as long with one**
on the 96-merge test. Even one Rust worker finished the timed loop in
about one eleventh of the time taken by twenty Python workers.

The gap held across all seven trials. At twenty workers the slowest Rust
run took 25.43 ms and the fastest Python run took 949.45 ms. Both
implementations met the 250 ms per-tick budget for 4× playback throughout
this experiment.

## Matched runs

| Workers | Implementation | Median time for 90 ticks | p95 tick | Worst tick |
| ---: | --- | ---: | ---: | ---: |
| 1 | Python | 5,004.63 ms | 139.418 ms | 162.371 ms |
| 1 | Rust | 88.22 ms | 2.209 ms | 2.770 ms |
| 20 | Python | 968.58 ms | 27.200 ms | 35.875 ms |
| 20 | Rust | 21.89 ms | 0.460 ms | 0.891 ms |

We ran the [connected merge ring](../native-scaling.md#what-crosses-a-worker-boundary)
with seed 42, 90 simulated seconds and 12 movement steps per second.
Of 2,880 requests, 2,808 finished and 72 remained active at the cutoff.
The busiest tick boundary had 2,376 active vehicles. The engines made
1,139,892 vehicle updates and 480 transfers between roads.

Before timing each configuration, a separate comparison matched all
1,080 Python and Rust movement records byte for byte, including positions,
speeds, lane changes and events. Each timed run then matched the reference
traffic counts at every tick. We checked records separately to keep
replay encoding and comparison outside the timer.

## What the ratio measures

We used Windows on an Intel Core i7-13700H with 14 physical cores and 20
logical processors, standard CPython 3.15.2 and a Rust 1.100.1 release
build at [ba03b2f](https://github.com/SixbucksSolutions/citiesspire/tree/ba03b2f47035f38344a16b25f3d3a2189475173c).
Windows scheduled the workers without explicit pinning. Each pair ran
sequentially, alternating which engine went first.

The Python side used a temporary adapter around the prototype's
[movement loop](../../prototypes/milestones/choice_flow.py),
[weave decisions](../../prototypes/milestones/weave_flow.py) and
[demand burst](../../prototypes/milestones/busy_flow.py). The adapter
added the ring connections, downstream permits, worker assignments
and full-precision record format. The earlier [Python scaling demo](../local-scaling.md)
uses different roads and includes JSON assembly in its timer.

We timed dispatch, movement, synchronization, handoffs and ordered
commit. We excluded setup, worker startup, rendering and disk output.
One Python worker ran on a thread. At twenty workers Python used separate
processes and serialized messages over pipes. The [Rust workers](../../crates/traffic-case/src/merge/scaling/team.rs)
exchanged ownership of in-memory link state between threads. These
costs are part of the measured implementations. The results cannot
isolate a language effect or predict the speed of a whole city.

### What happened at the handoff

At the end of tick 19, the twenty-worker runs reassigned 1,512 active
vehicles, including 48 changing lanes. The first Python adapter also
sent the twelve frames from the preceding tick. We repeated the
comparison after dropping those frames from the transfer.

| Python handoff | Median Python tick 19 | Median Python run | Median Rust run | Python time / Rust time |
| --- | ---: | ---: | ---: | ---: |
| Includes prior frames | 36.72 ms | 964.44 ms | 21.37 ms | 45.1× |
| Omits prior frames | 30.45 ms | 968.58 ms | 21.89 ms | 44.2× |

Omitting the frames reduced median handoff time. Total median Python
time barely changed. The main table uses the second comparison. The Rust
code stayed the same, but its worst tick reached 1.128 ms in the first
comparison. The original [Rust worker sweep](../native-scaling.md) saw
0.646 ms. Treat these observed maxima as samples, never a latency guarantee.

## Check the numbers

The [tick measurements](0056-python-rust-ticks.csv) contain 3,780 timings.
Each row identifies a trial (1–7) and a tick (0–89). The six time columns
use nanoseconds. The traffic columns are shared across runs. The suffix
`with_frames` identifies the earlier pair of runs, including its Rust
control. The CSV supports recalculation. Repeating the live comparison
requires the experimental Python adapter, which is outside the repository.

Run this from the repository root to divide the median Python run time
by the median Rust run time. For p95, take the 599th smallest tick out of
630 per column. The worst tick is the largest individual measurement.

```python
import csv
from statistics import median

with open("docs/studies/0056-python-rust-ticks.csv", newline="") as source:
    rows = list(csv.DictReader(source))


def median_run(column):
    totals = [0] * 7
    for row in rows:
        totals[int(row["trial"]) - 1] += int(row[column])
    return median(totals)


for case in ("one", "twenty", "twenty_with_frames"):
    ratio = median_run(f"python_{case}_ns") / median_run(f"rust_{case}_ns")
    print(case, f"{ratio:.1f}×")
```

## Could Python finish the Bay Bridge workday?

That remains open. The [#0056 workday](../iterations.md#bay-bridge-workday-at-full-resolution)
concentrates 231,000 daily trips on a few busy approaches and exits.
The ring spread demand over 96 merges for just 90 seconds.

Once the Rust workday runs, try the same demand, route choices, movement
rules and cutoff in Python if feasible. Check replay agreement first.
Record the first missed deadline, peak memory and how far each engine
gets. If Python stops early, report the reason and compare only the
shared interval. Keep this optional experiment separate from the native
workday acceptance gate.
