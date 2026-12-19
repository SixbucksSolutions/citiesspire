# Reading traffic results in CitiesSpire

These are discussion notes for the [backlog](iterations.md#tagged-backlog)
and the [queued multi-seed discussion](iterations.md#iteration-3--discuss-whether-a-traffic-improvement-holds-across-seeds).
The goal is to make the game useful to planning students. Each idea is
open for discussion when its turn comes.

| Card | Question to discuss |
|---|---|
| #0042 | Would a [time–space diagram](https://ops.fhwa.dot.gov/publications/fhwahop08024/chapter6.htm) make signal coordination clearer? Plot distance against time, overlay the greens and follow the group behind the first car. |
| #0043 | Which professional terms and measures should players see? The exercise below illustrates one possible approach. |
| #0044 | Could a speed heat map lead students to a bottleneck, then a [vehicle replay](https://ops.fhwa.dot.gov/trafficanalysistools/tat_vol4/sec4.htm) help diagnose it? |
| #0045 | How many matched runs would support a comparison, and how should we communicate uncertainty? |
| #0046 | Which observed traffic data would let us calibrate a corridor and independently test its predictions? |
| #0047 | Could we adapt the [Virginia I-66 study](https://vtrc.virginia.gov/reports/all-reports/22-r5/) into an experiment with tolls, carpooling and diversion? |

## An example planning question

**Which bridge plan moves more vehicles, and which saves more time?**
Those questions call for different *measures of effectiveness* (MOEs).
An MOE tells us how well a design meets a specific objective.
[FHWA's guide to traffic measures](https://ops.fhwa.dot.gov/publications/fhwahop08054/execsum.htm)
is a starting point for choosing one.

## A short exercise with Bridge choices

Open [Bridge choices](../prototypes/milestones/README.md#compare-bridge-capacity-and-route-choice)
with seed 42. Keep the 64 trips and signal plans fixed. Predict which
alternative will win before looking at the table.

1. Select **Tick 90** and switch plans. For each plan, divide finished
   trips by 90. Where would you place a counter to measure bridge flow
   instead of the network's trip completion rate?
2. Select **Peak entry** and **Peak after**. Where did the queue grow?
   Check the clock. The two peaks may occur at different times.
3. Select **Last arrival**. Compare mean travel time for the same vehicles
   across plans. How many people benefited? What data would you need
   to answer that last question?

| Seed 42 | Finished by tick 90 | Completed trips per tick | Mean trip time after all 64 finished |
|---|---:|---:|---:|
| Existing Bay Bridge | 26 | 0.289 | 102.05 ticks |
| Wider Bay Bridge | 26 | 0.289 | 99.71 ticks |
| Both bridges | 27 | 0.300 | 100.21 ticks |

**Interpretation.** Opening the second bridge finished one more trip by
the cutoff. Widening saved the most time on average. To measure bridge flow,
count crossings at a fixed point on the deck in a stated direction and
interval. To count people, we also need vehicle occupancy. Virginia's
[I-495 NEXT study, section 6](https://495next.vdot.virginia.gov/documents/studies/2022-01-14_final_signed_copy_of_i-495_next_ijr_addendum.pdf#page=16)
illustrates how engineers report person throughput alongside other measures.

## What the prototype measures

| Readout | How to read it |
|---|---|
| **Exits/t** | Network trip completion rate. Count final exits through tick 90 and divide by 90 ticks. Report unfinished and unserved requests separately. |
| **Mean and p95** | Travel time from request to final exit for vehicles that finish in every plan. Sort times from shortest to longest. For 64 trips, the 61st is the nearest-rank 95th percentile. This describes variation across trips in one run. [Day-to-day reliability](https://ops.fhwa.dot.gov/publications/tt_reliability/brochure/) needs comparable journeys on different days. |
| **Entry ↑ and After ↑** | Maximum stopped vehicle counts sampled at tick boundaries through tick 90, summed across directions and crossings at each sample. A [physical queue length](https://ops.fhwa.dot.gov/trafficanalysistools/tat_vol3/sect6.htm) also needs a location, a definition of queued traffic and the extent of the line. The demo allows unlimited storage after a crossing. |
| **Total wait** in [Signal coordination](../prototypes/milestones/README.md#coordinate-two-traffic-lights) | Stopped time summed across vehicles, including pending admissions, in vehicle-ticks. [Control delay](https://ops.fhwa.dot.gov/trafficanalysistools/tat_vol4/app_h.htm) also accounts for time lost slowing down, moving up in a queue and accelerating. |

## What to ask before adopting a measure

Can we explain the professional term in plain language? What was counted,
where, over which interval, in what units and relative to which baseline?
Could a student reconstruct the number from recorded events and distinguish
it from an original game measure such as Nav Advantage?

The current prototypes use simulation ticks. Before reporting Highway
Capacity Manual level-of-service grades, we would need to identify the
facility-specific method and check whether we have the required inputs.
[FHWA's intersection guide](https://highways.fhwa.dot.gov/sites/fhwa.dot.gov/files/2022-06/fhwasa13027.pdf#page=163)
describes the lane-group analysis behind signalized intersection results.

Identical replays establish repeatability. Predictions about a real corridor
would require calibration against observed traffic, separate validation
data and uncertainty estimates across representative conditions.
See FHWA's [calibration guidance](https://ops.fhwa.dot.gov/publications/fhwahop18036/chapter5.htm)
and [alternatives analysis](https://ops.fhwa.dot.gov/publications/fhwahop18036/chapter6.htm).
