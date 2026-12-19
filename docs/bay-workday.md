# What does another Bay Bridge lane buy?

In the seed 42 experiment the fifth westbound lane saves **under a second**
per morning trip. The fifth eastbound lane saves **9 minutes 47 seconds**
per afternoon trip. A sixth lane in either of those cases saves less than
one second per trip. The direction matters because the two exit roads have
different assumed capacities. These are results for a synthetic workday.
They cannot establish how many lanes the real bridge needs.

[Run the experiment](../prototypes/milestones/README.md#compare-a-bay-bridge-workday)
or examine the [headless analysis](../prototypes/milestones/day_study.py).
The annual counts set the scale. No calibration to observed travel times,
queues, arrivals or exit capacities has been performed.

## Follow the queue

One westbound lane can serve 1,800 cars per hour in this model. Four can
serve 7,200. At four lanes the westbound receiving road, rated at 6,500,
has the lowest nominal capacity. Compare four and five westbound lanes.
The largest sampled queue upstream falls from 3,085 vehicles to 1,604,
but the largest downstream grows from 3,051 to 3,958. Those maxima can
occur at different times. The extra space lets more drivers reach the
queue on the far side. Morning mean travel time stays at 52.33 minutes.

Eastbound, the receiving road is rated at 7,500 cars per hour. The fourth
lane leaves the deck below that rate. The fifth takes it above. In the
afternoon the mean falls from 37.21 to 27.43 minutes. Light demand can
make extra capacity irrelevant even before the exit becomes limiting.
A capacity label identifies the smallest rating. The actual waits show
whether drivers encounter it.

| Fixed lanes west + east | Finished by midnight | Still waiting or travelling | Time after midnight to last exit |
| --- | ---: | ---: | ---: |
| 1 + 1 | 79,073 | 151,927 | 43 h 32 m 07 s |
| 2 + 2 | 147,387 | 83,613 | 12 h 27 m 24 s |
| 3 + 3 | 213,902 | 17,098 | 2 h 33 m 02 s |
| 4 + 4 | 230,242 | 758 | 12 m 59 s |
| 5 + 5 | 230,242 | 758 | 12 m 59 s |
| 6 + 6 | 230,242 | 758 | 12 m 59 s |
| 4 + 2 | 186,919 | 44,081 | 12 h 27 m 24 s |
| 2 + 4 | 190,710 | 40,290 | 11 h 23 m 53 s |

All 231,000 vehicles eventually finish each plan. Even an uncongested
late departure can still be travelling at midnight. Holding the total
at six lanes, three each way finishes more trips by midnight than either
fixed asymmetric allocation. Changing directions during the day would
require stopping admissions, draining the affected lane and confirming
clearance before reopening. This experiment keeps every lane fixed.

## What Caltrans measured

The [California Department of Transportation Traffic Census](https://dot.ca.gov/programs/traffic-operations/census)
supplies three 2024 workbooks. References below use worksheet 2 and
one-based Excel row numbers. The [source and reuse record](../CREDITS.md#caltrans-bay-bridge-counts)
identifies the editions.

- [Traffic volumes](https://dot.ca.gov/-/media/dot-media/programs/traffic-operations/documents/census/2024/2024-traffic-volumes-ca-a11y.xlsx),
  row 3214. District 04, I-80, Alameda County, postmile 1.989, Bay Bridge
  toll plaza. Annual average daily traffic (AADT) is 231,000 across both
  directions. Back and ahead refer to the sides of a count location along
  increasing postmiles. Adding these two fields would count traffic twice.
  The annual report uses an October–September counting year and may adjust
  sampled counts. It supplies no complete weekday profile at this location.
- Rows 3210 and 3205 give the separate left and right alignments at
  San Francisco postmile 7.719 near Yerba Buena Island. The ahead volumes
  are 117,000 and 114,000. We use these as westbound and eastbound daily
  allocations respectively. They reconcile to the plaza total. They are
  a nearby proxy for the split at the plaza.
- [Truck traffic](https://dot.ca.gov/-/media/dot-media/programs/traffic-operations/documents/census/2024/2024-truck-aadt-a11y.xlsx),
  row 1573. Use the bridge side of the toll plaza (back leg), 5,960 trucks
  included in 231,000 vehicles, or 2.58%. The workbook reports verification
  fields 0 and V. A 2024 publication year does not establish a fresh truck
  classification count. We use one truck class for all axle groups and
  distribute it proportionally between directions.
- [Peak hours](https://dot.ca.gov/-/media/dot-media/programs/traffic-operations/documents/census/2024/2024-ca-peak-hours-a11y.xlsx),
  row 584. Control station 500, ahead leg at the same Alameda postmile,
  reports 9,368 westbound on a Tuesday in October and 8,542 eastbound on
  a Thursday in October. Caltrans records the **end** of the hour.
  The [hour definitions](https://dot.ca.gov/-/media/dot-media/programs/traffic-operations/documents/census/peak-hour/f0017710-peak-hour-definitions-k-and-d-factors.pdf)
  place these observations at 04:00–05:00 and 13:00–14:00 respectively.
  The two peaks come from different days and a different leg from the truck count.

We used no station time series from [PeMS](https://dot.ca.gov/programs/traffic-operations/mpr/pems-source).
There is no verified continuous weekday series or missing-interval audit in
this experiment. We set proposed departures equal to the annual daily scale,
hold those two directional hours fixed, and allocate each remaining total
across the other 23 hours using [explicit synthetic weights](../prototypes/milestones/day_demand.py).
The hourly profiles are available in the headless output. Observed flows
may understate attempted trips when a queue constrains throughput. Repeating
the same requests isolates the lane change. There is no induced demand,
departure-time adjustment, diversion, suppressed travel or next-day demand.

## Accounting and replay

The [event model](../prototypes/milestones/day_flow.py) starts empty at
midnight. Cars and trucks enter a finite approach, cross a finite deck and
leave through a finite receiving road. The two directions are independent.
This makes it possible to combine the twelve directional runs into eight
plans without changing any individual journey. There are no simulated
signal changes, ramp changes, collisions or lane changes.

| Assumption | Approach | Deck | Receiving road |
| --- | ---: | ---: | ---: |
| Free travel | 180 s | 420 s | 180 s |
| Vehicle slots | 600 | 900 per lane | 500 |
| Westbound cars/hour | 10,800 | 1,800 per lane | 6,500 |
| Eastbound cars/hour | 12,000 | 1,800 per lane | 7,500 |

Vehicles keep their order. Trucks use two service headways and one storage
slot. Each vehicle waits for the next available service time and for space.
A full exit backs traffic onto the deck, a full deck holds the approach,
and a full approach leaves requests outside the modelled road. This is
an aggregate queue approximation. Storage is shared across each deck.
The model does not resolve lane-by-lane driver interactions. Service uses
integer fractions of a second. Each public event rounds up to a whole
second before travel and wait measures are calculated.

- Group by requested departure, 04:00–10:00, 13:00–19:00 or all day,
  with the ending hour excluded. Compare each trip to its counterpart with
  one fewer lane in the selected direction. Means include the whole drain.
- Count a trip as finished by midnight if it exits by second 86,400.
  Unfinished includes vehicles outside. Every request has a route, so
  unserved is zero. The chart samples every 900 seconds. A wait begins
  when the vehicle is ready and ends just before release. Sample peaks
  can miss a shorter spike. **Clear** selects the first sample at or after
  the last directional exit. The combined drain time uses the actual last
  reported exit.
- Upstream wait includes time outside and delays entering the deck.
  Downstream wait includes time held on the deck and at the final exit.
  Each trip takes 780 free seconds plus those waits. The outside count is
  a subset of the upstream queue. On-road counts include moving vehicles.
- A stable direction and ordinal identify each request in the seeded
  `bay-workday` world. An optional JSONL ledger expands those keys into
  typed vehicle and lane IDs. For each directional plan the summary includes
  a SHA-256 digest of FIFO rows. Each row contains eight unsigned 32-bit
  little-endian integers in order of slot, request second, truck flag,
  lane number, admission, entry, transfer and exit seconds. Lane numbers
  start at one. Slots start at zero per direction.
- **Check replay** regenerates requests and runs the model again. It compares
  canonical records including setup, quarter-hour samples, cumulative results
  and trip digests. The first differing record pair is retained locally.
  This verifies repeatability of the Python prototype. It does not validate
  a new language port or a real bridge forecast.
