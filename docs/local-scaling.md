# How much local traffic fits at 4×?

On the test laptop, **96 junction pairs** was the first tested load where
one worker missed the 4× target. Sixteen workers ran the same traffic at **3.995×** under
real pacing. All 1,080 compared turns matched the reference byte for byte.
Keep the next experiment local. The next uncertainty is how much time it
takes to exchange traffic and queues between workers on a shared network.

[Run the measurement and inspect a tick](../prototypes/milestones/README.md#measure-local-traffic-scaling).
See [ADR-0001](adr/0001-free-threaded-python.md) for why the prototypes
use standard CPython and when to reconsider free threading.

## Seed 42 on Windows

Intel Core i7-13700H, 14 physical cores, 20 logical processors, CPython
3.15.2. One 90-turn demand window for each configuration, ascending load
and worker count, with no discarded warm-up ticks. Other activity, processor
scheduling, power and cooling can change the timings. These numbers describe
a single run on this machine.

| Pairs | Peak active | Workers | Median ms | p95 ms | Ticks/s uncapped | Ticks over 250 ms |
|---:|---:|---:|---:|---:|---:|---:|
| 16 | 323 | 1 | 36.9 | 65.5 | 26.11 | 0 |
| 16 | 323 | 4 | 12.3 | 22.8 | 78.43 | 0 |
| 16 | 323 | 8 | 10.2 | 18.3 | 90.56 | 0 |
| 16 | 323 | 16 | 9.9 | 14.1 | 99.03 | 0 |
| 48 | 970 | 1 | 116.9 | 208.5 | 8.04 | 0 |
| 48 | 970 | 4 | 44.5 | 84.8 | 21.05 | 0 |
| 48 | 970 | 8 | 30.5 | 66.2 | 29.46 | 0 |
| 48 | 970 | 16 | 21.9 | 38.0 | 42.55 | 0 |
| 96 | 1,931 | 1 | 248.8 | 422.5 | 3.95 | 43 |
| 96 | 1,931 | 4 | 83.4 | 182.1 | 10.49 | 0 |
| 96 | 1,931 | 8 | 62.4 | 104.5 | 15.75 | 0 |
| 96 | 1,931 | 16 | 42.0 | 73.7 | 22.65 | 0 |

At 96 pairs the 2,880 requests produced 1,152 transfers between junctions
and 2,544 final exits. Of those, 2,520 reached the requested destination.
The late-turn cases account for the 24 missed destinations. Another 336
trips were unfinished at turn 90. Peak active counts bodies on the map at
turn boundaries, excluding pending admissions.

## What the timers mean

- The deadline at 1×, 2× or 4× is 1,000, 500 or 250 ms per turn. We compare
  the nearest-rank 95th percentile with that budget and count **every**
  overrun. One late turn can occur even when p95 passes.
- Uncapped timing starts at dispatch and ends when the host assembles the
  ordered JSON line. It includes worker serialization, local process
  transfers and host publication. Setup, file writes, byte comparison,
  pacing and rendering are outside this timer.
- The chart shows simulation and encoding time on the worker with the
  largest combined duration. The remaining wall time includes scheduling,
  process communication and host work. At 96 pairs and 16 workers the
  slowest turn was 31, with 65.17 ms in simulation, 4.89 ms in encoding
  and 8.14 ms remaining. A separate indicator identifies the single
  slowest pair anywhere in that turn.
- Estimated speed allows at least one full budget per tick, without
  catching up later. For measured pacing, `--pace` replays the largest
  load on its lowest-p95 configuration. The real clock includes comparison
  and sleep overhead. The 16-worker run achieved 0.9996×, 1.9984× and
  3.9945× over 90 turns each.

## What each worker owns

Each independent pair reuses the [Driving lab junction scenarios](driving-comparison.md)
in rotation. The upstream junction gets 28 requests under open or blocked
exit conditions, or late guidance with or without a legal turn. The
downstream junction has two background trips. The isolated braking and
zipper fixtures stay separate. The test checks upstream movement against
the four junction cases at all 12 substeps of every tick.

Once the rear clears the first junction's bridge exit, a car or truck
queues for the second junction with its original ID and creation time.
It becomes eligible on the next turn and starts the new leg from rest.
This admission queue has no length limit and cannot block the first junction.
Both junctions stay on the same worker. Separate pairs do not exchange
traffic. The study measures local parallelism on that workload. It cannot
predict a whole city's capacity, the cost of cross-worker spillback or the
performance of a future native engine.

One worker runs directly in the host. Multiple workers run in persistent
local processes with contiguous groups of pairs. The host orders the
results by pair index and checks for missing, duplicate or stale results.
For each load, the reference stores one canonical JSON line per turn
with vehicle states, compact movement steps, counters, handoffs and events.
Three worker comparisons across three loads give 810 checked turns.
The three paced runs add 270. A divergence invalidates the comparison
and preserves the first differing records per trial in
`%LOCALAPPDATA%\CitiesSpire\scaling-differences` on Windows.

## When to try a LAN worker

First measure a shared network with finite link storage, traffic crossing
worker boundaries and uneven demand. If the best local configuration
repeatedly misses the required pace, compare an offload trial on the same
inputs including transfer and coordination costs. Require identical turns
after late results and worker loss. Keep that
[experiment conditional](simulation.md#when-to-use-another-machine).
No remote compute or provider credentials were used here.
