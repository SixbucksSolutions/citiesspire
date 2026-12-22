# Simulation and compute

> The key words "MUST", "MUST NOT", "REQUIRED", "SHALL", "SHALL NOT", "SHOULD", "SHOULD NOT", "RECOMMENDED", "NOT RECOMMENDED", "MAY", and "OPTIONAL" in this document are to be interpreted as described in [BCP 14](https://www.rfc-editor.org/bcp/bcp14) [[RFC2119](https://www.rfc-editor.org/info/rfc2119/)] [[RFC8174](https://www.rfc-editor.org/info/rfc8174/)] when, and only when, they appear in all capitals, as shown here.

## Planning engine and game

**Could another team replace every screen without changing or forking the
simulation engine?** That is the design test. The engine sets the limit
on what can be modeled. A client chooses what to show and how people
interact with it. A more detailed display cannot recover a physical
effect the engine never simulated.

We want one engine to support three kinds of client. A planning team
should be able to build its own interface without installing the game.

| Client | What it could do |
| --- | --- |
| Windows city-building game | Let a player build roads, follow drivers and try a more forgiving set of rules. |
| Independent planning application | Import GIS layers, edit alternatives and compare effects on corridors and neighborhoods in maps and reports. |
| Headless research tools | Run batches of scenarios and seeds, swap models and analyze exported observations without a display. |

These are possible uses of the engine. The planner interface could come
from a third party. The current prototypes have no stable public client API.

[ADR0009](adr/0009-traffic-engine-and-demand.md) applies the same test
to demand. A planner should be able to feed recorded trips to the engine
or use the demand generator with another simulator. In the Bay Bridge
example, the scenario chooses the volume and hourly curve. The engine
decides when each requested vehicle can safely enter the road.
Use [ADR0010’s vehicle trip terminology](adr/0010-words-matter.md) to
distinguish the desired departure time in the plan from actual departure
in the simulation. Report the delay before entry separately. See
[Words That Matter](words-that-matter.md) for definitions and examples.

### What crosses the boundary

- **Inputs.** A client supplies a versioned scenario, initial state, seed,
  models and parameters. Translate user actions and automation into ordered
  commands with a simulation turn. A mouse click and a batch instruction
  can issue the same command.
- **Simulation.** The engine validates commands, advances time, resolves
  interactions and publishes committed state, events and measurements.
  It owns the meaning of each result. It MUST run without a UI toolkit,
  game assets or a render loop.
- **Outputs.** Clients read the same documented observations, units and
  stable entity IDs. A client MAY plot or aggregate them. Keep derived
  analyses identifiable and record how to reproduce them. Camera position,
  playback speed and report formatting stay outside simulation state.

Replacing the interface and replacing a model are separate choices. A
researcher should be able to keep the existing client and
[supply a traffic rule in another language](modding.md#language-independent-extensions).
The engine still controls turn order and commits the validated decisions.

Consider a proposed road repair. Three ways to simplify play have
different implications for a study.

| What the game does | What the engine records |
| --- | --- |
| Summarizes ten maintenance accounts in one dashboard | No simulation change. The same inputs should produce identical committed turns. |
| Allocates a repair budget automatically | Record the resulting orders and their turns so a headless run can replay the decisions. |
| Makes pavement last longer to ease the financial pressure | Select an explicit, versioned rule or parameter set. Label the changed assumption in saves, comparisons and exports. |

For a planning study, record data sources, units, model versions,
parameters, seed and interventions. Carry [replay status](adr/0004-plugin-determinism.md)
and affected plugin versions into results. If either arm is at risk, flag
the comparison and identify the affected arm before presenting a ranking.
Explain what observations were used
to calibrate each model, what independent data tested it and where the
results remain uncertain. Evidence for one corridor, rule set or use
does not automatically apply to another. The current prototypes use
synthetic traffic and have yet to establish predictive accuracy.

**A test of professional usefulness.** Could a city, county, state or
federal planning team independently reproduce a published study and
challenge its recommendation? A strong demonstration would use a real
corridor, share the permitted inputs and methods, and report errors on
observations held out from calibration. Invite another team to vary a
key assumption, such as future travel demand, and identify when the
preferred design changes. Report where the model failed as well as where
it worked.

### How to check that a client can be replaced

Run a scenario through the interactive client and independently replay
its inputs without the interface. With the same starting state, model
versions, parameters, seed and ordered commands, compare every
[committed turn](turn-contract.md) byte for byte and check the reported
measures over the same window. Preserve the first difference. A deliberate
rule change is a separate experiment with its own repeatability check.

For example, the [bridge study](../prototypes/milestones/crossing_study.py)
and [desktop demo](../prototypes/milestones/crossing_demo.py) already use
the same experiment. A planner could chart the recorded queues differently.
The separate [roadworks experiment](../prototypes/milestones/README.md#reroute-around-roadworks-under-load)
tests how finite receiving space changes the queue on the bridge itself.

## Traffic engine priority

Prefer established components for routine engineering. For example, use
an existing graph library for representation and traversal when it fits.
CitiesSpire owns the meaning of a legal lane transition, the route costs
and the stable choice between tied routes. Verify that replacing a utility
preserves [the reference cases](portable-cases.md) at the same fidelity.

[Native lab](native-leader.md) moves one measured calculation into Rust.
Rust is the chosen language for the #0056 simulation core. Keep the
extension interface independent of the engine language.
Scheduling a calculation on a particular thread or worker cannot determine
a simulated driver's identity, order or behavior.

### MaxF

**MaxF** means **maximum simulation fidelity**. It is the most detailed
simulation CitiesSpire supports for the scenario. In the
[Bay Bridge workday](iterations.md#bay-bridge-workday-at-full-resolution),
the engine updates each active vehicle’s position and speed twelve times
per simulated second on the approaches, deck and exits. It applies the
same rules off camera and in a headless run. A viewer can sample fewer
frames without changing simulation fidelity.

MaxF describes the model’s detail. Real-world accuracy still requires
calibration and independent validation. State which behaviors a run
includes, such as fixed lanes or discretionary passing. Compare MaxF
with the [FIFO queue model](bay-workday.md) on matched trips and explain
where their predictions diverge. Require exact replay within each model.

### Replay and performance

Use the 2D overhead map to inspect a simulation that can also run without a
display. A future 3D view should be able to draw the same committed snapshots.
Keep decisions about speed, gaps, lane changes and routing in the simulation.

Keep Python as a reference for small, repeatable scenarios. Once we can
replay a queue, a contested merge and a diversion, use those cases to check
a compiled implementation. Compare vehicle states and events at every tick,
then measure how much more traffic it can handle within the same tick budget.
The map can stay in Python throughout.

Before the morning peak (#0079), the [standalone Rust proof](iterations.md#standalone-rust-core)
must run the bounded commute on a clean host without Python. The Rust
executable owns input decoding, creation IDs, demand generation, movement,
routing, reservations, worker handoffs, the clock, save and restore,
committed JSON and final accounting. Compare the same ordered inputs with
one and multiple workers, including a restored run. Retain the first
mismatch and reject the proof if any required comparison differs.

Run the morning peak, full day and final drain on this native path. A
Python test harness may compare files afterwards. The optional graphical
client can send commands and read committed snapshots. Measure rendering
and comparison separately from the simulation. Moving to Rust gives us a
performance hypothesis to test. Throughput and memory still need measuring.

Design work so independent batches can run on other machines. Prove identical
outcomes with one worker and many local workers. If local throughput falls
short, [test a LAN worker](#when-to-use-another-machine) on the same demand,
including a run where the worker disconnects.

The [SMARTS team at the University of Melbourne](../CREDITS.md#traffic-simulators)
studied spatial partitions and how workers share boundary traffic. A question
for CitiesSpire is whether moving work as a queue grows can lower the slowest
tick times while preserving every vehicle decision. Compare fixed and
cost-based assignments on the same incident before claiming a speedup.

## MVP scope

Start with road traffic on fixed San Francisco terrain. Cars and freight
trucks travel between highway connections to a shared outside market.
US-101, I-280 and the Bay Bridge start as stubs. The Bay Bridge starts with
two lanes each way. Upgrading it and eventually building the Golden Gate
Bridge give players regional goals.

Run entirely in memory from start to finish. Pause and speed controls
change wall-clock pacing. Use Space for pause and resume. Show both the
requested and achieved rates. Run every tick in sequence and speed back
up as work subsides.

Clients MAY omit 4× playback. The final game's 1× pace is open. A speed
label multiplies the client's base rate. It does not define the duration
of a simulated tick. If 1× advances half a simulated second per wall-clock
second, 4× advances two and allows 500 ms per simulated second. At a
real-time base rate, the same label allows 250 ms.

Report [measured performance](iterations.md#cpu-profiling-and-targeted-optimization)
in simulated seconds per wall-clock second. The engine MUST NOT skip a
tick, discard a required result or lower fidelity to keep up with playback.

## Units and simulation time

[ADR0007](adr/0007-units-and-time.md) keeps physical quantities in SI
units and uses a 24-hour clock with an explicit day across midnight.
Preserve the model’s exact ticks and substeps. Clients can display
different units and clock formats without changing a committed turn.

<a id="world-elevation"></a>

## World coordinates

For georeferenced 3D positions, [ADR0005](adr/0005-world-elevation.md)
uses one projected grid per map. X and Y are easting and northing in
meters. New San Francisco and Bay Bridge maps use
[CitiesSpire SFCS13 v001 (as published 2026-12-20)](adr/sfcs13-ros8080-m-v001.json).
Its horizontal frame is NAD83(2011) at epoch 2010.00, from Record of
Survey 8080 filed 2014-04-04. UTM remains the general default elsewhere.
Preserve each map's definition and epochs through replay. Z remains signed
WGS 84 (G2296) ellipsoidal height in meters. Derive global sea-level
estimates with EGM2008 by default.
Existing schematic road levels describe grade separation without
specifying physical heights.

## Road segments and lanes

**Candidate design.** Let an editor work with a road segment as a unit
for alignment, construction, maintenance and shared defaults. Give it
ordered sections with explicit lanes in each direction. A turn pocket
can start halfway along a segment. Preserve the identities of continuing
lanes even if their displayed lane numbers change.

**U.S. segment coverage (#0050).** The goal is to support every road
segment type used in the United States. A type can ship in the catalog or
be added through a custom definition or [documented extension](modding.md#language-independent-extensions)
without changing the engine. The separate [junction catalog](iterations.md#tagged-backlog)
goal still calls for built-in support for all known junction types.

Track examples as built in, demonstrated by an extension or still missing.
For a new type, check that its footprint, lane permissions and permitted
movements work in the editor, routing and simulation. Replay the same
scenario to verify that the behavior is reproducible.

**Road type catalog.** Give players built-in road types they can
copy, modify, save locally and share. Let modders add types using the same
versioned definitions. Compose an ordered cross-section from travel lanes,
medians, shoulders, sidewalks and other elements with explicit widths.
Allow asymmetric layouts and preserve the version used in each study.

Define lane access separately from width. Combine mode, vehicle class,
propulsion, occupancy, time, position and intended movement. This should
cover bus lanes, bike lanes, EV-only lanes, HOV lanes, truck restrictions
and combinations a mod author invents. A bus lane might admit other
vehicles only for a right turn in the last section before a junction.
The editor, route planner, guidance and driver must agree on where that
maneuver is legal. An access-only edit can change routes without moving
a curb. Physical space for a bike lane can be modeled before bicycle
traffic is simulated.

An upgrade changes the segment's complete cross-section. For example,
replacing a two-lane street with four lanes, a median, bike lanes and
sidewalks can consume land on both sides. Preview the old and new edges
and highlight affected parcels, buildings and driveways before committing.
Existing space may absorb part of the widening. Demolish only buildings
that the actual footprint displaces. Recheck access and lane connections
after the edit. This is [future road editing work](iterations.md#tagged-backlog).

Derive a graph of legal lane connections for movement. A driver can
follow a lane, change to a reachable neighbor over a permitted stretch,
or take a specific connection at a junction. Two adjacent lanes separated
by a solid barrier are neighbors in space but cannot exchange traffic.
Use a coarser road graph for long trips only where the lane paths and
multi-junction restrictions can still be satisfied. Keep these views
consistent by deriving them from the same authored network.

**Street lab (#0050).** The [catalog](../prototypes/milestones/street_catalog.py)
defines physical elements and stable lane keys. A versioned JSON file
uses the same parser as the built-in streets. The [experiment](../prototypes/milestones/README.md#preview-street-access-and-widening)
applies the selected cross-section to a centered block with fixed parcels,
previews removals and tests access against the Two lefts demand fixture.
Its small lane graph supports one or two travel lanes per direction.
General road editing, speed-dependent lane changes and time-based rules
remain open.

The current prototypes use different representations. The
[bridge experiment](../prototypes/milestones/crossing_flow.py) assigns a
`road_segment` ID to each lane in each direction. The [junction rules](../prototypes/milestones/lane_controls.py)
specify which outgoing lane each incoming lane can reach. A general
network format remains open. See [research references](../CREDITS.md#road-and-lane-representations).

### Lane connectors and closures

Each continuing incoming lane needs **one or more explicit outgoing
lane connections**. Allow one lane to serve multiple turns and multiple
incoming lanes to feed one lane. Validate segment endpoints, direction,
lane identity and duplicate movements. Two lanes meeting on screen do
not grant access. Mark true destinations and map boundaries explicitly.
Report any unintended disconnection before accepting an edit.

A closure selects one or more lanes. Each selected lane closes for
the whole length of its segment. At the upstream intersection remove
new turns into that lane. At the downstream intersection remove new
turns from it. Leave parallel lanes and unrelated connections intact.
Keep the base connections so they can be used again on reopening.
If roadworks cover part of a road, first split the segment at the
work limits and apply the closure only to the affected segment.

Temporary closures can remove the last continuation. Preserve the
travelled prefix and account for an unserved trip separately from a
vehicle waiting for receiving space. In the [Rust fork](native-route.md)
an occupant that entered before the closure may clear into an open
receiver. Schedule editing and recurring closures belong to #0113
outside #0056. See the [design influences](../CREDITS.md#native-route-choice).

### Driveways and factory gates

**[Driveway access experiment (#0054)](iterations.md#model-driveway-and-factory-access-from-live-traffic).**
Connect individual parcels to the legal
lanes on their frontage. Follow a truck slowing to enter a factory and
the queue behind it. A full gate must make the truck wait outside the
conflict area. Follow a car leaving a driveway as it yields to conflicting
traffic and waits for room to merge. Reserve space for the entire vehicle
and its gap before committing a crossing.

Compare the same requests on a two-way street, a street with double lines,
a divided road with and without a median opening and a one-way street.
Keep physical barriers, line markings and local crossing permissions
separate. A passing restriction and a driveway turn restriction can have
different rules. Preview legal entry and exit directions, any required
detour or U-turn and trips with no legal route. Use the same definitions
for the route planner and the driver.

Measure gate waits, through-traffic delay, braking, spillback, extra
distance and travel time, split by cars and trucks. Report access failures
and unfinished trips separately. Recheck the same committed turns across
worker counts.

## Junction types

The [planned catalog](iterations.md#tagged-backlog) covers all known
intersection and interchange types in the base game. A player should be
able to select a whole interchange as one junction with a stable ID, then
inspect its individual lane connections, signals and queues.

For freeway junctions, track physical lane paths, legal movements and
navigation cues separately. A crossing at different elevations creates no
turn. Preserve the actual distance available to merge or weave between
ramps. A sign or guidance change should never reshape a road.

Show which destinations each approach can reach through legal lane paths.
Determine complete or incomplete access from those paths, independently
of the layout name. Test a [missing movement](https://www.txdot.gov/content/txdotoms/us/en/manuals/des/rdw/chapter-15-grade-separations-and-interchanges-.html)
by removing one ramp. Let the editor mark intentional omissions. Compare
detours, extra travel time and unserved trips against the original layout.

One test inspired by the [USA Wazeopedia interchange guide](https://www.waze.com/discuss/t/junction-style-guide-interchange/378140)
uses a multi-lane exit followed immediately by a fork. Check whether a
driver can choose the correct lane before leaving the freeway. If the
driver misses the split, follow the legal branch and reroute. Measure missed
exits, travel time and queues reaching the mainline.

Keep the type definition separate from each junction placed on the map.
Provide a documented way to compose new types from lanes, legal movements,
conflict areas, priority rules, signals and finite storage. A new layout
using those elements should work with the existing editor, routing,
simulation, metrics and deterministic replay. Expose [extension points](modding.md#give-built-in-logic-and-mods-the-same-entry-points)
for genuinely new behavior. Every built-in type must work with plugins disabled.

Use the same versioned design format for the built-in catalog, the
Intersection Editor's local catalog and optional community sharing. Pin
placed junctions and research scenarios to the version they used so a
later edit or community update cannot silently change an existing replay.
Keep local editing, testing and placement available offline.

## Deterministic turns

For a supported stock build with the same starting state, map, seed, model
versions, configuration and ordered inputs at the same ticks, every committed
state and event MUST match. This holds across worker counts, batch boundaries,
completion orders, pauses and speed changes. The engine enforces
[plugin selection and consent](adr/0004-plugin-determinism.md) before
activation on every load. A worker change inside one running simulation
does not grant approval for different plugin code. The contract applies
equally to local and distributed work.

- A simulation MUST have [exactly one seed](adr/0011-stochastic-driver-replay.md).
  Address random draws by purpose and stable entity or event ID.
  Retrying a decision MUST NOT consume another driver's draw.
- Game logic declares dependencies and independent work. Compute may use
  measured costs per entity and operation to rebalance jobs. Timing informs
  scheduling. Game rules read only simulation inputs.
- Resolve contested resources with explicit tie-breakers. Wait for required
  results or recompute them before publishing the next tick.
- Require the same outcomes after loading mid-run. Preserve the tick, seed,
  active models, queued events and pending milestone inputs. Compare the first
  tick after loading and every subsequent tick to a continuous run.

## Ownership, data access and scheduling

**Reading an entity owned by another worker is an ordinary simulation
operation.** A driver can ask for the leader ahead in a target lane
even when the two vehicles have different owners. The same traffic rule
must work on both sides of a partition. The driver never has to subscribe
to a region, manage a replica or know a worker address.

Keep three decisions separate.

- **Authority.** One writer commits each fact. A vehicle can reserve two
  lanes while keeping one motion state and one identity. A change of
  owner MUST preserve both reservations and pending work.
- **Interest.** Each operation declares the inputs and dependencies
  it needs. Nearby vehicles are useful for following. A route decision
  can depend on a closure across the bay. A geographic radius cannot
  define the full set of valid reads.
- **Execution.** Compute places jobs on available workers. An operation
  can execute away from the owner and return a proposal for validation.
  Use geography where it reduces data movement. Independent route queries
  might instead run as batches on any available core.

### What a read guarantees

Identify the requested state by stable identity or query, world version,
turn, movement substep and phase. Include the model's ordering point where
a preceding decision in that phase is already visible. A follower may
need a leader's newly committed position or a reservation just granted
to another driver. A snapshot from the start of the tick can be too old.

The engine MUST distinguish a valid empty answer, such as no leader,
from a required result that has not arrived. It can wait, retry or
recompute against the same inputs. Discard stale replies and coalesce
duplicates. If the required state cannot be recovered, the engine MUST
stop before commit and identify the missing dependency. Missing a
wall-clock target may slow playback. The engine MUST NOT let that delay
open a gap or choose a route.

Allow direct shared reads, batched owner queries, versioned local copies
and other transports behind that contract. A worker MAY keep a halo of
nearby entities for speed. Correctness MUST also hold with a cold cache,
no replica and no prior interest registration. Keep remote service
selection open. Redis and Valkey are candidates for later measurement.
The [MVP state decision](adr/0006-live-traffic-state.md) keeps authoritative
traffic state in Rust. No per-vehicle database call is required.

### Why locality is optional

When Terry saw a car cross a worker boundary in a Bay Bridge prototype,
he asked whether we still met an early requirement. The engine must be
free to assign cars to workers independently of geography. His experience
with SpatialOS prompted the question.
Improbable's [public demonstration](https://www.youtube.com/watch?v=XXhxI4dKU_E)
shows pedestrians among buildings colored by physics engine. Its claim
of [a million entities](https://www.youtube.com/watch?v=XXhxI4dKU_E&t=10s)
leaves a question for anyone building a different
simulation. **How much does each entity need to know, and how often?**

Consider two drivers. A fast car crosses several regions while following
one leader. A stopped driver can reconsider a route because of a closure
across the bay. The first may change owners often. The second may need
fresh information from a distant owner without moving a meter. Measure
transfers and cross-worker reads separately. Smaller regions can make
both more frequent. Keep geography available as an optimization. Traffic
rules must also work when a scheduler groups cars by something else.

**Who learns about the closure first?** Suppose two runs have identical
inputs. In one, a worker's reply arrives just before a driver decides.
In the other, it arrives just after. If arrival time selects the route,
we have accidentally made machine scheduling part of driver behavior.
A study of warning delays can deliberately vary the simulated time at
which the news reaches a driver. The host must preserve that time even
when it has to wait. Recording the winning message order can reproduce
one run while leaving the next controlled comparison unreliable.

That is why we require determinism from the start. Once traffic rules
depend on incidental timing, restoring determinism means finding every
decision that used that timing. A missed deadline costs playback speed.
Treating a missing reply as a clear road can change the result.

The [fixed-boundary handoff](worker-handoff.md) checked that a car kept
both lane reservations while ownership changed. Its workers took turns
on shared state. The [full workday](full-day.md#cost-on-terrys-laptop)
measured traffic on one machine. Neither establishes how arbitrary
assignments or frequent distant reads would perform.

The [busy merge](busy-merge.md) exercises a scheduled transfer on shared
state. It does not test a demand-driven scheduler or a message transport.
For a future access test, put a leader and follower on different workers,
vary the partition during a lane change, delay and reorder replies and
disable local replicas. Require identical committed bytes to one worker.
Measure waiting time, bytes moved and missed tick budgets separately.

## Entity identity and recording time

Every entity needs **a stable creation key**. An authored junction can use a
map key. A generated building might use a parcel ID and a construction
generation. A citizen can use a household ID, a birth event and an ordinal
within that event. Choose any ordinal in deterministic simulation order.
Keep the ID when a building is upgraded. Give a replacement a new generation.
Reloading or moving work between machines MUST preserve the original IDs.

The [identity helper](../prototypes/milestones/sim_identity.py) derives a
UUID from the world, seed, entity type and immutable key. Each CitiesSpire
UUID gets a readable prefix such as `citizen_`, `building_` or `vehicle_`.
Use `citizen_` for the person across travel modes. Driving, riding and
walking are roles or activities. A citizen who parks and continues on
foot keeps the same ID. The vehicle retains its own `vehicle_` ID.

Vehicles preserve the original seed-and-slot formula and version-4 bits.
That ID may repeat in unrelated fixtures. Match trips within the same
scenario and demand family. Include that context when combining datasets.
New entity types SHOULD use a stable world namespace shared by replays.

**Who gets the next slot?** In the [incident generator](../prototypes/milestones/incident.py)
the simulation chooses slots before dispatch. Tick 30 requests slot 60.
Tick 31 requests slots 62 and 63. Unused slots stay unused. Changing
partitions or reversing the result order leaves the requests unchanged.

### Creation proposals from parallel generators

Treat Away as a logical source. It can distribute household creation over
many workers without making a worker the owner of an ID sequence. Moving
a trip from US-101 to I-280 keeps its identity when the gateway is only a
route choice. Give independent sources stable namespaces.

1. A stock or plugin generator proposes an entity type, immutable source
   and event keys, creation tick and substep, child ordinal and initial
   data. The same source can produce several children in one event.
   Use event-local random draws keyed by seed and purpose.
2. The engine gathers the required proposals at the phase boundary.
   Validate source ownership, keys and data. Coalesce identical retries.
   Reject conflicting proposals for one key with the source and turn
   identified. Never let arrival order decide which proposal wins.
3. Derive the ID from the immutable key. If dense slots are needed, sort
   by phase, source ID, event key and child ordinal, then assign disjoint
   ranges from the ordered source counts. If A precedes B, A gets slot 60
   and B gets 61 even when B's worker finishes first. Keep the slot out
   of identity when membership can change independently.
4. Commit once in canonical order. Preserve pending proposals, source
   counters and any versioned generator state needed at restore. A worker
   retry, reassignment or change in machine count must leave committed
   output identical.

This is the design for dynamic creation. Existing traffic fixtures use
preassigned demand slots.

### Creation time and recording time

Use `created_tick` and `created_substep` to capture the actual simulated
creation event. Tick zero covers map setup. For the worker replay, substep
zero marks arrivals before the turn's movement steps 1–12. Retain both
fields when restoring. Measure the age of a simulated entity on that clock.
Citizens and buildings are examples of the contract for future models.

The recording layer uses [UUIDv7](https://www.rfc-editor.org/rfc/rfc9562.html#section-5.7)
for `session_` and `run_` IDs. Its millisecond timestamp is useful when inspecting
files. Simulation logic MUST NOT read it. The [recording format](../prototypes/milestones/README.md#live-playtest-traces)
retains the diagnostic sequence and timing alongside a separate turn stream.

The [checkpoint experiment](../prototypes/milestones/README.md#verify-a-saved-turn)
checks the built-in traffic scenarios with one pinned model and input set.
Its equality target is compact UTF-8 JSON with sorted keys and LF endings.
Keep ordered arrays intact and sort unordered state before serialization.
Use the [versioned turn contract](turn-contract.md) when porting runtimes
or changing numeric formats. A clean implementation MUST produce the same
bytes for the same supported inputs. Test that at every supported scale,
including a million residents when those workloads exist. A matching
reference may still contain a modeling error.

## First turn graph

The [traffic experiment](../prototypes/milestones/README.md#traffic-run)
uses an editable [turn graph](../prototypes/milestones/turn.toml).
Road access and demand can be computed independently. Each gateway is a
physical endpoint even though all connections lead to the same market.

```mermaid
flowchart LR
    Seed[Seed and tick] --> Demand[Regional trips]
    Roads[Road topology] --> Gates[Connected gateways]
    Demand --> Admit[Admit trips]
    Gates --> Admit
    Prior[Previous queue] --> Queue[Eligible vehicles]
    Admit --> Queue
    Queue --> Cross[Bridge allocation]
    Queue --> Wait[Next queue]
    Cross --> Wait
    Roads --> Badges[Milestones when due]
```

## Later experiments

Keep the traffic baseline to measure the effects of walking, cycling and
public transit in later builds. One candidate graph follows. Each consumer
reads completed outputs. Feedback through new housing supply reaches
the economy on the following turn.

```mermaid
flowchart TD
    Cars[Traffic] --> Noise[Noise per structure]
    Sports[Stadium activity] --> Noise
    Noise --> Impact[Sensitivity by land use]
    Cars --> Air[Air pollution]
    Industry[Factory activity] --> Soil[Soil contamination]
    Outfall[Wastewater and river flow] --> Water[Water pollution]
    Air --> Health[Citizen health]
    Soil --> Health
    Water --> Health
    Air --> Value[Land value]
    Soil --> Value
    Water --> Value
    Impact --> Value
    Parks[Nearby parks by number, type and size] --> Value
    Shops[Shopping access] --> Value
    Jobs[Commute time and transit access] --> Value
    Market[Economy using prior housing supply] --> Value
    Value --> Levels[Building upgrades and downgrades]
```

Test whether land value alone can drive upgrades and downgrades. A home
could respond strongly to noise while a shop or factory barely reacts.
Separate exposure from its effect on value so health can use the same fields.

## Storage candidates for later

The [live-state decision](adr/0006-live-traffic-state.md) keeps compact
Rust records and explicit phases for MVP traffic. Save and recovery
remain separate choices. The [Rust comparison](studies/0103-results.md)
tests four in-memory layouts. All four passed the small replay test.
The next comparison needs dynamic road relationships and a real boundary.

**Open investigation.** Could PostgreSQL alone cover the planning tools?
Where would an embedded store or a shared cache earn its cost? Keep the
prototype in memory. No database, extension or service is required to
play or replay a scenario.

Let clients ask domain questions through a data layer. Route a driver's
next turn through the in-memory lane graph and use a local spatial index
for repeated proximity checks. Batch committed observations for background
analysis. A slow query, cache miss or worker completion order must never
change the next turn.

| Workload | First comparison |
| --- | --- |
| City records and scenarios | PostgreSQL tables for road revisions, scenario inputs, save metadata and references to replay files. |
| Spatial analysis | [PostGIS distance queries](https://postgis.net/docs/ST_DWithin.html) for nearby structures and geometry intersections for widening footprints. |
| Traffic history | Compare [native range partitions](https://www.postgresql.org/docs/current/ddl-partitioning.html) with [TimescaleDB](https://www.tigerdata.com/docs/learn/continuous-aggregates) for segment speeds, queues and travel times. Test [spatial and time-series queries together](https://www.tigerdata.com/docs/learn/tutorials/analyze-transport-data). |
| Background jobs | Try a durable job table with [SKIP LOCKED](https://www.postgresql.org/docs/current/sql-select.html), leases and retry-safe writes. Treat [NOTIFY](https://www.postgresql.org/docs/current/sql-notify.html) as a wake-up hint. |
| Local entity storage | Compare two embedded Rust key-value stores for loading inactive records and saving changed entities. [Fjall](https://docs.rs/fjall/latest/fjall/) uses an LSM tree like [RocksDB](https://rocksdb.org/). [redb](https://github.com/cberner/redb) uses copy-on-write B+ trees. |
| Shared caching and event delivery | Try [Redis](https://redis.io/docs/latest/develop/data-types/streams/) and [Valkey](https://valkey.io/topics/streams-intro/) separately. Would a rebuildable cache or stream consumer groups help concurrent observers enough to justify another service? |

Use the [workstation memory study](iterations.md#memory-on-planning-workstations)
to compare cold and warm reads at the same city size. Count database and
OS cache memory alongside engine memory. Measure reload stalls and
save/restore time. For a shared service, also measure round trips and
replay the same inputs with the service disconnected.

Keep independent runs and save branches separate in the analysis store.
Within each, use simulation tick, substep and stable entity ID. Show the
last fully imported tick. Never let the fastest run's clock expire a
paused branch's history. Keep ingestion IDs and wall time out of
[committed turn JSON](turn-contract.md).

A useful test for [the Bay Bridge workday](iterations.md#iteration-3--find-diminishing-returns-from-adding-bay-bridge-lanes)
would ask which segments within 500 metres of either landing gained queue
time in the morning peak after widening. Replay identical demand while
importing results and serving that query. Compare p95 turn and query times,
ingestion lag, disk growth and recovery after an interrupted import. Require
byte-identical turns with analysis disconnected. Check Windows deployment,
extension compatibility, [edition-specific features](https://www.tigerdata.com/docs/get-started/choose-your-path/timescaledb-editions)
and redistribution terms before adopting or shipping anything.

### Columnar observations for planners

The [#0103 study](studies/0103-results.md) split Rust keys, motion and
driver profiles into [separate vectors](../crates/state-study/src/plain.rs).
At 65,536 active rows the position sweep took 12.8 ms with columns and
15.6 ms with records. The bulk traffic comparison went the other way,
389 ms versus 344 ms. These are medians for separate 200-step workloads.
The experiment did not benchmark a columnar analytics engine.

Keep [live storage decisions](iterations.md#when-to-reconsider-an-ecs)
separate from how planners receive data. A useful first experiment would
publish completed trips in bounded batches after commit. Include the run
and branch, stable trip ID, request and exit steps, vehicle class, lane
changes and delay with explicit units. Report unfinished and unserved
trips at the cutoff so a slow trip cannot disappear from the comparison.

| Need | Candidates to compare |
| --- | --- |
| Typed, cross-language batches | [Apache Arrow in Rust](https://arrow.apache.org/rust/arrow/index.html). Its [columnar format](https://arrow.apache.org/docs/format/Columnar.html) favors scans. Count conversion, copying and any buffers retained by readers. |
| Interactive exploration | [Polars](https://docs.pola.rs/) for dataframes or [DataFusion](https://datafusion.apache.org/) for embedded Rust SQL over Arrow batches. |
| Repeated analysis of saved runs | [Parquet](https://arrow.apache.org/rust/parquet/index.html) for columnar files and [DuckDB](https://duckdb.org/faq) as an embedded query option. |

For example, compare the median and p95 delay of trucks by departure
window and whether they changed lanes. This describes an association.
Use matched counterfactual runs to test the effect of passing. Measure
export overhead, query latency, buffer memory and lag with normal, slow
and disconnected readers. Require identical committed turns in all cases.
No analytics dependency or service is required by the simulator.

**Recording experiment (#0106).** Compare [binary Avro](https://avro.apache.org/docs/1.12.0/specification/)
with the current JSONL writer using the same typed turns. Separate the
cost of building a turn from encoding and durable writes. Decode back
to the [canonical turn bytes](turn-contract.md) to test fidelity. An
Avro container includes framing such as sync markers, so comparing whole
container files would answer a different question. Measure conversion to
Parquet separately, then compare the same selective query on both formats
with [Trino](https://trino.io/docs/current/connector/hive.html).

Optionally query the same Parquet files through an [Iceberg table](https://iceberg.apache.org/docs/latest/performance/)
at a fixed snapshot. Iceberg can prune entire files during planning.
[Parquet page indexes](https://parquet.apache.org/docs/file-format/pageindex/)
can help readers skip data within a file. Hold file layout, query and
cache conditions constant. Compare planning time, files opened, bytes
read and results. Neither tool belongs on the simulation's update path.

### Investigate a traffic incident by turn

For #0106, start with a queue that suddenly grew. Select one run and
branch, find the first affected turn, then inspect lane occupancy,
reservations and braking in the preceding turns. Use stable IDs to
follow an individual vehicle through the same window.

Compare three Parquet layouts over the same rows within each run and
branch. Start with files sorted by turn without turn partitioning.
Then test one partition per turn and partitions covering consecutive
turn ranges. Keep the exact turn and substep in the data. Sort within
each layout by turn, substep and stable entity ID. Preserve event order
when an entity emits multiple events at the same step.

Test a single turn, a window that crosses a partition boundary and a
full-run scan. Compare explicitly ordered results against the committed
trace. Measure file counts and sizes, planning time, bytes scanned and
latency. [Fine partitions can produce many small files](https://arrow.apache.org/docs/19.0/python/dataset.html).
[Sorting by turn can help readers skip row groups](https://duckdb.org/docs/current/data/parquet/tips).
Choose the range width from observed data volume and query patterns.

## What to measure

The city size is an architectural target. The other figures below are proposed
test cases we can revise as the first playable builds teach us about the workload.

| Workload | Starting point |
| --- | --- |
| Mature city | One million residents. The depth of individual life histories is open. |
| Busy period | 100,000 active vehicles, including 30,000 using live guidance. |
| Simulation speed | Compare requested and achieved rates on identical inputs. |
| CPU scaling | Sweep worker counts, including runs on 16+ physical cores. Record physical cores and hardware threads separately. |
| Player experience | Measure input latency and frame times while building. Test 60 FPS as an initial target. |

Use ordinary traffic and a disruptive event such as a bridge closure during
rush hour. Record simulated seconds per real second, typical and worst spikes
in tick time, routing backlog, time to deliver a route and memory use. Verify
that the routes arrive while drivers can still act on them. Count completed
trips and compare outcomes across runs so that lost work can't look like a speedup.

## Local design to test

The [worker replay experiment](../prototypes/milestones/README.md#replay-across-workers)
partitions seeded demand and per-vehicle motion proposals. Workers read
immutable inputs. The simulation orders demand by slot, retrieves proposals
by vehicle ID and resolves contested gaps and exit capacity serially. If a
leader leaves less room than a proposal needs, the driver brakes again
against the permitted distance before committing movement.

Worst-tick time includes dispatch, the simulation step and traffic counters.
Thread startup, snapshot comparison, drawing and file output are outside
that interval. Keep the distinction between reproducibility and CPU scaling
when interpreting these small runs.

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
route quality. Apply the [native language guidance](#traffic-engine-priority)
when implementing the comparison. The scheduler and routing algorithm
remain open.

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
