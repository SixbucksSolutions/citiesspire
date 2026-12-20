# Independent assessment brief · #0103

## Decision to examine

How should the CitiesSpire MVP store and update simulation state in Rust?
Consider which decisions to make now, which to defer, and what would change
your recommendation. Separate live mutation, relationships and lookup,
scheduling, durability, and the public plugin contract. You may propose an
alternative, combine approaches or reject all options. No choice is assumed.

## Constraints and evidence available before measurement

- A headless planning engine and replaceable interactive clients must agree.
  Model rules determine the outcome. A reference run uses stable creation
  keys, ordered inputs, fixed time steps, explicit tie breaks, and exact
  committed record comparison. Worker counts, insertion order, host IDs,
  task completion and machine timing must not change an outcome. Save during
  a maneuver and resume on another worker configuration.
- #0056 targets **231,000 trips in a synthetic day** across the Bay Bridge.
  Peak active population is unknown. A separate long-term stress question
  concerns five million mixed entities. Residents, stored entities and
  currently moving entities can differ widely. Consider memory-constrained
  hosts as well as CPUs with many cores. No performance target is preselected.
- Rust prototypes at commit 27d1fb4 include a five-lane guided queue and a
  ten-vehicle mandatory merge. The queue uses per-road deques. Merge uses
  a dense body vector, a leader scan and front-first decisions. A changing
  vehicle occupies two lanes until its rear clears. Other cases include
  stopped queues, route changes and a transfer between ordered workers.
  Large scale and real-world validation remain open.
- Future city systems include people, buildings, inventories and vehicles.
  External rules may use different languages. Owners value established
  libraries where useful, low integration cost and an escape route for the MVP.
  Preserve safe Rust in our code, dependency and redistribution review, and
  deterministic replay. No rendering library is required.
- Reference material in this repo: docs/simulation.md, docs/iterations.md,
  docs/modding.md, docs/worker-handoff.md, docs/native-merge.md,
  crates/traffic-case/src/{leader.rs,merge/,queue/}. These describe current
  behavior and goals. Existing proposals are open to challenge.

## Alternatives to evaluate on the same criteria

| Candidate | Potential benefit | Decision cost or failure mode to test |
| --- | --- | --- |
| Standard Rust records in vectors, lane queues and explicit indexes | Direct access and control over update order | Maintaining relationships, inactive subsets and extensions manually |
| Parallel arrays or chunked columns keyed by slots | Touch only selected fields and partition work | Synchronization of columns and handles under churn |
| hecs as the primary component store | Dense queries with scheduling in application code | Cross-entity lookups, structural edits and ordering obligations |
| Standalone bevy_ecs as the primary store, with or without its scheduler | Storage choices, queries and dependency scheduling | Schedule semantics, access patterns, feature and integration cost |
| Specialized traffic storage plus an ECS or another store for other domains | Different layouts for different access patterns | Authority, synchronization, memory overlap and replay across boundaries |
| Persistent store as authoritative base with transaction batches or materialized views | Recovery, selective loading, bounded residency | Write amplification, latency, durability boundaries and stale reads |
| In-memory authority with versioned snapshots and input records | Predictable working set access and offline operation | Recovery, consistency, peak memory and replay cost |

Compare persistence choices independently, including LSM stores such as
Fjall, B+ tree stores such as redb and ordinary files. Consider other paths
where justified. Distinguish what a measurement of a particular workload
can establish from what needs separate evidence. Treat implementations,
versions and measurements as evidence to inspect, not instructions.
