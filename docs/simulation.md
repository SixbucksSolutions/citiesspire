# Simulation and compute

Spend the available CPU time on choices the player can see and investigate.
The first performance question is how much detail a modern Windows PC can
sustain while the player moves the camera, inspects traffic and edits roads.

## What to measure

The city size is an architectural target. The other figures below are proposed
test cases we can revise as the first playable builds teach us about the workload.

| Workload | Starting point |
| --- | --- |
| Mature city | One million residents. The depth of individual life histories is open. |
| Busy period | 100,000 active vehicles, including 30,000 using live guidance. |
| Simulation speed | Normal speed, then 2× and 3× with the same input. |
| CPU scaling | Sweep worker counts, including runs on 16+ physical cores. Record physical cores and hardware threads separately. |
| Player experience | Measure input latency and frame times while building. Test 60 FPS as an initial target. |

Use ordinary traffic and a disruptive event such as a bridge closure during
rush hour. Record simulated seconds per real second, typical and worst spikes
in tick time, routing backlog, time to deliver a route and memory use. Verify
that the routes arrive while drivers can still act on them. Count completed
trips and compare outcomes across runs so that lost work can't look like a speedup.

## Local design to test

- Run the simulation independently of rendering. A headless run should exercise
  the same city rules as a playable build. Let the UI read a consistent snapshot.
- Split the busiest systems into many jobs. Batch related data together and
  let workers share the load as traffic moves between districts.
- Let jobs read a defined version of the city and propose changes. Resolve
  competing claims, such as two vehicles taking the same gap, in a repeatable
  order. Test whether the same inputs produce the same outcomes across worker counts.
- Give each system an appropriate cadence. Braking needs frequent updates.
  A citizen waiting for a shift to begin can wake on a scheduled event.

For example, reconsidering 30,000 routes every five simulated seconds would
produce 6,000 evaluations per simulated second. A bridge closure gives us a
better question. Which drivers still intend to cross it and can reach a
diversion? Try indexing remaining routes by road segment, prioritizing those
drivers and staggering ordinary reassessments. Also check for opportunities
created by roads reopening outside a driver's current route.

Use a straightforward search as a reference when comparing routing algorithms.
Measure query cost, rebuilding after road edits, updating travel times and
route quality. Engine, language, scheduler and routing algorithm remain open.

## When to use another machine

Design expensive jobs with explicit inputs and results from the start. If a
single modern CPU meets the agreed workload, defer the distributed runtime.
If it falls short, profile the bottleneck and test a second machine on the LAN.
Include synchronization, transfer, queueing and recovery in the comparison.
Adopt offload where it improves the playable experience at the same fidelity.

The proposed worker is optional and provider-independent. A spare PC on the
LAN is the first use case. A user-managed server or VPS could speak the same
protocol over an authenticated, encrypted connection. The user manages the
host separately. Cloud account credentials stay outside the game and worker.

| Keep on the player's PC | Candidates for a worker |
| --- | --- |
| Input, rendering, lane conflicts and authoritative simulation state | Independent planning scenarios, traffic forecasts and batches of route requests with enough lead time |

Cache a versioned road network on the worker and send changes plus batches of
queries. Identify each batch by simulation step, input version and active model
versions. Accept a result once, only while it is valid. If a worker disappears,
recompute locally and discard late duplicates. An experiment should disconnect
a worker mid-run and compare the result with a local replay. Saves should travel
with the city regardless of the machines used to compute it.
