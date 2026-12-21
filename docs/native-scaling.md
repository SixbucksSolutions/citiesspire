# How many workers help?

The fastest worker count depends on how much traffic can move in
parallel. On this laptop, four workers handled the small case fastest.
On the largest network, the median time for 90 simulated seconds fell
from **90.72 ms with one worker to 21.45 ms with twenty**. Every
schedule reproduced the same committed movement records as its
one-worker reference.

For [the Bay Bridge workday](iterations.md#bay-bridge-workday-at-full-resolution)
this gives us a way to test worker counts with live traffic moving
between workers. It leaves a key question open. How much work can run
in parallel when most vehicles are waiting at the same few exits?
Repeat the comparison on the concentrated morning commute before
choosing a default. A daily trip count says little about that peak.

A separate [early Python and Rust comparison](studies/0056-python-rust.md)
used the same 96 merges. At twenty workers, the Python prototype took
44.2 times as long as Rust. The 4.23× figure below measures the gain
from adding workers within Rust. The two experiments used separate trials.

## Results on the i7-13700H

Windows reported 14 physical cores and 20 available logical processors.
The two efficiency classes cover eight single-threaded cores and six
cores with two threads each. Workers inherited affinity. Windows chose
their placement, which we did not observe. We cannot attribute a slow
tick to a particular core. If testing affinity later, separate P-core
and E-core runs and retain the unpinned baseline.

| Merges | Requests | Peak active | Finished / active at cutoff | First flat or slower | Fastest workers | Speedup | Native ms, 1 → fastest |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 8 | 240 | 198 | 234 / 6 | 5 | 4 | 1.57× | 9.72 → 6.19 |
| 32 | 960 | 792 | 936 / 24 | 5 | 19 | 3.19× | 38.38 → 12.03 |
| 96 | 2,880 | 2,376 | 2,808 / 72 | 13 | 20 | 4.23× | 90.72 → 21.45 |

Peak active is sampled at tick boundaries. No trips were waiting off
the map at the cutoff. The first slowdown compares adjacent medians.
On 96 links the gain fell from 3.92× at twelve workers to 3.85× at
thirteen, then recovered. Twenty was the last count tested.

**How stable was that result?** On 96 links the slowest twenty-worker
trial (23.96 ms) still beat the fastest single-worker trial (88.38 ms).
But twenty workers won only two of seven passes through the sweep.
The winners in order were 18, 19, 20, 20, 13, 15 and 16. This makes
the case for parallel execution much stronger than the case for a
particular thread count. On 32 links, twelve workers came within
0.07 ms of the best median.

| Merges at fastest count | Million updates/s | Simulated s/wall s | p95 tick ms | Worst tick ms | Peak MiB |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 8 | 15.35 | 14,546 | 0.145 | 0.314 | 6.35 |
| 32 | 31.58 | 7,479 | 0.268 | 0.375 | 9.83 |
| 96 | 53.14 | 4,196 | 0.424 | 0.646 | 12.16 |

[All 60 measurements](native-scaling.csv) come from the release build
with Rust 1.100.1 and a Python 3.15.2 controller. Each point uses seven
fresh processes. The sweep rotates loads and starting counts, reversing
the order of counts on alternate passes. Both rates use median native
elapsed time. The 95th percentile uses nearest rank over all 630 ticks.
Worst tick and peak memory use maxima. Trials start at 1 and ticks at 0.

- The native timer covers dispatch, the slowest worker completing its
  batch, gathering all links and ordered commit including transfers and
  traffic accounting. All configurations pay the dispatch cost. Each
  update counts one vehicle in a movement frame, including stopped
  vehicles and those completing a leg that step.
- The process interval also covers launch, setup, native output and
  shutdown. The Python adapter covers surrounding work such as temporary
  files and parsing. On 96 links at twenty workers the medians were
  33.61 ms outside the loop in the process interval and 5.13 ms in the
  adapter. Individual medians need not add up to the median total.
  Replay encoding, byte comparison, rendering and trace writes are
  outside the timed simulation. See the [separate trace study](native-trace.md) for output costs.
- Peak memory is the fresh child's lifetime peak working set on Windows,
  or peak RSS from wait4 on Linux. Missing readings leave a gap.
  This includes setup and thread costs. It cannot isolate storage
  costs or justify changing the [state layout](adr/0006-live-traffic-state.md).

CSV columns use milliseconds for times and MiB for memory. `throughput`
counts updates per wall second and `rate` counts simulated seconds per
wall second. `outside_ms` is the process interval minus timed work.
`client_ms` covers the adapter. `shifted` and `changing` count vehicles
that changed owners and the subset changing lanes. `transfers` counts
link transfers across workers. `matched` counts equal movement records.
The final seven columns give native loop times in sweep order.

## What crosses a worker boundary

This is a synthetic ring of connected busy merges with seed 42.
Each link starts with 30 scheduled requests. Origins are staggered by
nine movement steps per link, repeating every eight links. The engine
runs twelve movement steps per synthetic second for 90 seconds.
Changing worker count preserves every request, lane rule and step.

Five trips per link continue onto the next ramp. A pending admission
or occupied receiving slot can hold a through vehicle upstream. After
the rear clears, the vehicle enters the next admission queue at the
next tick boundary, keeping its vehicle ID, citizen ID and creation time.
The ramp starts it from rest. This simplified connection tests back
pressure. It does not model continuous freeway speed across a seam.

Persistent workers each advance whole links. Every tick waits for all
workers before resolving transfers in link order. After movement step
239 the assignment rotates by one worker. The 96-link case moves 1,512
active vehicles between owners, including 48 in lane changes, when
using multiple workers. The same run has 480 transfers between roads
and 2,160 denied requests for a receiving slot. Workers in excess of
the number of links have no links to advance.

## Reproduce the experiment

Use the [CPU scaling window](../prototypes/milestones/README.md#compare-cpu-scaling)
for a full sweep. To run one point without Python, build from the
repository root and choose an existing directory for mismatch evidence.

```powershell
cargo build --release --frozen -p traffic-case
./target/release/traffic-case.exe --scale 96 20
./target/release/traffic-case.exe --scale-check 96 20 $env:TEMP
./target/release/traffic-case.exe --scale-check 96 20 $env:TEMP --inject
```

Each configuration first compares a fresh pair of schedules byte for
byte using bounded streams. The 60 checks matched 64,800 records,
2,345,246,200 bytes per side. Each of the 420 separate timed trials also
matched the reference counts at every tick. The measured trials omit
the replay streams. This keeps the second schedule and JSON encoding
out of the timing and memory sample.

The final command deliberately changes the active count in a copy of
record 239. It should exit with status 1 after 239 matches and retain
the first pair and summary in a new directory. An unexpected mismatch
stops the sweep. A clean replay verifies traffic, never wall times.
