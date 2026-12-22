# Run traffic with or without a demand generator

Two cars want to leave for school at the same instant. A third trip names
an unknown entry point. What happens to each request? Run this small case
from the repository root with stable Rust and the locked dependencies.

```powershell
cargo run --quiet --frozen -p citiesspire-traffic-sim --example run_trips
```

The [standalone client](../crates/citiesspire-traffic-sim/examples/run_trips.rs)
supplies individual [VehicleTrip v1](vehicle-trip.md) proposals in memory.
Read `desired_departure_time` beside the outcome. The two cars ask to leave
at step 0. The first enters immediately. The other enters at step 5, when
there is room. Both arrive. The third gets `invalid_origin` and no vehicle.
A rejected trip has no actual departure time or final delay.

## What to depend on

| Need | Rust package | What it owns |
| --- | --- | --- |
| Identify anything | [citiesspire-id](../crates/citiesspire-id/src/lib.rs) | One type of ID per kind of thing. 16 bytes in memory, a readable prefix wherever people see it. |
| Exchange a trip list | [citiesspire-traffic-trip](../crates/citiesspire-traffic-trip/src/lib.rs) | The journey, logical source key and strict JSON binding. |
| Generate trips without a simulation | [citiesspire-traffic-demand](../crates/citiesspire-traffic-demand/src/lib.rs) | Per-interval counts and deterministic departure times. |
| Run traffic without a generator | [citiesspire-traffic-sim](../crates/citiesspire-traffic-sim/src/lib.rs) | The road network, identity, admission, movement, observations and an in-memory checkpoint for the direct-link case. |
| Run the bridge or compare the components | [traffic-case](../crates/traffic-case/src/lib.rs) | Scenario geometry, fixed route selection, study rules, legacy compatibility and commands. |

Both peer libraries depend on `citiesspire-traffic-trip`, which uses
`citiesspire-id`. Neither depends on the other, the game or the study runner. The game, generators and workers
do not advance separate clocks.

## Describe the roads, then run

