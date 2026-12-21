# Where does the morning backup form?

At full demand, the individual-vehicle model finished **67,261 of
75,858 trips** before 10:00. The five-lane FIFO model finished
**68,001** on the same requests. Of the 740 extra unfinished trips
in the microscopic model, 611 were westbound.

The westbound exit alone reached **547 stopped vehicles**. At 06:36,
the busiest minute sample, 531 were stopped along the receiving roads.
The [2D viewer](../prototypes/milestones/README.md#inspect-the-morning-peak)
shows the last 300 m of those roads. Of 140 vehicles visible there,
47 were stopped. Switch to 50% or 25% to compare the same minute.

The first question for the [231,000-trip workday](iterations.md#bay-bridge-workday-at-full-resolution)
was whether a concentrated rush could be simulated and replayed at
movement resolution. This test covers one morning with fixed lanes.
It leaves the afternoon, final clearance, discretionary moves and
individual travel-time effects open. These are synthetic scenarios.
The results cannot establish real bridge capacity or recommend an
interchange design.

## Count every trip at the cutoff

The [minute counts](studies/0079-morning.csv) include the lead-in.
Each stage starts empty at 03:00. Requests from 03:00 up to 04:00
populate the roads before the 04:00–10:00 morning. The full lead-in
has 5,876 trips and the morning adds 69,982. The 04:00–05:00 hour
alone has 9,368 westbound requests. The input is the same
[seed 42 workday](native-demand.md) in each test. It includes 1,967
trucks in the full seven-hour window.

| Demand | Requested | Active on road | Off map | Waiting | Arrived | Unfinished | Peak active | FIFO arrived |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 25% | 18,964 | 639 | 0 | 0 | 18,325 | 639 | 762 | 18,331 |
| 50% | 37,929 | 1,317 | 0 | 0 | 36,612 | 1,317 | 1,548 | 36,663 |
| 100% | 75,858 | 7,251 | 1,346 | 3,609 | 67,261 | 8,597 | 7,636 | 68,001 |

Peak active counts both directions at the same movement step.
All other values in the table are cumulative or current at 10:00.
The first two stages retain original directional slots whose remainder
on division by four is less than one or two, respectively. The samples
are nested and approximate the percentages. Every retained vehicle keeps
its request second, citizen and vehicle IDs, class and assigned route.

| Model and direction at 10:00 | Requested | Active | Off map | Waiting | Exit queue | Arrived | Unfinished |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Micro west | 48,338 | 5,906 | 1,346 | 3,604 | 489 | 41,086 | 7,252 |
| FIFO west | 48,338 | 5,600 | 1,041 | 5,271 | 184 | 41,697 | 6,641 |
| Micro east | 27,520 | 1,345 | 0 | 5 | 5 | 26,175 | 1,345 |
| FIFO east | 27,520 | 1,215 | 1 | 1 | 0 | 26,304 | 1,216 |

**Unfinished = active + off map. Requested = arrived + unfinished.**
Waiting overlaps those categories. Both models count all requests still
waiting outside the entrance. On the road the microscopic model counts
vehicles at zero speed. A creeping vehicle is active and moving. FIFO
counts service delays at the feeder, deck and receiving road. Its exit
queue counts those ready for final service. Micro counts stopped vehicles
across the whole receiving section. These distinctions explain why
a lower waiting count can coexist with more unfinished trips.

All timestamps use a common exclusive boundary. A label of 10:00 means
movement through 09:59:59, including its twelfth substep, and FIFO
public event seconds strictly before 10:00. The original #0051
quarter-hour display includes events exactly on its boundary. The
[external comparison](../prototypes/milestones/native_peak_reference.py)
uses the same FIFO engine with this study’s cutoff and lead-in. The
models are checked independently. No agreement in their travel outcomes
is required.

## What drivers can do

- Rust uses the [accepted lane graph](../crates/traffic-case/src/merge/corridor.rs)
  to validate ten disjoint paths. West meter lanes 1, 4, 7, 11 and 14
  feed W1–W5. W3 goes to Fremont. East approaches 1–5 lead to the first
  three Oakland receiving lanes, ramp 1 and branch 1 respectively. The
  diagram separates destinations schematically. The stress test assigns
  lane 1 plus the original directional slot modulo five. There are no
  optional moves, island entries, reroutes or changes of lane in this
  case. Real route shares are unknown.
- The [movement model](../crates/traffic-case/src/peak/motion.rs) advances
  every on-road vehicle twelve times per second. It uses millimetres and
  a 3,086.64 m approach, 7,200 m deck and 3,086.64 m receiving section.
  The two outer distances approximate 180 seconds each at the car speed
  limit. These are effective lengths for this experiment, independent of
  the earlier diagram’s map units.
- Cars and trucks are 4.5 and 12 metres long with a minimum 2 m gap.
  Their speed limits are 1,429 and 1,250 mm per movement step. They
  accelerate by up to 18 and 10 mm per step per step and brake by up to
  38. Front-to-back updates reserve stopping room. Traffic can enter
  moving if there is room. A stopped follower needs additional clearance
  to restart.
- The five lanes share a directional entrance and exit meter. West uses
  10,800 and 6,500 cars/hour, east 12,000 and 7,500. Trucks consume two
  headways. The nearest unreserved lead can book a free rear clearance
  before braking. Otherwise a driver may brake to a stop at the meter.
  Ties use the original slot. This policy and physical gaps affect
  throughput. A target service rate need not be reached.
- The [FIFO reference](../crates/traffic-case/src/peak/reference.rs)
  keeps the [#0051 point queues](bay-workday.md#accounting-and-replay),
  finite slots, earliest available deck lane, 1,800 cars/hour per lane,
  exact service clocks and rounded public events. Micro uses physical
  spacing on its fixed paths in place of the deck service clock.

## Worker comparison

On the i7-13700H laptop (Windows, 14 physical cores, 20 logical processors,
Rust 1.100.1 release), a fresh process ran all three tests, including
both worker configurations, comparison, recording and readback, in
**31.03 seconds**. Peak working set was **44.62 MiB** for the entire
process. This single observation includes both copies of the model,
the departure manifests and the verifier. It excludes the viewer.

| Load | Workers | Wall s | West s | East s | p95 tick ms | Worst tick ms | Ticks over 250 ms |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 25% | 1 | 1.167 | 0.739 | 0.425 | 0.061 | 0.231 | 0 |
| 25% | 2 | 0.942 | 0.740 | 0.494 | 0.061 | 0.243 | 0 |
| 50% | 1 | 2.383 | 1.533 | 0.848 | 0.122 | 0.456 | 0 |
| 50% | 2 | 1.771 | 1.533 | 0.917 | 0.100 | 0.391 | 0 |
| 100% | 1 | 10.650 | 8.900 | 1.747 | 0.616 | 1.774 | 0 |
| 100% | 2 | 9.139 | 8.977 | 1.956 | 0.502 | 1.335 | 0 |

Westbound movement dominated the full run. Two workers gave a
1.17× speedup. The west worker still had to finish the busier
direction each second. The full-load trace peaked at 196 outstanding
lines and 57,856 bytes of charged line capacity. Those peaks may
occur at different times. The queue stayed within its limits.

The full-load comparison checked
**1,702,680,272 vehicle positions** across worker schedules. The
same vehicle appears once per movement while active. The stored
recording for that load occupied 101,591,275 bytes.

With one worker, west and east run in sequence. With two, a persistent
worker advances east while the caller advances west. The directions
share no traffic conflicts. Both finish every simulated second before
the next batch starts. The [scheduler](../crates/traffic-case/src/peak/schedule.rs)
alternates which schedule runs first each second. Each has independent
movement state.

Wall is the sum of dispatch through gathering the twelve movement
samples. West and east times overlap with two workers. Coordination
is the time left after subtracting the sum of direction times for one
worker or the longer direction per second for two. The slowest stage
compares cumulative costs. The p95 and worst tick cover individual
one-second batches. These intervals exclude demand and route setup,
the FIFO run, equality checks, trace encoding and file output. They
are not the cost of a complete game tick with other city systems.

## What the replay verifies

Run `traffic-case --morning-peak NEW_DIRECTORY` using the release build.
See the [commands and walkthrough](../prototypes/milestones/README.md#inspect-the-morning-peak).
The executable owns both demand streams, both models, timing and output.
It refuses to overwrite an existing directory.

1. Compare the one- and two-worker request manifests, including the
   original stable IDs, before the first movement.
2. At each movement compare every active slot, fixed lane, front
   position and speed directly, along with the counts in both directions.
   Retain at most one second of poses per schedule. Stop on a mismatch
   and save the first differing values. This checks observable state.
3. Compare compact canonical JSON movements byte for byte. One file per
   stage records setup, births, directional counts and a westbound
   close-up every minute. The count array order is requested, active,
   off map, waiting, arrived and exit queue. Close-up entries contain
   slot, lane, front distance remaining in mm, speed in mm per step
   and truck flag. A negative distance means the front crossed but the
   rear still occupies the road. The recording omits all other detailed
   poses after direct comparison.
4. Drain the [bounded writer](native-trace.md), verify the file against
   the other schedule’s digest and produce the summary only on success.
   **Check replay** rereads the stored files and their measurements.
   A new native run is required to recompute the movements.

All three stages matched 302,400 movements each. Windows and isolated
Linux produced identical files. The independent Python check compared
132,751 recorded births across the nested stages and 1,260 pairs of
directional minute reports. Python supplies no traffic decisions to Rust.
