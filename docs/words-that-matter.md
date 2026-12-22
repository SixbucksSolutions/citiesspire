# Words That Matter

> The key words "MUST", "MUST NOT", "REQUIRED", "SHALL", "SHALL NOT", "SHOULD", "SHOULD NOT", "RECOMMENDED", "NOT RECOMMENDED", "MAY", and "OPTIONAL" in this document are to be interpreted as described in [BCP 14](https://www.rfc-editor.org/bcp/bcp14) [[RFC2119](https://www.rfc-editor.org/info/rfc2119/)] [[RFC8174](https://www.rfc-editor.org/info/rfc8174/)] when, and only when, they appear in all capitals, as shown here.

This glossary is the authority for domain vocabulary in CitiesSpire.
Each concept MUST have **one canonical term and definition** across the engine,
demand generator, clients and studies. Map external labels and legacy
fields to that term at the boundary. [ADR0010](adr/0010-words-matter.md)
explains how to choose terms.
The examples below describe the Bay Bridge prototype. They do not imply
that a reusable API has shipped.

## What counts as a trip?

A driver and two passengers go from home to the same school in one car.
Count **one vehicle trip** and **three person trips**. If all three ride
home together, the round trip totals two vehicle trips and six person
trips. Occupancy changes person counts without changing vehicle counts.

| Term | Definition |
| --- | --- |
| **Trip** | One journey from an origin to a destination. Specify whose journey and whether the count covers planned, started or completed trips. |
| **Person trip** | One person’s one-way journey. Count each traveler, including the driver. |
| **Vehicle trip** | One vehicle’s one-way journey, independent of occupancy. In a demand plan, `VehicleTrip` describes the intended journey. A vehicle can make many trips, and a planned trip may never start. |
| **Origin and destination (OD)** | The specified start and end of a trip. State whether they represent real places, zones or entry and exit points in the modeled network. |
| **Route** | The ordered path through the network between the endpoints. Two trips can share a route. A reroute can change the path during one trip. |

The [National Household Travel Survey guide](https://nhts.ornl.gov/assets/2022/doc/2022%20NextGen%20NHTS%20%20User%27s%20Guide%20V1_PubUse.pdf#page=30)
illustrates the distinction for household vehicles. CitiesSpire uses
the vehicle counting convention for trucks too. See also the distinction
between vehicles and individuals in [Aimsun Next](https://docs.aimsun.com/next/26.0.0/UsersManual/ODMatrixEditing.html).

## How much travel is requested?

| Term | Definition |
| --- | --- |
| **Travel demand** | Travel people or goods require over a stated period. Report the unit, such as vehicle trips, and the area or OD pairs covered. A bottleneck can prevent some of that demand from being served. |
| **Trip generation** | In the conventional four-step planning model, estimating trip productions and attractions for each zone during a period. |
| **Trip distribution** | Estimating how many trips connect each pair of zones. |
| **Mode choice** | Selecting how to travel, such as by car or transit. |
| **Route choice** | Selecting a path for the trip. A scenario can also prescribe a path. |
| **Demand plan** | CitiesSpire’s ordered list of intended trips and desired departure times. Two identical-looking entries can represent two trips. A retry of the same logical entry represents one. |

The [University of Washington CEE 320 slides](https://courses.washington.edu/cee320ag/Lecture/Route_Choice.pdf#page=2)
separate these planning steps. [FHWA’s assignment guide](https://ops.fhwa.dot.gov/publications/fhwahop13015/sec6.htm)
describes counts by OD pair, time slice and vehicle type.

**Production and attraction** describe the roles of trip ends in a
demand model. Under the [CAMPO home-based trip convention](https://www.jeffersoncitymo.gov/CAMPO/CAMPO%20TDM%20Documentation_05242019.pdf#page=20),
home is the production end and school the attraction end on both legs.
For the ride home, school is the origin and home is the destination.
Keep the two pairs of terms distinct.

**Bay Bridge example.** The [workday scenario](bay-workday.md) starts
with a chosen total of 231,000 vehicle trips. The generator schedules
those trips using hourly weights. It does not estimate how many trips
a new neighborhood would produce. A vehicle count measured at the bridge
also cannot tell us how many drivers wanted to enter but were still waiting.

## When does the clock start?

For the [recorded crossing](two-commutes.md#two-recorded-trips), let
`r`, `a` and `e` be the values of `request_tick`, `admit_tick` and
`exit_tick`. These legacy fields index **movements** at 12 per simulated
second. The demand record’s `second` counts whole seconds. The formulas
below apply to this recording format.

| Term | Meaning in the traffic model | Seconds from midnight or duration |
| --- | --- | --- |
| **Desired departure time** (`desired_departure_time`) | When a trip is requested to start, even if the road is full. | `r / 12` |
| **Actual departure time** (`actual_departure_time`) | When the engine admits the vehicle to the modeled road network. **Admission** is that event. | `a / 12` |
| **Departure delay** | Time waiting to enter. Excludes stops after entry. | `(a − r) / 12` |
| **Arrival time** | When the trip meets the exit rule. Here the rear clears at the end of the final movement. | `(e + 1) / 12` |
| **Time in the network** | Duration from admission through arrival, including on-road stops. | `(e + 1 − a) / 12` |
| **Elapsed time from desired departure** | Duration from the requested start through arrival. Includes departure delay. | `(e + 1 − r) / 12` |
| **Stopped time on the road** | Time counted from on-road poses with zero speed. A subset of time in the network. | `stopped_steps / 12` |

For car 40,067, `r = 345564`, `a = 345572` and `e = 380753`.
The [checkpoints](studies/0081-trips.csv) give **8 steps of departure
delay + 35,182 steps in the network = 35,190 steps from desired departure**.
That last quantity is the prototype’s `travel_steps`. A report should
name the interval instead of making the reader infer it from “Trip time”.

An immediately admitted trip has zero departure delay. A requested trip
still waiting at the cutoff has no actual departure time yet. Report its
wait so far separately. Leave any time or final duration whose endpoint
was never observed unset. An incomplete recording is a data error, never
evidence that a trip was unserved.

[SUMO’s TripInfo](https://sumo.dlr.de/docs/Simulation/Output/TripInfo.html)
also distinguishes departure delay from duration in the network. Its
waiting-time measure uses a low-speed threshold. Check definitions before
comparing it with the zero-speed count above.

## What makes a driver's choice reproducible?

| Term | Definition in CitiesSpire |
| --- | --- |
| **Seed** (`seed`) | The recorded value that selects the simulation's random draws together with their keys. Each simulation MUST have exactly one, shared across all stochastic components. Its width is a separate question. |
| **Draw** | One pseudorandom sample for a declared purpose. |
| **Draw key** | Stable information identifying which sample a decision uses. It can include a driver, an opportunity and a purpose. It adds no seed or independent source of randomness. |
| **Stochastic behavior** | A model uses probabilities to choose among possible actions. A given choice can still replay exactly. |
| **Deterministic replay** | The same starting state, seed, models, configuration and ordered inputs reproduce identical committed turns within the supported build, including across worker changes and restore. |
| **Driver behavior model** | The rule that uses available information and driver state to propose an action. |
| **Worker** | An executor of simulation work. Assigning a decision to another worker cannot change the modeled driver. |

See [ADR0011](adr/0011-stochastic-driver-replay.md) for the example of
one gap and [ADR0012](adr/0012-driver-model-evidence.md) for how to assess
a model's credibility.

## Keeping definitions current

At [P3MC15 Docs Hygiene](iterations.md#post-milestone-order), the lead
checks this glossary against current contracts, labels, code and recorded
examples. Start with [course material](traffic-references.md#where-to-look-next) for terminology, then
verify the meaning with primary references and the actual implementation.
Resolve competing labels for the same concept. Mark local conventions
explicitly. Keep legacy field mappings usable.
Have a fresh reader reproduce one count and one timing calculation.
Record corrections and unresolved discrepancies on the hygiene card.
