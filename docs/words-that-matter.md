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

## What do the roads look like to the engine?

The modeled Bay Bridge has **five lanes in each direction**. Its workday
scenario divides each direction's deck into three consecutive parts. Part 1
is 3,040 m long. In the terms below, westbound part 1 is **one link with
five lanes**, and the westbound deck is **3 links**, each with five lanes.
Both directions together make 6 links, because a link carries traffic
one way.

| Term | Definition |
| --- | --- |
| **Road network** (`RoadNetwork`) | The nodes and links that vehicles can travel on, without any traffic. It never changes during a run, and several runs can share it. Its `network_` ID derives from its contents, names included, so the same network always has the same ID. |
| **Node** (`Node`) | A place where links start, end or meet, such as an intersection, a ramp split or the edge of the modeled area. A vehicle trip starts at one node and ends at another. |
| **ID** and **name** | A node or link always has an ID, such as `node_` and a UUID. It never changes. It can also have a **name**, a label for people that no other node or link of the same network shares. Renaming a road changes neither its ID nor any traffic. The network gets a new `network_` ID, because its contents changed. |
| **Link** (`Link`) | One stretch of road in one direction, from one node to another. It has a length and holds its lanes. A two-way street is two links. |
| **Lane** (`Lane`) | One lane of a link. Count from **1 at the driver's left**. |
| **Connection** (`Connection`) | Permission to continue from one lane to another where their links meet. A lane without one leads out of the network. SUMO uses the same word. GMNS calls it a movement. |

MIT's introductory lecture draws [streets as links and intersections as
nodes](https://ocw.mit.edu/courses/1-225j-transportation-flow-systems-fall-2002/resources/lec4networks2/)
(1.225J, Lecture 4, pages 3 and 4). FHWA's [microsimulation guidelines, PDF page 56](https://rosap.ntl.bts.gov/view/dot/43570/dot_43570_DS1.pdf#page=56)
also use links and nodes. Ideally each link has uniform geometry, so a
node can also mark where the road changes shape.

**Translate these when exchanging data.**

- [GMNS](https://github.com/zephyr-data-specs/GMNS), a shared format for
  routable networks, also uses nodes and links and [numbers the leftmost
  through lane 1](https://github.com/zephyr-data-specs/GMNS/blob/main/docs/spec/lane.md).
  It gives left-turn lanes negative numbers. A GMNS segment is a portion of a link.
- [SUMO](https://sumo.dlr.de/docs/Networks/SUMO_Road_Networks.html) calls
  a link an **edge** and a node a **junction**. Its edges are one-way and
  contain lanes, like our links. It numbers lanes from **0 at the right**.
  In a five-lane link, our lane 1 is SUMO's lane 4.
- Earlier CitiesSpire records and designs say **segment** or `road_segment_`
  for a link. FHWA's [multiresolution modeling guidebook, PDF page 30](https://rosap.ntl.bts.gov/view/dot/60726/dot_60726_DS1.pdf#page=30)
  treats the two as synonyms. Use link in new work.
- In the bridge workday (`traffic-case`), the Rust type `Link` and the
  recorded `links` field mean one section of a **single lane**. The five
  parallel sections `west.deck.D1.part.1` through `west.deck.D5.part.1`
  make what this glossary calls one link with five lanes. Recorded keys
  keep their names. `D1` to `D5` are diagram positions. They are not lane
  numbers counted from the driver's left.
- The bridge's `RoadNetwork` does use five-lane links, but its lanes keep the
  `D` numbers. Eastbound D1 is at the driver's left. **Westbound D1 is at the
  driver's right.** A driver free to pass on either side takes the lower
  number, so a westbound driver goes right. Renumbering would change the
  accepted recordings.

## What is one run?

| Term | Definition |
| --- | --- |
| **Simulation run** (`SimulationRun`) | One execution of the simulation on a road network. It has exactly one seed and its own rules, trips, clock and vehicles. Its `run_` ID is new each time, including after a restore, and never enters a committed turn or checkpoint. |

Suppose we want to know whether a passing rule helps on the westbound
deck. Run the current rule and the new rule on one road network, both with
seed 42. That is **one network, two runs and one seed value**. The two runs
face the same demand, so the rule is the intended difference. To ask
whether the result was luck, repeat the pair with seeds 43 and 44. That
makes **six runs**, each with one seed. FHWA's guidelines compare
"simulation runs" and advise [varying the random number seed across several
of them, PDF page 87](https://rosap.ntl.bts.gov/view/dot/43570/dot_43570_DS1.pdf#page=87)
when analyzing alternatives.

A `session_` ID in a recording labels one opening of a demo window. One
session can cover many runs, because Restart begins another. Sessions
belong to the client. The engine has no such concept.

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
| **Seed** (`seed`) | The recorded value that selects the simulation's random draws together with their keys. Each [simulation run](#what-is-one-run) MUST have exactly one, shared across all stochastic components. Use the same seed to compare two policies. Use different seeds to check whether a result is luck. Its width is a separate question. |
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
