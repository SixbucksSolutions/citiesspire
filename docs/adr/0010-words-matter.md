# ADR0010 · Words Matter (and Use Theirs)

**Accepted · 2026-12-21 · #0114 · Domain language across the engine and clients**

## Decision

Use the words practitioners use for the concept they mean. A planner
should recognize the same quantity in an API, an exported study and a
map. A name that makes sense only to the author of a demo is a poor
choice for a reusable interface.

### How to choose and verify a name

1. Define the thing being counted or the event being timed. State the
   population, units and boundaries when they affect interpretation.
2. Check a primary domain source and how established tools use the term.
   Link the evidence beside the definition. If usages differ, name the
   convention we chose and explain the difference. Avoid inventing a
   standard where there is none.
3. Use the same meaning across public types, fields, language bindings,
   reports, controls, documentation and examples. Follow each language’s
   spelling conventions. A display label can use ordinary words.
4. Ask an independent reader to interpret a worked example from the
   published names and definitions. If they need the implementation to
   tell what was measured, revise the name or definition.

Apply this whenever a new domain enters CitiesSpire. During
[P3MC30](../iterations.md#adr-review-and-groom), check decisions against
actual names and examples in use.

## First application · A vehicle trip

A household travel survey counts one vehicle trip even when several
people ride together. [The 2022 National Household Travel Survey guide](https://nhts.ornl.gov/assets/2022/doc/2022%20NextGen%20NHTS%20%20User%27s%20Guide%20V1_PubUse.pdf#page=30)
uses that counting unit for private vehicles. [Aimsun Next](https://docs.aimsun.com/next/26.0.0/UsersManual/ODMatrixEditing.html)
distinguishes trips by vehicles from trips by individuals. In
[SUMO’s trip input](https://sumo.dlr.de/docs/Demand/Shortest_or_Optimal_Path_Routing.html#trip_definitions),
a trip can specify an origin, destination, departure time and vehicle type.
[SUMO’s trip output](https://sumo.dlr.de/docs/Simulation/Output/TripInfo.html)
distinguishes actual departure from delay before entry.

Use **vehicle trip** (`VehicleTrip`) for one planned journey by one vehicle
from origin to destination in the [portable demand contract](0009-traffic-engine-and-demand.md).
The name is our API choice. A trip can be planned without knowing the
route or whether it will be served. Keep the trip distinct from the
vehicle, its occupants and the command that submits it.

| Term | Meaning in CitiesSpire |
| --- | --- |
| Origin and destination | Where the trip is intended to start and end. |
| Route | The path chosen between them. A different route can serve the same trip. |
| Desired departure time (`desired_departure_time`) | When the source wants the vehicle to start. |
| Actual departure time (`actual_departure_time`) | When the vehicle enters the modeled road network. The engine calls this admission. |
| Departure delay | Actual minus desired departure time, measured before entry. |
| Arrival time | When the trip ends under the stated exit rule. In the bridge study the rear must clear. |

For a pending or rejected trip, show the outcome and leave unobserved
event times unset. An unknown departure delay is different from zero.
Count planned, admitted and completed trips separately. Preserve distinct
trips with identical attributes, and recognize a retry by its stable
source key. A trip list keeps deterministic order.

## Why the distinction changes a report

[Trip lab](../two-commutes.md#two-recorded-trips) records westbound car
40,067 at movement 345,564 and admits it at 345,572. The delay is eight
movements, or two-thirds of a second. The car’s final movement is 380,753.
Its end is the start of 380,754. Each second contains 12 movements.

- **Elapsed time from desired departure** includes 35,190 movements.
- **Time in the network** includes 35,182 movements.
- **Stopped time on the road** excludes the eight movements before entry.

Both elapsed figures are useful. Label the starting event so a reader
can tell which one they have. The earlier record remains valid.

## Compatibility

The prototype’s [Rust request](../../crates/traffic-case/src/workday.rs)
and [Python request](../../prototypes/milestones/day_demand.py) have
different responsibilities. Map their fields by meaning. A record that
lacks endpoints needs scenario context to describe a full trip.

Retain existing identifiers, units, creation times, schema keys and
committed replay bytes when improving names. Document any legacy aliases.
A changed meaning requires explicit versioning and compatibility checks
under [ADR0003](0003-game-logic-messages.md) and the
[turn contract](../turn-contract.md). Keep [ADR0007](0007-units-and-time.md)
for units and display preferences. This decision does not change the
simulation, adopt a new metric or prescribe an implementation language.
