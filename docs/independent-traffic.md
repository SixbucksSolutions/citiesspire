# Run traffic with or without a demand generator

Two cars want to leave for school at the same instant. A third trip names
an unknown entry point. What happens to each request? Run this small case
from the repository root with stable Rust and the locked dependencies.

```powershell
cargo run --quiet --frozen -p traffic-engine --example run_trips
```

The [standalone client](../crates/traffic-engine/examples/run_trips.rs)
supplies individual [VehicleTrip v1](vehicle-trip.md) proposals in memory.
Read `desired_departure_time` beside the outcome. The two cars ask to leave
at step 0. The first enters immediately. The other enters at step 5, when
there is room. Both arrive. The third gets `invalid_origin` and no vehicle.
A rejected trip has no actual departure time or final delay.

## What to depend on

| Need | Rust package | What it owns |
| --- | --- | --- |
| Exchange a trip list | [traffic-trip](../crates/traffic-trip/src/lib.rs) | The journey, logical source key and strict JSON binding. |
| Generate trips without a simulation | [traffic-demand](../crates/traffic-demand/src/lib.rs) | Per-interval counts and deterministic departure times. |
| Run traffic without a generator | [traffic-engine](../crates/traffic-engine/src/lib.rs) | Identity, admission, movement, observations and an in-memory checkpoint for the direct-link case. |
| Run the bridge or compare the components | [traffic-case](../crates/traffic-case/src/lib.rs) | Scenario geometry, fixed route selection, study rules, legacy compatibility and commands. |

Both peer libraries depend on `traffic-trip`. Neither depends on the other,
the game or the study runner. A Rust client can pass proposals directly to
`RoadRun::new`, advance the clock with `advance`, and inspect `outcomes`.
The client decides when to stop. The engine decides when it is safe to
enter. The game, generators and workers do not advance separate clocks.

## Try the generator alone

The [school profile](../crates/traffic-demand/examples/generate_trips.rs)
requests two cars, then zero, then one over three one-step intervals.
Use PowerShell 7.4 or later for byte-preserving native stdout redirection.
Choose a fresh directory for the examples.

```powershell
$work = New-Item -ItemType Directory -Path (Join-Path $env:TEMP ("cities-trips-" + [guid]::NewGuid()))
cargo run --quiet --frozen -p traffic-demand --example generate_trips > "$work/school.jsonl"
python -B -c "import json,sys; print([json.loads(x)['trip']['desired_departure_time'] for x in open(sys.argv[1],encoding='utf8')])" "$work/school.jsonl"
```

The independent reader prints `[0, 0, 2]`. The list contains no assigned
vehicle IDs. Each profile uses a distinct source, and the key identifies
the zero-based interval and ordinal. [The generator](../crates/traffic-demand/src/lib.rs)
divides each interval by its count and selects a time within each part
using the simulation seed, source and key. Equal times remain legal.

## Combine them and check replay

```powershell
cargo run --quiet --frozen -p traffic-engine --example run_trips -- "$work/school.jsonl"
cargo run --quiet --frozen -p traffic-case --example compare_trips -- "$work/first-difference.json"
```

For the three school trips the engine reports actual departures at steps
0, 5 and 23. The last vehicle's identity is created at step 2 while it
waits. It receives no second identity when it enters.

[The in-process comparison](../crates/traffic-case/examples/compare_trips.rs)
adds a clinic road so both workers have vehicles to move. A handwritten
list and generated profiles represent the same logical sources. Each
producer runs on one and two workers, continuously and with restores.
The restore cases reverse input order, duplicate each submission and
switch worker count after steps 0 and 2. All eight runs matched over 78
movements. The comparator saves the first unequal pair at the supplied
fresh path. A [negative test](../crates/traffic-case/tests/trip_independence.rs)
changes one departure, detects the difference at step 2 and checks that
a subsequent failure cannot overwrite the evidence.

The [direct-link profile](../crates/traffic-engine/src/road.rs) uses one
one-way lane per entry, car and truck types, twelve movements per second
and free exits. The caller supplies a length in millimeters for each link.
The engine shares [braking and following rules](../crates/traffic-engine/src/motion.rs)
with the bridge. It stages each movement, reports creation separately
from admission and removes a vehicle after its rear clears. One entry can
admit at most one vehicle per movement. Trips retain their identity claims
for this closed batch. The command-line example caps input at 256 proposals
and execution at 3,600 steps. It fails if trips remain unfinished.

