# State storage comparison protocol · #0103

Written before timed comparisons. This is a decision experiment for the
Rust MVP. It does not establish a city capacity, a real traffic flow rate,
a mature plugin ecosystem or the correctness of all future executions.

## Gates

1. A candidate must reproduce the canonical bytes at every step in the
   correctness cases, including changed insertion order, handle reuse,
   different worker assignments and a checkpoint inside a lane change.
   A deliberately lost reservation must be caught. Retain the first
   difference. Fix and rerun any integration defect before ranking.
   An unexplained mismatch excludes the implementation. Relaxing the
   replay contract requires a separate owner decision.
2. Compare working implementations under the same model rules, logical
   inputs, lane access, observation cadence, compiler and machine. Count
   staging, structural changes, mapping from logical keys and checkpoint
   reconstruction. Report build, traversal, churn, traffic, tail, memory
   and snapshot costs separately. A fast sweep alone cannot choose the
   architecture. Separate projection, UI and durability from live updates.
3. For an adoption based on speed, look for a repeatable improvement of
   at least 20% in representative full-step time or peak memory without
   materially worse tails, memory, or recovery. This is a study threshold
   to screen noisy results, not a product requirement. A close comparison
   goes to the simpler verified design. Also consider an adopted library
   that removes substantial bespoke lifecycle or query logic with similar
   measured costs. Explain any exception and test a credible alternative.
4. Require a stable external identity independent of table or thread
   order. Verify license compatibility, portability, maintainability and
   what an external rule author must know. Keep a path back to a previous
   implementation using portable committed state.

## Experiment

Compare packed Rust records, split component columns, hecs and standalone
bevy_ecs. Use a common synthetic two-lane traffic rule with deterministic
front-first changes and rear clearance, plus separate dense queries and
optional freight components. Compare keyed access and a gather/update/
scatter path so library users can amortize lookups. Keep the same lane
ordering in every run. Include an explicit per-lane grouping cost. Vary
active traffic separately from passive people and buildings. The scale
cases are sensitivity tests, not a claim about concurrency on the bridge.

Time fresh processes in balanced rotating order. Use at least four trials
per configuration for the core comparison. Report variability as well as
medians. Measure sustained load, database durability and the full Bay
Bridge model separately before making any claim about those workloads.