A Rust client works in this order. [Words That Matter](words-that-matter.md#what-do-the-roads-look-like-to-the-engine)
defines the terms.

1. Build a [`RoadNetwork`](../crates/citiesspire-traffic-sim/src/network.rs)
   from nodes, links and connections, which say where each lane leads. It is
   checked once and read-only afterwards. Nodes and links refer to one another
   by ID and can also have a name. Two that share a name or an ID make the
   network invalid.
2. Start a [`SimulationRun`](../crates/citiesspire-traffic-sim/src/run.rs)
   with `SimulationRun::new(&network, rules, seed)`. The `RunRules` name the
   world and the accepted sources, vehicle types, vehicles and travelers.
   They also say who may pass and which nodes share a metered rate.
   Several runs can borrow the same network.
3. Hand it trips with `submit`, before the first movement or between any two
   movements. They take effect at the next movement, in one call or several.
   The rules for [an open run](vehicle-trip.md#keep-a-run-open) cover
   retries, changed versions and departure times that have passed.
4. Call `advance` for each movement and read `outcomes`. A long study can
   call `step` instead, which reports the movement without describing every
   trip again. The client decides
   when to stop. The engine decides when it is safe to enter. `finished`
   says that no trip is scheduled, waiting or on the road right now. The
   clock can keep running, and a later trip makes it false again.
5. Read `submissions` to replay the run. It lists the trips the run was
   given, rejected ones included, with the movement each group took effect at.

**What a run can move today.** Vehicles follow connected links with several
lanes. They keep their gap across links, take turns where lanes merge, queue
back from a slow exit and can pass a slower truck inside a link.

- Each trip takes the shortest way from its origin to its destination. When
  several lanes are equally short, a draw from the seed and the trip's own
  key picks one. Another trip cannot change that choice.
- **Roads cannot loop.** A run refuses lanes that lead back to themselves,
  so it cannot yet move traffic around a city block.
- A driver keeps the lanes chosen at the start. There is no lane change to
  reach a turn, no rerouting and no signal.
- A connected link must be longer than about 42 m, enough for a truck to
  clear the boundary and the next car to brake.

A run accepts a destination only if some link ends there. If its source
and origin are valid, a trip to any other node is rejected as
`invalid_destination`, even if its vehicle type, vehicle or travelers are
also invalid. `RoadRun` callers could register a place that
no link reached and see the later reason instead.

## Try a road that is not the bridge

Would metering a busy on-ramp help the drivers already on the highway?

```powershell
cargo run --quiet --release --frozen -p citiesspire-traffic-sim --example highway_ramp
```

The [example](../crates/citiesspire-traffic-sim/examples/highway_ramp.rs)
sends 600 vehicles downtown twice, with the same trips and seed. Metering the
ramp cuts the highway drivers' average from 5.2 minutes to 3.8 and raises the
ramp drivers' from 4.3 to 9.0. The road clears 5 minutes later. Those numbers
describe this synthetic model. They do not predict a real ramp.

## Submit a trip while the clock is running

A citizen drives to work at 08:00. At 08:05 they decide to fetch a laptop
from home. No trip home existed when the run started.

```powershell
cargo run --quiet --frozen -p citiesspire-traffic-sim --example trips_during_a_run
```

The [client](../crates/citiesspire-traffic-sim/examples/trips_during_a_run.rs)
makes the citizen's decision and submits the trip. The same car departs
again at 08:06:00. Its first trip ended at 08:00:58, which released the car
and the citizen for another one. The client then starts a new run, submits
the recorded trips before the same movements and compares all 5,760 turns
byte for byte.

## Try the generator alone

The [school profile](../crates/citiesspire-traffic-demand/examples/generate_trips.rs)
requests two cars, then zero, then one over three one-step intervals.
Use PowerShell 7.4 or later for byte-preserving native stdout redirection.
Choose a fresh directory for the examples.

```powershell
$work = New-Item -ItemType Directory -Path (Join-Path $env:TEMP ("cities-trips-" + [guid]::NewGuid()))
cargo run --quiet --frozen -p citiesspire-traffic-demand --example generate_trips > "$work/school.jsonl"
python -B -c "import json,sys; print([json.loads(x)['trip']['desired_departure_time'] for x in open(sys.argv[1],encoding='utf8')])" "$work/school.jsonl"
```

The independent reader prints `[0, 0, 2]`. The list contains no assigned
vehicle IDs. Each profile uses a distinct source, and the key identifies
the zero-based interval and ordinal. [The generator](../crates/citiesspire-traffic-demand/src/lib.rs)
divides each interval by its count and selects a time within each part
using the simulation seed, source and key. Equal times remain legal.

## Combine them and check replay

```powershell
cargo run --quiet --frozen -p citiesspire-traffic-sim --example run_trips -- "$work/school.jsonl"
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

The two streets in this comparison use one
one-way lane per entry, car and truck types, twelve movements per second
and free exits. The caller supplies a length in millimeters for each link.
The engine shares [braking and following rules](../crates/citiesspire-traffic-sim/src/motion.rs)
with the bridge. It stages each movement, reports creation separately
from admission and removes a vehicle after its rear clears. One entry can
admit at most one vehicle per movement. A trip claims its vehicle and
travelers from its desired departure until the vehicle arrives. The
command-line example caps input at 256 proposals and execution at 3,600
steps. It fails if trips remain unfinished.

Checkpoints copy the live state, including pending identities, lane
occupancy and the record of submissions. `SimulationRun::restore` resumes
one as a new run in the same process, with a new run ID. It refuses a
different road network.
This small case tests producer and worker independence. It provides no
durable checkpoint format, inter-worker merge or large-network performance
guarantee.

## Bridge compatibility and migration

The [bridge producer](../crates/traffic-case/src/workday.rs) and its
[Python counterpart](../prototypes/milestones/bridge_vehicle_trips.py)
translate the old records using [the scenario mapping](vehicle-trip.md#preserve-the-bay-bridge-workday).

| Old name | Use now | Meaning |
| --- | --- | --- |
| Python `day_demand.Request` | `DemandSample` | A sampled second, slot and truck flag. The scenario supplies the direction and endpoints. |
| Rust `workday::Request` | `DemandEvent` | Committed demand with driver and vehicle IDs. It does not establish road entry. |
| Planned journey in either language | `VehicleTrip` inside `TripProposal` | Endpoints, type, desired departure and optional existing references, with a stable submission key. |
| Rust `RoadRun` | `SimulationRun` on a `RoadNetwork` | One execution with one seed. The roads are now a separate value that runs can share. |
| Crate `traffic-engine` | `citiesspire-traffic-sim` | The traffic simulation. |
| Crate `traffic-demand` | `citiesspire-traffic-demand` | The optional trip generator. |
| Crate `traffic-trip` | `citiesspire-traffic-trip` | The shared VehicleTrip contract. |

The two `Request` names remain aliases. `RoadRun` and the old crate names
do not. The existing workday command, event keys, IDs, route assignments
and recordings retain their meanings. The bridge profile retains [its original draw sequence](../crates/citiesspire-traffic-demand/src/sequential.rs).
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
- **Limits.** The bridge chooses its own route mapping. Only small networks
  exercised restore across producers.
  Matching this synthetic day does not establish field accuracy or a
  performance gain.
- **Stronger evidence.** Independently vary entrance constraints and
  demand profiles. Check replay across additional topologies and compare
  traffic claims with observations held out of calibration.

## What could come next

Deciding to travel happens outside the engine. **The engine's job starts
when it is handed a trip.** The next limits to lift are roads that loop and
lane changes to reach a turn. Neither is scheduled. Both need Terry's
direction.