Checkpoints copy the live state, including pending identities and lane
occupancy. They can resume in another run object in the same process.
This small case tests producer and worker independence. It provides no
durable checkpoint format, arbitrary road graph, inter-worker merge or
large-network performance guarantee.

## Bridge compatibility and migration

The [bridge producer](../crates/traffic-case/src/workday.rs) and its
[Python counterpart](../prototypes/milestones/bridge_vehicle_trips.py)
translate the old records using [the scenario mapping](vehicle-trip.md#preserve-the-bay-bridge-workday).

| Old name | Use now | Meaning |
| --- | --- | --- |
| Python `day_demand.Request` | `DemandSample` | A sampled second, slot and truck flag. The scenario supplies the direction and endpoints. |
| Rust `workday::Request` | `DemandEvent` | Committed demand with driver and vehicle IDs. It does not establish road entry. |
| Planned journey in either language | `VehicleTrip` inside `TripProposal` | Endpoints, type, desired departure and optional existing references, with a stable submission key. |

The old type names remain aliases. The existing workday command, event
keys, IDs, route assignments and recordings retain their meanings. The
bridge profile retains [its original draw sequence](../crates/traffic-demand/src/sequential.rs).
Keep this compatibility behavior distinct from the general profile.

Run the following after creating `$work` above. Use Python 3.15. Stop on
a nonzero exit. Keep both files when a comparison reports a difference.

```powershell
cargo build --release --frozen -p traffic-case
$exe = './target/release/traffic-case.exe'
python -B prototypes/milestones/bridge_vehicle_trips.py --seed 42 > "$work/plan.jsonl"
python -B prototypes/milestones/bridge_vehicle_trips.py --seed 42 --committed > "$work/events.jsonl"
foreach ($workers in 1,2) {
    & $exe --trip-plan $workers --seed 42 > "$work/rust-plan-$workers.jsonl"
    & $exe --committed-trips $workers --seed 42 > "$work/rust-events-$workers.jsonl"
    foreach ($view in 'plan','events') {
        python -B prototypes/milestones/compare_turns.py "$work/$view.jsonl" "$work/rust-$view-$workers.jsonl"
        if ($LASTEXITCODE) { throw "Mismatch in $view with $workers workers" }
    }
}
& $exe --full-day-plan "$work/plan.jsonl" "$work/imported"
& $exe --full-day "$work/generated"
python -B prototypes/milestones/compare_turns.py "$work/generated/day.jsonl" "$work/imported/day.jsonl"
```

The import command accepts a complete, unassigned bridge plan. Supply
UTF-8 JSON Lines, at most 256 KiB per line and 128 MiB total. The closed
batch can arrive out of order. An exact retry counts once. Conflicting
keys, missing slots, incompatible endpoints and already assigned IDs
fail before output. The adapter checks the original directional totals,
truck count, whole-second departures and nondecreasing times by slot.

**The import run uses seed 42.** A file of proposals carries times and
classes, not a seed override. Importing a plan generated under another
seed still resolves identities with 42. For the accepted comparison,
generate both views with 42. Never resubmit the committed view as demand.

## Evidence and limits

- **Observation.** With seed 42, Python and Rust agreed byte for byte
  on all 231,000 plans and all 231,000 committed identity views, with
  one and two Rust workers. A reversed Python plan with two exact retries
  reproduced all 1,047,427 accepted movements, including the drain.
- **Supported conclusion.** Those producer changes preserved the recorded
  day. The matched `day.jsonl` contains 367,383,241 bytes with SHA-256
  `bd61a9ac50bcef3e3c73450a73ed8797ecf63c6c0589632c2ab1cb56ebe9c851`.
  [Trip lab](two-commutes.md#reading-the-clocks) also reproduced both
  tagged streams and the headless receipt. The [one-driver passing
  comparison](lane-policies.md#one-permission-changes) with westbound
  slot 11,753 reproduced its original day and policy records byte for byte.
- **Limits.** The bridge still uses its own route mapping and motion
  loop. Only the small direct links exercised restore across producers.
  Matching this synthetic day does not establish field accuracy or a
  performance gain.
- **Stronger evidence.** Independently vary entrance constraints and
  demand profiles. Check replay across additional topologies and compare
  traffic claims with observations held out of calibration.
