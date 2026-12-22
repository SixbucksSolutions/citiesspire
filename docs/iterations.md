# CitiesSpire · Rolling iteration plan

> The key words "MUST", "MUST NOT", "REQUIRED", "SHALL", "SHALL NOT", "SHOULD", "SHOULD NOT", "RECOMMENDED", "NOT RECOMMENDED", "MAY", and "OPTIONAL" in this document are to be interpreted as described in [BCP 14](https://www.rfc-editor.org/bcp/bcp14) [[RFC2119](https://www.rfc-editor.org/info/rfc2119/)] [[RFC8174](https://www.rfc-editor.org/info/rfc8174/)] when, and only when, they appear in all capitals, as shown here.

**Planning comes first in the [engine](simulation.md#planning-engine-and-game).**
Start each demo with a decision someone could
face. Compare alternatives against a baseline, show who gained and who
lost, and identify assumptions that could change the conclusion. A result
where an expensive intervention achieves little is worth showing.

Build a little, play a little, then choose what the city needs next.
Terry approved the [Bay Bridge milestone](#bay-bridge-workday-at-full-resolution)
and its final demo, [Pass lab](lane-policies.md), on 2026-12-21.

The MVP is road traffic on fixed San Francisco terrain, running entirely in
memory. Cars and freight trucks connect highway gateways to a shared outside
market. Keep the Bay Bridge map, road-building controls, milestones, Restart,
and Space to pause. The prototype maps keys 1, 2 and 3 to 1×, 2× and 4×.
The [playback policy](simulation.md#mvp-scope) leaves 4× optional.

**Traffic simulation is the sole development focus.** Keep other ideas as
unscheduled notes until the project changes direction. Use the 2D overhead
map for playtests. Prioritize driving behavior, dynamic routing and
[deterministic scaling](simulation.md#traffic-engine-priority)
when choosing future demos. Leave 3D in the backlog while we prove the
traffic engine.

Keep accidents out of the MVP. Drivers must avoid collisions. A blocked lane
or exit is an input to a traffic experiment. Crash generation, reporting
and response remain separate ideas for later.

## When to reconsider an ECS

Keep **#0104** In Progress outside the demo queue.
At each demo and refill, check whether evidence has changed for a
particular population. Record material findings on #0104 with the affected
workload, measured cost and next comparison. Keep the current design when
there is no new evidence.

Watch for repeated joins, component lifecycle code, changes that spread
across unrelated systems, or a missed tick, memory or recovery budget.
Separate time spent finding neighbors from time spent accessing records.
The [#0091 comparison](native-corridor.md#storage-recheck) includes changing
lane relationships, admissions, exits and index maintenance. Recheck
worker handoff costs and engineering effort before a migration.

One population can move first. For example, residents could benefit from
flexible component queries while traffic keeps its lane queues. Identify
one writer per fact, measure the cost of publishing views, and show a
reversible migration with stable IDs and byte-identical replay. Bring
the recommendation to Terry before changing authoritative storage.
The [accepted decision](adr/0006-live-traffic-state.md) still applies.

## Bay Bridge workday at full resolution

**Completed · #0056 and all 37 linked stories.** Each of four MaxF runs
served the same [231,000 requests](bay-workday.md) across both commutes,
including 225,040 cars and 5,960 trucks. The live replay check confirmed
the records for 4,189,708 movements that matched between one and two
workers within each policy. The hourly profile is synthetic.

The milestone tested whether we could follow an individual driver,
measure the benefit of a pass and account for its cost to everyone else.

- **Drive the whole corridor.** Model the lanes feeding and leaving the
  bridge on both shores. At [MaxF](simulation.md#maxf), follow each vehicle
  from its requested departure through merges, weaving, the crossing and
  the receiving roads to its exit. Resolve following gaps, acceleration,
  braking and lane changes in the engine, including outside the camera view.
  The [day baseline](full-day.md) uses mandatory connections on fixed routes.
- **Test who gains.** Begin on one approach (#0055). Compare required
  maneuvers alone, discretionary changes and a mix of drivers. Hold demand
  and route assignments fixed. Compare trip times, braking, queues, unfinished
  trips at midnight and time to clear. To isolate one driver's effect,
  repeat the run changing only that driver's behavior.
- **Prove it scales.** Watch the same trip in 2D and inspect its headless
  trace. Match stable IDs and committed turns across replays and worker
  counts for each configuration. Report peak active vehicles, tick cost,
  memory and simulated time per wall-clock second on named hardware.
  Use [measurements](simulation.md#traffic-engine-priority) to guide the
  native port and any offload.

The [early Python and Rust comparison](studies/0056-python-rust.md)
matched all 1,080 movement records on a short synthetic network. Once
the Rust workday runs, a matched Python attempt could show where the
prototype first misses a deadline or runs out of resources. This is an
optional follow-up outside the #0056 acceptance criteria.

### Where the workday stops

Use five lanes each way. Include the last merge onto each end of the
bridge and the first split off it. A driver must have room to approach
the decision, change lanes and wait for space. A full receiving road
must be able to back traffic up onto the deck.

| Boundary | Keep in #0056 | Stop before |
| --- | --- | --- |
| San Francisco | Short I-80 approach and receiving lanes, Essex entry and Fremont/Folsom exit | US-101 interchange and the street network |
| Yerba Buena Island | Short entry and exit links at the deck, with local sources and destinations | Island streets |
| Oakland | Final westbound convergence and first eastbound split with finite receiving lanes | Upstream feeder network and downstream interchange detail |

Use identical arrival times, vehicle identities, turning destinations
and exit capacities in each lane-policy comparison. Count waiting
upstream of the entry gate from the original request time. Keep the
231,000-trip ledger intact when allocating trips to gateways. Record
synthetic splits as assumptions. The plaza count alone cannot tell us
how many trips use the island.

The [Oakland experiment](oakland-connections.md) remains a separate
stress test. Its complete plaza, scheduled restrictions and toll policy
are outside the required workday. The [exit test](spillback.md) isolates
spillback on one approach. Include island junctions in the bounded
inventory check on #0070 and carry finite storage into #0091.

### What blocks the goal

Move an epic to Ready For Review when every constituent card is Ready
For Review or Completed. Keep each prerequisite link in place. Work that
requires the epic's approval still waits for that approval.

The accepted ramp (#0040) and driver (#0055) experiments provide the
starting cases. The [bridge stories](#bay-bridge-stories) split the remaining
work into independent demos. Every story blocks #0056. Sibling stories have
a **relates to** link. Only actual prerequisites also have blocking links.
The three original briefs (#0057, #0059 and #0058) remain in the archive.

- **Corridor.** Connect one approach first. Inventory the lanes before
  building both shores. Show a safe weave, a missed exit and spillback.
- **Engine.** Compare one compiled calculation with Python. Preserve the
  same driver, vehicle and route decisions across the integrated cases.
- **Standalone Rust core.** Before the morning peak (#0079), prove on
  [#0094](#standalone-rust-core) that the engine runs a bounded two-way
  commute on a machine without Python. Keep the 2D client replaceable.
- **Scaling.** Trace one worker transfer before increasing network size,
  worker counts and demand. Compare headless and interactive trips across
  the full synthetic workday.

The milestone establishes reproducible outcomes for these scenarios.
Field validation remains a separate goal.

<a id="iteration-3--set-lane-connections-and-intersection-priority"></a>

<a id="iteration-2--set-lane-connections-and-intersection-priority"></a>

<a id="iteration-1--set-lane-connections-and-intersection-priority"></a>

## Accepted demo — Set lane connections and intersection priority

**Accepted.** All 28 drivers exited the map. With late guidance, 27 reached
the requested destination. Connecting bridge lane 1 to I-280 lane 1 restored
the missing arrival. In the stop-sign playtest, 12 mandatory stops left
waiting unchanged at 279.75 vehicle-ticks, spillback at 1.5833 ticks and
correct arrivals at 28 compared with the previous layout.

Draw from `driving`, `intersections` and `road-tools`. Carry the per-lane turn
arrows, explicit exit-lane connections and junction priority overrides forward
from backlog #0036. Inspired by flexible traffic controls, use an original
design to test whether players can shape legal movements and see their effects.

**Demo**

1. [Open Lane controls](../prototypes/milestones/README.md#set-lane-connections-and-priority).
   Start with automatic lane connections and intersection priority defaults
   on the accepted two-way regional road network. Inspect permitted movements
   and run cars and freight with fixed demand.
2. Edit permitted turns for each incoming lane and connect each movement to a
   specific outgoing lane. Preview invalid or disconnected movements before
   applying the edit.
3. Set priority, yield or stop for each approach. Inspect the resulting routes
   and follow drivers obeying the lane connections and approach controls.
4. Give a driver late guidance near the intersection. Check that lane changes
   finish before entry and the driver follows the chosen connection until its
   rear clears the intersection. Record a missed turn when needed.
5. Compare queue spillback, waiting, completed and unfinished trips and missed
   turns before and after the edits at matched demand and measurement windows.
   Show lost connectivity and unserved demand separately.

**Pass when** automatic defaults provide a usable starting point and player
edits control permitted turns, specific exit lanes and approach priority.
Invalid or disconnected movements are visible in the preview. Routing and
drivers obey the applied controls. Drivers keep the junction clear when exits
are full and never change lanes inside it. The matched comparison exposes
spillback and missed turns without concealing lost connectivity.

**Depends on** acceptance of the first-road and two-way regional demos.
Keep the experiment to player-edited intersections on that network. Broader
traffic-control systems remain open.

<a id="iteration-3--compare-lane-changes-and-junction-behavior"></a>

<a id="iteration-2--compare-lane-changes-and-junction-behavior"></a>

<a id="active-demo--compare-lane-changes-and-junction-behavior"></a>

## Accepted demo — Compare lane changes and junction behavior

**Accepted.** The clock-driven change slid 8.25 map units after braking to
zero. The distance-based rule stayed still. Keep distance-based movement
for future work. The isolated merge used prescribed release order. A
full-corridor throughput claim still needs a separate experiment.

Draw from `driving`, `junctions`, `research` and `performance`. Use the
player-built roads to decide which driving rules are worth improving.

**Demo**

1. [Compare driving rules](../prototypes/milestones/README.md#compare-driving-rules).
   Replay a zipper merge from rest, braking during a lane change and a
   turn into a full exit. Include the earlier fixed sideways steps and
   the distance-based maneuver. Show each vehicle's path and occupied lanes.
2. Compare the treatment of gaps, yielding, turn restrictions and exit
   clearance with documented behavior in SUMO, OpenTrafficSim and SMARTS.
   Distinguish simulated motion from display interpolation.
3. Show minimum gaps, distance per step, queues, missed turns, repeatability
   and runtime for matched cases. Identify differences in demand or fidelity
   that prevent direct comparisons.

**Pass when** every finding links to a primary source and version or a
reproducible run. Label untested cases and avoid ranking incomparable
measurements. Identify one improvement to test or explain why to keep the
current model. Credit the authors and check licenses before any reuse.

**Depends on** the edited lane and priority scenarios for the comparison.
Crash generation stays outside the MVP.

<a id="active-demo--verify-identity-and-restore-by-turn"></a>

## Accepted demo — Verify identity and restore by turn

**Accepted.** Four stock scenarios matched byte for byte across 240 turns
after restoring at turn 30 on 16 workers. A separate one-million-citizen
fixture tested serialization only. It does not measure city throughput.

1. [Save and restore the four worker cases](../prototypes/milestones/README.md#verify-a-saved-turn)
   at turn 30. Resume with a different number of workers.
2. Compare every committed turn, its 12 movement steps, entity IDs, events
   and counters against an uninterrupted run. Check the restored suffix
   in a fresh process.
3. Compare the turn files across playback speeds, pauses and new recording
   IDs. Verify that earlier UUIDv4 playtests remain readable.

**Pass when** the turn JSON matches byte for byte and an injected difference
reports its first turn. All entity types follow the same identity convention.
General playable city saves, historical storage and long-term scenario
comparisons remain future goals of #0026.

<a id="iteration-3--measure-traffic-scaling-before-offloading"></a>

<a id="iteration-1--measure-traffic-scaling-before-offloading"></a>

<a id="active-demo--measure-traffic-scaling-before-offloading"></a>

## Accepted demo — Measure traffic scaling before offloading

**Accepted.** The [laptop study](local-scaling.md) compared
1,080 turns with the single-worker reference. All matched. With 96 pairs,
one worker missed the 4× budget on 43 ticks. Sixteen workers missed none.
Keep the next traffic experiment local.

Draw from `performance` and `compute`. Find the first traffic load at
which the local simulation falls behind. Use the driving cases from the
previous comparison so we can tell whether faster runs do the same work.

**Demo**

1. [Measure local traffic scaling](../prototypes/milestones/README.md#measure-local-traffic-scaling).
   Increase traffic around connected junctions, including a busy approach
   beside a quiet one. Replay each load with the same seed, demand, driving
   rules and measurement window on one and several local workers.
2. Show active vehicles, median and 95th-percentile tick times, throughput
   and achieved speed at 1×, 2× and 4×. Include coordination time. Check
   every committed tick and event against the single-worker run.
3. Inspect the slowest work at the first missed speed target. If all tested
   loads sustain the target, report the largest tested load. Identify what
   evidence would justify a [LAN experiment](simulation.md#when-to-use-another-machine).

**Pass when** the demo shows a reproducible local capacity measurement,
names the hardware and distinguishes a simulation slowdown from a change
in results. Flag the first divergent tick if any. Do not extrapolate a
full city's capacity from a prototype run.

**Depends on** the matched driving cases from the engine comparison.
Keep the original offload evaluation open. If local results justify it,
compare LAN and self-hosted workers including transfer time, deterministic
recovery after disconnect and late results. Keep provider credentials
outside the game.

<a id="iteration-2--coordinate-two-traffic-lights"></a>

<a id="iteration-1--coordinate-two-traffic-lights"></a>

<a id="active-demo--coordinate-two-traffic-lights"></a>

## Accepted demo — Coordinate two traffic lights

Draw from `signals`, `intersections`, `road-tools` and `metrics`. On the
connected pair from #0025, test whether coordinating neighboring lights
reduces delay or shifts it between approaches.

**Accepted (#0039).** With seed 42, delaying B by ten ticks let the lead
car cross without stopping there. Total wait fell from 926.08 to 846.42
vehicle-ticks. At tick 90 only 37 of 44 trips had finished, down from 39.

**Playtest feedback and carryover.** Make the applied **Catch first car**
setting clearer so the player can distinguish the active timing from a preview.
Measure trips through the last completion as well as at the matched horizon and
retain unfinished-trip counts at that horizon so the two views stay comparable.

**Demo**

1. [Coordinate two traffic lights](../prototypes/milestones/README.md#coordinate-two-traffic-lights).
   Run automatic phases at two neighboring junctions. Scrub through a full
   cycle and inspect permitted movements. Flag conflicting movements before
   applying a timing edit.
2. Offset the neighboring signals while keeping demand, road layout and the
   measurement window fixed. Follow vehicles between both junctions.
3. Compare queues, stops, waiting and completed and unfinished legs for all
   six approaches. Show spillback so improvement at one light cannot hide a queue
   at the other.

**Pass when** automatic phases and the scrub view agree with traffic, conflicts
are visible, and the matched comparison shows the effect on both junctions.

**Depends on** acceptance of #0025 and its connected junction network. Broader
signal control remains open.

<a id="iteration-3--compare-bridge-capacity-and-route-choice"></a>

<a id="iteration-2--compare-bridge-capacity-and-route-choice"></a>

<a id="iteration-1--compare-bridge-capacity-and-route-choice"></a>

<a id="active-demo--compare-bridge-capacity-and-route-choice"></a>

## Accepted demo — Compare bridge capacity and route choice

Draw from `construction`, `regional`, `routing` and `metrics` on #0013.
Compare widening the Bay Bridge from two lanes per direction with adding
the Golden Gate as an alternative regional route.

**Accepted (#0013).** On seed 42, 22 of the 64 drivers chose the new
bridge. The entry queue peaked at 23 instead of 32, while the number
stopped after crossing peaked at 28 instead of 10 through tick 90.
All three layouts eventually served all 64 trips. Make the tick-90 shortcut
easier to find in future comparisons. Keep finite queue storage in #0018.

**Demo**

1. [Compare bridge capacity and route choice](../prototypes/milestones/README.md#compare-bridge-capacity-and-route-choice).
   Use the connected network from #0025 with the approach timings accepted in
   #0039 held fixed. Record the two-lane-per-direction Bay Bridge baseline.
2. Widen the Bay Bridge in one run and add the Golden Gate alternative in
   another. Keep demand, seed, driving rules and measurement windows matched.
3. Compare route shares, queue migration, travel times, completed and unfinished
   trips and unserved demand. Show which approaches benefit and where delay
   remains or moves. Report the matched horizon and follow trips through the
   last completion, retaining unfinished and unserved counts separately.

**Pass when** both alternatives produce a reproducible comparison against the
same baseline. Lost connectivity and unserved demand remain visible alongside
travel times and throughput.

**Depends on** acceptance of #0025 and #0039. Funding progression and unlocking
further regional routes remain later goals from the original brief.

<a id="iteration-3--generate-commutes-shopping-and-freight-trips"></a>

<a id="iteration-2--generate-commutes-shopping-and-freight-trips"></a>

<a id="iteration-1--generate-commutes-shopping-and-freight-trips"></a>

<a id="active-demo--generate-commutes-shopping-and-freight-trips"></a>

## Accepted demo — Generate commutes, shopping and freight trips

**Accepted (#0017).** Terry saw the freight verification: all 230 committed
records matched between interactive and headless runs. All 72 requests repeat across the three layouts.
Moving jobs north changed which bridge nine shopping trips used even
though their destinations and departure times were unchanged. At tick
90 all layouts had served 26 trips. Compare final arrivals as well.

Draw from `economy`, `regional`, `routing` and `metrics` on #0017.
Use fixed homes, jobs, shops and freight sites to learn how the location
of demand changes traffic on the accepted bridge network.

**Demo**

1. [Compare trip demand by purpose](../prototypes/milestones/README.md#compare-trip-demand-by-purpose).
   Generate seeded commutes, shopping and freight requests from fixed sites
   within fixed departure windows. Record stable request IDs, purpose and timing.
2. Relocate a job or freight cluster while retaining request IDs, purpose and
   timing. Keep roads, signal timings, driving rules and measurement windows fixed.
3. Compare route shares, waits, spillback and missed and unserved trips by
   purpose. Show completed and unfinished trips so a quieter road cannot hide
   demand that failed to travel.
4. Repeat each layout [without the game interface](simulation.md#how-to-check-that-a-client-can-be-replaced).
   Use the same inputs as its interactive run. Compare clients within each
   layout, since relocating jobs can change the traffic itself.

**Pass when** the demand repeats with the same seed and each request remains
traceable across the relocation. The matched comparison shows how changing
site locations affects traffic and accounts for missed and unserved trips
separately for commutes, shopping and freight. For each layout, the
interactive and headless runs produce byte-identical committed turns
and the same trip measures over the same time window.

**Depends on** acceptance of #0013 and its bridge capacity and route comparison.
The original zoning, households, jobs, shopping, industry and trade with Away
brief remains on #0017. Broader zoning, household growth and economic pricing
remain later goals.

<a id="iteration-3--reroute-around-roadworks-under-load"></a>

<a id="iteration-2--reroute-around-roadworks-under-load"></a>

<a id="iteration-1--reroute-around-roadworks-under-load"></a>

<a id="active-demo--reroute-around-roadworks-under-load"></a>

## Accepted demo — Reroute around roadworks under load

**Accepted.** In the seed-42 experiment, two drivers already
approaching the affected lane switched bridges when it closed. Twelve
trips used different crossings between the two plans. All 72 requests
eventually finished in each plan. The one-worker and two-process runs
matched on all 505 records, including both initial states.

The closure reduced total stopped time by 23.33 vehicle-ticks while
mean trip time rose from 122.22 to 122.50 ticks. Both layouts filled
all downstream spaces during the run. Keep measuring completed trips
and travel times alongside queue lengths. This synthetic comparison
does not establish what adding downstream capacity would achieve.

Draw from `maintenance`, `routing`, `performance` and `metrics` on #0018.
Carry the original weather, maintenance, utilities and municipal budgets brief
forward as a planned lane-closure experiment on the #0013/#0017 bridge network.

**Demo**

1. [Reroute around roadworks under load](../prototypes/milestones/README.md#reroute-around-roadworks-under-load).
   Run the accepted bridge network with fixed seeded trips, signal timings,
   driving rules and measurement windows. Keep the uneven load between approaches.
2. Close one lane for planned roadworks at fixed ticks, then reopen it. Compare
   detours, spillback, lost access, travel times,
   completed and unfinished trips and throughput against the open-lane baseline.
   Report unserved demand separately.
3. Probe finite queue backpressure and traffic crossing worker boundaries.
   Compare every committed turn with one local worker and preserve the first mismatch.
   Measure runtime separately before considering any LAN experiment.

**Pass when** the matched comparison exposes detour costs and queue migration
without hiding lost access or unfinished trips. Full downstream queues constrain
upstream traffic, and worker changes preserve deterministic traffic outcomes.

**Depends on** acceptance of #0013 and #0017. This is planned roadworks only.
Accidents remain outside the MVP. Weather, utilities, municipal budgets and
service fleets remain deferred goals of the original brief.

<a id="iteration-3--control-a-movement-across-multiple-junctions"></a>

<a id="iteration-2--control-a-movement-across-multiple-junctions"></a>

<a id="iteration-1--control-a-movement-across-multiple-junctions"></a>

<a id="active-demo--control-a-movement-across-multiple-junctions"></a>

## Accepted demo — Control a movement across multiple junctions

**[Run Two lefts](../prototypes/milestones/README.md#restrict-a-u-turn-across-two-junctions).**
At seed 42 the south restriction sends four of 56 trips around the west
bypass. Mean travel for the four rises from 40.75 to 115.25 ticks.
All 56 finish. Closing the bypass leaves those four without a route.
Check legal access alongside completed-trip averages.
Of the other 52 trips in the bypass comparison, eight got slower and five
got faster. Their combined travel time increased by 54 ticks. With the
bypass closed the live replay matched all 326 records.

Draw from `traffic`, `routing`, `intersections`, `editor` and `metrics` on
#0041. Use the seeded trips, finite links and detours from #0018 to test
whether a restriction on a path can preserve other legal junction movements.
Inspired by Australia Wazeopedia's
[Junction Boxes](https://www.waze.com/discuss/t/junction-boxes/375456).

**Demo**

1. On a divided road, select an entry and exit and preview paths across two
   junctions. Keep each individual left turn legal for other traffic.
2. Prohibit one U-turn formed by two legal left turns. Show the affected path
   and unaffected paths before applying the restriction, then follow seeded
   turning and through trips with the same demand and measurement windows.
3. Reroute a driver mid-trip after entry. Verify that the remaining path obeys
   the restriction and the entry already taken. Compare detours, delay and
   completed, unfinished and unserved trips for turning and through traffic.

**Pass when** the prohibited sequence is avoided while unaffected paths remain
legal, the preview agrees with routing, and mid-trip rerouting retains entry
history. The comparison exposes delay and lost access on finite links.

**Depends on** acceptance of #0018. Keep unaffected rules through road edits
and flag broken paths. Broader path selection, time windows and vehicle
classes remain future goals of #0041.

<a id="iteration-3--replace-a-traffic-rule-and-observe-events-from-another-language"></a>

<a id="iteration-2--replace-a-traffic-rule-and-observe-events-from-another-language"></a>

<a id="iteration-1--replace-a-traffic-rule-and-observe-events-from-another-language"></a>

<a id="active-demo--replace-a-traffic-rule-and-observe-events-from-another-language"></a>

## Accepted demo — Replace a traffic rule and observe events from another language

**[Run Rule lab](../prototypes/milestones/README.md#compare-rules-across-languages).**
At seed 42 the observer, equivalent rule, changed-rule comparison,
repeat and restore checks matched 300/300 records. The deliberate change
first affected tick 30. Ten of 87 paired completed trips got slower,
with 5.92 total ticks lost. Three requests remained unfinished.
See the [binding contract and measurements](detour-wire.md).

Draw from `engine`, `extensibility`, `modding`, `traffic`, `replay` and `api`
on #0049. Test whether a third party can add a language without changing the
engine, using the [portable extension goals](modding.md#language-independent-extensions).

**Demo**

1. Start with the accepted #0027 detour example. Publish versioned portable
   example inputs and expected results, including fields, units, stable IDs,
   ordering and errors. Implement an equivalent replacement rule and a read-only
   event observer in a second language.
2. Compare committed turns with the reference on identical inputs. Attach and
   detach the observer and require unchanged turns. Then intentionally change
   the policy and show that its different outcomes repeat exactly.
3. Measure setup effort, failure diagnostics and batch processing costs at
   representative loads. Reorder, delay and duplicate replies. Require results
   independent of wall-clock timing, with deterministic simulation ordering.

**Pass when** equivalent implementations produce byte-identical committed
turns, observers cannot alter them, and the changed policy repeats on its own.
The examples let another author implement the contract without engine changes.
Report batch costs separately from correctness and expose reply failures.

**Depends on** the already accepted #0027 detour example. This work is
independent of #0041.
The [three first-class 1.0 integration plugins](modding.md#replaceable-transports) target OS
pipes on Windows and Unix, a standard messaging protocol plugin and REST.
This demo exercises pipes on Windows. It selects no required broker,
production API, engine language or runtime.
Whole-model replacement, versioned model state and broader extension tooling
remain goals of #0049 beyond this bounded traffic example.

<a id="active-demo--readable-ids-across-replays"></a>

## Accepted demo — Readable IDs across replays

For #0052, [the v2 examples](../prototypes/milestones/port_contract_v2.json)
preserve the UUIDs from the [original vectors](../prototypes/milestones/port_contract_v1.json).
Four processes agreed on IDs for overlapping requests. Two orders of
one million citizen records matched byte for byte. Session and run IDs
identify recordings and stay outside authoritative turns.
Historical playback, checkpoint restore and the JavaScript peer passed
their respective compatibility checks.

<a id="iteration-3--compare-lane-restrictions-and-street-widening"></a>

<a id="iteration-2--compare-lane-restrictions-and-street-widening"></a>

<a id="iteration-1--compare-lane-restrictions-and-street-widening"></a>

<a id="active-demo--compare-lane-restrictions-and-street-widening"></a>

## Accepted demo — Compare lane restrictions and street widening

**[Run Street lab](../prototypes/milestones/README.md#preview-street-access-and-widening).**
For seed 42, restricting through trucks diverts seven without touching
property. The wider alternative saves 98 ticks across 56 trips, with
29 faster and 13 slower, and removes eight buildings. These are synthetic
tradeoffs on a single block. The asymmetric street matched all 165 records
in the live replay. Keep the **No route** count distinct from trips still
underway. Clicks used for playtest guidance stay outside committed turns.

Draw from `traffic`, `road-tools`, `construction`, `land-use`, `geometry`,
`modding`, `lanes`, `routing` and `catalog` on #0050.
Compare a truck restriction with widening a built-in two-lane street.

**Demo**

1. Use the same seeded traffic and measurement windows as #0041 on a built-in
   two-lane street. Record the unrestricted baseline.
2. Restrict trucks to local access only. Preview legal access and through
   routes, then compare detours, travel times, completed and unfinished trips
   and unserved demand for cars and trucks.
3. Restore the baseline and preview widening to four lanes with a median,
   sidewalks and bike lanes. Show the footprint and buildings lost before
   applying it. Compare routes and travel impacts with the same traffic.
4. Use #0049's portable data concepts to define a simple alternative street.
   Compare its footprint and traffic results through the same engine rules.
   Record each alternative's inputs and verify deterministic replay within it.

**Pass when** the preview exposes footprint and building loss, applied lane
restrictions govern legal access and routing, and matched comparisons show
who gains or loses travel time without hiding unfinished or unserved trips.
The data-defined alternative uses the same rules as the built-in street.
Sidewalks and bike lanes reserve space. Pedestrian and bicycle simulation
remains outside this demo.

**Prerequisites met.** Both #0041 and #0049 were accepted. The broader U.S. road
catalog, reusable designs and sharing, and pavement styling remain future
goals of #0050.

<a id="iteration-3--find-diminishing-returns-from-adding-bay-bridge-lanes"></a>

<a id="iteration-2--find-diminishing-returns-from-adding-bay-bridge-lanes"></a>

<a id="iteration-1--find-diminishing-returns-from-adding-bay-bridge-lanes"></a>

<a id="active-demo--find-diminishing-returns-from-adding-bay-bridge-lanes"></a>

## Accepted demo — Find diminishing returns from adding Bay Bridge lanes

**Accepted.** The live five-lane comparison showed how a lane can move a
queue without saving time. All 272 committed records matched on replay.
Keep the demand as a reference for #0056. The next model needs to resolve
what each driver does between bridge entry and exit.

[Run the dashboard](../prototypes/milestones/README.md#compare-a-bay-bridge-workday)
or inspect the [counts, assumptions and measured results](bay-workday.md).
At seed 42 the fifth lane saves under one second per westbound morning
trip and about 9.8 minutes per eastbound afternoon trip. The experiment
uses a synthetic hourly profile and assumed downstream capacities.

Draw from `traffic`, `bridges`, `lanes`, `demand`, `calibration` and `metrics`
on #0051. How much does the next lane save on the whole journey? Can the
roads at the far end absorb the additional vehicles?

**Demo**

1. Start with one lane in each direction. Use a published I-80 count from
   the [Caltrans Traffic Census](https://dot.ca.gov/programs/traffic-operations/census)
   and seek directional weekday profiles in [PeMS](https://dot.ca.gov/programs/traffic-operations/mpr/pems-source).
   Document the station, year, truck share, missing observations, reuse terms
   and assumptions. Distinguish observed crossings from attempted demand
   and annual averages from a weekday.
2. Replay the same 24 hours of requests through both commute peaks. Add
   one lane per direction at a time. Hold feeders, exits and signals fixed.
   Follow queues on both shores and measure end-to-end time by direction.
3. Plot each added lane's marginal benefit. Include waiting outside the map,
   trips unfinished at midnight, unserved trips and time to clear. Where the
   peaks differ, compare asymmetric splits at equal total width.

**Pass when** the comparison shows where returns diminish, reverse or remain
inconclusive, without assuming a particular answer. Identify whether the deck,
approaches or receiving roads constrain each peak. Keep reversible operation
with clearance time and longer-term induced demand as separate extensions.

**Prerequisites met.** The crossing experiments #0013 and #0018 and the
lane definitions in #0050 are accepted. This controlled comparison does not establish a
real-world optimum. Discuss the separate research proposals #0045 and #0046
with Terry before adopting them.

<a id="iteration-2--test-a-diamond-interchange-with-a-missing-ramp"></a>

<a id="iteration-3--test-a-diamond-interchange-with-a-missing-ramp"></a>

<a id="iteration-1--test-a-diamond-interchange-with-a-missing-ramp"></a>

<a id="active-demo--test-a-diamond-interchange-with-a-missing-ramp"></a>

## Accepted demo — Test a diamond interchange with a missing ramp

**Accepted.** All 173 committed records matched. Six drivers detoured,
four lost access and no reachable trip remained unfinished. Driver #0
took 49 ticks instead of 58. Through driver #2 took 38 instead of 31.
The ramp test locks approach lanes before admission. Carry those
connections into #0057 and use the accepted #0055 movement checks.

[Run Ramp lab](../prototypes/milestones/README.md#test-a-missing-freeway-ramp)
to inspect every movement in the stock diamond and preview a local edit.
The same driver can reach north via the next exit. A southbound destination
from the same approach loses access. Through drivers share a busier lane.

Draw from `traffic`, `interchanges`, `routing`, `editor` and `catalog` on
#0040. Can an interchange look connected yet strand an entire movement?

**Demo**

1. Place a built-in diamond with plugins disabled. Inspect the lane paths,
   grade separation, ramp terminals, signals and finite storage.
2. Duplicate it locally and remove a ramp. Preview which movements lose
   access. The original remains playable at its saved version.
3. Run the same seeded trips through both versions. Track an approaching
   driver before the fork and compare detours, delay, queues and spillback
   by movement. Separate unserved requests from unfinished trips.

**Pass when** the preview agrees with the routes drivers actually take.
Crossing at different levels creates no turn. A driver unable to reach a
legal lane must take a legal alternative or report lost access.

**Prerequisites met.** The path restrictions in #0041 and the road
definitions in #0050 are accepted. The wider built-in catalog, local editor and
optional community publishing goals remain on #0040.

<a id="iteration-1--test-discretionary-lane-changes"></a>

<a id="active-demo--test-discretionary-lane-changes"></a>

## Accepted demo — Test discretionary lane changes

**Accepted.** The live seed 42 replay matched all 672 records. Letting only
driver #0 pass saved that driver 10 ticks. Eight other drivers arrived
earlier, one lost 0.75 ticks and 18 saw no change. With all eligible
drivers free to switch, the 28 trips saved 54.67 vehicle-ticks in total
but seven took longer. Braking episodes rose from 28 to 47.

Keep the solo comparison as a reference for #0084 and #0073. The driver occupied
both lanes during the maneuver. A full crossing, repeated maneuvers and
larger traffic volumes remain separate tests.

**Demo #0055.** On one synthetic Bay Bridge approach,
[follow driver #0](../prototypes/milestones/README.md#compare-lane-changes)
behind a slow truck. Would the driver arrive sooner by switching? Who
else would gain or lose time?

1. Watch the driver pick a gap, hold both lanes during the maneuver and
   release the original lane when the rear clears.
2. At the same step switch between **Driver 0 only** and **Required only**.
   The two runs differ only in one driver's permission to seek a faster lane.
3. Compare the mixed and all-eligible policies. Show braking, waiting,
   queues, matched gains and losses and unfinished trips. Check replay.

**Pass when** requests, routes, IDs and seeded preferences stay fixed
across policies. Require forward motion for lateral movement, check gaps
ahead and behind, and verify the same committed records on replay.

**Prerequisites met.** #0038 established the distance-based movement
checks. #0051 supplied the workday context. The small approach has its
own demand and ends at a gate. The full corridor and performance at scale
remain open in the [bridge stories](#bay-bridge-stories).

<a id="iteration-1--trace-one-cross-bay-trip"></a>

<a id="active-demo--trace-one-eastbound-car-and-truck"></a>

## Accepted demo — Trace one eastbound car and truck

**Accepted.** The live seed 42 run finished all ten trips. All 939
committed step records matched a fresh headless run after looking away
and switching vehicles. Keep this crossing as a small continuity case for
the worker handoff. The synthetic lanes remain a separate test from the
shore inventory.

**#0061.** [Follow the car from the feeder to the far shore](../prototypes/milestones/README.md#follow-the-eastbound-crossing).
Watch it reject an unsafe gap next to a truck and occupy both lanes during
the merge. Look at the far shore while both vehicles move across the deck.
Return to the same step and compare their positions with the trip records.

Check every step and identity against an independent headless run. Use a
single synthetic eastbound corridor, fixed requests and two through lanes.
The blocked-exit comparison belongs to #0068. The opposite direction and
real lane inventory have their own stories.

<a id="iteration-2--verify-one-native-traffic-calculation"></a>

<a id="iteration-3--check-the-first-native-traffic-component"></a>

<a id="iteration-1--verify-one-native-traffic-calculation"></a>

<a id="active-demo--verify-one-native-traffic-calculation"></a>

## Accepted demo — Verify one native traffic calculation

**Accepted on #0084**, the replacement review for #0062. All 121,501
leader lookups and 672 committed step records matched. The checker caught
the altered position at step 190. Across four live pairs, the median fell
from 351.6 ms to 336.5 ms (4.3%). This is a separate run from the
[ten-pair measurement](native-leader.md#timing-protocol). Both results
describe the small Lane lab workload. The [Rust checks](../prototypes/milestones/README.md#rust)
were approved separately on #0083.

The [leader lookup](native-leader.md) was the largest
individual cost in the Python profile. The Rust implementation receives
the current positions and lane reservations at each call.

1. Inspect which vehicle driver #0 follows in the original and native
   runs. Check a lane change and a clear lane.
2. Compare every lookup and every committed step from the four policies.
   Introduce a single wrong position in a private copy and locate it.
3. Measure the whole simulation cost in alternating pairs. Keep timing
   data out of the replay and account for the cost of crossing languages.

The accepted lane-choice case #0055 supplies the reference. The
[demo instructions](../prototypes/milestones/README.md#compare-python-and-rust)
include the separate backend commands.

<a id="iteration-2--export-portable-traffic-reference-cases"></a>

<a id="iteration-1--export-portable-traffic-reference-cases"></a>

<a id="active-demo--export-portable-traffic-reference-cases"></a>

## Accepted demo — Export portable traffic reference cases

**#0071 accepted.** [Reference lab](../prototypes/milestones/README.md#replay-portable-traffic-cases)
loaded four seed 42 cases without a graphical client. Two passes matched
all 1,731 records across four pairs and verified each digest. Changing
the diversion warning first changed the report at tick 29, then traffic
at tick 30. All input numbers are integers. Scaled constants
carry explicit decimal exponents. The existing turn format stays intact.

**Demo.** Delay the diversion warning in a copy. Identify the exact first
field that changes and the next tick where traffic reacts. Inspect the
[format, intervention limits and command-line workflow](portable-cases.md).

<a id="iteration-2--connect-both-bay-bridge-approaches"></a>

<a id="iteration-3--map-the-lanes-and-ramps-on-both-shores"></a>

<a id="iteration-2--map-the-lanes-and-ramps-on-both-shores"></a>

<a id="iteration-1--map-the-lanes-and-ramps-on-both-shores"></a>

<a id="active-demo--map-the-lanes-and-ramps-on-both-shores"></a>

## Accepted demo — Map the lanes and ramps on both shores

**#0064 accepted.** [Shore atlas](../prototypes/milestones/README.md#inspect-the-bay-bridge-lanes)
separates the [Caltrans evidence](shore-inventory.md) for each facility
from estimates of which lane feeds which ramp. The bounded diagram gives
#0065 a deck layout. Physical merges and exit behavior remain open.

Both directions had a route via D3, the third deck row in the diagram.
All 20 checks ruled out turns to or from the lower road. The San Francisco
ramp counts and exact attachments remain estimates. Cross-check them in
the [shore stories](#corridor-and-ramps).

<a id="iteration-3--run-a-queue-and-a-merge-in-the-same-traffic-loop"></a>

<a id="iteration-2--run-a-queue-and-a-merge-in-the-same-traffic-loop"></a>

<a id="iteration-1--run-a-queue-and-a-merge-in-the-same-traffic-loop"></a>

<a id="active-demo--run-a-queue-and-a-merge-in-the-same-traffic-loop"></a>

## Accepted demo — Run a queue and a merge in the same traffic loop

**#0072 accepted.** [Merge lab](../prototypes/milestones/README.md#follow-a-queued-merge)
combines admission, following, braking and lane reservations in one
[ordered loop](queued-merge.md). Watch a truck stop and a merging car
hold both lanes. Check the handoff and every exit across Python and Rust
leader searches. All five vehicles exited and all 455 steps and 5,147
queries matched. The native lookup (#0084) and fixtures (#0071) are accepted.

<a id="iteration-2--load-a-traffic-case-and-mint-stable-ids-in-rust"></a>

<a id="iteration-1--load-a-traffic-case-and-mint-stable-ids-in-rust"></a>

<a id="active-demo--load-a-traffic-case-and-mint-stable-ids-in-rust"></a>

## Accepted demo — Load a traffic case and mint stable IDs in Rust

**#0085 accepted.** [Input lab](../prototypes/milestones/README.md#load-a-case-in-standalone-rust)
matched all 276 request IDs and 62,107 initial report bytes across four
cases. The [standalone Rust reader](native-inputs.md) runs without Python
and rejected the duplicate vehicle ID in a private copy. Driving and
discharge follow separately.

**Supporting demo #0098 accepted.** [Two recording pairs](native-inputs.md#stable-entity-ids-and-fresh-recording-ids)
received fresh v7 IDs. The vehicle IDs and the queue report stayed identical.

<a id="iteration-3--catch-the-last-legal-exit-or-continue-safely"></a>

<a id="iteration-2--catch-the-last-legal-exit-or-continue-safely"></a>

<a id="iteration-1--catch-the-last-legal-exit-or-continue-safely"></a>

<a id="active-demo--catch-the-last-legal-exit-or-continue-safely"></a>

## Accepted demo — Catch the last legal exit or continue safely

**#0069 accepted.** [Exit lab](../prototypes/milestones/README.md#catch-or-miss-an-exit)
changed one ramp truck's arrival by a single step. All 396 paired
records matched in the live replay. Car #0 took the exit with 14.46 units
of clearance and continued straight with 12.66. The [paired runs](exit-weave.md)
end at the two downstream gates. Travel after missing the exit remains open.

<a id="iteration-3--advance-the-queue-one-native-step-at-a-time"></a>

<a id="iteration-2--advance-the-queue-one-native-step-at-a-time"></a>

<a id="iteration-1--advance-the-queue-one-native-step-at-a-time"></a>

<a id="active-demo--advance-the-queue-one-native-step-at-a-time"></a>

## Accepted demo — Advance the queue one native step at a time

**#0086 accepted.** The [standalone Rust queue](native-queue.md) handles admission,
following, braking, junction grants and discharge for the accepted guided
queue case. The [viewer](../prototypes/milestones/README.md#follow-the-standalone-rust-queue)
follows car #233 from I-280 to the bridge gate.

All 148 trips exited. Replay matched all 100 turns, including the 40
turns after demand stopped. This establishes parity on the guided queue.
Runtime at workday scale remains open.

<a id="iteration-3--reserve-the-last-merge-space-in-rust"></a>

<a id="iteration-2--reserve-the-last-merge-space-in-rust"></a>

<a id="iteration-1--reserve-the-last-merge-space-in-rust"></a>

<a id="active-demo--reserve-the-last-merge-space-in-rust"></a>

## Accepted demo — Reserve the last merge space in Rust

**#0087 accepted.** In the [native merge](native-merge.md), the car
yielded at step 42, held both lanes at 63 and released the ramp at 89.
All ten trips finished. The live replay matched all 939 records.

**Demo.** [Follow the two vehicles](../prototypes/milestones/README.md#compare-a-merge-in-rust-and-python).
Compare the gap before each step with the reservation afterward, then
compare braking, both exits and the complete recording. A separate
contention test gives two ramp drivers room for only one merge.

<a id="iteration-3--transfer-a-queued-vehicle-between-two-workers"></a>

<a id="iteration-2--transfer-a-queued-vehicle-between-two-workers"></a>

<a id="iteration-1--transfer-a-queued-vehicle-between-two-workers"></a>

<a id="active-demo--transfer-a-queued-vehicle-between-two-workers"></a>

## Accepted demo — Transfer a queued vehicle between two workers

**#0063 accepted.** All five vehicles crossed the fixed worker boundary
once. At step 241, A moved car 0 and B took ownership. B moved it at
242 with both lanes still reserved. Live replay matched all 455 records.
The workers took turns updating the queue. Parallel scaling remains open.

**Demo.** [Follow car 0](../prototypes/milestones/README.md#follow-a-car-between-workers)
at steps 240–242. Compare ownership, the two held lanes, committed bytes
and trip totals. The [measurement notes](worker-handoff.md) explain the
time and memory figures and how to retain the first difference.

<a id="active-demo--choose-how-to-store-active-entities"></a>

## Accepted demo — Choose how to store active entities

**#0103 accepted.** Keep compact Rust records and explicit phases for
MVP traffic. All four layouts passed the [bounded replay comparison](studies/0103-results.md).
Reversing insertion order changed the first visitor in every layout.
An explicit tie-break kept the winner unchanged.

The [review record](studies/0103-review.md) explains the three-way
decision in [ADR0006](adr/0006-live-traffic-state.md). Keep the
determinism gate for every candidate. See [the bulk hecs recheck](native-corridor.md#storage-recheck)
for dynamic lane indexing and contention costs. Check arithmetic
across supported builds in the native replay work.

<a id="iteration-3--replay-a-discretionary-pass-in-the-integrated-engine"></a>

<a id="iteration-2--replay-a-discretionary-pass-in-the-integrated-engine"></a>

<a id="iteration-1--replay-a-discretionary-pass-in-the-integrated-engine"></a>

<a id="active-demo--replay-a-discretionary-pass-in-the-integrated-engine"></a>

## Accepted demo — Replay a discretionary pass in the integrated engine

**#0073 accepted.** [One driver can pass](discretionary-pass.md) after the stopped
merge. The #0055 policy and the #0072 motion loop preserve the same
drivers, gate and physical layout in both runs.

**Demo.** [Allow the pass](../prototypes/milestones/README.md#compare-one-discretionary-pass).
Check when the car occupies and releases both lanes. Compare trip times
and braking for the passing driver and everyone else. Verify the saved
paired records against fresh headless runs with the same seed.

Terry verified all 455 paired records. The five trips saved 59 movement
steps in total. Brake starts rose from five to eight. The standalone
Rust policy remains on #0088.

<a id="iteration-3--carry-a-legal-diversion-through-the-shared-exit-logic"></a>

<a id="iteration-2--carry-a-legal-diversion-through-the-shared-exit-logic"></a>

<a id="iteration-1--carry-a-legal-diversion-through-the-shared-exit-logic"></a>

<a id="active-demo--carry-a-legal-diversion-through-the-shared-exit-logic"></a>

## Accepted demo — Carry a legal diversion through the shared exit logic

**#0074 accepted.** The [moving diversion](integrated-diversion.md) connects two
fixture requests to the #0072 motion loop and finite exit. Driver 60
keeps the roads already traveled when the planned turn closes.

**Demo.** [Close a turn](../prototypes/milestones/README.md#follow-a-driver-around-a-closed-turn). Follow the driver along
a legal detour to a clear exit. Remove the alternative and distinguish
a driver with no route from one waiting for room.

Terry verified all 573 detour records and 563 records with both turns
closed. Only driver 60 lost the route. Truck 38 waited and finished.
The [native comparison](native-route.md) follows on #0089.

<a id="iteration-3--drive-the-westbound-return-across-the-same-corridor"></a>

<a id="iteration-2--drive-the-westbound-return-across-the-same-corridor"></a>

<a id="iteration-1--drive-the-westbound-return-across-the-same-corridor"></a>

<a id="active-demo--drive-the-westbound-return-across-the-same-corridor"></a>

## Accepted demo — Drive the westbound return across the same corridor

**#0065 accepted.** The [two-way corridor](two-way-bridge.md) connects the #0061
motion model to all ten through lanes inventoried in #0064. The eight
estimated ramp attachments are visible. Driving those ramps remains
on #0066 and #0067.

**Demo.** [Follow truck 101](../prototypes/milestones/README.md#follow-a-westbound-truck)
to San Francisco. Inspect both trucks' reservations while passing, then
watch a queue form in one direction. Verify the 24 assignments and exits.

Terry verified all 978 records. At step 740 the westbound queue held
12 vehicles and the eastbound queue was empty. All 24 trips finished.

<a id="iteration-1--check-the-integrated-replay-through-both-clients"></a>

<a id="active-demo--check-the-integrated-replay-through-both-clients"></a>

## Accepted demo — Check the integrated replay through both clients

**#0075 accepted.** The [integrated replay](client-replay.md) compares five cases
at matching fidelity. Commands, events and vehicle identities are shared.
Only the leader lookup switches between Python and Rust.

**Demo.** [Open Replay lab](../prototypes/milestones/README.md#check-the-integrated-replay).
Pause, switch speed and follow a vehicle. Compare the recording to the
headless reference. Locate one altered lane in a copy and check the
original again. Inspect the stage costs for each implementation.

Terry verified all 3,024 records with the camera and playback speed
changed. The test copy differed at tick 784. The original file still
matched after the fault check. Long replay work remains on #0078.

<a id="iteration-1--build-the-inventoried-san-francisco-lane-connections"></a>

<a id="active-demo--build-the-inventoried-san-francisco-lane-connections"></a>

## Accepted demo — Build the inventoried San Francisco lane connections

**#0066 accepted.** [SF ramps](sf-connections.md) connects five eastbound city
approaches and five westbound receiving lanes to the separate decks.
The Essex entry and Fremont/Folsom exit use estimated attachments.

**Demo.** [Choose a movement](../prototypes/milestones/README.md#inspect-san-francisco-connections)
and follow both cars through their joins. Compare actual coverage with
a copy containing three faults. Verify the recorded trips.

Terry verified all 391 records. Both cars finished and released every
section. The test copy exposed one missing, one extra and one illegal
movement. The original graph had none. The gold route alone made the
Essex merge hard to read. Selecting L_E3 showed the continuing through
lane. Keep that distinction visible in future shore views. All 12
geometries remain estimates. The combined check stays on #0070.

<a id="iteration-2--build-the-inventoried-oakland-lane-connections"></a>

<a id="iteration-1--build-the-inventoried-oakland-lane-connections"></a>

<a id="active-demo--build-the-inventoried-oakland-lane-connections"></a>

## Accepted demo — Build the inventoried Oakland lane connections

**#0067 accepted.** [Oakland](oakland-connections.md) separates I-580, I-80
and I-880 paths. Drive nine vehicles through the westbound 20 → 16 → 5
convergence and eastbound split. Lane pairings are illustrative.
Keep access and toll policies outside #0056.

**Demo.** [Inspect the Oakland movements](../prototypes/milestones/README.md#inspect-oakland-connections).
Compare delay with solo trips at both merges. Inject three coverage faults
in a copy and verify all 858 recorded steps.

Terry verified 858 of 858 records in Oakland 2. All nine trips finished.
The test copy exposed one missing, one extra and one illegal movement.
Restore cleared all three. The detailed plaza remains a separate stress
test. Combined coverage stays on #0070.

In future two-way bridge views, place westbound traffic on top moving
left and eastbound traffic below moving right. Swap the two groups as
units. Preserve lane order, geometry and ramp sides within each group.

<a id="iteration-3--move-a-worker-boundary-through-a-busy-merge"></a>
<a id="iteration-2--move-a-worker-boundary-through-a-busy-merge"></a>
<a id="iteration-1--move-a-worker-boundary-through-a-busy-merge"></a>

<a id="active-demo--move-a-worker-boundary-through-a-busy-merge"></a>

## Accepted demo — Move a worker boundary through a busy merge

**#0076 accepted.** [Busy merge](busy-merge.md) combines the ownership check
from #0063 with the open weave from #0069. Nine vehicles change
owners together. Two are using two lanes apiece.

**Demo.** [Follow car 0](../prototypes/milestones/README.md#move-a-boundary-through-a-busy-merge).
Compare the two splits at the same step. Check reservations, IDs,
turns and worst full tick cost. The [Rust handoff](native-handoff.md) repeats
the transfer on native workers. Scaling stays on #0077.

Terry verified all 764 saved records. All 30 trips finished and the
two simultaneous lane reservations survived the handoff. Rebalancing
the vehicle count did not reduce the measured worst tick in these runs.
Keep [geographic grouping optional](simulation.md#ownership-data-access-and-scheduling).

<a id="iteration-3--run-lane-changes-and-weaving-in-rust"></a>
<a id="iteration-2--run-lane-changes-and-weaving-in-rust"></a>
<a id="iteration-1--run-lane-changes-and-weaving-in-rust"></a>

<a id="active-demo--run-lane-changes-and-weaving-in-rust"></a>

## Accepted demo — Run lane changes and weaving in Rust

**#0088 accepted.** [Rust weave](native-weave.md) runs the five-trip passing
comparison from #0073 and the two exit cases from #0069. The standalone
executable uses the merge motion from #0087. It owns gap checks, lane
reservations, driver time and the consequences of missing the exit.

**Demo.** [Compare both decisions](../prototypes/milestones/README.md#compare-rust-lane-decisions).
Inspect the held lanes and first rejected gap, then verify the 455
passing and 396 weaving records against the accepted Python cases.

Terry verified both recordings. Car 0 saved 29 steps by passing. A
one-step change in the ramp truck’s arrival was enough for the other
driver to miss the exit. Keep the fork visible throughout the comparison
and use cyan for lane reservations in future demos.

<a id="iteration-3--make-route-and-exit-decisions-inside-rust"></a>
<a id="iteration-2--make-route-and-exit-decisions-inside-rust"></a>
<a id="iteration-1--make-route-and-exit-decisions-inside-rust"></a>

<a id="active-demo--make-route-and-exit-decisions-inside-rust"></a>

## Accepted demo — Make route and exit decisions inside Rust

**#0089.** [Rust routes](native-route.md) connects route choice to the
shared vehicle motion and finite receiver. A driver can change only
the remaining route. Account separately for drivers waiting at a full
exit and drivers with no legal continuation.

Terry approved #0089. [Changing the warning time](../prototypes/milestones/README.md#compare-rust-route-decisions)
moved the detour decision from step 168 to 156. Both trips still finished.
Closing both turns left one unserved. Replay verified 573 records for the
late detour and 563 for the early two-turn closure.

<a id="iteration-3--watch-a-full-exit-back-traffic-onto-the-deck"></a>
<a id="iteration-2--watch-a-full-exit-back-traffic-onto-the-deck"></a>
<a id="iteration-1--watch-a-full-exit-back-traffic-onto-the-deck"></a>

<a id="active-demo--watch-a-full-exit-back-traffic-onto-the-deck"></a>

## Accepted demo — Watch a full exit back traffic onto the deck

**#0068.** [Exit spillback](spillback.md) compares the same ten trips,
driver profiles and geometry from #0061. A full exit stopped three cars
on the deck. All ten trips finished in both runs. The held gate added
1,739 travel steps across six trips. The four through trips were unchanged.

Terry approved #0068 and the [lane diagrams](../prototypes/milestones/README.md#reading-lane-diagrams)
on #0116. The ramp now peels away just past car 5. All 1,135 paired
steps matched the original recording. Keep downstream waiting in #0091.

<a id="iteration-3--check-every-modeled-lane-connection-on-both-shores"></a>

<a id="iteration-2--check-every-modeled-lane-connection-on-both-shores"></a>

<a id="iteration-1--check-every-modeled-lane-connection-on-both-shores"></a>

<a id="active-demo--check-every-modeled-lane-connection-on-both-shores"></a>

## Accepted demo — Check every modeled lane connection on both shores

**#0070.** [Path audit](corridor-coverage.md) connects both shores and
the four short island ramps. All 37 isolated trips finished. The probes
crossed 76 different connections. One worker and two workers matched
for all 643 steps. Exact lane pairings remain estimates.

Terry approved #0070. The island and shore routes finished, replay
verified 643 steps, and the damaged copy lost the Essex path while
keeping the same path count. Restore cleared all three injected errors.
The route mockup distinguishes the area where lane changes are allowed
from a particular driver's intended path. These probes keep fixed lanes.

<a id="iteration-3--compare-long-replays-without-retaining-every-frame"></a>
<a id="iteration-2--compare-long-replays-without-retaining-every-frame"></a>
<a id="iteration-1--compare-long-replays-without-retaining-every-frame"></a>

<a id="active-demo--compare-long-replays-without-retaining-every-frame"></a>

## Accepted demo — Compare long replays without retaining every frame

**#0078.** [Long replay](long-replay.md) compares canonical turns
from one and two Rust workers. At seed 42, doubling the run length
from 7,680 to 15,360 steps changed median peak process memory from
5.55 to 5.68 MiB. Both clean comparisons retained nine previews.

Terry approved #0078. [Delaying one gate command](../prototypes/milestones/README.md#compare-long-replays)
reproduced the first difference at step 15,110 with five affected
vehicles. After Restore, all 15,360 steps and nine saved snapshots
matched. Keep the linear scan for the MVP. Native restore stays on
#0093 and deferred trace writing on #0115.

<a id="iteration-3--transfer-a-live-lane-reservation-between-rust-workers"></a>
<a id="iteration-2--transfer-a-live-lane-reservation-between-rust-workers"></a>
<a id="iteration-1--transfer-a-live-lane-reservation-between-rust-workers"></a>

<a id="active-demo--transfer-a-live-lane-reservation-between-rust-workers"></a>

## Accepted demo — Transfer a live lane reservation between Rust workers

**#0092.** In [Rust handoff](native-handoff.md), nine vehicles change
owners at step 239. Two keep both lane claims through the transfer.
All 30 trips finish and 764 committed turns match across one worker,
two workers with a fixed boundary and two with a moving boundary.

Terry approved #0092 after [checking the handoff](../prototypes/milestones/README.md#follow-a-handoff-in-rust).
Worker A moved car 0 at step 239. Worker B took over at commit and
moved it at step 240 with both lanes still reserved. The saved replay
matched all 764 turns. The workers ran their batches in order. One
worker was fastest in this case. Parallel scaling remains on #0077.

<a id="iteration-3--generate-both-commutes-from-the-rust-clock"></a>
<a id="iteration-2--generate-both-commutes-from-the-rust-clock"></a>
<a id="iteration-1--generate-both-commutes-from-the-rust-clock"></a>

<a id="active-demo--generate-both-commutes-from-the-rust-clock"></a>

## Accepted demo — Generate both commutes from the Rust clock

**#0090 accepted.** [Rust demand](native-demand.md) streams 231,000 requests
on one or two workers. Every request matches the reference, including
the vehicle ID and the ID of the citizen driving it. The workload is ready
for the next driving experiments.

**Demo.** [Inspect both peaks](../prototypes/milestones/README.md#inspect-native-departures).
Follow one car and one truck, verify the 225,040 cars and 5,960 trucks,
then check all 289 snapshots. These are requests. Travel and exit
queues still need a connected corridor.

Terry approved #0090. The recorded workday verified all 289 snapshots.
The citizen ID stays independent of the driver role.

<a id="iteration-3--drive-a-bounded-two-way-corridor-in-rust"></a>
<a id="iteration-2--drive-a-bounded-two-way-corridor-in-rust"></a>
<a id="iteration-1--drive-a-bounded-two-way-corridor-in-rust"></a>

<a id="active-demo--drive-a-bounded-two-way-corridor-in-rust"></a>

## Accepted demo — Drive a bounded two-way corridor in Rust

**#0091 accepted.** [Rust corridor](native-corridor.md) runs the two
approaches, island connections, lane changes and finite Oakland exit
in a standalone Rust process. Holding the exit delayed six of 26 trips.
Truck 101 cleared Fremont at step 967 in both runs.

Terry [compared the gate settings](../prototypes/milestones/README.md#drive-the-native-corridor)
at step 869 and verified all 1,135 saved steps with the exit held.
The open run matched 978 reference records. The engine combines
independent traffic histories on a common clock. Running the full
231,000-trip demand through the corridor remains open. The
[storage recheck](native-corridor.md#storage-recheck) supports keeping
compact rows for this workload.

<a id="iteration-3--restore-and-compare-a-rust-run-without-python"></a>
<a id="iteration-2--restore-and-compare-a-rust-run-without-python"></a>
<a id="iteration-1--restore-and-compare-a-rust-run-without-python"></a>

<a id="active-demo--restore-and-compare-a-rust-run-without-python"></a>

## Accepted demo — Restore and compare a Rust run without Python

**#0093.** Terry approved [Rust restore](native-restore.md). Saving at
step 418 preserved truck 101’s four claims. A fresh process matched all
716 later records and all 26 trips finished. Delaying one command
[changed the queue](../prototypes/milestones/README.md#resume-the-native-corridor)
from three to six at step 980. Restoring it verified the full suffix.

<a id="iteration-2--measure-scaling-across-available-cpu-cores"></a>
<a id="iteration-1--measure-scaling-across-available-cpu-cores"></a>

<a id="active-demo--measure-scaling-across-available-cpu-cores"></a>

## Accepted demo — Measure scaling across available CPU cores

**#0077.** Terry approved the [native scaling study](native-scaling.md).
Workers exchanged ownership of the same links while requests and
movement rules stayed fixed.
All 60 configurations matched a one-worker reference step for step.
The fastest observed counts were four, nineteen and twenty workers for
8, 32 and 96 connected merges on the mixed-core i7-13700H. The live
twenty-worker replay matched all 1,080 records.

**Demo.** [Compare the curves](../prototypes/milestones/README.md#compare-cpu-scaling).
Find the first slowdown, check the slowest tick and memory at the
fastest median, then test the first differing record. Recheck placement
and timing under the actual morning load before choosing a worker count.

<a id="iteration-2--prove-the-simulation-core-runs-without-python"></a>
<a id="iteration-1--prove-the-simulation-core-runs-without-python"></a>

<a id="active-demo--prove-the-simulation-core-runs-without-python"></a>

## Accepted demo — Prove the simulation core runs without Python

**#0094.** Terry approved the [standalone release](native-commute.md).
Rust finished all 26 trips without Python. Both worker switches matched
all 716 records after the save. The [viewer](../prototypes/milestones/README.md#inspect-the-standalone-commute)
verified all 1,135 records after restarting from two workers to one.

<a id="iteration-3--keep-pre-step-json-trace-writes-off-the-simulation-clock"></a>
<a id="iteration-1--keep-pre-step-json-trace-writes-off-the-simulation-clock"></a>

<a id="active-demo--keep-pre-step-json-trace-writes-off-the-simulation-clock"></a>

<a id="awaiting-review--keep-pre-step-json-trace-writes-off-the-simulation-clock"></a>

## Accepted demo — Keep pre-step JSON trace writes off the simulation clock

**#0115.** Terry approved the [native writer](native-trace.md).
In the slow-disk playtest all 26 trips finished with 831 lines still
pending. The writer drained and flushed without another movement.
All 1,135 records matched. After an injected write failure only the
first 419 lines verified, and the replay remained incomplete.

**Demo.** [Compare the clocks](../prototypes/milestones/README.md#compare-trace-costs).
Watch the gap between traffic and disk output. Compare the last commit
with writer shutdown, verify the files and inspect the failed prefix.

<a id="iteration-2--stress-the-corridor-with-one-morning-peak"></a>
<a id="iteration-1--stress-the-corridor-with-one-morning-peak"></a>

<a id="active-demo--stress-the-corridor-with-one-morning-peak"></a>

## Accepted demo — Stress the corridor with one morning peak

**#0079.** Terry approved [Peak lab](morning-peak.md). Of 75,858
requests including the 03:00 lead-in, MaxF finished 67,261 by the
10:00 cutoff. The FIFO model finished 68,001. One and two workers
agreed on all 302,400 movement steps at each load.
At 06:36, the westbound exit had 531 stopped vehicles at full demand,
one at half demand and none at quarter demand.

**Demo.** [Inspect a westbound backup](../prototypes/milestones/README.md#inspect-the-morning-peak)
at the same minute under three loads. Compare active, off-map and
waiting trips, then inspect the slowest stage. This experiment uses
fixed lanes. The effect of switching lanes remains open.

<a id="iteration-3--account-for-both-commutes-and-the-final-drain"></a>
<a id="iteration-2--account-for-both-commutes-and-the-final-drain"></a>
<a id="iteration-1--account-for-both-commutes-and-the-final-drain"></a>

<a id="active-demo--account-for-both-commutes-and-the-final-drain"></a>

## Accepted demo — Account for both commutes and the final drain

**#0080.** Terry approved the [full-day baseline](full-day.md). All
225,040 cars and 5,960 trucks reached their assigned exits across 37
fixed paths. The on-road population peaked at 8,379. The playtest
showed 761 still driving at midnight and 475 at 00:05. The last vehicle
cleared at 00:14:45.58. The replay check verified all 1,047,427 movement
steps matched between one and two workers.

**Demo.** [Follow both peaks](../prototypes/milestones/README.md#follow-both-commutes),
then watch the backlog clear. Inspect total and per-direction counts,
worker timings and replay evidence. Routes are fixed during this
baseline. The next two studies cover individual trips and passing.

<a id="iteration-3--follow-one-full-day-crossing-in-2d-and-headlessly"></a>
<a id="iteration-2--follow-one-full-day-crossing-in-2d-and-headlessly"></a>
<a id="iteration-1--follow-one-full-day-crossing-in-2d-and-headlessly"></a>

<a id="active-demo--follow-one-full-day-crossing-in-2d-and-headlessly"></a>

## Accepted demo — Follow one full-day crossing in 2D and headlessly

**#0081.** Terry approved [Trip lab](two-commutes.md). The morning car
stopped 2 m behind a leader. The evening truck stopped at the Essex
merge while it waited for space. The live replay verified 62,002 tagged
steps and 1,047,427 day movements. The assigned paths stayed fixed.

**Demo.** [Compare the first braking decisions](../prototypes/milestones/README.md#follow-two-individual-trips).
Inspect the available distance and the next movement. Verify the
trip records and the closing ledger against the headless audit.
Both trips stay on their assigned routes. The policy test is separate.

<a id="iteration-3--measure-who-gains-from-a-lane-change-across-the-workday"></a>
<a id="iteration-2--measure-who-gains-from-a-lane-change-across-the-workday"></a>
<a id="iteration-1--measure-who-gains-from-a-lane-change-across-the-workday"></a>

<a id="active-demo--measure-who-gains-from-a-lane-change-across-the-workday"></a>

## Accepted demo — Measure who gains from a lane change across the workday

**#0119.** Terry approved [Pass lab](lane-policies.md). It extends the
[single approach](#accepted-demo--test-discretionary-lane-changes)
across both commutes. Changing one permission saved the driver 2.75 s
and cost the other trips 3,986 vehicle-seconds in aggregate. The change
affected 92,350 arrival times. All four policies cleared the last trip
14 minutes 45.58 seconds after midnight.

**Demo.** [Follow car 11,753](../prototypes/milestones/README.md#compare-four-lane-policies)
through a pass and return, compare exits, then inspect arrivals, queues,
braking and clearance. Compare each policy’s one- and two-worker replay.

## Ready For Work

The Bay Bridge demo queue is complete. The next work follows the
[post-milestone order](#post-milestone-order). A card can be ready for
work while its prerequisite awaits Terry’s approval.
The [#0056 handoff](handoffs/0056.md) collects the evidence and opening
question for the Bay Bridge debrief.

### Post-milestone order

Read uppercase requirements using [ADR2119](adr/2119-requirement-levels.md).
At Docs Hygiene, check changed rules for shifts in meaning. A reviewer
should be able to explain what would fail a binding requirement and
when an exception to a recommendation is reasonable.

**Protect two tech debt paydown blocks around every major milestone
planning session.** Give each block its own card each cycle. The order
below follows #0123 and includes Terry’s decisions since
[Mara’s consultation](mara/2026-12-21-bay-bridge.md).

| Order for this cycle | What the next step needs |
| --- | --- |
| P3MC05 · Inside #0123 | Capture Terry’s experience. Record independent findings before discussion, hold the retrospective and make one process decision. Hand the claim and its limits to the walkthrough. |
| P3MC10 · Tech Review · #0114 → #0112 → #0117 → #0111 | Terry selects the topics. This cycle, follow one car, establish who owns its state, trace the recording and explain the architecture. |
| P3MC15 · Docs Hygiene · #0124 | Reconcile documentation and decisions with the running system. Groom [Words That Matter](words-that-matter.md#keeping-definitions-current). Have a fresh reader follow the README to the [traffic flow guide](traffic-references.md), reproduce a count and check a timing example. |
| P3MC20 · Code Quality Hygiene · #0120 | Test consequential claims and plausible failures. |
| P3MC25 · Code Metadata Hygiene · #0125 | Check whether callers can use changed code correctly. |
| P3MC30 · [ADR Review and Groom](#adr-review-and-groom) · #0133 | Check every decision against current needs and evidence. Hand unresolved risks to #0126. |
| P3MC35 · Tech Debt Paydown (Long Term) · #0126 | Would we still fund the fix if we canceled the next demo? Address recurring costs, compounding risks and options we could lose over several milestones. |
| P3MC40 · [CPU Profiling and Targeted Optimization](#cpu-profiling-and-targeted-optimization) · #0139 | Profile the engine and compare performance with the previous baseline. Investigate improvements only when justified. |
| P3MC70 · Plan Next Major Feature Demo · #0129 | After Terry accepts #0126 and #0139, discuss options with him. Reserve time for P3MC90 before sizing features. Bring Terry one scope decision. |
| P3MC90 · Tech Debt Paydown (Short Term) · #0131 | Immediately after Terry approves #0129, address existing weaknesses that the agreed plan makes costly to defer. |

The six commitments now live on #0123. The debrief hands off by
the next working day with a recommendation to hold, repair or continue
review. The team chooses the process change for the next sprint. The lead
chooses only if the team passes. Either can justify keeping the current
practice. Record the evidence, opportunity cost and success check for
Terry’s review. Save feature recommendations and commitments for P3MC70.

At P3MC10, capture suspected or established debt using
[ADR0008](adr/0008-tech-review-debt.md). At P3MC35, the lead checks
open `#techdebt` candidates tagged `#p3mc35` against their revisit
triggers. Link each decision from that cycle’s long-term paydown card.

**Before planning**, keep the entire long-term block separate from
first-sprint capacity. Independently verify the fix and separate measured
results from projected savings. If nothing qualifies, explain why waiting
is sound. Even a provisional feature sketch MUST wait for Terry to accept
both the long-term paydown outcome and the profiling report. Ideas in
planning comments stay open for discussion.

**Check ADR adherence** during paydown and planning. Before recommending
a repair, deferral or sprint item, the lead identifies the applicable
decisions and explains how the proposal honors them. Say when none apply.
Include Terry’s suggestions. Carry unresolved risks into planning and
recheck changed scope before approval. If a proposal conflicts with an
ADR, revise the proposal or bring Terry an explicit decision on changing
the ADR first. Plan approval alone MUST NOT override an ADR.

**After planning**, the lead and the developer closest to the risk spend
20 minutes identifying what changed. Use the reserved time to make and
independently verify the smallest justified repair. If nothing qualifies,
record why it is safe to proceed. Only affected stories wait for repair
verification and Terry’s approval. Use Sprint 0 only for a shared blocker.

This cycle, reserve one engineering day for short-term paydown including
review. With ten days available, commit at most nine to features. Keep
scope frozen. Unused time stays schedule margin. Bring overruns or
exceptions to Terry. Reassess the amount after this cycle. Both blocks recur.

**After P3MC**, Terry’s approval of #0131 releases this cycle’s
Monthly-ish State of the Art Survey (#0128). Keep #0104 and #0127
independent of demo timing. Reuse current sources from #0127, check gaps
that could change a decision and record the coverage date for each source.
Flag unsupported claims. Check corrections to sources we rely on as soon
as we learn of them.

During each #0127 survey, use the [driver behavior catalog](driver-behavior.md#survey-check)
to record changes in coverage and evidence. Check [ADR0012](adr/0012-driver-model-evidence.md)
before claiming parity or improvement. A source review alone cannot
establish how another simulator performs.

#### ADR Review and Groom

Give P3MC30 its own card each cycle, after Code Metadata Hygiene and
before long-term paydown. P3MC15 checks how well the documentation
describes the system. P3MC30 asks whether the decisions still make
sense and whether the system and team follow them.

The engineering lead links one dated review record from the card.
Include every [ADR](adr), even if it has not changed since the last
review. Use a short entry for an unchanged decision with current evidence.

1. **Relevance.** Record the ID, status and which assumptions still hold.
   For historical decisions, check the disposition and successor links.
2. **Compliance.** For each applicable obligation, cite current code,
   tests, run results or a process record. Mark it honored, violated or
   unverified. Explain exceptions. For example, check ADR0008 against
   actual backlog cards and paydown decisions when those decisions are due.
3. **Disposition.** Explain why to keep, clarify, supersede or retire the
   decision. Correct stale guidance. Preserve the original rationale and
   link replacements both ways. Bring changes of intent to Terry before
   treating them as accepted.
4. **Follow-up.** For each unresolved gap, name an owner, a next step and
   a linked follow-up. Escalate correctness failures immediately. Send
   recurring risks to P3MC35 using [ADR0008](adr/0008-tech-review-debt.md).

Before handoff, a fresh reviewer MUST compare the record with the full ADR
directory again, including additions during review, and challenge the
evidence. Show Terry the exceptions and decisions needed. His approval
releases P3MC35.

#### CPU Profiling and Targeted Optimization

After every major milestone the lead **MUST profile the engine and
record the performance trend**. The team **MAY investigate improvements**
based on those measurements. Give P3MC40 its own card between long-term
paydown and planning. Preserve both debt windows. This cycle, #0139
is in Ready For Work behind #0126. Both directly block #0129.

**Four times real time is a reference goal.** At this rate, all turn
logic gets 250 ms per simulated second. A traffic-only timer covers just
one part. Missing the target does not fail the ceremony or require an
optimization. A late turn still needs all required results.

Measure unpaced throughput in simulated seconds per wall-clock second.
For playback, also record the [base rate](simulation.md#mvp-scope),
multiplier and achieved rate. The game can change its pacing or omit a
speed setting. Keep the reference rate fixed across reports so changing
the labels cannot conceal a regression.

1. **Establish a baseline.** Choose a representative MaxF case and a
   metric, such as slow ticks at the reference rate or time to complete
   a planning study. For this cycle, run the [Bay Bridge workday](full-day.md#cost-on-terrys-laptop)
   through final clearance. Keep the same seed, inputs, rules, worker
   count, hardware and measurement window within each comparison.
2. **Find the cost.** Sample CPU stacks across workers on an optimized
   Rust build with symbols. Show the leading call paths and their share
   of samples. Separate traffic from setup, recording and verification.
   Distinguish CPU work from waits and elapsed time. A hot function can
   run in parallel with the work that actually determines tick duration.
3. **Track the trend every cycle.** Repeat runs without the profiler.
   Record throughput, p95 and worst tick duration, the count and share
   over the target, variation and peak memory. Link the previous comparable
   result and show the change. When hardware, scope or workload breaks
   comparability, explain the break and establish a new baseline.
4. **Consider an experiment.** Look for a material regression, shrinking
   headroom or avoidable time in a planning study. A few microseconds
   saved in isolation rarely justify added complexity. If investigating,
   state the smallest worthwhile improvement and unacceptable tradeoffs
   first. Test the suspected cause, then alternate repeated baseline and
   candidate runs of the whole workload without the profiler.
5. **Verify any change.** An optimization MUST preserve fidelity, stable
   IDs and byte-identical committed turns against the baseline across
   supported worker layouts. Preserve the first mismatch. Keep a change
   only when the measured benefit clears the stated threshold beyond
   run-to-run noise and justifies its maintenance cost.

Link one dated record with the build commits, toolchain, hardware,
commands, profile summary, trend and decision. Have a fresh reviewer
check the evidence and applicable ADRs even when the code stays unchanged.
Record what would prompt another look. Keep raw profiles out of Git.

#### Reporting simulation results

For every consequential simulation result, the author MUST answer four questions
once in the study or demo record. Link that record from the demo card.
The independent reviewer checks the conclusion against the evidence.
Before Ready For Review, the engineering lead checks that all four answers
are present and narrows or withdraws any unsupported claim.

Here is how the questions apply to the [Bay Bridge passing experiment](lane-policies.md).

1. **What did we observe?** On one synthetic workday we gave one additional
   westbound driver permission to pass. The driver arrived 2.75 seconds
   earlier. Across all trips, 92,350 arrival times changed and total travel
   time rose by 3,983.25 vehicle-seconds.
2. **What can we conclude?** With the other inputs held fixed, changing that
   permission affected other drivers in this model. One and two workers
   reproduced the same movements within each policy.
3. **What can't we conclude?** We selected a driver with an opportunity to
   pass. The 231,000 trips shared one simulated day. We cannot infer the
   typical effect of a pass or predict the impact on the real bridge.
4. **What evidence would increase our confidence?** Repeat the comparison
   across different drivers and demand profiles. Vary the assumed exit
   capacity to check how much it drives the result. Compare modeled queue
   discharge and recovery with independent observations under similar conditions.

#### What a reviewer should be able to check

For each consequential claim, make it possible to find the inputs,
units, assumptions, build, reproduction steps and uncertainty. For example,
an engineer checking the Bay Bridge result can do the following.

1. Separate the [Caltrans counts](bay-workday.md#what-caltrans-measured)
   from the synthetic hourly demand and the [assumed westbound exit
   capacity](full-day.md#what-each-vehicle-does) of 6,500 service units per hour.
2. Use the [recorded build](https://github.com/SixbucksSolutions/citiesspire/commit/78d871b9f0edd935270a11ac8ec7b2efbad89601)
   and [run instructions](../prototypes/milestones/README.md#compare-four-lane-policies).
   Compare the same requests with one permission changed. Check the
   [first differing move](lane-policies.md#where-the-effect-spread).
3. In the [paired totals](studies/0119-effects.csv), subtract 5,173,390
   steps gained from 5,221,189 lost. At 12 steps per second that is
   **3,983.25 vehicle-seconds of net delay**. The CSV expresses savings,
   so its signed value is −47,799 steps. Inspect the
   [distribution by hour](studies/0119-hours.csv) as well.

Report the limits with the result. Reproducing the arithmetic does not
establish accuracy on real roads. That needs independent observations,
matched conditions and a report of where the predictions missed.

### Bay Bridge stories

These experiments are grouped by capability. The prerequisite column
describes dependencies rather than a delivery schedule.
The standalone workday engine uses Rust. Keep Python as a small-case
reference and an optional client.

<a id="iteration-3--check-one-worker-handoff-on-the-approach"></a>

#### Corridor and ramps

Source brief #0057 is archived.

For #0066, #0067 and #0070, compare each shore with a dated
[Northern California extract](https://download.geofabrik.de/north-america/us/california/norcal.html)
from Geofabrik. Credit [© OpenStreetMap contributors](https://www.openstreetmap.org/copyright).
Record the snapshot date and checksum so the comparison can be repeated.
Check ramp direction, connectivity, lane counts and turn restrictions.
Missing tags leave a question open.

Follow the [OpenStreetMap Foundation's verification guidance, question 4](https://osmfoundation.org/wiki/Licence/Licence_and_Legal_FAQ).
Use discrepancies to guide investigation. For each correction to our
independent network, cite a directly consulted agency record, field
observation or other independent source. Keep estimates visible until
confirmed. Before copying or distributing OSM-derived data, review
[ODbL attribution, share-alike and data access requirements](https://opendatacommons.org/licenses/odbl/1-0/).

| Story | Requires | Demo |
| --- | --- | --- |
| #0061 · Trace one eastbound car and truck across the bridge | — | Follow the car and truck through a contested merge to the far exit. Move the camera away, then return. Show the same step-by-step positions and IDs in the headless trace, with no jump across the deck. |
| #0064 · Map the lanes and ramps on both shores | — | Inspect a lane diagram in each direction. Select one ramp per shore and show where it leads, its source and any gap. A grade separation alone must create no route. |
| #0065 · Drive the westbound return across the same corridor | #0061, #0064 | Run opposing cars and freight at once. Follow a westbound truck to the receiving road. Account for all arrivals and verify that replay preserves the assigned carriageways. |
| #0066 · Build the inventoried San Francisco lane connections | #0065 | Highlight each San Francisco connection in the live graph and drive one inbound and one outbound probe. Show a coverage list for missing, extra or illegal connections, including uncertain geometry. |
| #0067 · Build the inventoried Oakland lane connections | #0065 | Highlight each Oakland connection in the live graph and drive one inbound and one outbound probe. Show a coverage list for missing, extra or illegal connections, including uncertain geometry. |
| #0068 · Watch a full exit back traffic onto the deck | #0061 | Watch the exit queue reach the bridge and then clear. Show the stopped leader, available storage, upstream queue and final trip ledger. No driver may enter a full exit. |
| #0069 · Catch the last legal exit or continue safely | #0061 | Watch the same driver weave into the exit lane when safe, then miss the exit when the gap closes. Trace braking, following distance and the legal continuation without teleporting. |
| #0070 · Check every modeled lane connection on both shores | #0066, #0067, #0069 | Select an approach on each shore. Compare legal paths with actual crossings in the 2D and headless traces. List inaccessible destinations, undocumented gaps and any mismatches. |

#### Integrated traffic and native code

Source brief #0059 is archived.

| Story | Requires | Demo |
| --- | --- | --- |
| #0084 · Verify one native traffic calculation (replaces #0062) | — | Switch implementations on the same seed. Show step outputs and committed turns matching, report comparable cost on the same machine and expose a deliberate mismatch in a test copy. |
| #0071 · Export portable traffic reference cases | — | Load the four cases headlessly from their portable inputs. Reproduce each reference record stream twice and point to the first differing field after changing one input in a test copy. |
| #0072 · Run a queue and a merge in the same traffic loop | #0071, #0084 | Run a truck and car into a queued merge with each implementation. Show the queue, reservation handoff and exit records side by side. Explain any intended model change separately from parity. |
| #0073 · Replay a discretionary pass in the integrated engine | #0072 | Turn permission on for one driver. Compare braking, both-lane occupancy, release and matched travel effects across clients. Repeat with the same seed and verify the committed records. |
| #0074 · Carry a legal diversion through the shared exit logic | #0072 | Close a movement ahead of one vehicle. Follow its legal detour to a clear exit, then remove the alternative and show the no-route outcome separately from a trip still waiting. |
| #0075 · Check the integrated replay through both clients | #0073, #0074 | Pause, change playback speed and move the camera. Compare the same committed turns and stable IDs across clients and implementations. Report the first differing tick and field on a test perturbation. Show the most expensive stage and matched costs. |

#### Standalone Rust core

The approved gate for #0079 is a **complete native simulation** on a
bounded network (#0094). No part of a trip may require a Python server,
embedded interpreter, generator or callback. Earlier prototype demos
establish the expected behavior. Reuse any Rust work from those demos.
Check the [engine boundary](simulation.md#traffic-engine-priority) before
claiming performance at the morning peak or full-day scale.

| Story | Requires | Demo |
| --- | --- | --- |
| #0085 · Load a traffic case and mint stable IDs in Rust | #0071, #0084 | Load the queue case with no Python installed. Print the ordered request IDs and initial state, compare with the reference, and reject one invalid input. |
| #0086 · Advance the queue one native step at a time | #0085, #0072 | Drive one car up to the queue, release it, and show the first differing field or identical committed bytes through the final exit. |
| #0087 · Reserve the last merge space in Rust | #0086 | Replay the portable merge. Follow a car and truck competing for one space and compare the owner, gap, braking and exit records at each step. |
| #0088 · Run lane changes and weaving in Rust | #0087, #0073, #0069 | Replay a voluntary pass and a missed exit. Compare the lane handles, driver times and committed records with the accepted small cases. |
| #0089 · Make route and exit decisions inside Rust | #0087, #0074 | Change the warning tick. Show the same first changed report, route decision and completed or unserved ledger as the reference. |
| #0090 · Generate both commutes from the Rust clock | #0085, #0051 | Stream the 231,000 requests twice. Compare IDs, both peaks and daily totals with the accepted reference, including 225,040 cars and 5,960 trucks. No MaxF performance claim yet. |
| #0091 · Drive a bounded two-way corridor in Rust | #0088, #0089, #0070, #0068 | Follow one car and truck in opposite directions through a backed-up exit. Compare the small run against the accepted topology, per-step records and final accounting. |
| #0092 · Transfer a live lane reservation between Rust workers | #0087, #0076 | Move the partition through a busy merge. Compare one and two native workers for single ownership, exact turn bytes and identical trip totals. Measure cost separately. |
| #0093 · Restore and compare a Rust run without Python | #0078, #0075, #0088, #0089 | Save during a lane change, resume in a fresh process and compare the suffix byte for byte to uninterrupted execution. Change one command and show the first differing record. |
| #0094 · Prove the simulation core runs without Python | #0090, #0091, #0092, #0093 | Run a short two-way commute headlessly with one and two workers. Compare saved and uninterrupted JSON, then show the same trip in 2D. Report native time, memory and host separately. Stop on any unresolved mismatch. |

#### Workers and full-day replay

Source brief #0058 is archived.

| Story | Requires | Demo |
| --- | --- | --- |
| #0063 · Transfer a queued vehicle between two workers | #0061, #0084 | Follow a car across the seam with one worker and two. Show exactly one owner per step, identical committed turns and trip totals, and time and memory for both runs. Retain the first mismatch if they differ. |
| #0076 · Move a worker boundary through a busy merge | #0063, #0069 | Show which worker owns the changing driver before and after transfer. Check both reservations, all trip IDs and every turn against one worker. Compare worst tick cost for the two splits. |
| #0077 · Measure scaling across available CPU cores | #0076, #0092 | Plot native throughput, simulated time per wall second, worst tick and peak memory against workers. Flag the first mismatch and show where adding workers stops helping, if it does. |
| #0078 · Compare long replays without retaining every frame | #0063, #0075 | Double the run length and report peak memory. Confirm identical outputs for one and two workers, then change one recorded command and locate the first divergence. |
| #0115 · Keep pre-step JSON trace writes off the simulation clock | Independent | Queue ordered JSON lines, let disk writes lag and flush the remainder after stopping the clock. Compare bytes and peak memory under slow storage. Time simulation through commit separately from encoding, enqueue, disk writes and flush. Report end-to-end time too. |
| #0079 · Stress the corridor with one morning peak | #0077, #0078, #0070, #0068, #0094 | Run in standalone Rust. Show requested, active, waiting, arrived and unfinished vehicles at the same cutoff. Locate the slowest stage, compare worker runs for exact replay and inspect one backed-up exit in 2D. |
| #0080 · Account for both commutes and the final drain | #0079 | Reconcile 225,040 cars and 5,960 trucks. Show peak simultaneous traffic, midnight backlog, unserved trips, clearance and cost. Report any cutoff, mismatch or capacity shortfall explicitly. |
| #0081 · Follow one full-day crossing in 2D and headlessly | #0080 | Trace each vehicle from request to exit, including its gap choices, braking and any detour. Match committed turns and the final ledger across clients and worker counts. Show the evidence for the #0056 review. |
| #0119 · Measure who gains from a lane change across the workday | #0080 | Hold demand and routes fixed. Change one driver’s discretionary permission and measure the effects on them and the rest of the network. |

## Move the window after each demo

The following rules describe the usual three-demo window during feature
work. Do not refill it during the post-milestone reviews.

- Record what worked, what confused the player and what remains. Keep the
  active demo at the head until the player accepts its demo. Keep three other
  demos in Ready For Work and refill on pickup. In Progress and Ready For Review
  demos do not count toward those three.
- Use P1, P2 and P3 for first, second and third in Ready For Work.
  If priorities are inherited, keep the links and show pickup ranks in titles.
  Recheck the ranked lane after changes and preserve the original ticket numbers.
- At each refill, rank previously queued demos alongside the full backlog.
  Choose the three demos with the greatest traffic impact and the most
  important risks to test. Prior queue position reserves no slot. Keep scope,
  prerequisites and approval gates when reordering or reshaping the selection.
- Group related features that answer one player question into one demo.
  Promote an existing backlog card and retain every source and outstanding
  goal on it. Remove superseded entries from the unscheduled list.
  Write the demo steps, pass condition and prerequisites before starting.
- If a demo needs another pass, revise these same three slots. Features in the
  pool have no iteration number or promised delivery order.

## Wider goals carried by scheduled demos

- **Worker replay** establishes a correctness baseline. Cost-based balancing
  and throughput at a million residents remain open.
- **Policy swap and matched trips** cover one routing rule. Whole-model
  replacements, the [mod debugging tools](modding.md), district effects and
  broader [city-assisted versus crowdsourced navigation](traffic.md) remain open.
  The Connected Roads demo compares one fixed incident feed and its costs.
- **Guidance adoption** uses controlled percentages. Persistent driver
  preferences, trip familiarity and personal diversion thresholds remain open.
- **Connected Roads pricing** covers illustrative sensors, retrofits, operations
  center capital and recurring IT costs. Citywide deployment, reliable coverage,
  service operations and municipal budget integration remain open.
- **First road construction** combines endpoint snapping and junction editing
  with the bare SF terrain start. Bridge expansion and new regional routes
  remain open.
- **Regional trips and freight** cover both directions on the player-built
  connection and legal fallback or unserved demand under a restriction. Service
  dispatch from the original regional brief remains open.
- **Turn and exit behavior** covers one junction with conflicting traffic and
  downstream blockage. Broader turn restrictions, yielding across junction
  networks and lane selection ahead of multiple exits remain open.

<a id="iteration-3--walk-mvp-logic-and-data-structures-of-one-car-crossing-the-bridge"></a>
<a id="backlog--walk-bay-bridge-demo-logic-and-data-structures-of-one-car-crossing-the-bridge"></a>

<a id="post-demo-deep-dive--follow-one-car"></a>

<a id="p3mc01--tech-review"></a>

## P3MC10 · Tech Review

After each major demo, Terry chooses which parts of the system to
explore as the L8. Start with his questions and the P3MC05 evidence.
Show the running system, explain the design tradeoffs and record what
remains uncertain. Carry the findings into P3MC15.

For the Bay Bridge, follow these four parts of the same ceremony.

1. **#0114 · One car across the Bay Bridge.** Follow the car from
   departure to exit. Trace its data, routing graph, worker ownership,
   handoffs, section queues and neighbor lookups. Show which reads and
   writes accompany acceleration, braking, following below the desired
   speed and lane changes. Label separate examples for cases this car
   never encountered.
2. **#0112 · Worker/Engine Interface.** Identify the writer for each
   decision and follow the commands and results across worker boundaries.
3. **#0117 · Run Traces.** Recover the ordered decisions. Explain how
   an incomplete recording is detected.
4. **#0111 · Software Architecture.** Bring the evidence together in a
   diagram and a plain-language account of how the system works.

## Vehicle trip review

Terry approved the four directed P2 cards from the #0114 walkthrough.
Search for `#terrydirectedchange` or `#p3mc10` on the board.
The [review order](#post-milestone-order) and accepted #0056 baseline
are unchanged.

### Independent traffic engine and demand generator

- **#0134** · The [VehicleTrip v1 contract](vehicle-trip.md) distinguishes
  a planned trip, its submission, and the outcome of admission.
- **#0135** · [Run either component alone](independent-traffic.md)
  or compare both together across producers, worker layouts and restore.

### Vehicle trips and departure times

- **#0136** · [Compare Rust and Python trip records](independent-traffic.md#bridge-compatibility-and-migration).
  Legacy recordings retain their original IDs, routes and clocks.
- **#0137** · [Reconstruct the two trip intervals](two-commutes.md#reading-the-clocks)
  from the same recording in Trip lab and the headless report.

### Road networks and simulation runs

- **#0140** · Terry directed this change from the #0114 walkthrough, so
  that transportation engineers recognize the engine's main types.
  [Describe a road network once and run it with a seed](independent-traffic.md#describe-the-roads-then-run).
  The [glossary](words-that-matter.md#what-do-the-roads-look-like-to-the-engine)
  defines the terms. This changes names and structure. The direct-link
  turns and the full Bay Bridge day still match their earlier recordings
  byte for byte.
  Accepted 2026-12-22.
- **#0142** · [Submit trips while the clock is running](independent-traffic.md#submit-a-trip-while-the-clock-is-running).
  Accepted 2026-12-22.
- **#0141** · The full Bay Bridge day is now a client of the traffic
  simulation, in three stories. #0143 moved merges, metering and lane changes into it.
  #0144 runs [connected, multi-lane roads](independent-traffic.md#try-a-road-that-is-not-the-bridge).
  #0145 runs the full bridge day as one simulation with one clock. The
  older queue, merge and morning-peak studies still move their own vehicles.
  Accepted 2026-12-22 with all three stories, after Terry sent #0145 back to
  cut its memory. The paired study now peaks at
  195 MiB instead of 748. See [the current cost](full-day.md#cost-as-a-client-of-the-simulation).
  His feedback set a rule for the engine: clear, maintainable code comes
  before speed. #0139 carries the remaining slowdown and #0146 holds his idea
  for trips that start and end at parking lots and driveways.
- **#0147** · Terry directed this change from the #0114 walkthrough. Every
  engine ID is a [native UUID with its own type](../crates/citiesspire-id/src/lib.rs)
  and a readable prefix. A trip [names each end](vehicle-trip.md#name-a-place)
  by ID or by an optional unique name. Bridge recordings match byte for byte.

## Tagged backlog

In localswim, search **Backlog** with description search enabled.
Use either `#futurefeature` or `#featurecandidate` to find the same
feature ideas. Debt candidates carry both `#techdebt` and `#p3mc35`
for [long-term review](adr/0008-tech-review-debt.md). A card can carry
all four tags. These tags preserve the existing priorities and approval gates.

| Candidate tags | Tickets |
| --- | --- |
| Feature | #0014, #0015, #0016, #0019, #0020, #0021, #0022, #0023, #0035, #0037, #0042, #0043, #0044, #0047, #0048, #0054, #0060, #0101, #0113, #0122 |
| Feature and debt | #0045, #0046, #0053, #0106, #0109 |
| Debt | #0082, #0095, #0096, #0097, #0099, #0100, #0105, #0107, #0108, #0132, #0138 |

**#0138 · P5 · [Driver draw isolation](adr/0011-stochastic-driver-replay.md)**.
Check whether adding a draw in the legacy lane prototype can change
unrelated driver traits. Revisit before reusing that pattern. This is
separate from the choice of seed width in #0132.

### Other backlog items

#0122 covers [unit and clock preferences](adr/0007-units-and-time.md).
#0113 covers UTC closure intervals, including daily windows crossing
midnight. The earlier traffic engine survey (#0110) is superseded.

The [traffic analysis ideas](traffic-measures.md) on #0042–#0047 are
open questions. Discuss each when it reaches the top of triage before
deciding whether to adopt it. #0045 remains a discussion in the backlog.

| Feature | Possible groupings |
| --- | --- |
| Compare Avro and JSONL for [turn recording](turn-contract.md), verify recovery and replay, and test [Parquet turn partitions](simulation.md#investigate-a-traffic-incident-by-turn) for offline analysis with Trino (#0106) | `traffic` `performance` `serialization` `replay` `analytics` |
| [Compare binary UUIDs with prefixed strings](#memory-on-planning-workstations) while preserving readable IDs and exact replay (#0099) | `rust` `identity` `memory` `performance` `replay` |
| [Measure city capacity on lower-memory planning workstations](#memory-on-planning-workstations), including the viewer and save/restore (#0100) | `planning` `memory` `performance` `scaling` `replay` |
| If profiling shows [leader search](native-leader.md) limits throughput, compare the scan with binary search and maintained neighbors per lane. Include update cost, memory and exact replay (#0097) | `traffic` `performance` `rust` `lanes` `determinism` |
| Test skipping the adjacent-lane leader lookup when [passing](discretionary-pass.md) is disabled for a driver. Measure whole-step cost and require identical committed turns. Reconsider P1 only if profiling links this cost to a real-time miss on #0056 (#0108). | `traffic` `performance` `lanes` `determinism` |
| For eligible drivers, compare gap, headway, closing speed, sustained delay and braking as cues to look for a pass. Check for missed opportunities in [steady following](discretionary-pass.md) and verify replay for each policy (#0109). | `traffic` `driving` `lanes` `performance` `replay` |
| If lane-change checks are costly, compare on-demand evaluation with keeping candidate gaps in adjacent lanes current. Include the cost of updates and recheck safety before granting a reservation (#0107) | `traffic` `performance` `lanes` `determinism` |
| Compare [`+crt-static`](https://doc.rust-lang.org/reference/linkage.html#static-and-dynamic-c-runtimes) with the current Windows release on a clean machine. Check runtime DLLs, startup, size and replay parity (#0095) | `rust` `windows` `build` `packaging` |
| Compare [Cargo LTO modes](https://doc.rust-lang.org/cargo/reference/profiles.html#lto) against the current release build. Test `"off"`, `false`, `"thin"` and `"fat"` (`true`). Measure build cost, size and traffic throughput at identical replay output (#0096) | `rust` `cargo` `build` `performance` |
| Keep Eastbound labels readable over lane markings and across camera views at [WCAG AAA text contrast](https://www.w3.org/WAI/WCAG22/Understanding/contrast-enhanced.html) (#0082) | `accessibility` `ui` `labels` `traffic` `contrast` |
| [Model driveway and factory access from live traffic](#model-driveway-and-factory-access-from-live-traffic) (#0054) | `traffic` `driveways` `freight` `lanes` `routing` |
| [Discuss whether improvements hold across seeds](#discuss-whether-a-traffic-improvement-holds-across-seeds) (#0045) | `discussion` `traffic` `metrics` `research` `statistics` |
| [After #0056, optimize signal timing automatically and allow planner overrides](#automatic-signal-timing) (#0060) | `traffic` `signals` `optimization` `coordination` |
| [Require fresh consent for plugins that risk replay on every load](adr/0004-plugin-determinism.md) (#0053) | `engine` `modding` `determinism` `replay` `sdk` `planning` `saves` |
| Explore a time–space diagram for coordinated signals (#0042) | `discussion` `traffic` `signals` `visualization` `education` |
| Choose traffic measures and vocabulary for planning students (#0043) | `discussion` `traffic` `metrics` `education` |
| Investigate bottlenecks with speed heat maps and vehicle replays (#0044) | `discussion` `traffic` `visualization` `debugging` `education` |
| Consider calibrating and validating a corridor against field observations (#0046) | `discussion` `traffic` `research` `calibration` `education` |
| Explore an I-66-style express lane policy experiment (#0047) | `discussion` `traffic` `routing` `pricing` `research` |
| After MVP, explore traffic accidents, lane clearance and how drivers respond to the obstruction (#0037) | `driving` `incidents` `traffic` |
| Replay service budget cuts, 911 call surges and staffing choices (#0035) | `services` `dispatch` `economy` `metrics` `education` `replay` |
| Run a classroom budget challenge and automatically score submitted saves (#0048) | `education` `scenarios` `replay` `budgets` `metrics` |
| Add population and infrastructure achievements through rule packs (#0014) | `regional` `modding` |
| Import real-world terrain, shoreline, trees and grassland (#0015) | `maps` `world building` |
| Import a San Francisco map using [versioned SFCS13](adr/0005-world-elevation.md#san-francisco-horizontal-grid), verify control points and replay (#0101) | `maps` `coordinates` `gis` `replay` |
| Project Windmills (#0105, P5). After MVP, consider a separate Rust ECS repository only if [#0104](#when-to-reconsider-an-ecs) demonstrates a gap that maintained options cannot reasonably close. A separate decision is required. | `post-mvp` `architecture` `ecs` `rust` `research` |
| Explore a 128-bit simulation seed (#0132, P5). [Suspected debt from #0114](adr/0008-tech-review-debt.md#example--0132). Revisit if a study needs a wider seed or unique assignment cannot address a demonstrated collision problem. | `techdebt` `p3mc35` `determinism` `replay` |
| Explore optional procedural terrain in V3 or later (#0016) | `maps` `world building` |
| Noise exposure by land use, parks, accessibility, land value and building levels (#0019) | `neighborhoods` `economy` |
| Air, soil and water pollution, exposure and citizen health (#0020) | `neighborhoods` `environment` |
| Walking, cycling and transit, measured against the cars-only baseline (#0021) | `mobility` `environment` `metrics` |
| Rail and boat connections for passengers and goods (#0022) | `mobility` `regional` |
| Evaluate 3D rendering, camera controls and engine options on SF terrain (#0023) | `maps` `performance` |

**Difficulty goal for the full game.** Make it easy to get started. Expect
even experienced city builders to struggle with the tradeoffs of sustaining
growth and reliable services in their first few cities. Let sound plans
succeed on the first attempt. Keep the model's assumptions visible when
an outcome seems too easy or too hard.

One playtest question is whether the city can still pay for the roads and
crews it already has when growth slows. A new district might raise revenue
while funneling every trip through one junction. Show the growing queue,
the neighborhoods losing access and the upkeep coming due early enough to
act. After a setback, can players explain the cause, try a different plan
from the same save and see why it worked? Leave formal victory conditions
open for playtesting.

**Citywide budget tradeoffs.** Give players a limited budget across services
and infrastructure. Test whether the constraint is staffing, facility
location, road condition, lane capacity or the lack of another route.
Track who benefits, who pays and what upkeep the city commits to. Higher
taxes can fund improvements, but some households may leave if the cost
outweighs the benefit. Changes in population feed back into tax revenue
and demand for services. Emergency response is one example.

**Classroom experiment for a future city save (#0035).** Which residents
wait longer when the city saves the same amount on emergency communications
or fire staffing? Give 911 and dispatch a budget separate from police,
fire and EMS.

1. Everyone loads the same save and runs N turns. Restore and repeat the
   unchanged baseline to verify identical committed results.
2. Reload the original save for each alternative. Cut one budget on the
   same turn. Leave savings unallocated and run the same N turns. Replay
   the same external events while allowing consequences to unfold.
3. Compare equal cuts to road repairs, dispatch or response crews. Let
   deferred repairs affect road conditions over time. Trace both trips,
   from the responder to the scene and from the scene to the closest
   reachable facility able to provide the required care. Which crew is
   available for the next call? Each branch should reproduce its own results.

| Proposed measure | What students would compare |
|---|---|
| Call answer time | Time from receipt to answer for each answered call |
| Unanswered calls | Count calls that ended unanswered. Report calls still ringing at the cutoff separately. |
| Dispatch time | First report of an incident to first unit dispatch |
| First responder arrival | First report to arrival of the first qualified responder on scene |
| Time to higher care | Incident onset to arrival at an appropriate facility for each injured resident needing transport. Show transport time separately. |

Several calls may describe one incident involving multiple residents.
Keep the three counts distinct. The intervals overlap, so adding them
would overstate elapsed time.

Keep detailed controls available by default. A later citywide complexity
slider could simplify the controls while preserving the underlying model.
The game could also offer more forgiving rules as a clearly labeled option.

**One-hour classroom challenge (#0048).** Everyone starts from the same
save. Before play, the instructor publishes the scoring rules, including
which measures to maximize or minimize. Students adjust budgets as events
unfold and watch the effects on city funds, response times and residents.
At the end of class, students upload their saves for automatic scoring.

Consider replaying each student's decisions to a common final turn.
Show points by objective, raw outcomes and a baseline with unchanged
budgets. Consider service targets alongside savings. Show missed targets,
unresolved incidents, residents still awaiting care and deferred repairs
at the deadline. Compare two cities with similar balances. Which districts
waited longer, and which earlier decisions explain the difference?

**Built-in junction catalog (#0040).** Ship every currently known road
intersection, junction and interchange type as a first-class object.
Players must be able to place, edit, route through and measure every type
with plugins disabled. Maintain a sourced inventory of types, regional
names, variants and coverage gaps. Verify each with a built-in example
and a reproducible traffic test.

**Intersection Editor.** Start from scratch or copy a design. Edit lanes,
turns and signals, preview conflicts and test with traffic. Save a reusable
version to the local catalog for offline use. An optional **Publish** action
shares a chosen version with an online community catalog. Let players browse
and import designs with their authorship, source, license and version intact.

**Freeways.** The built-in catalog, editor and sharing tools cover every
freeway-to-freeway and freeway-to-street junction. Support whole interchanges
and their individual exits, forks, merges and ramp terminals. Include
diamonds, folded diamonds, full and partial cloverleafs, trumpets, stacks,
turbines and hybrids. Let players mix layouts by quadrant and add
collector/distributor roads or local/express connections.
Use [Interchange (road)](https://en.wikipedia.org/wiki/Interchange_%28road%29)
as a catalog checklist. Include directional and semi-directional T and Y
layouts, double trumpets, cloverstacks, windmills, braided interchanges
and three-level roundabouts. Record system or service use separately
from layout and [which movements the junction serves](simulation.md#junction-types).
Use the [USA Wazeopedia interchange guide](https://www.waze.com/discuss/t/junction-style-guide-interchange/378140)
as a reference for [routing and guidance tests](simulation.md#junction-types).

Let universities and public agencies [add and share new designs](simulation.md#junction-types)
as they are invented. Compare layouts with the same seeded trips and
publish replayable results, including door-to-door times and trips that
never finished.

Examples include [displaced left turns and diverging diamond interchanges](https://highways.dot.gov/safety/intersection-safety/intersection-types/crossover-intersections),
[single-point urban interchanges](https://connect.udot.utah.gov/2026/08/17/udot-finishes-weber-county-i-15-interchange-reconstruction-project/)
and [Michigan lefts](https://www.michigan.gov/mdot/Travel/safety/Road-Users/michigan-lefts).
For a Michigan left, model both the side street's right turn followed by
a median U-turn and the main road's through movement, U-turn and right turn.

<a id="iteration-3--run-cars-and-freight-both-ways"></a>

<a id="iteration-2--run-cars-and-freight-both-ways"></a>

<a id="iteration-1--run-cars-and-freight-both-ways"></a>

## Unscheduled demo briefs

Keep these questions for future triage.

### Memory on planning workstations

Separate the number of entities stored in a city from the number resident
in RAM and the number active this turn. Holding all five million IDs in
memory is a stress case. At fixed city size, vary the working set while
preserving simulation fidelity. Once [database storage](simulation.md#storage-candidates-for-later)
is available, repeat with cold and warm caches. Measure reload I/O and
tick stalls. Account for database and OS caches without double-counting
shared pages. Some indexes may still cover the entire city.

**#0099.** Holding five million mixed IDs as individual Rust strings added
453 MB of private memory in a local Windows test at revision `5ec1703`.
The raw UUIDs would contain 80 MB of data at 16 bytes each. Measure the
complete cost of both representations, including type information, indexes,
repeated references and conversion to text. Compare lookup and export times.
Preserve [readable prefixes and exact replay](native-inputs.md#stable-entity-ids-and-fresh-recording-ids)
through save and restore.

**#0100.** What size city can a planner run, save and reopen comfortably?
Use 16 GB and 32 GB as example test configurations. Define responsiveness
and memory headroom criteria before testing. Increase load in stages,
matching inputs, fidelity and worker count across configurations. Include
the viewer, measure its overhead separately and track paging, peak working
set, tick latency and save/restore time. Report the largest passing case,
the first observed limit and whether the matched runs replay identically.
Keep minimum hardware requirements open until measured.

### Automatic signal timing

After #0056, use vehicle detection to adjust individual signals and
coordinated groups by default. Planners can inspect or override the
settings. For #0060, aim for good results in roughly 80% of representative
scenarios. Decide what qualifies as good and define the scenario mix before
measuring it. This target is separate from a routing prediction that a
driver has an 80% chance of reaching a green light.

<a id="iteration-1--model-driveway-and-factory-access-from-live-traffic"></a>

<a id="iteration-2--model-driveway-and-factory-access-from-live-traffic"></a>

### Model driveway and factory access from live traffic

Draw from `driveways`, `freight`, `lanes`, `routing` and `land-use` on
#0054. Can a delivery reach the factory without blocking a junction?
Can the car next door safely enter the traffic stream?

**Demo**

1. Follow a truck as it slows and waits for a gap to enter a factory.
   Fill the gate and show how following traffic brakes and queues.
2. Follow a car leaving a driveway. Show which lanes it must yield to
   and whether the receiving lane has room for the entire car and its gap.
3. Replay identical requests on a two-way street, with double lines,
   with and without a median opening, and on a one-way street. Change
   crossing permissions independently of the paint. Preview legal
   turns, a detour or U-turn, and **No route** where access disappears.

**Pass when** the preview, routes and actual vehicle movements agree.
Check for illegal crossings, blocked junctions and skipped movement.
Compare gate waits, braking, through-trip delay, extra distance, spillback
and travel time by vehicle type. Separate unfinished and unserved trips.
Verify identical committed turns across worker counts.

**Prerequisites met.** Reuse the accepted #0041 movement rules and #0050
[street and parcel definitions](simulation.md#driveways-and-factory-gates).
Keep driveway access distinct from the interchange work in #0040.

<a id="iteration-3--discuss-whether-a-traffic-improvement-holds-across-seeds"></a>

### Discuss whether a traffic improvement holds across seeds

**Discussion only.** Before adopting or implementing #0045, ask Terry
which evidence he wants before calling an intervention an improvement.
See the [planning questions](traffic-measures.md).

**Demo for that discussion**

1. Revisit the [guidance experiment](../prototypes/milestones/README.md#compare-guidance-adoption)
   with seeds 42 and 43. Use identical requests for the alternatives
   within each seed. At full adoption the net travel-time effect changes sign.
2. Contrast a repeat of the same seed with changing the seed. The first
   checks implementation repeatability. The second can expose sensitivity
   to the traffic mix. Two examples cannot estimate how often a plan wins.
3. Review completed, unfinished and unserved trips before interpreting
   any time saving. Compare the common cutoff with the final arrival
   where available.

**Finish when** Terry has decided whether to pursue a broader study or
defer it. Keep repetitions, time windows and uncertainty measures open.
The prior adoption demo is available. This slot authorizes no new analysis
method or code.

## Accepted demo — Run cars and freight both ways

**Accepted.** Cars and freight trucks use the player’s first connection in
both directions. The junction admits one vehicle at a time.

**Exit regression.** The one-way layout with seed 42 and junction (616, 424)
used to strand 19 vehicles. Motion and departure now share the same limit
and check rear clearance. The [placement test](../prototypes/milestones/test_first_exits.py)
checks all 252 positions with each exit setting. With all movements allowed,
each of the 20 original trips must leave exactly once by tick 90.

**Demo**

1. [Run the two-way demo](../prototypes/milestones/README.md#run-cars-and-freight-both-ways)
   on the accepted player-built connection. Follow a car
   and a freight truck in each direction between regional gateways and the
   shared outside market, Away. Inspect their legal lanes and turns.
2. Restrict travel in one direction. Repeat with matched demand and measurement
   windows. Show a legal fallback when one exists. Otherwise record the trip
   as unserved. Away must not provide a shortcut between disconnected gateways
   or bypass the direction restriction.
3. Compare waiting time, peak queues, completed and unfinished trips by direction
   and vehicle type. Report unserved demand separately so fewer vehicles on the
   road cannot conceal lost connectivity.

**Pass when** cars and freight trucks visibly use the player's connection in
both directions, obey restrictions and cannot shortcut through shared Away.
The matched comparison exposes waiting, queues, completions, unfinished trips
and unserved demand for each direction and vehicle type.

**Depends on** acceptance of the first-road construction demo. Service dispatch
from the original regional brief remains an unscheduled wider goal. This demo
covers regional cars and freight only.

**Playtest finding.** Closing both movements in one direction left 12 of
24 trips without a route. Reversing the restriction switched which 12 could
travel. Keep unserved trips visible alongside queue and wait measures so
closing a route cannot masquerade as a traffic improvement.

<a id="iteration-3--draw-the-first-road-on-bare-terrain"></a>

<a id="iteration-2--draw-the-first-road-on-bare-terrain"></a>

<a id="iteration-1--draw-the-first-road-on-bare-terrain"></a>

## Accepted demo — Draw the first road on bare terrain

**Accepted.** Draw from `construction`, `junctions` and `maps`. Combine drawing roads,
snapping endpoints and editing junctions with the bare San Francisco terrain
start. Learn whether a player can build a legal route between regional gateways.

**Demo**

1. [Draw the first road](../prototypes/milestones/README.md#draw-the-first-road)
   on fixed, bare San Francisco terrain with only US-101, I-280 and
   small Bay Bridge stubs. The Bay Bridge has two lanes each way. The Golden
   Gate remains unbuilt. Inspect the disconnected gateways and regional trips
   before construction.
2. Draw roads between the stubs and snap their endpoints into connections.
   Inspect the resulting junctions and lane connections before starting traffic.
3. Run cars and freight trucks between the connected gateways and the shared
   outside market. Record completed and unfinished regional trips.
4. Pause and edit a junction. Inspect permitted turns and lane legality, then
   compare regional trips before and after the edit with matched demand and
   measurement windows. Show any loss of connectivity or illegal movement.
5. Fill the exit lane. Drivers going straight or turning must wait outside
   the intersection until they can clear it. Open one space and check that
   two drivers cannot both claim it.
6. Give a car and a truck late guidance while an adjacent lane is free.
   Test both a straight crossing and a turn. Check that each vehicle follows
   its chosen lane connection even while its rear is still in the junction.

**Pass when** the player can draw roads, snap endpoints and edit a junction
on the bare terrain. Traffic uses connected, legal lanes and turns. Disconnected
or forbidden routes cannot silently carry trips. The player can inspect the
network and compare regional trips before and after construction and the edit.
Before entering, a driver must have a clear path through the conflict area
and reserve enough room beyond it for the whole vehicle and its following gap.
Right of way alone never grants entry to a full exit.
Drivers must finish changing lanes before entering the intersection. They
must follow the selected connection to the reserved exit lane until the
rear of the vehicle clears the junction. A late instruction can mean a
missed turn.

**Depends on** acceptance of the turn-and-exit junction demo. This combines
both original construction briefs. Preserve the bare-terrain start and all three
editing controls. Bridge widening, building the Golden Gate and additional
regional routes remain open.

**Playtest finding.** With seed 42 and the example junction, all 20 trips
finished. With the junction at (616, 424), both exit settings left 19
vehicles stopped at tick 90. In the always-open run the first stalled
vehicle had reached its travel limit, but its rear position was a fraction
of a map unit short of the departure threshold. The two-way iteration
addresses this case, preserves the placement preview and makes both the
disconnected state and the exit obstruction visible.

<a id="iteration-3--make-the-turn-or-miss-the-exit"></a>
<a id="iteration-2--make-the-turn-or-miss-the-exit"></a>

<a id="iteration-1--make-the-turn-or-miss-the-exit"></a>

## Accepted demo — Make the turn or miss the exit

**Accepted.** Draw from `junctions`, `driving` and `metrics`.
Test whether earlier guidance gives drivers time to reach a legal turn lane
without forcing their way through conflicting traffic.

**Demo**

1. [Run the junction guidance comparison](../prototypes/milestones/README.md#compare-junction-guidance).
   Compare earlier and later guidance at one junction with a turn lane and
   conflicting traffic. Keep demand, road layout, restrictions and the
   measurement window fixed. Change only guidance timing.
2. Follow a driver preparing for the exit. Show legal lane selection and
   yielding. When no safe gap opens, the driver should continue legally
   past the turn.
3. Block the north exit and show left-turning vehicles waiting outside the
   junction box. Release the blockage and observe recovery.
4. Compare completed trips, unfinished trips and waiting time over the same
   window. Record missed turns separately so lower waiting time cannot conceal
   a failed turn.

**Pass when** vehicles obey turn restrictions, yield to conflicting traffic
and use safe gaps to reach the turn lane. Left-turning drivers keep the box
clear until the north exit has room. Both drives show a matched
wait comparison. A legal missed turn is a valid outcome.

**Depends on** acceptance of the Connected Roads comparison. Keep this demo
to one junction. Broader junction networks, general turn restrictions and
lane selection across multiple exits remain open.

**Accepted comparison** · Seed 42, matched demand and measurement windows,
in the blocked-exit run at tick 65. Early guidance recorded 52.6667
vehicle-ticks of waiting, five finished trips and two unfinished trips. Late
guidance recorded 35.0 vehicle-ticks, six finished trips and one unfinished trip.
Early guidance had no missed turns. Late guidance had one. Lower waiting here
does not establish a better result.

Drivers no longer slide between lanes inside the junction. Turning vehicles
wait outside until the exit has space. This acceptance covers the bounded
junction demo. Earlier merge limitations remain open.

<a id="iteration-3--price-the-connected-roads-program"></a>

<a id="iteration-2--price-the-connected-roads-program"></a>

<a id="iteration-1--price-the-connected-roads-program"></a>

## Accepted demo — Price the Connected Roads program

**Accepted.** Draw from `navigation`, `services` and `metrics`. Test whether an
earlier municipal incident feed adds enough traffic benefit to justify its cost
compared with crowdsourced reports.

**Demo**

1. [Run the Connected Roads comparison](../prototypes/milestones/README.md#compare-connected-roads).
   Compare crowdsourced reports with an earlier municipal feed. Keep demand,
   detour policy, guidance adoption, closure commands and measurement window
   fixed. Change only the incident-report feed and its timing.
2. Show report delay, actual diversions and matched-trip gains and losses for
   diverted drivers and traffic already on the alternate road. Report unfinished
   trips, both roads' peak queues and stopped time over the same window.
3. Price new-road sensors, retrofits and an operations center as separate capital
   test costs. Show recurring IT costs separately, with explicit assumptions and
   the period covered. Keep these illustrative costs separate from measured
   traffic results.
4. Show cost per simulation tick saved only where the matched comparison shows
   positive gains. Show zero or negative gains directly. Retain losses and
   unfinished trips so a favorable ratio cannot hide them.

**Optional experiment.** [Inspect the city feed](../prototypes/milestones/README.md#inspect-the-city-feed)
for segment speeds, travel times, lane detectors and a short signal countdown.
Keep both approaches under the same controller when comparing feeds. The
separate driver routing test uses one local green window and does not
contribute to the price calculation.

**Pass when** the player can compare report timing, traffic benefits and harms,
and capital versus recurring costs under matching inputs. No benefit is a valid
result. Exclude incomplete trips from savings.

**Depends on** acceptance of the adoption demo and its matched-trip report.
This bounded test carries the sensors, retrofits, operations center and IT cost
scope forward. A complete municipal program and budget simulation remain open.

**Accepted comparison** · Original unmetered seed 42, with matching demand
and measurement windows: at 30% adoption the city feed saved 5.42 travel
ticks against crowdsourced reports; at 100% it cost 8.75 ticks. These
results do not establish a universal adoption threshold. Capital and
recurring costs are illustrative pricing assumptions, separate from
measured traffic results. The optional signal experiment remains separate
from this price calculation.

<a id="iteration-3--send-more-drivers-down-the-detour"></a>
<a id="iteration-2--send-more-drivers-down-the-detour"></a>

<a id="iteration-1--send-more-drivers-down-the-detour"></a>

## Accepted demo — Send more drivers down the detour

**Accepted.** Draw from `navigation`, `driving` and `metrics`. Test whether wider adoption
of live guidance helps the network or shifts delay onto the alternate road.

**Demo**

1. [Run the guidance adoption comparison](../prototypes/milestones/README.md#compare-guidance-adoption).
   Give 0%, 30% and 100% of eligible drivers live guidance in three matched
   runs. Keep demand, closure, warning timing and the accepted detour policy
   the same. Record eligible drivers, guidance recipients and actual diversions.
2. Compare matched trips to show gains and losses for diverted drivers and
   traffic already using the alternate road. Use the same measurement window
   and report unfinished trips separately.
3. Compare both roads' peak queues and stopped time. Check whether more
   diversions improve travel times, move the queue or reverse earlier gains.

**Pass when** the comparison distinguishes guidance adoption from actual
diversions and shows gains, losses, both queues and unfinished trips. A result
with no reversal is valid.

**Depends on** acceptance of the policy swap and its matched-trip report.
Keep the same policy throughout this adoption comparison.

**Accepted comparison** · Each adoption level replayed identically across
60 ticks, for 180 matching ticks in total. The report compared 87 common
completed trips over matching demand and measurement windows. Against 0%
guidance, seed 42 saved 9.83 travel ticks at 30% adoption and 3.17 at 100%.
Seed 43 saved 12.17 ticks at 30% but lost 1.83 at 100%. Wider adoption
can reverse a gain in these scenarios. The exact threshold remains unknown.

<a id="iteration-2--swap-a-detour-policy"></a>
<a id="iteration-1--swap-a-detour-policy"></a>

## Accepted demo — Swap a detour policy

**Accepted.** Draw from `navigation`, `modding` and `metrics`. Compare the built-in
detour acceptance rule with a replacement through one
common interface. Learn whether a different rule helps diverted drivers
without hiding costs imposed on traffic already using the alternate road.

**Demo**

1. [Run the policy comparison](../prototypes/milestones/README.md#compare-detour-policies).
   Run the built-in rule, then substitute a replacement through the same
   interface. Keep demand, incident commands and warning timing identical.
2. Replay each rule with identical inputs and confirm identical results within
   that rule. A policy change may change outcomes between the two rules.
3. Show a matched-trip report of gains and losses in travel time for diverted
   traffic and traffic already using the alternate road. Measure time in
   simulation ticks over the same window. Report unfinished trips separately.

**Pass when** both rules use the common interface, each replays identically,
and the comparison makes gains, losses and unfinished trips visible for both
traffic groups. The player can judge who benefits and who bears the delay.

**Depends on** acceptance of the worker replay demo. Keep the experiment to
one built-in rule and one replacement, with matching demand and warning timing.

**Accepted comparison** · Each rule replayed identically across 60 ticks,
for 120 matching ticks in total. The report compared 87 completed pairs
and listed three unfinished trips separately. In this scenario the empty-only
rule cost 10 drivers a total of 5.92 travel ticks. Nobody gained time.

<a id="iteration-3--replay-the-same-incident-across-workers"></a>

## Accepted demo — Replay the same incident across workers

**Accepted.** Draw from `performance`, `metrics` and `diagnostics`. Check
whether local worker count changes the traffic outcome for one repeatable
incident. Keep this a bounded replay comparison.

**Demo**

1. [Run the worker replay comparison](../prototypes/milestones/README.md#replay-across-workers).
   Record each incident's seed and commands, including the ticks for construction, obstruction,
   warning and clearance.
2. Replay those same scenarios with one local worker and then multiple local
   workers, using the same seed and commands for each paired run.
3. Compare driver choices, lane occupancy and events at every tick. Show the
   first divergence with its tick and differing records, or report the matched
   tick count when the full comparison agrees.
4. Report worst tick time separately for each worker count over the same
   measurement window.

**Pass when** each paired replay has the same driver choices, lane occupancy
and events at every compared tick, with an explicit matched tick count.
Any divergence is a failed comparison with enough evidence to locate the first
different tick. Timing remains a separate measurement from correctness.

**Depends on** acceptance of the blocked-lane and warning demos.
LAN and self-hosted workers stay in the backlog.

**Accepted comparison** · One versus 16 local threads matched all 240/240
compared ticks for driver choices, lane occupancy and events. The 16-thread run
had a slower worst tick. This establishes replay correctness for the measured
window; it makes no speedup claim.

<a id="iteration-2--warn-drivers-before-the-last-exit"></a>

## Accepted demo — Warn drivers before the last exit

**Accepted, with no carryover.** Use one incident and two report timings to
test how much a driver benefits from getting a warning in time.

**Demo**

1. [Run the guided warning demo](../prototypes/milestones/README.md#compare-early-and-late-warnings).
   Both roads start open. The right freeway lane closes automatically
   downstream of the fork after the request at tick 12.
2. Keep **Early** selected at tick 28. Look for driver #60 at tick 32
   and record the arrival time at the bridge entrance.
3. Restart after tick 60. Use **Late** to deliver the same report after
   the fork. Compare the trip time and both roads' peak queues and waits.

**Pass when** the driver can divert only at a legal decision point, a late
report leaves the chosen route intact, and the player can tell whether
the diversion saved time or moved congestion to the surface road.

**Accepted comparison** · Seed 42, 90 requested trips in each run. Driver
#60 took 4.42 ticks with the early warning versus 5.08 with the late warning,
saving 8 substeps. Network stopped time was 40.75 versus 45.5 vehicle-ticks;
both runs completed 87 trips.

**Depends on** the accepted inspection tools and repeatable blocked-lane
scenario. The full municipal data program stays in the backlog.

<a id="iteration-1--get-past-a-blocked-lane"></a>

## Accepted demo — Get past a blocked lane

**Accepted.** Give one bridge approach two lanes and a temporary obstruction. Drivers slow down,
wait for a safe gap and merge into the open lane. Let the player place and clear
the obstruction at a designated location. Keep route choice at the level already
demonstrated on the Bay Bridge map.

**Demo**

1. [Run the guided closure](../prototypes/milestones/README.md#watch-a-zipper-merge)
   with seed 42. Press Space to start.
2. At tick 12, block the right lane and resume. Follow a truck and the cars
   behind it as they approach, wait and merge.
3. At tick 36, inspect the queue, clear the obstruction and resume. Restart
   after tick 60 and repeat with both lanes open. Compare the waiting time
   even if both runs deliver the same number of trips by the end.

**Pass when** no vehicle enters the obstruction or shares an occupied
gap. The open lane continues serving trips, the queue occupies real upstream
space and clearing the lane allows recovery. Learn whether players understand
the merge and can see the cost in waiting time and completed trips.

**Depends on** the accepted inspection tools. Limit the experiment
to one obstruction and one merge area.

**Accepted comparison** · Seed 42, matching demand and measurement windows.
At tick 36, the blocked run had completed 45 trips and the open run 51.
Both finished with 87 completed trips, while stopped time was 96.8
vehicle-ticks with the obstruction versus 10.0 with both lanes open.
The waiting-time comparison preserves the cost hidden by equal final throughput.

<a id="iteration-1--find-the-bottleneck-and-try-a-fix"></a>

## Accepted demo — Find the bottleneck and try a fix

**Accepted.** Click a road to see its queue, recent speed and completed trips.
Use the congestion view and comparison panel to try two road layouts under
the same morning's demand.

**Demo**

1. [Start the guided map](../prototypes/milestones/README.md#compare-two-mornings).
   Build **Surface road** and **I-280 connector**. Press Space. At the tick 40
   pause, turn on **Congestion** and click the bridge. Resume without building.
2. At tick 60, select **Restart**. Repeat the same setup. This time build
   **Freeway** at the tick 40 pause, then resume.
3. Compare ticks 1–60. Which road saw the biggest drop in waiting time?
   Which approach still accumulated the most delay?

With seed 42, both mornings request the same 148 trips. The upgrade increases
completed trips from 50 to 70 and cuts stopped time from 1,388.4 to 947.4
vehicle-ticks, including off-map waits. The bridge saves 151.6 vehicle-ticks.
I-280 still accounts for 259.0 vehicle-ticks, the largest remaining share.

**Pass when** the display agrees with the vehicles on the road and
both runs use the same demand and measurement window. The player can identify a
bottleneck, predict an effect and check it. More throughput can still leave a
bridge queue. Learn whether the measurements help explain that outcome.

**Depends on** the accepted vehicle movement and trip accounting model.
Keep comparison records in memory for the current session.

<a id="iteration-1--watch-the-queue-reach-the-junction"></a>

## Accepted demo — Watch the queue reach the junction

**Accepted.** Trucks are longer and slower to accelerate than cars.
Vehicles brake when space runs out. Queues reach upstream junctions, and
drivers choose between the surface road and freeway when both are available.

**Demo** · [Bay Bridge controls](../prototypes/milestones/README.md#play-the-bay-bridge-map)

```shell
python -B prototypes/milestones/bridge.py --demo
```

1. Build **Surface road** and **I-280 connector**. Press Space to start.
2. Watch the red tail lights work back from the bridge. The demo pauses at
   tick 40. Inspect the gap behind a truck on an upstream approach.
3. Build **Freeway** while paused. Press Space and watch new trips choose a
   route. Record the crossing counts and peak queue at tick 60.
4. Select **Restart**. Build **Freeway** and **I-280 connector** before
   pressing Space. Compare the same measures at tick 60.

**Pass when** vehicles brake behind occupied space, trucks visibly
gain speed more slowly, and a full downstream road holds upstream traffic.
Completed-trip counts change when vehicles finish their journeys. Repeating
the same actions at the same ticks gives the same outcomes.

**Reference runs** · Seed 42, I-280 connected before the first tick, 148 trips
requested in each run. The peak includes vehicles waiting off map.

| Freeway opens | Cars across | Trucks across | Total across | Peak queue |
| --- | ---: | ---: | ---: | ---: |
| After tick 40 | 50 | 20 | 70 | 59 |
| Before tick 1 | 75 | 25 | 100 | 16 |

**Playtest finding.** Braking and merging were visible in the first playtest
([original build](https://github.com/SixbucksSolutions/citiesspire/commit/8771c2f)).
That build completed 70 and 98 trips. The table reflects the updated braking
and junction rules. The next question is where the extra delay occurred.

The [accepted build](https://github.com/SixbucksSolutions/citiesspire/commit/42d4a44) also records
[live JSONL traces](../prototypes/milestones/README.md#live-playtest-traces).
Use the same seed to follow individual trips through both layouts.
