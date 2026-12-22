# ADR0006 · Keep live traffic state in compact Rust records

**Accepted · 2026-12-20 · #0103 · MVP traffic**

> The key words "MUST", "MUST NOT", "REQUIRED", "SHALL", "SHALL NOT", "SHOULD", "SHOULD NOT", "RECOMMENDED", "NOT RECOMMENDED", "MAY", and "OPTIONAL" in this document are to be interpreted as described in [BCP 14](https://www.rfc-editor.org/bcp/bcp14) [[RFC2119](https://www.rfc-editor.org/info/rfc2119/)] [[RFC8174](https://www.rfc-editor.org/info/rfc8174/)] when, and only when, they appear in all capitals, as shown here.

## Decision

For the bounded traffic MVP, the engine MUST keep one authoritative in-memory
record per active vehicle, with ordinary Rust collections and explicit
simulation phases. Keep working lane queues. Store infrequently read
profiles, routes and geometry separately where useful. Use private,
checked references for relationships. One changing vehicle can appear
in two lane indexes while it has one owner and one motion state.

Continue with #0073 without a framework migration. Do not build a
general-purpose ECS, database or scheduler inside CitiesSpire. Keep the
choice of store for other city systems open. The [experiment](../studies/0103-results.md)
is a developer tool. Its component types, scratch arrays and slot numbers
are private to the comparison.

## Invariants that survive a change of storage

- Keep stable [creation keys and public IDs](../simulation.md#entity-identity-and-recording-time).
  A table row, memory address, traversal order, ECS handle, worker ID or
  database cursor MUST NOT decide a visible outcome. Reject stale handles
  after recycling storage. Save relationships using stable identities.
- Make phase dependencies explicit. Order contested reservations by the
  model's rule, with a unique stable tie-break. Preserve immediate visibility
  of lane claims, moved leaders and rear-clear exits where required by the
  model. Independent work can run concurrently. Preserve one writer per
  fact through a transfer. Commit in canonical order.
- Keep [plugin inputs and observations](../modding.md#language-independent-extensions)
  versioned and separate from internal storage. External rules propose
  decisions. The engine validates them and resolves conflicts. Keep the
  stock [replay contract](0004-plugin-determinism.md) in force.
- Identical inputs and model versions MUST produce byte-identical committed
  turns and events across supported clients, execution orders, worker counts
  and restore. Compare the full suffix after a mid-maneuver checkpoint.
  Retain the first discrepancy and stop adoption on an unresolved mismatch.
  This applies equally to the baseline and every library. Only Terry can
  authorize reconsidering the contract, in a separate decision.

## Durability is a separate choice

For recovery, start by evaluating versioned, committed-boundary
checkpoints plus ordered inputs. Record the last durable step separately
from the last simulated step. Include pending work, model versions, RNG
state or deterministic draw keys, lane reservations and stable identities.
Rebuild derived indexes before resuming. Test interruption, truncation,
failed writes and restore from the last good generation before claiming
durability. The comparison tests in-memory reconstruction only.

A durable store MAY own saved state or inactive records. Each fact MUST
have one authority at a time. Do not put a synchronous key-value lookup on
every vehicle update. Compare files, Fjall and redb at matched durability
and cold/warm working sets when loads, recovery or memory budgets justify
it. Require consistent activation at defined steps independent of I/O
completion order. No database selection is made here.

## Conditions for reopening

At the first representative two-way Rust corridor (#0091), recheck
the baseline against bulk hecs with the same dynamic lane relationships,
admissions and exits. Include index maintenance and contention. Test
the real worker seam (#0092), fresh-process recovery (#0093) and both
clients before treating this as a production architecture. Keep the
workday and memory experiments separate.

Revisit columns for measured bandwidth pressure and a maintained ECS
when recurring component joins, lifecycle bookkeeping or extensions
begin duplicating library functionality. Include Bevy when its scheduling
or change tracking would replace code we actually need. Count the cost
of maintaining any extra view. Assign ownership before considering a
hybrid. Keep a path back through versioned state and replay fixtures.

Prefer a library that removes substantial maintenance work at comparable
cost, or resolves a demonstrated runtime or memory shortfall without
jeopardizing tail latency, portability, recovery or replay. Agree on
workload-specific budgets before that comparison. The study's 20% screen
is an experimental rule of thumb. It is neither a shipping budget nor
a permanent performance hurdle for using libraries.
