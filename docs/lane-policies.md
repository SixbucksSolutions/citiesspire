# Who benefits when one driver passes?

**Westbound car 11,753 arrived 2.75 seconds earlier. The truck it passed
arrived 5 seconds later.** Across the remaining 230,999 trips, including
that truck, the delays outweighed the gains by 3,986 seconds in total.

[Open Pass lab](../prototypes/milestones/README.md#compare-four-lane-policies)
to watch both versions of the trip on the same clock. This is a controlled
comparison on one synthetic Bay Bridge workday. Its strongest result is
that the engine can trace how a single decision affects other drivers.
The magnitude and sign of the effect depend on the model.

## One permission changes

Both runs start with the same mixed policy. Even-numbered request slots
in each direction have permission to pass. In **Mixed + one**, westbound
slot 11,753 also gets permission. That is the only change to the inputs.
The driver still needs a safe opportunity.

We selected the first qualifying odd-numbered westbound car whose
departure and opportunity fell in the 04:00–10:00 morning window.
The [selection test](../crates/traffic-case/src/day/crossing/tests.rs)
uses the mixed run up to the decision and breaks ties by slot. It reads
no arrival outcomes. This deliberately samples a driver with a chance to
pass. It cannot estimate how often a randomly chosen driver would benefit.

The car requested departure at 04:16:23 on route 18, from Oakland meter
12 to the fourth San Francisco receiving lane. At 04:27:57 it was
following truck 11,728 in W4. It moved into W5, overtook the truck
and returned to W4. The car was 69.223 m farther along the deck at the
end of the return than it was at that instant in the mixed run.

| Car 11,753 | Mixed | Mixed + one |
| --- | ---: | ---: |
| Arrival | 04:36:16.83 | 04:36:14.08 |
| Request to exit | 19 min 53.83 s | 19 min 51.08 s |
| Waiting | 2 min 44.17 s | 3 min 10.17 s |
| Braking episodes | 72 | 71 |
| Movements spent braking | 1,040 | 1,257 |

The car waited 26 seconds longer yet arrived earlier. It spent 28.75
fewer seconds moving. A count of stops or braking episodes alone would
miss part of the story.

### Where the effect spread

- Apart from the recorded policy declaration, day records agree up to
  movement 192,924. The first different event is the car starting to pass.
- At movement 198,888 the mixed run released the truck. The other run
  released the car at that same movement. The truck then cleared 60
  movements later. Vehicles compete for shared exit capacity in each
  direction. A different release order can change later gaps, entry times
  and subsequent passing opportunities.
- Some 51,226 vehicles arrived earlier and 41,124 later. The remaining
  138,650 had identical arrival times. All 114,000 eastbound trip records
  were unchanged. The largest gain was 228.92 seconds for westbound slot
  30,270. The largest delay was 190.08 seconds for westbound slot 33,355.
- The gains add up to 119.754 vehicle-hours and the delays to 120.861.
  The net loss was 3,983.25 vehicle-seconds **including** the selected car,
  about 0.017 seconds per trip averaged across the day. Many arrivals
  shifted even though the net difference was small. The
  [hourly breakdown](studies/0119-hours.csv) groups trips by request hour.

## Four policies on the same day

Every run uses [the approved day](full-day.md), seed 42, all 37 assigned
paths, 225,040 cars and 5,960 trucks, identical stable vehicle and citizen
IDs, the same admission and exit capacities and twelve movements per
second. All four runs served all 231,000 requests. Every last exit was
14 min 45.58 s past midnight. There were no unserved trips or cutoffs.

| Policy | Passes | Braking episodes | Peak waiting | Waiting in vehicle-hours | Unfinished at midnight |
| --- | ---: | ---: | ---: | ---: | ---: |
| Required only | 0 | 35,954,640 | 3,903 | 35,368.89 | 761 |
| Mixed | 623 | 36,163,410 | 3,952 | 35,352.76 | 761 |
| Mixed + one | 625 | 36,252,206 | 3,920 | 35,324.10 | 761 |
| All eligible | 4,712 | 37,653,313 | 3,920 | 35,507.16 | 754 |

A pass includes both lane changes. A braking episode begins when the
recorded forward speed decreases after a step with no decrease. It can
last multiple steps and includes small adjustments. Waiting combines
stopped vehicles on the road and requests still outside the entry gate.
Peak waiting is the largest simultaneous count. Travel time starts at
the requested departure and ends when the rear clears the last link.

| Comparison | Earlier | Later | Unchanged | Net vehicle-hours saved |
| --- | ---: | ---: | ---: | ---: |
| Mixed vs required only | 104,579 | 77,093 | 49,328 | +119.84 |
| All eligible vs required only | 89,292 | 114,099 | 27,609 | −120.28 |
| Mixed + one vs mixed | 51,226 | 41,124 | 138,650 | −1.11 |

See [exact trip totals](studies/0119-effects.csv) and the
[policy measurements](studies/0119-policies.csv). One step is 1/12 second.
Saved steps equal reference exit tick minus variant exit tick. Braking
and waiting deltas use variant minus reference. The request time cancels
because the pair uses the same departure. The totals reconcile against
the independently accumulated time spent in the system.

## What counts as a safe opportunity

The [Rust policy](../crates/citiesspire-traffic-sim/src/traffic/passing.rs)
extends the [single-approach experiment](iterations.md#accepted-demo--test-discretionary-lane-changes)
to the workday. All policies retain required merges, splits and exits.
Optional moves are deliberately narrow.

1. At a whole simulated second, consider a car at least 100 m into a
   deck section behind a cruising truck. The car must be travelling at
   least as fast as the truck. Their fronts must be within 50 m.
2. Check the adjacent lane’s rear gap and the space ahead in both lanes.
   Require enough distance to pass and return before the next section.
   Resolve competing requests by original slot and then adjacent link.
   Reserve the pair of sections against another pass until the car returns.
   Ordinary following traffic keeps moving.
3. Each lane change takes 36 movements. Both lanes are occupied during
   those three seconds. The car occupies one position in the ledger.
   An assumed 3.6 m lateral crossing uses 100 mm of the distance budget
   each movement and caps forward travel at 1,425 mm per movement.
   The model checks the gaps again when entering and releasing each lane.
   The viewer interpolates lateral placement between the recorded events.

The model excludes opportunistic jumps between stopped queues, arbitrary
weaving and route changes. Only cars behind cruising trucks can qualify,
even under **All eligible**. The mixed policy uses slot parity, which
can correlate with the deterministic route rotation. It is not a random
sample. The shared exit meters and conservative reservations can amplify
small changes. Testing more demand profiles, policies and observed
behavior would be necessary before recommending a lane rule in the field.

## Replay and performance

For each policy, the native executable compares one and two workers at
every movement, including poses, lane reservations, return deadlines,
events and committed turn bytes. It also compares the complete policy
records, which include trip outcomes and the selected trajectory.
All 1,047,427 movements matched within each policy. The required-only
stream matched #0080 byte for byte. A second set of runs reproduced all
four day files and all four policy files, including after additional live
gap checks. Timing measurements are separate.

The [headless audit](../prototypes/milestones/native_policy_reference.py)
checks the common births, assigned paths, admission and exit events, lane
use, waiting totals, midnight backlog and clearance. It reconstructs the
selected car’s braking and waiting from its movement history. Other
vehicles’ braking totals rely on native instrumentation. The viewer checks
the audit receipt and retained files. The 4,189,708 matched movements on
screen sum the four within-policy comparisons.

| Policy | Two-worker p95 | Two-worker worst | Peak active | Native process | Peak working set |
| --- | ---: | ---: | ---: | ---: | ---: |
| Required only | 0.559 ms | 2.788 ms | 8,379 | 98.70 s | 128.17 MiB |
| Mixed | 0.563 ms | 6.973 ms | 8,398 | 97.41 s | 128.81 MiB |
| Mixed + one | 0.585 ms | 10.286 ms | 8,396 | 96.81 s | 127.59 MiB |
| All eligible | 0.541 ms | 2.283 ms | 8,379 | 89.36 s | 129.21 MiB |

Windows release on a Core i7-13700H, inherited processor affinity.
Each timed tick covers both directions and twelve movement updates, with
dispatch and collection. The process measurement includes both worker
schedules, comparison, instrumentation and disk output. Python audit and
playback ran separately. Other tests were running on the laptop. These
are observations under load, unsuitable for ranking the policies by CPU
cost or estimating a full city's performance.
