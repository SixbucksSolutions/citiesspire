# CitiesSpire

CitiesSpire is an open-source urban planning simulation project. Our goal
is an [independent engine](docs/simulation.md#planning-engine-and-game)
that planners can use to evaluate real proposals. The Windows city-building
game, a planning interface built by another team and automated research
tools should all be able to run the same scenario on that engine. The
game can simplify the controls or offer different rules for play.

The current traffic prototypes use synthetic scenarios. They can show how
the model responds to a change. Predicting outcomes on real streets will
require field data, calibration and independent validation.

**[Run the traffic engine and demand generator separately](docs/independent-traffic.md).**
Try a school trip without the game, compare two producers, or supply
a complete Bay Bridge plan. Both libraries use the
[VehicleTrip v1 contract](docs/vehicle-trip.md).

**[Traffic flow theory and MIT lecture notes](docs/traffic-references.md)**
— Explore why one car brakes, how queues form and how routes are chosen.
Or open the [MIT Transportation Flow Systems course](https://ocw.mit.edu/courses/1-225j-transportation-flow-systems-fall-2002/pages/lecture-notes/) directly.
See [Words That Matter](docs/words-that-matter.md) for terminology and
[ADR2119](docs/adr/2119-requirement-levels.md) for requirement levels.

> The key words "MUST", "MUST NOT", "REQUIRED", "SHALL", "SHALL NOT", "SHOULD", "SHOULD NOT", "RECOMMENDED", "NOT RECOMMENDED", "MAY", and "OPTIONAL" in this document are to be interpreted as described in [BCP 14](https://www.rfc-editor.org/bcp/bcp14) [[RFC2119](https://www.rfc-editor.org/info/rfc2119/)] [[RFC8174](https://www.rfc-editor.org/info/rfc8174/)] when, and only when, they appear in all capitals, as shown here.

**[Driver behavior catalog](docs/driver-behavior.md)** — Inspect the
rule behind a maneuver, compare it with published alternatives and see
what remains unverified. Our [replay requirement](docs/adr/0011-stochastic-driver-replay.md)
for stochastic drivers is simple. A simulation MUST have exactly one seed.
An extra decision by one driver MUST NOT reroll another driver’s traits.

[Day lab](docs/full-day.md) runs a synthetic Bay Bridge workday at
[MaxF](docs/simulation.md#maxf), our term for maximum simulation fidelity.
The Rust engine tracks each of the 231,000 vehicles individually.
At midnight 761 are still travelling. The last one clears 14 minutes
45.58 seconds later. Follow both peaks on the optional
[2D map](prototypes/milestones/README.md#follow-both-commutes).
[Trip lab](docs/two-commutes.md) follows an individual morning car
and evening truck. Compare how much room each had to brake and
check both trips against the headless recording.
[Pass lab](docs/lane-policies.md) changes one driver’s permission
to pass. That car arrived 2.75 seconds earlier. The truck it passed
arrived 5 seconds later. Compare all 231,000 trips across four policies
in this [synthetic experiment](docs/iterations.md#bay-bridge-workday-at-full-resolution).

**Project stage — early prototypes.** The [standalone Rust reader](docs/native-inputs.md)
loads four traffic cases and regenerates IDs without a Python runtime.
It runs the [guided bridge queue](docs/native-queue.md) and the
[eastbound merge](docs/native-merge.md) through the last departure.
The [Rust lane comparisons](docs/native-weave.md) reproduce a discretionary
pass and a missed exit with the same committed records as Python. [Rust routes](docs/native-route.md)
uses [petgraph and its contributors’ work](CREDITS.md#native-route-choice)
to compare warning times, detours and unserved trips on a bounded fork.
Thanks to the [Serde, BLAKE2 SIMD and UUID contributors](CREDITS.md#standalone-rust-reader).

The [live storage study](docs/studies/0103-results.md) compares Rust
records, component columns, [hecs and Bevy ECS](CREDITS.md#entity-storage-study)
under the same traffic rules. Run it with
`python -B prototypes/milestones/state_study.py` after `cargo fetch --locked`.
It includes a demonstration of how insertion order can change a winner
even when the simulation starts with the same two claims.

The desktop demos use Python 3.15 or newer with Tkinter.

[Peak lab](docs/morning-peak.md) compares individual vehicle movement
with the earlier queue model on the same morning requests. Inspect
the westbound exit at three demand levels and see how many trips
remain on the road or outside it at 10:00.

[Trace lab](docs/native-trace.md) measures how long a slow disk can
keep writing after traffic stops. Compare synchronous and queued output
on the same trips, then see how the engine reports a failed recording.

In [Rust commute](docs/native-commute.md), a standalone Linux release
drives 26 trips with one and two workers. It saves while a truck is
changing lanes, then resumes in a fresh process with a different worker
count. The optional map reads the resulting files after Rust exits.

In [CPU scaling](docs/native-scaling.md), compare one to twenty Rust
workers on three connected networks. Inspect the slowest tick, memory
and the first slowdown, then check whether the same trips replay exactly.

In [Rust restore](docs/native-restore.md), save while a truck holds
four lane sections. A fresh process finishes the crossing from the
checkpoint. Delay one gate command to locate the first changed step.

In [Rust corridor](docs/native-corridor.md), follow a westbound truck
changing lanes for Fremont while an Oakland exit backs up onto the other
deck. Open the exit at the same step to compare the two runs.
Thanks to [the bridge data contributors](CREDITS.md#bridge-corridor-check)
and [the petgraph contributors](CREDITS.md) for the routing tools.

In [Rust demand](docs/native-demand.md), follow the two commutes
through all 231,000 departures. Inspect a car or truck and check its
citizen and vehicle IDs against both native worker schedules.
Thanks to [Caltrans, the Python contributors, rand_mt and RustCrypto](CREDITS.md#native-workday-generator)
for the source counts and reproducible sampling tools.

In [Long replay](docs/long-replay.md), double the run length, compare
peak memory and delay one gate opening by one step. The Rust engine checks
every pair of turns until the first difference, then preserves that pair
and the affected vehicle IDs.

In [Path audit](docs/corridor-coverage.md), follow 37 isolated trips across
both shores and the short Yerba Buena Island ramps. See how two wrong
connections can cancel out in a path count. Thanks to
[SFCTA, Caltrans and OpenStreetMap contributors](CREDITS.md#bridge-corridor-check)
for the independent facility checks.

In [Exit spillback](docs/spillback.md), compare two runs of the same ten
trips. When a three-vehicle exit fills, the next three cars queue on
the bridge. Watch the gate open and see why drivers still have to wait.

In [Rust handoff](docs/native-handoff.md), follow a car as one worker
finishes its step and another takes over both lane reservations. Check
the same 30 trips in a standalone Rust process.

In [Busy merge](prototypes/milestones/README.md#move-a-boundary-through-a-busy-merge),
watch nine vehicles change worker ownership in one step. Check that two
ongoing lane changes keep both reservations and that the whole run
matches a single worker.

In [Oakland](prototypes/milestones/README.md#inspect-oakland-connections),
watch westbound traffic narrow from 20 lanes to 16 to five, then follow
the eastbound branches toward I-880 and I-580.
Route shields group the lanes in both shore views. Thanks to
[Caltrans, MTC, Alameda CTC and the map contributors](CREDITS.md#oakland-and-mainline-checks)
for the independent facility checks.
In [SF ramps](prototypes/milestones/README.md#inspect-san-francisco-connections),
follow two cars between the city and the bridge. Select any of the
12 connections and test what happens when the inventory and graph disagree.
Thanks to [Caltrans, San Francisco agencies and OpenStreetMap contributors](CREDITS.md#san-francisco-shore-check)
for the facility descriptions and independent checks.
In [Replay lab](prototypes/milestones/README.md#check-the-integrated-replay),
change speed and camera, verify the saved turns across five cases and
locate an altered lane reservation in a private test copy.
In [Two-way](prototypes/milestones/README.md#follow-a-westbound-truck),
watch two trucks pass while each holds lanes 3 and 4 on its own deck. Check which vehicles
stop when a gate closes on the San Francisco side.
In [Diversion](prototypes/milestones/README.md#follow-a-driver-around-a-closed-turn),
close a turn after a driver sets out. Follow the surface detour to the
exit, then close both turns to see how a missing route differs from a queue.
In [Passing](prototypes/milestones/README.md#compare-one-discretionary-pass),
give one driver permission to pass a truck after a queue clears.
Inspect who saved time and who had to brake again.
In [Handoff](prototypes/milestones/README.md#follow-a-car-between-workers),
follow a queued car as a second worker takes over mid-merge. Compare
its lane reservation and recorded motion with a single worker.
In [Rust merge](prototypes/milestones/README.md#compare-a-merge-in-rust-and-python),
watch a car yield to a truck, claim room in a second lane and release
the ramp. Compare the two engines one movement step at a time.
In [Exit lab](prototypes/milestones/README.md#catch-or-miss-an-exit),
see how delaying one ramp truck by one motion step leads a driver to take
the exit in one run and miss it in the other.
In [Input lab](prototypes/milestones/README.md#load-a-case-in-standalone-rust),
compare the ordered requests and initial state, then try an invalid ID.
In [Merge lab](prototypes/milestones/README.md#follow-a-queued-merge),
watch a car stop between lanes behind a truck. Compare every step and
exit using Python and Rust to find the vehicle ahead.
In [Shore atlas](prototypes/milestones/README.md#inspect-the-bay-bridge-lanes),
inspect five lanes each way and trace example ramps on both shores.
Thanks to [Caltrans](CREDITS.md#bay-bridge-lane-inventory) for the public
facility descriptions. The [inventory](docs/shore-inventory.md) distinguishes
reported counts from assumptions about which lanes connect.
In [Reference lab](prototypes/milestones/README.md#replay-portable-traffic-cases),
load four traffic cases from [portable JSON inputs](docs/portable-cases.md).
Change just one input and see when it first affects traffic.
In [Native lab](prototypes/milestones/README.md#compare-python-and-rust),
inspect the exact traffic that Python and Rust see when a driver looks for
the vehicle ahead. Try a mismatch in a copy and time both implementations.
This optional experiment builds one Rust function locally. See the
[results and limits](docs/native-leader.md).
In [Eastbound](prototypes/milestones/README.md#follow-the-eastbound-crossing),
watch a car merge beside a truck. Look away from the bridge, return to the
same trip and compare every recorded step with an independent headless run.
In [Lane lab](prototypes/milestones/README.md#compare-lane-changes),
watch a driver move out from behind a truck. Hold the other drivers'
policies fixed and see who arrives sooner and who loses time. The
[driving experiments](docs/driving-comparison.md) explain the movement rule.
In [Ramp lab](prototypes/milestones/README.md#test-a-missing-freeway-ramp),
remove one exit from a diamond interchange. See who detours, who loses
access and why even drivers going straight can face a longer trip.
In [Bay Bridge workday](prototypes/milestones/README.md#compare-a-bay-bridge-workday),
follow 231,000 trips through eight lane plans. The California Department
of Transportation's [2024 Traffic Census](CREDITS.md#caltrans-bay-bridge-counts)
provides the scale and two peak hours. Explore [why the fifth lane helps
one commute more than the other](docs/bay-workday.md) in our synthetic day.
In [Street lab](prototypes/milestones/README.md#preview-street-access-and-widening),
restrict through trucks or widen a block. Preview the buildings that
would be lost and compare which drivers gain or lose time.
In [Rule lab](prototypes/milestones/README.md#compare-rules-across-languages),
let JavaScript observe and replace a detour rule. Compare every committed
turn, try bad replies and measure batch costs. This optional example needs
Node.js on PATH. The [interface design](docs/modding.md#replaceable-transports)
draws on the example of MAK Technologies' VR-Link.
In [Two lefts](prototypes/milestones/README.md#restrict-a-u-turn-across-two-junctions),
ban a U-turn across a divided avenue while keeping both left turns legal.
Watch the driver replan between signals and compare who loses access
if the bypass closes.
In [Roadworks](prototypes/milestones/README.md#reroute-around-roadworks-under-load),
watch a closed bridge lane divert drivers, follow queues back to a green
light and replay the same traffic across two worker processes.
In [Trip demand](prototypes/milestones/README.md#compare-trip-demand-by-purpose),
move a job cluster or freight depot, track the same requests across layouts
and verify each run without the map.
Try [Bridge choices](prototypes/milestones/README.md#compare-bridge-capacity-and-route-choice)
to compare widening the Bay Bridge with opening the Golden Gate. Follow
the same drivers and see where the queue moves.
In [Signal coordination](prototypes/milestones/README.md#coordinate-two-traffic-lights),
give the lead car a green light and see how many trips finish across the whole corridor.
Try [Local scaling](prototypes/milestones/README.md#measure-local-traffic-scaling)
to see when traffic falls behind at 4× and whether adding workers changes
any vehicle movements. See the [laptop measurements](docs/local-scaling.md).
Open the [Driving lab](prototypes/milestones/README.md#compare-driving-rules)
to see why one car moves sideways while stopped. Read the [engine comparison](docs/driving-comparison.md)
with credits to Eclipse SUMO, OpenTrafficSim and the University of Melbourne SMARTS team.
Try [Lane controls](prototypes/milestones/README.md#set-lane-connections-and-priority)
to give a driver a legal turn, change who yields and compare how far the
queues reach.
In [Two-way traffic](prototypes/milestones/README.md#run-cars-and-freight-both-ways),
follow a car or freight truck over the Bay Bridge. Close just one direction
and see which trips still finish and which lose their route.
Start with [First road](prototypes/milestones/README.md#draw-the-first-road).
Draw the first connection to the Bay Bridge, give two approaches a single
exit space and see what happens when you ban a turn.
Try the [Bay Bridge map](prototypes/milestones/README.md#play-the-bay-bridge-map)
to connect US-101 and I-280, inspect traffic and [compare two road designs](prototypes/milestones/README.md#compare-two-mornings).
In the [blocked-lane demo](prototypes/milestones/README.md#watch-a-zipper-merge),
follow a truck through a zipper merge and measure the cost of the closure.
Then [warn a driver before or after the last exit](prototypes/milestones/README.md#compare-early-and-late-warnings)
and see where the delay goes.
Use [worker replay](prototypes/milestones/README.md#replay-across-workers)
to check the same trips on one and several local worker threads.
The [checkpoint experiment](prototypes/milestones/README.md#verify-a-saved-turn)
resumes traffic with a different worker count and checks every turn byte for byte.
Then [swap the detour rule](prototypes/milestones/README.md#compare-detour-policies)
to see which drivers gain or lose time.
Next, [vary live guidance adoption](prototypes/milestones/README.md#compare-guidance-adoption)
to see how sending more drivers down the shortcut changes both queues.
In [Connected Roads](prototypes/milestones/README.md#compare-connected-roads),
compare a faster city report with a crowdsourced report and price the difference.
At [one junction](prototypes/milestones/README.md#compare-junction-guidance),
watch the same driver get directions five ticks apart and see who makes the turn.
The [rolling iteration plan](docs/iterations.md) describes the next three
playable demos and the tagged backlog.

**Map credits.** First road uses an original, stylized peninsula. The
earlier San Francisco map uses elevation from the U.S. Geological
Survey and streets and water from the U.S. Census Bureau's 2025 TIGER/Line®
Shapefiles. TIGER/Line® is a registered trademark of the U.S. Census Bureau.
The CitiesSpire team rendered the map independently. Meet the
[people and projects behind the map and traffic research](CREDITS.md).

## What happens when the bridge backs up?

Drivers with live navigation discover a shortcut through a residential street.
The bridge queue shrinks. Now the neighborhood bus runs late. Would publishing
better traffic data help, or just send more drivers past the school?

That's the kind of question we want players to investigate. Change the city,
watch people respond, then look at trip times, neighborhood traffic and the
municipal budget to decide whether the change was worth it.

## What we're building toward

- **A planning experiment you can repeat.** Start from a shared city,
  change a decision and trace the effects. Make the assumptions visible
  enough for someone else to reproduce and challenge the result.
- **A familiar city builder.** Make it easy to lay out streets, inspect a
  bottleneck and try another design. Let the challenge of sustaining a
  growing city come from the demands it places on roads and services.
- **A city that reacts.** Drivers can change lanes, reconsider routes and act on
  different information. A decision that helps one commuter can delay hundreds
  of other people.
- **One budget for a whole city.** Would you fund another firehouse, repair
  a bridge or give a neighborhood a second way out? Each choice competes
  for money now and upkeep later. Households weigh taxes against the services
  and access they get. If some move away, the city's tax base changes too.
- **A large, detailed simulation.** Aim for one million residents and useful
  work across 16 or more physical CPU cores. Measure how much city a single
  modern PC can sustain before committing to distributed compute.
- **A teaching tool for planning students.** Explore vocabulary and
  measures students encounter in transportation studies. Try the
  [sample bridge exercise](docs/traffic-measures.md) to see why
  moving a queue and saving travel time are different outcomes.
- **An engine people can extend in their own language.** A researcher should
  be able to subscribe to traffic events or replace a routing model without
  learning the engine's implementation language. Give built-in and external
  models the [same documented extension points](docs/modding.md#language-independent-extensions).
  A game-focused fork could use these tools with more forgiving economic rules.

## How we'll learn

Get the smallest playable version of an idea in front of the player quickly.
Watch what they try, what they learn and what they can't explain. Keep the
findings, example cities and useful measurements. Throw away a prototype or
change direction whenever playtesting gives us a better idea.

## Development checks

Run `cargo fetch --locked` to cache the reviewed dependencies on a new
checkout. Run `./lint.ps1` in PowerShell to check both the Python prototypes and
the Rust workspace. See the [test commands and toolchain setup](prototypes/milestones/README.md#tests)
for individual languages and replay verification.

## Design notes

| Question | Where to start |
| --- | --- |
| What does the city gain by sharing live traffic data? | [Traffic, navigation and municipal investment](docs/traffic.md) |
| When would another machine actually help? | [Simulation and compute](docs/simulation.md) |
| How could I replace a model and debug my version? | [Modding and diagnostics](docs/modding.md) |
| Can I replay a city that uses plugins? | [Plugin replay policy](docs/modding.md#plugin-replay-policy) |

## License and mod support

CitiesSpire's original code and documentation use the [MIT license](LICENSE).
You're welcome to use, study, modify and build on them. The license includes
the warranty disclaimer. See [credits and source terms](CREDITS.md) for the
map inputs and the projects we study.

**Use mods and custom builds at your own risk.** We take responsibility for
investigating defects in the stock game and its documented extension points.
Mod authors and users are responsible for changes they make, conflicts between
mods and damage to saves caused by those changes.

**Deterministic replay is the stock release commitment.** The approved
[plugin policy](docs/adr/0004-plugin-determinism.md) requires advance warning
and fresh approval for each unknown or nondeterministic plugin version
**on every load**, even when nothing changed.
Risk stays visible in play, saves and planning results. The current
prototypes exercise replay checks. The loader, consent controls and
conformance badges are planned. Official releases will have no bypass.
Forks may set their own policy.

## Inspiration and acknowledgment

The freedom to build and mod the original *Cities: Skylines* inspired
CitiesSpire. We're grateful to its developer, Colossal Order, and to the
modders who showed us how much players can add to a city builder.

*Cities: Skylines* is a [registered trademark](https://tsdr.uspto.gov/#caseNumber=86397034&caseSearchType=US_APPLICATION&caseType=DEFAULT&searchType=statusSearch)
of Paradox Interactive AB, which retains all rights in the mark. All rights
to the original game and its assets remain with their respective owners.

CitiesSpire is independent of both companies. Neither sponsors or endorses
this project.

We're also grateful to the teams behind **OpenTrafficSim, Eclipse SUMO,
SMARTS, CityFlow and A/B Street** for sharing their work on traffic behavior,
simulation and street design. Our [credits](CREDITS.md#traffic-simulators)
explain what we're learning from each project.
