# Live entity storage · Review record for #0103

## Outcome

The three reviewers agreed to [ADR-0006](../adr/0006-live-traffic-state.md)
as a proposal for Terry. Keep compact records for this MVP traffic path,
keep replay mandatory and recheck the choice at the first representative
two-way corridor. No migration or database purchase is required for #0073.
The [comparison](0103-results.md) and [individual trials](0103-trials.csv)
support a bounded default. They leave the architecture for the wider city open.

## How the review worked

The primary prepared [one brief](0103-brief.md) against commit
`27d1fb4`. Two fresh-context reviewers received the same assignment, no
prior chat or preferred answer, and no access via messages to each other's
initial assessments. They shared the repository and could read the prior
project goals. This is independent first-pass review, not independent
replication on two machines. The primary participated in implementation.
The two decision reviewers did not author the code.

Each reviewer first assessed the alternatives before seeing results, then
separately examined the study and initial measurements. Only after that
did we circulate the combined objections, corrected evidence and common
proposal for an explicit agreement or objection. No majority fallback.

| Participant | Main challenge | Final position |
| --- | --- | --- |
| Sol 6.2 / XHigh | Requesting mutable components while gathering could add Bevy change bookkeeping. Audit the hot path and include arithmetic in platform qualification. | Agreed. Revisit with real lane transfers, index maintenance and contention. |
| Astra 6.3 / XHigh | A shared scratch buffer and fixed corridors omit joins, moving ownership and the maintenance cost where an ECS might help most. | Agreed. Keep the bulk hecs comparison and equally strict replay checks. |
| Primary | The initial appeal of Bevy was its integrated scheduler. Neither the hot path nor the measured lifecycle required adopting a scheduler. | Agreed. Keep identity, conflict policy and replay independent of storage. |

Additional independent implementation reviews covered thread boundaries,
adapters and measurements. We separated read access, reran the matrix,
alternated access order, tested clearance and stale handles, and retained
mismatching rows in the byte comparisons. All three decision participants
accepted the same bounded recommendation. Terry retains final approval.

## Trade-offs kept visible

| Path | Reason to use it | What would justify changing the MVP |
| --- | --- | --- |
| Rust records and lane queues | Existing motion rules already use them. Per-vehicle state and stable ordering are easy to inspect. | Revisit when custom composition, membership tracking or query code grows, or the representative corridor misses budget. |
| Split component arrays | The independent sweep touched selected fields efficiently. | Profile for memory bandwidth or cache pressure. Count the cost of updating all columns on moves and deletion. |
| [hecs](https://github.com/Ralith/hecs) | Dense component queries while retaining application scheduling. | First challenger at #0091. Count lifecycle and join code saved alongside timing, memory and portability. |
| [Standalone Bevy ECS](https://docs.rs/bevy_ecs/0.20.1/bevy_ecs/) | Tables, sparse components, change detection and an optional scheduling framework. | Show that these features replace actual infrastructure. Verify explicit phase ordering and staged edits. Only the storage options were measured here. |
| [Shipyard](https://docs.rs/shipyard/0.11.5/shipyard/sparse_set/struct.SparseSet.html) and [Specs](https://docs.rs/specs/0.20.0/specs/world/trait.Component.html) | Sparse membership and per-component storage choices could fit frequent edits. | Revisit if sparse joins or lifecycle churn become significant. Neither was benchmarked. Bevy's sparse component trial is specific to Bevy. |
| Hybrid | A fast traffic loop can coexist with flexible building or citizen composition. | Require measured benefit from real heterogeneous behavior. Include the cost of publishing views and define who writes each fact. |
| Database-centered world | Transactional updates, indexing and selective loading may justify a durable primary store. | Establish required crash guarantees and residency first. Compare committed batches and active views with file checkpoints at the same durability. |

The study adapters use standard dense indexes, native queries and actual
component attachment. The plain and ECS paths both needed private handle
management, retirement and ordering rules. This experiment did not remove
an existing custom scheduler or plugin registry. It did not measure
development time. Avoid extrapolating the adapter code size to a whole city.

## Risks outside the storage comparison

- Neither [hecs iteration](https://docs.rs/hecs/0.11.4/hecs/struct.World.html#method.query)
  nor [Bevy iteration](https://docs.rs/bevy_ecs/0.20.1/bevy_ecs/system/struct.Query.html#method.iter)
  defines our traffic order. [Bevy scheduling](https://docs.rs/bevy_ecs/0.20.1/bevy_ecs/system/)
  needs explicit dependencies for observable order. The same conflict
  policy must work if component placement changes on restore.
- The real [leader search](../../crates/traffic-case/src/leader.rs) scans a
  supplied slice. The [merge](../../crates/traffic-case/src/merge/motion.rs)
  checks every relevant neighbor for a proposed lane change. An ordered
  lane index could reduce work independently of ECS. Validate against the
  scan and count maintenance costs (#0097). A faster, farther follower
  might veto a change. Checking only the nearest car needs justification.
- The production-bound merge path uses [Rust `f64::hypot`](https://doc.rust-lang.org/std/primitive.f64.html#method.hypot),
  whose precision has no cross-platform guarantee. The integer experiment
  cannot clear that risk. No divergence was observed here. Recheck the
  actual floating-point movement on supported builds at #0093 and #0094.
- [Fjall](https://docs.rs/fjall/3.1.13/fjall/) uses a log-structured merge
  tree. [redb](https://docs.rs/redb/latest/redb/) uses copy-on-write B+
  trees. For later storage tests measure compaction stalls, retained readers,
  write volume, cache memory, cold activation and recovery under equal
  durability. Include relational storage if planning queries need it.
  Neither library's persistence or crash behavior was measured here.
