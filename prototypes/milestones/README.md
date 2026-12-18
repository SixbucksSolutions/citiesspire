# Milestone prototype

Run a scripted San Francisco scenario from the repository root with Python
3.11 or newer. The demo prints each check, how many rules ran, the elapsed
microseconds and any newly earned badges.

```shell
python -B prototypes/milestones/demo.py --mod prototypes/milestones/example-mod.toml
python -B prototypes/milestones/demo.py --catalog
```

## Write a milestone

The [stock pack](stock.toml) and [example mod](example-mod.toml) use the same
loader. Add a TOML file with one or more entries like this one.

```toml
[[milestone]]
id = "peninsula.morning-express"
name = "Morning Express"
when = "population >= 10000 and connected('us101', 'bay_bridge', 'freeway')"
```

Pass each additional file with `--mod PATH`, or substitute your own pack for
the stock one with `--base PATH`. IDs must be unique across loaded packs.
Use lowercase letters and digits separated by periods, hyphens or underscores.

Use `--catalog` to list counters, queries, operators and scenario IDs. The
loader validates every branch before the demo starts. Conditions support
counter comparisons to nonnegative integers, queries with quoted arguments,
`and`, `or`, `not` and parentheses. They are limited to 1,024 characters.

| Input | What it measures |
| --- | --- |
| `population`, `peak_population` | Current and highest recorded resident counts |
| `exports`, `completed('project')` | Cumulative commercial exports and completion of a named project |
| `connected('a', 'b', 'mode')` | Legal travel in both directions between distinct gateways |
| `any_connected('mode')`, `all_connected('mode')` | Connectivity of at least one pair or every pair, with at least two gateways |

Use `'road'` for any legal road route and `'freeway'` for routes using only
freeways and ramps. A faster surface route can coexist with a qualifying
freeway. A gateway ends a trip, so passing through the outside world never
connects two gateways.

## Simulation hook

Create a `MilestoneSystem` per city. Deliver population changes, completed
exports, completed projects and committed road snapshots through its four
event methods. Each directed link represents a legal move. The transport
model is responsible for encoding one-way roads and turn restrictions.

Call `advance(simulation_second)` on the simulation clock. The first check
evaluates every rule. Later checks evaluate pending rules only when an input
changed. Each unlocked milestone emits once per run. The default interval
is five simulated seconds. Try `--interval 10` to change it.

The evaluator samples the latest network. A connection built and demolished
between checks earns no badge. Population peaks and completed events survive
the gap. Connectivity is computed on first use per network and mode, then
shared across all interested rules.

The demo uses a small scripted network. Timings cover the milestone check
including any lazy graph traversal. Snapshot construction happens separately.

```shell
python -B -m unittest discover -s prototypes/milestones
```
