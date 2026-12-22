# ADR0009 · Keep traffic simulation and demand generation independently usable

**Accepted direction · 2026-12-21 · #0114 · Traffic engine and clients**

> The key words "MUST", "MUST NOT", "REQUIRED", "SHALL", "SHALL NOT", "SHOULD", "SHOULD NOT", "RECOMMENDED", "NOT RECOMMENDED", "MAY", and "OPTIONAL" in this document are to be interpreted as described in [BCP 14](https://www.rfc-editor.org/bcp/bcp14) [[RFC2119](https://www.rfc-editor.org/info/rfc2119/)] [[RFC8174](https://www.rfc-editor.org/info/rfc8174/)] when, and only when, they appear in all capitals, as shown here.

## Why this came up

Terry asked where the first westbound car came from. In the Bay Bridge
prototype, [the workday code](../../crates/traffic-case/src/workday.rs)
uses the world `bay-workday` and a key such as `["west", 0]` to derive
a vehicle ID and a citizen ID. The [day runner](../../crates/traffic-case/src/day.rs)
generates its own demand and checks the two directional totals.
[Route assignment](../../crates/traffic-case/src/day/network.rs) also uses
the directional slot to choose a path.

Those choices made a repeatable experiment. They would force a researcher
importing observed departures at a junction to invent bridge directions
and slot numbers. Assigning a different slot can even change the path.
Terry wants planners to be able to use either component with their own
software. Keep the experiment reproducible and the public interface
independent of its assumptions.

## Decision

Give the **traffic engine** and **demand generator** a shared, versioned
contract. Either component MUST be usable without the other, the game or
the Bay Bridge demo. Clients MAY combine them, replace either one or
consume their outputs directly.

| Responsibility | Owner |
| --- | --- |
| Choose daily volumes, hourly curves, trip purposes and vehicle mix | The study author, game or other source of demand |
| Turn those assumptions into individual trip proposals | An optional generator. An importer can supply observed trips directly. |
| Supply the bridge inventory, fixed path rotation, seed 42 and legacy slot mapping | The Bay Bridge scenario |
| Validate requests, assign or resolve stable simulation IDs, order competing inputs and commit traffic state | The traffic engine |
| Enforce capacity, safe entry, motion and reservations. Report outcomes and authoritative measurements | The traffic engine |
| Present, store or analyze results and decide what to request next | Replaceable clients. Decisions that affect the simulation re-enter as recorded inputs. |

A useful test for adding a responsibility to the engine is whether it
must own that decision to enforce the traffic rules or preserve replay.
Keep a replaceable policy outside the core when validated inputs suffice.
For example, an external planner may propose a path. The engine still
checks that the vehicle can legally take it.

## What crosses the boundary

A producer can request that a vehicle start at a specified simulation
time and network location and head to a destination. Each request MUST have
a stable source key and preserve any existing vehicle and traveler references.
A trip need not create a new citizen. The engine resolves new identities
and conflicts under the [creation rules](../simulation.md#creation-proposals-from-parallel-generators).

**A requested start and an actual entry are different facts.** If another
car occupies the entry point, the engine can keep a valid request waiting.
A consumer MUST be able to distinguish waiting, admission and rejection,
associate each outcome with its request, and recover the simulated times.
A driver who waited outside the network MUST still count in the study.

Specify fields, units, time, ordering, retry behavior, errors and expected
results in [language-independent terms](../modding.md#language-independent-extensions).
Use the same semantics in process or across a transport. A Rust caller
can pass a value directly. A file, pipe, broker or service is optional.
Reuse [ADR0002](0002-rest-openapi.md) and [ADR0003](0003-game-logic-messages.md)
for their respective interfaces. Keep read-only observations separate from
commands. A viewer's timing MUST NOT decide a traffic outcome.

## How to verify the separation

- Run a small case with a hand-authored trip and no workday generator.
  Include an occupied entry and an invalid request. Check the reported
  outcomes, timestamps and absence of duplicate vehicles on retry.
- Generate departures without starting the engine. Have a separate reader
  interpret the output using only the contract. In a separate run, use
  another producer to replay the same logical source and stable keys.
  Distinct sources keep distinct namespaces.
- Hold the scenario, seed, models and logical inputs fixed. Compare
  [committed turns](../turn-contract.md) byte for byte across producers,
  worker assignments and save/restore. Keep the first difference.
- Preserve the accepted [Bay Bridge workday](../full-day.md) through a
  compatibility path. Check existing IDs, routes, timing and replay bytes.
  Keep the old key derivation scoped to the existing scenario and version.

The cost is maintaining a contract, compatibility examples and tests
across components. Keep the interface small. A packaging change alone
cannot satisfy these checks.

The [independent prototypes](../independent-traffic.md) exercise this
boundary on small networks and, since #0145, on the full bridge day. The
bridge still owns its workday assumptions
and accepts an external plan through a scenario adapter.
[ADR0010](0010-words-matter.md) names the planned trip
`VehicleTrip` and distinguishes desired departure from actual entry.
The [v1 JSON binding](../vehicle-trip.md) is one representation. No new
transport or seed migration is required.
