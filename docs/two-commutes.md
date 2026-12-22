# Two commutes, movement by movement

**What made these drivers brake?** At the first slowdown the westbound
car was following another car. The eastbound truck was waiting for
permission to merge from Essex Street. Both had less distance available
than they needed to keep their current speed for one more movement and
then brake to a stop.

[Open Trip lab](../prototypes/milestones/README.md#follow-two-individual-trips)
to compare the same trips in a 2D viewer and a headless report.
The [#0080 day](full-day.md) fixes the routes and demand. These two
illustrative trips exercise different connections. Differences between
them do not measure the value of changing lanes. [#0119](iterations.md#iteration-1--measure-who-gains-from-a-lane-change-across-the-workday)
covers that [matched policy comparison](lane-policies.md).

## Two recorded trips

| Observation | Westbound car 40,067 | Eastbound truck 83,277 |
| --- | ---: | ---: |
| Desired departure time | 07:59:57 | 17:06:56 |
| Actual departure time (network entry) | 07:59:57.67 | 17:06:56.67 |
| Departure delay | 8 steps | 8 steps |
| First brake, day tick | 347,543 | 741,843 |
| First stop, day tick | 347,583 | 741,876 |
| Arrival time (rear clear) | 08:48:49.50 | 17:44:10.33 |
| Time in the network | 35,182 steps (48 min 51.83 s) | 26,804 steps (37 min 13.67 s) |
| Elapsed time from desired departure | 35,190 steps (48 min 52.50 s) | 26,812 steps (37 min 14.33 s) |
| Stopped time on the road | 21 min 32.08 s | 7 min 30.17 s |
| Movements with a speed decrease | 4,503 | 4,060 |
| Changes of link | 4 | 6 |
| Lane changes or detours | 0 | 0 |

The car took route 14 from Oakland meter 9 via W3 to the estimated
Fremont/Folsom exit. The truck took route 9 from Essex via E3 to I-80
lane 3 in Oakland. Both travelled 13,373.28 m. The route numbers and
vehicle slots are zero-based within each direction. The
[checkpoint table](studies/0081-trips.csv) gives the vehicle and citizen
IDs, section, motion and constraint at each pause.

### Reading the clocks

The headless report and the panel below the speed chart summarize the
whole recording. The clock above the map follows the selected movement.
Each day tick indexes one movement, starting at zero. There are 12 steps
per second. Use exact steps for arithmetic because displayed seconds
round to hundredths.

For the car, **Request** marks desired departure at step 345,564
(`request_tick`). **Admitted** marks actual departure at step 345,572
(`admit_tick`). **Arrived** shows the end of the final movement, so the
arrival time is step 380,754 (`exit_tick + 1`).

- Departure delay (`offmap_steps`) is 345,572 − 345,564 = **8 steps**.
- Time in the network is 380,754 − 345,572 = **35,182 steps**.
- Elapsed time from desired departure (`travel_steps`) is
  8 + 35,182 = **35,190 steps**.
- Stopped time on the road (`stopped_steps`) counts zero-speed poses
  within those 35,182 steps. It excludes the wait before entry.

[Immediate entry](words-that-matter.md#when-does-the-clock-start)
means zero departure delay. A trip still waiting at cutoff has a wait
so far. Its actual departure, arrival and final durations remain unset.
Both recorded vehicles arrived. Both clients reject incomplete evidence.

One braking episode can include many steps with decreasing speed.
A move to the next link does not imply a change of deck lane.

## Read a braking decision

The ruler starts at the vehicle’s front before it moves. The vertical
salmon line marks the farthest permitted position in the visible 30 m.
The gold segment is the actual movement. When following a vehicle on the
same link, available travel ends 2 m behind its rear. At merges and splits
the limit can instead come from the junction or a different branch.
The display gives a bumper gap only for an identified same-link leader.

At **First brake** in the westbound trip, the car was moving 1,429 mm
per step. The distance to stop if it held that speed this step is the
sum of 1,429, 1,391, 1,353 and so on, decreasing by 38 mm per step down
to zero. That takes **27.588 m**. Only **27.478 m** was available, so it
advanced 1,426 mm. At **First stop** it was 2 m behind slot 40,062.

For the truck, the same calculation gives **21.186 m** against **20.889 m**
available before the merge. The truck slowed from 1,250 to 1,241 mm per
step. By its first stop the merge had been granted but there was no
room to advance. Eight steps later the truck entered E3. These limits
come from the [Rust model](../crates/citiesspire-traffic-sim/src/traffic.rs).
The prescribed gaps and synthetic route choices lack field validation.

## How replay is checked

1. **Engine.** Rust runs the day with one worker and two workers. It
   compares the manifests, every active pose and every compact day
   record. The [trip recorder](../crates/traffic-case/src/day/follow.rs)
   also compares both selected decisions at each step before retaining
   one copy. A disagreement stops the run with the first difference.
   The extra records are written after the timed traffic loop.
2. **Headless.** The [audit](../prototypes/milestones/native_trip_reference.py)
   compares each day record byte for byte with the untagged run. It
   reconstructs link queues, checks the selected requests against demand,
   and checks the positions, braking bounds, order and exits. It reports
   the first mismatching tick and only writes a receipt after success.
   The day file does not contain all other drivers’ poses. Exact gap
   distances rely on the limiting position observed by Rust.
3. **2D.** The [viewer](../prototypes/milestones/native_trip_study.py)
   reads the same committed day and both trip files. It checks the
   approved day digest, recalculates trip statistics and compares all
   three digests, the selected identities, both trip summaries, midnight
   counts, final ledger and clearance against the headless receipt.
   **Check replay** repeats the file checks and compares them to the
   loaded trips. Both clients use Rust’s recorded decisions. Neither
   client chooses a speed or runs a second traffic model.

The full day matched **1,047,427 movements** across worker schedules,
including **4,612,865,655** active vehicle comparisons. All 62,002 tagged
movements agreed. The Windows and isolated Linux releases produced
byte-identical day, car and truck files. The day still covered all 37
paths and 225,040 cars plus 5,960 trucks. At midnight 761 vehicles were
still driving. All 231,000 arrived by 00:14:45.58 the next day, with
zero unserved and no cutoff.

## Cost of this run

One Windows release run on the i7-13700H gave the following measurements.
Each timed tick includes dispatch, movement and collection for twelve
substeps, including the in-memory capture of the selected decisions.

| Traffic workers | Timed ticks | Movement wall time | p95 per tick | Worst tick |
| ---: | ---: | ---: | ---: | ---: |
| 1 | 87,286 | 19.968 s | 0.4884 ms | 2.3131 ms |
| 2 | 87,286 | 15.739 s | 0.3968 ms | 2.3629 ms |

The whole native process took **47.95 s** with a **97.6 MiB** peak
working set, including demand, both schedules, checks and file output.
The headless Python audit and viewer ran separately. Timings and playback
controls are excluded from replay equality. This run took longer than
the earlier #0080 measurement. The runs were taken at different times
under uncontrolled host load, so they cannot isolate the recorder’s cost.
