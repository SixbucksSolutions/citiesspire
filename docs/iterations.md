# CitiesSpire · Rolling iteration plan

Build a little, play a little, then choose what the city needs next. This plan
holds exactly three iterations. Each ends with a short demo and a decision about
what we learned.

The MVP is road traffic on fixed San Francisco terrain, running entirely in
memory. Cars and freight trucks connect highway gateways to a shared outside
market. Keep the Bay Bridge map, road-building controls, milestones, Restart,
Space to pause and keys 1, 2 and 3 for 1×, 2× and 4×.

## Iteration 1 — Watch the queue reach the junction

**Ready to demo.** Trucks are longer and slower to accelerate than cars.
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

**Depends on** the existing Bay Bridge prototype and its repeatable demand.
Keep the first movement model small enough to inspect on this map.

## Iteration 2 — Find the bottleneck and try a fix

Let the player click a road to see its queue, recent speed and completed trips.
Add a simple congestion view and a comparison panel for two runs of the same
morning. Use the existing surface and freeway construction choices as the tools
for changing traffic.

**Demo**

1. Run the surface connection with I-280 feeding it. Inspect the busiest approach
   and record completed trips and time spent waiting over a fixed interval.
2. Restart with the same demand. Build the freeway at a stated simulation time.
3. Compare the same interval and inspect where any remaining queue has moved.

**Pass when** the display agrees with the vehicles on the road and
both runs use the same demand and measurement window. The player can identify a
bottleneck, predict an effect and check it. More throughput can still leave a
bridge queue. Learn whether the measurements help explain that outcome.

**Depends on** accepted Iteration 1 movement and trip accounting. Keep comparison
records in memory for the current session.

## Iteration 3 — Get past a blocked lane

Give one bridge approach two lanes and a temporary obstruction. Drivers slow down,
wait for a safe gap and merge into the open lane. Let the player place and clear
the obstruction at a designated location. Keep route choice at the level already
demonstrated in Iteration 1.

**Demo**

1. Start with a single approach and demand below the two-lane capacity.
2. Block the designated lane. Follow a truck and the cars behind it as they
   approach, wait and merge. Inspect the growing queue.
3. Clear the obstruction and watch the queue drain. Restart and repeat without
   the obstruction to compare the same interval.

**Pass when** no vehicle enters the obstruction or shares an occupied
gap. The open lane continues serving trips, the queue occupies real upstream
space and clearing the lane allows recovery. Learn whether players understand
the merge and can see the cost in waiting time and completed trips.

**Depends on** accepted Iteration 1 movement and Iteration 2 inspection. Limit the
experiment to one obstruction and one merge area.

## Move the window after each demo

- Record what worked, what confused the player and what remains. Keep the
  current iteration at the head until the player accepts its demo.
- When the head is accepted, move the remaining iterations forward. Preserve
  unfinished scope and dependencies visibly when revising their contents.
- Filter the backlog by a shared tag and choose the smallest set of features
  that answers one player question. Move just that set into Iteration 3.
  Write the demo steps, pass condition and prerequisites before starting.
- If a demo needs another pass, revise these same three slots. Features in the
  pool have no iteration number or promised delivery order.

## Tagged backlog

Tags overlap so a feature can fit more than one future demo. For example,
`navigation` and `incidents` could pair a closure with drivers learning
about it at different times.

| Feature | Possible groupings |
| --- | --- |
| Draw roads, snap endpoints and edit junctions | `construction` `junctions` |
| Start on bare SF terrain with three highway stubs | `construction` `maps` |
| Turn restrictions, yielding and lane selection ahead of exits | `junctions` `driving` |
| Two-way regional trips, freight delivery and service dispatch | `regional` `driving` |
| Driver familiarity, live guidance adoption and diversion thresholds | `navigation` `driving` |
| Closures, delayed reports and rerouting before the last exit | `navigation` `incidents` |
| Connected Roads sensors, retrofits, operations center and IT costs | `navigation` `services` |
| [Nav Advantage](traffic.md), minutes lost or saved and neighborhood spillover | `navigation` `metrics` |
| Widen the Bay Bridge, fund the Golden Gate and unlock new regional routes | `construction` `regional` |
| Add population and infrastructure achievements through rule packs | `regional` `modding` |
| Import real-world terrain, shoreline, trees and grassland | `maps` `world building` |
| Explore optional procedural terrain in V3 or later | `maps` `world building` |
| Zoning, households, jobs, shopping, industry and trade with Away | `economy` `regional` |
| Weather, maintenance, utilities and municipal budgets | `services` `economy` |
| Noise exposure by land use, parks, accessibility, land value and building levels | `neighborhoods` `economy` |
| Air, soil and water pollution, exposure and citizen health | `neighborhoods` `environment` |
| Walking, cycling and transit, measured against the cars-only baseline | `mobility` `environment` `metrics` |
| Rail and boat connections for passengers and goods | `mobility` `regional` |
| Evaluate 3D rendering, camera controls and engine options on SF terrain | `maps` `performance` |
| Measure CPU scaling toward one million residents, balance jobs by execution cost | `performance` `metrics` |
| Optional LAN and self-hosted workers if [local benchmarks](simulation.md) justify offload | `performance` `compute` |
| Deterministic save and resume, historical data and scenario comparisons | `persistence` `metrics` |
| Replace whole models and expose a [mod console, breakpoints, logs and traces](modding.md) | `modding` `diagnostics` |
