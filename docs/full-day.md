# A full day on the Bay Bridge

**At midnight, 761 of 231,000 trips were still on the road.** In this
synthetic workday (#0080), the last vehicle cleared 14 minutes and
45.58 seconds later. Stopping at midnight would have lost the end of
those trips. The busiest instant had 8,379 vehicles on the network,
including approaches and receiving roads.

This gives [#0056](iterations.md#bay-bridge-workday-at-full-resolution)
a fixed-route baseline for [following a trip across clients](two-commutes.md) (#0081) and
testing who benefits from discretionary lane changes (#0119). The
[morning test](morning-peak.md) ran a shorter window on five independent
paths each way. This experiment also changes topology and initial
conditions, so differences between those runs cannot be attributed to
one particular change.

## Where the trips went

| Time from start | Requested | Arrived | On road | Waiting to enter | Waiting in total |
| --- | ---: | ---: | ---: | ---: | ---: |
| 05:00 | 24,084 | 19,326 | 4,758 | 0 | 1,691 |
| 08:11:43.42 | 61,213 | 52,562 | 8,379 | 272 | 3,769 |
| 14:00 | 131,625 | 126,313 | 5,312 | 0 | 1,165 |
| 18:00 | 188,532 | 180,595 | 7,937 | 0 | 2,650 |
| 24:00 | 231,000 | 230,239 | 761 | 0 | 0 |
| 24:05 | 231,000 | 230,525 | 475 | 0 | 0 |
| 24:14:45.58 | 231,000 | 231,000 | 0 | 0 | 0 |

Requested equals arrived plus on road plus waiting to enter plus
unserved. All requests had legal paths, so unserved was zero throughout.
Waiting in total includes both stopped vehicles on the road and those
waiting to enter. It overlaps those columns. The largest waiting count was
3,903. The largest number outside the network was 912. These are maxima
over all movements, independent of the on-road peak.

| Direction | Trips | Trucks included | Active at peak | Still driving at midnight | Last exit next day | Mean minutes from request |
| --- | ---: | ---: | ---: | ---: | --- | ---: |
| West | 117,000 | 3,019 | 6,756 | 344 | 00:14:45.58 | 36.10 |
| East | 114,000 | 2,941 | 1,623 | 417 | 00:14:05.92 | 20.82 |

See the [directional samples](studies/0080-workday.csv) and
[requests per path](studies/0080-routes.csv). The viewer shows counts
in 240 m deck cells, with separate shore and island summaries. Five-minute
samples cover the day, followed by minute samples during clearance.
The exact first maximum and final exit have their own samples. A vehicle
counts as arrived only once its rear has cleared.

## What each vehicle does

The [native case](../crates/traffic-case/src/day.rs) takes the
[seed 42 demand](bay-workday.md) from the start of the day up to, but
excluding, the next midnight. It preserves all 225,040 cars and 5,960
trucks, their identities, departure seconds and directions. Movement
continues at twelve steps per simulated second even away from the camera.

- **Routes.** The [assignment rule](../crates/traffic-case/src/day/network.rs)
  uses the original slot within each direction to rotate through five deck
  lanes, then among the legal paths for that lane. It used all 24 west and
  13 east paths from the [corridor inventory](corridor-coverage.md). Sixteen
  westbound feeders merge toward five lanes. One in four E3 requests enters
  from Essex. Island entries and exits each account for 1% of requests in
  each direction, on W1 and E5. The fixed paths include merges and splits.
  There is no voluntary passing or rerouting.
- **Distance.** A through trip covers 3,086.64 m on each shore and
  7,200 m across three deck sections. Eastbound receiving distance is
  divided equally among three links. Island trips use a 560 m stub and
  cover 6,686.64 m in total. These distances, splits and turn proportions
  are assumptions. No local counts or travel times were fitted.
- **Motion.** Cars are 4.5 m long and trucks 12 m. Both keep a 2 m gap on
  shared pavement. The [following rule](../crates/citiesspire-traffic-sim/src/motion.rs)
  uses integer millimetres. Cars advance up to 1,429 mm per step and
  trucks up to 1,250. The engine checks room to brake. It processes each
  link front to back, downstream links first. A vehicle carries remaining
  distance into its next link and its rear can still constrain traffic
  on the previous one.
- **Capacity.** At a merge, the nearest eligible lead takes the grant,
  with original slot breaking ties. Separate inlets can approach the line
  until there is room to share the destination. The entrance and exit
  meters apply across each direction including island access. West allows
  10,800 and 6,500 service units per hour respectively. East allows
  12,000 and 7,500. A truck costs two units. Eventual clearance here
  does not establish that the actual bridge can serve this demand.

## Cost on Terry’s laptop

**These figures describe the bridge’s own movement code, before #0145.**
See [the cost as a client](#cost-as-a-client-of-the-simulation) for the change.

One Windows x86-64 release run on the Core i7-13700H with Rust 1.100.1
gave these results. Each timed tick advances both directions by one
simulated second, including all twelve substeps, dispatch and collection.
The last batch includes empty substeps after the last exit. Only the
movements through that exit enter the record.

| Traffic workers | Timed ticks | Movement wall time | Simulated seconds per wall second | p95 tick | Worst tick |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 87,286 | 15.460 s | 5,646 | 0.3139 ms | 1.1758 ms |
| 2 | 87,286 | 11.986 s | 7,282 | 0.2544 ms | 0.9773 ms |

Westbound movement took the most time in both cases. The two-worker
schedule ran about 1.29 times as fast. Neither exceeded 250 ms in this
test. These intervals exclude demand setup, independent comparisons,
ledger checks, encoding and file output. They cover traffic alone.
They cannot predict a full city's tick budget or future worker scaling.

The whole headless process took **37.42 s** with a peak working set of
**97.1 MiB**. This includes both schedules, comparisons and recording.
The writer peaked at 224 pending lines and took 160 ms to finish.
The separate Python audit and playback ran afterward. Scheduling,
processor load and disk speed can change the measurements.

## Cost as a client of the simulation

Since #0145 the whole crossing runs through the reusable
[traffic simulation](independent-traffic.md). That costs time and memory.
We ran the old and new release builds together, three times, on a shared
eight-core Linux server (Neoverse V3, arm64) with Rust 1.100.1. These are the
median results on 2026-12-22. Every run reproduced the recorded day.

| Measure | Own movement code | As a client |
| --- | ---: | ---: |
| Movement, one worker | 18.3 s | 18.9 s |
| Movement, two workers | 12.8 s | 17.9 s |
| p95 tick, one worker | 0.375 ms | 0.389 ms |
| Peak memory for both schedules | 98 MiB | 215 MiB |

- **One worker is up to 15% slower.** Nine rounds that day, over three versions
  of the client, ranged from equal to 15%. The old build varied from 16.8 to
  18.7 seconds and the new ones hardly at all. Compare only runs made together.
  In a separate test, shrinking each vehicle's record from 24 to 16 bytes saved
  about 6%. We have not explained the rest, or why the old build varies.
- **A second worker barely helps.** It saves about 5%, where the old code
  saved 30%. The workers now meet after every movement instead of every
  second, and on a road this small, waiting costs almost as much as sharing
  saves. Two workers remain useful as a check on replay.
- **Memory.** The old code shared one list of trips between both schedules.
  Each run now keeps its own, so it can accept trips and be saved without
  affecting another. That adds about 270 bytes per trip to each run. A day
  with mixed passing permission peaks at 267 MiB, up from 141.
- The time is not divided by direction, because one run moves both. The
  summary reports all of it as `coord_ns`.

A slow second still takes under half a millisecond against the 250 ms
reference. That covers traffic alone.

## What we verified

The [bridge client](../crates/traffic-case/src/day/crossing.rs) runs the whole
crossing as one [simulation run](words-that-matter.md#what-is-one-run) with
one clock for both directions. The
[scheduler](../crates/traffic-case/src/peak/schedule.rs) advances two
independent runs, alternating which goes first each second. In one, a single
worker moves both directions. In the other, two workers take one direction
each and meet after every movement.

1. Compare demand manifests and original IDs. For each movement, compare
   every active vehicle’s directional slot, current link, front and speed.
   Also compare counts and ordered events. This run checked **4,612,865,655**
   active vehicle states and **1,140,480** transfers between links. On a
   movement mismatch the engine saves the first difference and fails.
2. Compare canonical JSON line by line between schedules. Keep admissions,
   transfers, exits, births, routes and counts in `day.jsonl`. Each
   zero-based tick is one movement. The second is tick divided by 12,
   rounded down. The substep is the remainder. The last line also contains
   the exact peak view. The file keeps sampled views in place of a history
   of every continuous position. Timing stays in `summary.json`.
3. The [Python audit](../prototypes/milestones/native_day_reference.py)
   independently reconstructs the demand, path assignment, link queues,
   transitions and trip durations. It checks the accounting without a
   second implementation of the traffic physics. **Check replay** in the
   viewer rereads the files and verifies the recorded result. Run the
   native command again to recompute movement.

All **1,047,427** movements matched in both worker configurations. Windows
and isolated Linux produced byte-identical files of 367,383,241 bytes.
The SHA-256 receipt for this case is
`bd61a9ac50bcef3e3c73450a73ed8797ecf63c6c0589632c2ab1cb56ebe9c851`.

A development run reached the [writer](native-trace.md) limit of 4,096
pending lines and failed after 695,323 writes. That recording was rejected.
The day case now permits 32,768 lines and retains the 16 MiB byte cap.
On output failure, movement continues, the command fails and it writes
`incomplete.json` when possible. A regression forces that condition.
The simulation also has a 48-hour safety cutoff. Reaching it without
clearing produces a failed result with the outstanding trips.

## Reproduce the study

Run the [Windows commands and walkthrough](../prototypes/milestones/README.md#follow-both-commutes)
from the repository root. Use a new result directory for each run.
The headless executable has no Python dependency. For an isolated run
with the Linux musl target and Bubblewrap available, use the following
commands from the checkout.

```sh
set -eu
cargo build --release --frozen -p traffic-case --target x86_64-unknown-linux-musl
bin="$PWD/target/x86_64-unknown-linux-musl/release/traffic-case"
root=$(mktemp -d)
bwrap --die-with-parent --unshare-all --clearenv --ro-bind "$bin" /case \
  --proc /proc --dev /dev --bind "$root" /out /case --full-day /out/result
sha256sum "$root/result/day.jsonl"
```
