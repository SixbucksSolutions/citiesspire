# Modding and diagnostics

Any built-in simulation rule or entire model should be replaceable. A player
might tune how drivers accept detours. A university might bring an entire
economy or weather model. Both should be able to use the same engine as the
stock game and compare results in the same city.

CitiesSpire's own game and third-party forks can both offer more forgiving
rules. For example, a game could reduce maintenance costs while a planning
study uses local cost estimates. Keep those choices in replaceable models
and configuration. The [engine and game](simulation.md#planning-engine-and-game)
should identify the active rules so a class can tell which assumptions
produced each result.

## Language-independent extensions

**Can a third party add support for a new language without changing the
engine?** That is the design test for [backlog #0049](iterations.md#tagged-backlog).
It applies to an individual rule, a whole model and event callbacks.
The Python examples below are prototypes. The engine language, transport,
packaging and runtime remain open.

The public contract should describe the data and behavior in terms a
developer can implement in any language. Publish versioned field definitions,
units, IDs, ordering, errors and small examples with expected results.
Language-specific libraries can make common tasks easy in each ecosystem.
Keep enough detail in the public specification for someone to write a
binding from scratch.

| What an author wants to do | What the engine promises |
| --- | --- |
| Observe a route decision | Publish a read-only event with the turn, vehicle ID, choice and reason. Attaching an observer cannot change committed turns. |
| Replace a detour rule | Supply the same observations as the built-in rule, validate the response and apply it at a defined point in the turn. |
| Replace a stateful model | Describe its inputs, outputs, update cadence and versioned state so a saved experiment can resume reproducibly. |

**First proposed test.** Give an author the [detour example](#replace-the-detour-rule)
and test cases. Have them observe and then reproduce the rule in a second
language. Compare decisions and [committed turns](turn-contract.md) with
the reference on identical inputs. Then change the rule intentionally and
check that the changed run repeats exactly on its own. Record setup effort,
failure diagnostics and the cost of processing batches at realistic loads.

**Transport options.** Consider a REST API or a message queue with a
gateway such as Webdis. A research team starting a study and a routing
model making thousands of decisions per turn may need different ways to
use the same contract. Neither approach is selected.

For a queue experiment, send a batch of observations with a run reference,
turn, decision IDs and model version. Match replies to the pending requests
and commit in simulation order. Test reversed delivery, duplicate replies,
stale results after a restart and missing responses. A slow consumer may
hold up a required decision. Wall-clock delays must never silently select a
different route. The same test cases should work without a particular
broker, SDK or language runtime.

## Replace the detour rule

The [policy demo](../prototypes/milestones/README.md#compare-detour-policies)
uses a Python callback at one legal fork. The [stock rule](../prototypes/milestones/detour.py)
and the [replacement](../prototypes/milestones/example_policy.py) receive the
same frozen observation. The prototype assumes drivers can see how many
vehicles are already on each approach. Counts exclude trips waiting off map.
The driver learns about closures through the report received so far.

Try this from `prototypes/milestones` with Python 3.15+.

```python
from detour import Decision, Observation
from policy_study import study


def prefer_empty(road: Observation) -> Decision:
    if road.known_blocked and road.surface_count == 0:
        return Decision("surface", "Clear detour around a reported blockage")
    return Decision("freeway", "No clear detour needed or available")


result = study(42, prefer_empty)
if result["report"] is not None:
    print(result["report"]["groups"]["total"])
```

Return a `Decision` with route `surface` or `freeway` and a nonempty
explanation. The engine asks once when driver #60 reaches the fork. Reports
that arrive later cannot change the route. Use a deterministic function of
the observation and fixed configuration. The callback runs as ordinary
Python code in your process, so only use code you trust.

## An experiment outside the game

Our goal is for a researcher to run a published scenario without the game,
replace one driver model through the same interface we use, and publish
results that another team can reproduce. Keep the project, contributor and
model credits with the experiment. The [traffic research credits](../CREDITS.md#traffic-simulators)
identify the work we plan to build on.

The [headless queue prototype](../prototypes/milestones/README.md#traffic-run)
already supports a small version of this experiment. Run this example from
`prototypes/milestones` with Python 3.15+. It gives the other approach a
chance at the second of two bridge slots. The rule lives outside the engine.

```python
from traffic import City
from turn import MODELS, Model, TurnGraph, oldest_first


def share(eligible):
    for trip in eligible[1:]:
        if trip.origin != eligible[0].origin:
            return eligible[0], trip
    return oldest_first(eligible)


rules = TurnGraph.load().definition()
rules["crossings"] = ["share", "eligible"]
models = {**MODELS, "share": Model("crossings", ("eligible",), share)}
for graph in (TurnGraph.load(), TurnGraph(rules, models)):
    city = City(seed=42, graph=graph)
    for _ in range(21):
        event = city.step(lambda work, items: work(items))
    print([trip["origin"] for trip in event["crossings"]])
```

At tick 21 the stock rule serves two US-101 vehicles. The replacement serves
one from US-101 and one from I-280. This tests access to the queue policy.
Physical merging and gap acceptance need their own experiment.

For that experiment, hold the road geometry, arrival stream and incident
timing fixed. Compare accepted gaps, hard braking and queue recovery across
models. Validate ordinary merges against [field observations](../CREDITS.md#driver-behavior-and-field-observations)
separately from blocked lanes. Within each model, vary worker count and
require identical events at every tick. Report hardware, simulation step,
throughput and worst tick times alongside the behavioral results.

## Give built-in logic and mods the same entry points

Whenever the engine creates an entity, chooses a policy, computes a model
update or publishes a result, identify what another implementation would need
to do that work. Expose the smallest useful replaceable rule as well as the
whole system that owns it. Register the stock implementation through the same
factory or provider interface a mod uses.

| Area | Replace one decision | Replace the model | Observe through callbacks |
| --- | --- | --- | --- |
| Citizens | Select a workplace | Create households and schedule their activities | Trip requested, shift missed |
| Transport | Score a lane change | Plan routes and handle diversions | Route proposed, accepted or rejected |
| Economy | Set a wage or price | Run a different market for labor, goods and services | Trade settled, employment changed |
| Weather | Set the rain-to-snow threshold | Supply a regional forecast and local surface conditions | Storm arrived, road conditions changed |
| Municipal services | Prioritize a street | Dispatch and coordinate the entire snowplow fleet | Plow assigned, road cleared |

The same rule applies to future systems. For each new model, ask whether a
third party could supply a different implementation without editing engine
source. If the answer is no, identify the missing contract while the model
is still small.

For the proposed [road type catalog](simulation.md#road-segments-and-lanes),
an author should be able to combine existing lane types and access rules
as data. Reserve custom code for behavior the supplied rules cannot express.
Include a preview showing which vehicles can use each lane and why.

## How models work together

Consider a weather mod that predicts freezing rain. It publishes the location,
time and severity of ice. Road maintenance can dispatch a truck, traffic can
reduce safe speeds and a navigation service can learn about the slowdown
through its usual observations. The weather author can change the forecast
algorithm without learning how the router stores its graph.

The following conventions would make these boundaries testable.

- **Declare the contract.** Name the inputs, outputs, units, cadence, state
  owner and dependencies. Use stable identities for models and entities.
  Allow a model to introduce its own state and events.
- **Make choices explicit.** Select one active provider for each exclusive
  role. Allow multiple observers. Explain conflicts and missing dependencies
  before starting a city. Expose which provider won each selection.
- **Control writes and ordering.** Give observers read-only events. Models
  propose changes at defined simulation steps. Document when callbacks run,
  which may run concurrently and how to submit a change for a later step.
  Make bulk operations possible for frequently executed decisions.
- **Preserve experiments.** Record active model IDs, versions, configuration,
  random seeds and versioned model state with a save. Identify missing or
  incompatible models before loading. Keep the original save available
  through any migration or recovery attempt.
- **Keep execution portable.** Models declare their requirements for replay
  and parallel execution. A remote worker must have compatible models and
  inputs for the work it accepts. Local execution is the fallback.

## Design for debugging from the first prototype

Make the active model, simulation step, affected entity or batch, inputs,
decision and outcome identifiable at each boundary. Provide a way to explain a
decision, including why a proposed change was rejected. Keep diagnostic
collection optional, filterable and cheap when disabled.

The developer tools below are **post-MVP**. Design the hooks now and build
the tools as needed.

| Tool | What a mod author should be able to do |
| --- | --- |
| Console | Inspect active providers and query a selected vehicle, household or road. |
| Breakpoints and stepping | Pause at a safe simulation boundary when a condition matches, inspect state and advance one step. |
| Structured logging | Filter records by mod, severity, simulation step and entity. |
| Tracing | Follow a single cause across models and workers, including time spent waiting and computing. |

A useful test would be to follow one late delivery from a weather event through
road conditions, rerouting, arrival and the receiving business's inventory.
The same tools should work when any of those decisions comes from a mod.

## What we support

Use mods at your own risk. Keep a separate save before changing a city's
models. Mod authors and players own the effects of their modifications and
the interactions among them.

For a stock-game defect, share the smallest reproduction with built-in models.
For a suspected extension defect, share a minimal plugin that demonstrates
where the engine violates its documented contract. Both belong with the core
project. Include the game version, model versions, seed and relevant trace
when available.
