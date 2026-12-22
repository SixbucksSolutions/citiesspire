# VehicleTrip v1 · From a planned journey to actual departure

> The key words "MUST", "MUST NOT", "REQUIRED", "SHALL", "SHALL NOT", "SHOULD", "SHOULD NOT", "RECOMMENDED", "NOT RECOMMENDED", "MAY", and "OPTIONAL" in this document are to be interpreted as described in [BCP 14](https://www.rfc-editor.org/bcp/bcp14) [[RFC2119](https://www.rfc-editor.org/info/rfc2119/)] [[RFC8174](https://www.rfc-editor.org/info/rfc8174/)] when, and only when, they appear in all capitals, as shown here.

Two cars want to leave Oak Street for the same school at 08:00:00. One
enters immediately. The other waits a second. A planner needs both trips
even if the recording ends before the second car gets in.

**Scope of #0134.** This is a portable contract with a small executable
example for one closed batch of proposals. #0142 added [open runs](#keep-a-run-open),
which accept trips while the clock is running. The [engine and generator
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
| `origin`, `destination` | The entry and exit points in the scenario. Give each as a node's ID or its unique name. See [name a place](#name-a-place). Each resolves to a specific location, including direction, lane and longitudinal offset in meters where applicable. The town uses the upstream end of each entry and the downstream end of each exit. |
| `vehicle_type` | Token naming a scenario type. The type catalog owns physical parameters, including lengths in meters and speeds in meters per second. |
| `desired_departure_time` | Movement index when the vehicle first wants to enter the network. |
| `vehicle_id` | Existing vehicle reference or `null` for engine assignment. |
| `traveler_ids` | Ordered array of existing citizen references. Preserve order. An empty list supplies no identities and says nothing about occupancy. It creates no citizen. |

All fields are required, including nulls and empty arrays. Tokens are
case-sensitive, nonempty ASCII strings matching `[A-Za-z0-9._-]+` in
full. References use `vehicle_`, `citizen_` or `node_` followed by a canonical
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

## Name a place

An origin or destination is a node, given in either of two ways.

| Form | Example | Suits |
| --- | --- | --- |
| Its ID | `node_8b288d61-2267-4ab6-8ca9-6790763367c2` | Software that generates trips |
| Its name | `oak.entry` | A person who writes trips by hand |

- Text that reads exactly as a node ID **MUST** be taken as an ID.
  Anything else is a name.
- A node may have no name. Two nodes of one network **MUST NOT** share a
  name, and a name **MUST NOT** read as an ID. The engine **MUST** refuse a
  network that breaks either rule.
- The engine **MUST** look names up before it compares or records a trip. A
  name and its node's ID are the same place, so sending one trip in both
  forms is a retry. They share one queue.
- The record keeps the ID. Renaming the node later does not change it.
- An unknown name or ID is rejected as `invalid_origin` or
  `invalid_destination`, and its outcome does not stop other trips.

The [node ID fixture](../prototypes/milestones/fixtures/vehicle-trip/node-ids-v1.json)
covers each rule for trips. Its `nodes` object maps each name to its ID.
Fixtures without one use names only.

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
   has no later submission phase or amendment operation. An
   [open run](#keep-a-run-open) has the former.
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

## Keep a run open

At 08:00 nobody knows that a citizen will leave work early. An **open run**
accepts proposals between any two movements, so the producer can submit
that trip when the citizen decides on it. The proposal record is still v1.
Trips submitted before movement 0 follow every rule above. The rules
below extend them to later movements and to vehicles that arrive.

1. A trip submitted before movement **n** takes effect at movement **n**.
   All proposals submitted between two consecutive movements form one
   group. The engine MUST resolve the group as it resolves a closed batch.
   Delivery order and the division into calls MUST NOT affect the result.
   Two versions of a new key in one group reject the key as `conflicting_key`.
2. Movement **n** settles the keys in its group. Later, an identical
   proposal is a retry and MUST change nothing, even if the trip has
   already departed or been rejected. A different version of a settled
   key MUST be refused with an error. A key settled as `conflicting_key`
   has no version to compare. Any well-formed retry of it changes nothing
   and the rejection stands.
3. A new trip MUST NOT ask to depart before movement **n**. Refuse it with
   an error naming the trip. The engine did not know about the trip at that
   time, so any delay it reported would be invented. Departing at **n** is
   allowed.
4. Each call is atomic. If any proposal in it is malformed or refused under
   rules 2 or 3, the engine MUST leave the run as it was, including the
   good proposals in that call. A semantic rejection such as `invalid_origin`
   is an outcome, never an error.
5. An outcome first appears in the snapshot after movement **n**. Until
   then no movement has considered the trip.
6. The clock can keep advancing with no trips at all.
7. When a vehicle arrives, the engine MUST release its claim and the claims
   of its travelers at the end of that movement. Another trip can claim them from
   the next movement on. A trip that comes due earlier is still rejected as
   `identity_conflict`. This also applies to trips submitted before
   movement 0. The outcome of the finished trip stays the same.

A trip in a group can never be due before one that is already waiting, by
rule 3. Earlier demand therefore still goes first at each entry.

**Record the inputs.** Submissions during a run are inputs to the
simulation. The engine MUST record each proposal that changed the run with
the movement it took effect at. A new run with the same scenario and seed,
given that record at the same movements, MUST produce identical turns. The
record leaves out retries that changed nothing, because replay does not
need them. Trips submitted before the same movement can be recorded in any
order. Compare the turns that two records replay, not the records.

**Limits.** An open run cannot amend or cancel a trip. Use a new key for a
new plan. The engine does not check where a vehicle or traveler is. A
traveler may have walked somewhere, which this contract does not describe.
If a car arrived at work and its next trip starts at home, the engine does
not report the mistake. The scenario still registers every existing vehicle
and traveler at the start. A trip cannot refer to a vehicle the engine
created for an earlier trip.

### Example · Late submissions and a trip back

The [open-run fixture](../prototypes/milestones/fixtures/vehicle-trip/open-run-v1.json)
starts with one trip. Each step lists its `calls` in order, before the
movement `at`. `refused` says whether that call MUST return an error.
`arrivals` lists the vehicles that arrive during that movement. Like
`blocked`, it is an input to a checker that has no roads. There are twelve
movements per second.

| Before movement | Submitted | Result |
| --- | --- | --- |
| 0 | school / a, departing at 0 | Admitted at 0. |
| 1 | school / a again, unchanged | A retry. Nothing changes, although movement 0 is over. |
| 1 | clinic / a, departing at 1 with a registered car and citizen | Admitted at 1, delay 0. The car arrives during movement 9. |
| 1 | school / c as a car, then school / c as a truck in another call | Same group, so both versions are rejected as `conflicting_key`. |
| 1 | school / late, departing at 0 | Error. The next movement is 1. School / d in the same call is not accepted either. |
| 1 | school / a, departing at 1 instead of 0 | Error. Movement 0 settled school / a. School / d in the same call is not accepted either. |
| 1 | school / b, departing at 2 | Scheduled. |
| 2 | school / a, school / b and the car version of school / c, all unchanged | Retries. School / c stays rejected. |
| 2 | school / b, departing at 3 instead of 2 | Error. Movement 1 settled school / b, although it has not departed. |
| 9 | clinic / early, departing at 9 with the same car and citizen | Rejected as `identity_conflict`. Both are still on the road when movement 9 begins. |
| 10 | clinic / back, departing at 10 with the same car and citizen | Admitted at 10, delay 0. Movement 9 released both at its end. |

The first school car occupies Oak through movement 4, so school / b waits
and enters at 5. Six keys have outcomes. School / d and school / late have
none. Reversing or dividing the accepted calls before one movement leaves
every expected snapshot identical. The fixture covers rules 1 to 5 and 7.
The [Rust tests](../crates/citiesspire-traffic-sim/tests/trips_during_a_run.rs)
cover rule 6, several arrivals in one movement and replay from the record.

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

Run the reference with Python 3.15 from the repository root. It checks the
closed batch and the [open run](#example--late-submissions-and-a-trip-back).
The [Rust proposal binding](../crates/citiesspire-traffic-trip/src/lib.rs) and
[engine admission example](../crates/citiesspire-traffic-sim/src/admission.rs)
read the same data independently. A Rust `SimulationRun` replays the open
run on real roads and has to produce the same `arrivals` itself.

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
