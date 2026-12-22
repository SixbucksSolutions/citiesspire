# VehicleTrip v1 · From a planned journey to actual departure

> The key words "MUST", "MUST NOT", "REQUIRED", "SHALL", "SHALL NOT", "SHOULD", "SHOULD NOT", "RECOMMENDED", "NOT RECOMMENDED", "MAY", and "OPTIONAL" in this document are to be interpreted as described in [BCP 14](https://www.rfc-editor.org/bcp/bcp14) [[RFC2119](https://www.rfc-editor.org/info/rfc2119/)] [[RFC8174](https://www.rfc-editor.org/info/rfc8174/)] when, and only when, they appear in all capitals, as shown here.

Two cars want to leave Oak Street for the same school at 08:00:00. One
enters immediately. The other waits a second. A planner needs both trips
even if the recording ends before the second car gets in.

**Scope of #0134.** This is a portable contract with a small executable
example for one closed batch of proposals. The [engine and generator
walkthrough](independent-traffic.md) demonstrates the interface on direct
links and with the [accepted workday](full-day.md) inputs. The contract
defines neither a transport nor a production road model. See
[ADR0009](adr/0009-traffic-engine-and-demand.md) for who owns each
decision and [ADR0010](adr/0010-words-matter.md) for the terminology.

## Write a proposal

The inner `trip` is a [vehicle trip](words-that-matter.md#what-counts-as-a-trip),
one planned journey by one vehicle. The outer record tags that plan
with a stable key. **Submit** is the command to give this proposal to
the engine. A producer can publish the same record for analysis without
submitting it. The route is a separate path between the endpoints.

```json
{
  "version": 1,
  "source": "school",
  "key": "a",
  "trip": {
    "origin": "oak.entry",
    "destination": "campus.exit",
    "vehicle_type": "car",
    "desired_departure_time": 0,
    "vehicle_id": null,
    "traveler_ids": []
  }
}
```

| Field | Meaning |
| --- | --- |
| `version` | Integer 1 for this proposal and its outcomes. |
| `source`, `key` | Two tokens. The logical source owns its namespace. The key names one journey there for the run. Keep both stable across retries, producer replacements and worker changes. |
| `origin`, `destination` | Tokens naming the network entry and exit points in the scenario. Each resolves to a specific location, including direction, lane and longitudinal offset in meters where applicable. The town uses the upstream end of each entry and the downstream end of each exit. |
| `vehicle_type` | Token naming a scenario type. The type catalog owns physical parameters, including lengths in meters and speeds in meters per second. |
| `desired_departure_time` | Movement index when the vehicle first wants to enter the network. |
| `vehicle_id` | Existing vehicle reference or `null` for engine assignment. |
| `traveler_ids` | Ordered array of existing citizen references. Preserve order. An empty list supplies no identities and says nothing about occupancy. It creates no citizen. |

All fields are required, including nulls and empty arrays. Tokens are
case-sensitive, nonempty ASCII strings matching `[A-Za-z0-9._-]+` in
full. References use `vehicle_` or `citizen_` followed by a canonical
lowercase UUID with the [v4 layout](turn-contract.md#identity).
Indices and durations are integers from 0 through 4,294,967,295.
For JSON use UTF-8 and decimal integer tokens, without fractions,
exponents or negative zero. Booleans are distinct. Reject duplicate
fields before decoding loses them. Unknown versions, extra or missing
fields and malformed values invalidate the batch before any change.
Do not guess a version or round an off-grid input.

The scenario supplies the time origin and an integer
`steps_per_second` from 1 through 4,294,967,295. Movement **n** begins **n / steps_per_second**
simulated seconds after the origin. Count across midnight. In the town
example, step 0 starts at 08:00:00 and step 1 starts at 08:00:00.5.
See [ADR0007](adr/0007-units-and-time.md). Client clocks and playback
speed do not enter the calculation.

## Resolve one closed batch

The engine gathers all submissions before movement 0. It **MUST** own
validation, identity resolution, conflict order and safe admission.
Delivery order, retries and observer timing **MUST NOT** decide who
enters. The following rules give the expected results for the
[town fixture](../prototypes/milestones/fixtures/vehicle-trip/v1.json).

1. Group by the pair `(source, key)`. Identical trips within a group
   count once. Compare field values, ignoring object member order and
   preserving array order. If any differ, reject the whole key as
   `conflicting_key`. No variant wins. Equal trips under different keys
   remain distinct. Closing the batch freezes these inputs. This example
   has no later submission phase or amendment operation.
2. Check the remaining keys against the scenario in the order below.
   Keep the first applicable reason. A semantic rejection affects just
   that key. Other proposals can proceed.
3. At each movement boundary, consider due trips still awaiting admission
   in ascending order of `(desired_departure_time, source, key)`, using
   unsigned ASCII byte order for tokens. Earlier demand goes first.
4. When first due, resolve and claim the vehicle and any travelers
   together. A waiting trip keeps its claim. Reject a second claim as
   `identity_conflict` without taking any of its other identities.
   The fixture has no arrivals or releases. It cannot model a later
   journey by a vehicle that has finished a trip.
5. Check safe entry against current conditions and earlier grants.
   In the fixture, every origin can reach every destination. The
   engine grants one entry per unblocked origin per movement, in the
   order above. A blocked or already used entry leaves the trip waiting.
   Recheck at the next movement without another submission. This rule
   tests the interface only. Real admission depends on the road model.

| First failing check in step 2 | Reason |
| --- | --- |
| Source absent from authorized `sources` | `invalid_source` |
| Unknown entry in `origins` | `invalid_origin` |
| Unknown exit in `destinations` | `invalid_destination` |
| Unknown type in `vehicle_types` | `invalid_vehicle_type` |
| Existing vehicle absent from `vehicles` or registered there under another type | `invalid_vehicle` |
| Any traveler absent from `travelers` or repeated on this trip | `invalid_traveler` |

For a new vehicle use the [turn identity rule](turn-contract.md#identity)
with kind `vehicle` and creation key `["vehicle-trip-v1",source,key]`.
The scenario supplies a world token and its [one seed](adr/0011-stochastic-driver-replay.md).
The example supports signed integer seeds with magnitude below 2⁵³.
An assigned ID colliding with an existing vehicle is also an
`identity_conflict`. Preserve existing IDs and creation times. New
creation occurs when the valid trip first becomes due, even if blocked.
On the example clock, quotient and remainder of the movement index
divided by `steps_per_second` give `created_tick` and `created_substep`.
These describe creation, independently of actual departure.
The example snapshots report the resolved identities. They omit the
separate creation records a recording engine keeps. For example, a
new vehicle due at movement 3 with two steps per second is created at
tick 1, substep 1, even if it enters at movement 4.

## Read an outcome

After each boundary, publish one read-only snapshot per logical key
in ascending `(source, key)` order. It carries `version`, `source` and
`key` from the submission, the movement index `observed_at` and all
six fields below. Join on **both** key components to recover the plan.

| `status` | `reason` | `vehicle_id` and `traveler_ids` | `actual_departure_time` | `departure_delay` |
| --- | --- | --- | --- | --- |
| `scheduled` | null | As proposed | null | null |
| `waiting` | null | Resolved | null | null |
| `admitted` | null | Resolved | First entry movement | Actual minus desired, in steps |
| `rejected` | Rejection code | null and [] | null | null |

Admission and rejection are final for this departure. Preserve their
results in later snapshots. A waiting trip has no final delay yet.
Report its wait so far separately as `observed_at − desired_departure_time`.
An admitted trip with delay **0** entered exactly on time.

## Reproduce the example

The [fixture](../prototypes/milestones/fixtures/vehicle-trip/v1.json)
lists the scenario, registries, `commands` and consecutive `steps`
starting at `at = 0`. Each `blocked` array names registered origins
occupied for that step. `expected` contains comparison data only.
Compare the ordered snapshots field for field. To try a different order,
reverse the commands or submit the entire batch twice before it closes.
The expected arrays stay identical.

| Source / key | Step 0 | Step 1 | Step 2 |
| --- | --- | --- | --- |
| clinic / a | Scheduled | Admitted, delay 0 | Same departure |
| school / a | Admitted, delay 0 | Same departure | Same departure |
| school / b | Waiting behind a | Oak occupied | Admitted, delay 2 |
| school / c | Conflicting destinations | Rejected | Rejected |
| school / d | Invalid origin | Rejected | Rejected |

Seven submissions produce five key outcomes. Three valid trips enter.
The retry of school / a adds no car. Clinic / a keeps the van and both
travelers. School / b waits **(2 − 0) / 2 = 1 second**. The example
measures no arrivals, traffic capacity or real-world delays.

Run the reference with Python 3.15 from the repository root. The
[Rust proposal binding](../crates/citiesspire-traffic-trip/src/lib.rs) and
[engine admission example](../crates/citiesspire-traffic-sim/src/admission.rs)
read the same data independently.

```powershell
python -B prototypes/milestones/vehicle_trip_contract.py
python -B -m unittest discover -s prototypes/milestones -p test_vehicle_trip_contract.py
cargo test --frozen -p traffic-case --test vehicle_trip
```

## Preserve the Bay Bridge workday

Use this [compatibility view](../prototypes/milestones/fixtures/vehicle-trip/bridge-v1.json)
only for the existing [workday records](native-demand.md#stable-records).
Keep the original records, identifiers and turn bytes. The committed
view is read-only. The [bridge importer](independent-traffic.md#bridge-compatibility-and-migration)
accepts only unassigned proposals with `vehicle_id: null` and an empty
`traveler_ids` array. The array does not tell us how many people are aboard.

| Legacy input or scenario rule | VehicleTrip v1 view |
| --- | --- |
| `direction` and numeric `slot` | Source `bay-workday-v1`. Key is the direction, a dot and the six-digit zero-padded slot. Retain the legacy order by second, west before east, then numeric slot. |
| [slot-routes-v1](../crates/traffic-case/src/day/network.rs) | Use the original direction and slot to select the path. Its first and last link keys supply origin and destination. Retain the whole path separately. |
| `second` and `class` | Desired departure is `second × 12` movements from midnight. Use `car` or `truck` from the record. The Python request needs the direction supplied separately and maps its `truck` flag to the same type. |
| `vehicle.id` and `driver.id` | Use the original vehicle and a one-element traveler list. The scenario retains the driver role. Both creation keys stay `[direction, slot]` in world `bay-workday`, with kinds `vehicle` and `citizen`. Preserve `created_tick = second` and `created_substep = 0`. |
| `request_tick` and `admit_tick` in the crossing trace | Desired and actual departure in movements. A demand record alone contains no admission evidence. |

With seed 42, `west.000000` starts at `west.meter.1` and heads to
`west.ybi.exit` by way of `west.deck.D1.part.1`. The test compares the
first demand line byte for byte and checks the route, endpoints and both
IDs. For a later example, [car 40,067](words-that-matter.md#when-does-the-clock-start)
waited **(345572 − 345564) / 12 = 2/3 second**. This compatibility
check does not replace full-day replay qualification.
