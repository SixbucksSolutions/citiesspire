# Rust route choice and finite exits

[Open Rust routes](../prototypes/milestones/README.md#compare-rust-route-decisions)
to see why a closed turn and a full exit lead to different trip outcomes.
Both can keep a vehicle from moving. A driver waiting at a gate still
has a path. A driver with no legal continuation must stay visible in
the unserved count, even after the road empties.

## What moves into Rust

The [standalone executable](../crates/traffic-case/src/main.rs) validates
the [diversion fixture](../prototypes/milestones/fixtures/v1/diversion.json)
and regenerates its creation identities. The [route controller](../crates/traffic-case/src/merge/routing.rs)
uses truck 38 and car 60, the same two trips as the
[accepted Python experiment](integrated-diversion.md). The warning
command after city tick 28 or 32 is the only editable input in this
fixture family. The separate mode selects the closure. This is the
bounded two-trip experiment, distinct from replaying the full 90-trip
incident in the input inventory.

The [shared motion loop](../crates/traffic-case/src/merge/motion.rs)
checks clearances and reserves both lanes until the rear clears.
The [ledger](../crates/traffic-case/src/merge/route_records.rs) records
actual segment entries separately from plans. The Rust executable
requires the input file alone. Python compares original v2 bytes
and renders the native observations.

## Read the timing

The first step is city tick 19. Each tick has 12 movement steps.
The report becomes available on the tick following the warning command.
The restriction takes effect at step 156. A new decision needs both
the active closure and the report.

| Warning after | First informed city tick | Report step | Decision step |
| --- | ---: | ---: | ---: |
| 28 | 29 | 120 | 156 |
| 32 | 33 | 168 | 168 |

The two input headers differ immediately. Comparing the actual samples
first reveals a difference at step 120, in the report flag alone.
The early warning is already available when car 60 enters at step 132.
In both cases the car has entered US-101 and the junction before
replanning. A new route can change only the roads still ahead. Truck 38
entered the freeway at step 134 and can drain into the open receiving
lane. The downstream gate holds traffic until step 520.

| Case | Car 60 | Trips at the end | Records per timing |
| --- | --- | --- | ---: |
| Original | Enters freeway at 211 | Two completed | 573 |
| Close turn | Enters surface road at 213 | Two completed | 573 |
| Close both | No legal route at decision time | One completed, one unserved | 563 |

The truck clears at step 562. When the car has a route, it clears at
572. The gate masks the earlier decision's effect on completion time.
No travel-time benefit can be inferred from this scenario.

## Routing and replay contract

Each node represents a specific directed segment and lane. Edges
enumerate allowed lane pairs. A continuing incoming lane must have at
least one legal outgoing connection in the base graph. The fork has
two. Both branches can feed the same receiver. The original recording
describes a single logical lane on each named link. The viewer's L_E1
and L_E2 refer to lateral positions on the freeway and surface tracks.

[petgraph](../CREDITS.md#native-route-choice) enumerates the possible
continuations from the occupied lane to the receiver. On this five-link
acyclic graph there are at most two. CitiesSpire checks the previous
approach when applying the three-link restriction. It minimizes the sum
of link costs and breaks ties by the ordered segment names and lane
numbers. Neither insertion order nor random hash iteration decides.
Enumerating paths this way is bounded here. Do not extend it directly
to a city graph.

A [whole-lane closure](simulation.md#lane-connectors-and-closures)
removes connectors into and out of each selected lane for new trips.
Drivers legally inside can clear into an open receiver. Unaffected
parallel lanes remain available. To close a shorter stretch, first
split the road at the work limits. The viewer exercises the stock
freeway and two-branch closures. The unit tests separately cover
multiple target lanes, ties, invalid connections and the two endpoints
of a closure. Schedule editing and recurring closures are outside #0056.

## Reproduce the evidence

From the repository root, use Python 3.15 and stable Rust. Choose unused
paths and use a binary-safe shell such as PowerShell 7.4 or newer.

```powershell
cargo fetch --locked
cargo build --release --frozen -p traffic-case
$fixture = 'prototypes/milestones/fixtures/v1/diversion.json'
target/release/traffic-case.exe $fixture --diversion detour > target/early-0089.jsonl
python -B prototypes/milestones/native_route_study.py --early --check target/early-0089.jsonl --inject
python -B prototypes/milestones/native_route_study.py --mode isolated --inject
```

The fixture as shipped has the early warning. For late Rust execution
use a copy with `body.inputs.commands[3].after_tick` set to 32.
The [comparison adapter](../prototypes/milestones/native_route_study.py)
makes this change in a temporary directory. It checks all combinations
before displaying the selected case. The injected fault changes the
route of a private copy at the decision step. The verifier preserves
the first differing pair and field without altering the original.

The Windows release and the static Linux release, [isolated with
Bubblewrap](native-inputs.md#reproduce-the-isolated-check) with only
the executable and input, matched Python 3.15 byte for byte. The route
check in the isolated process is `/case /input --diversion detour`.
Both binaries include the [third-party notices](../THIRD_PARTY_NOTICES.txt)
via `--notices`.

| Case | Early bytes | Late bytes |
| --- | ---: | ---: |
| Original | 468,910 | 468,910 |
| Close turn | 469,813 | 469,784 |
| Close both | 383,745 | 385,863 |

Across both timings the six executions checked 3,418 committed records.
These results establish correctness on the specified inputs. The
[workday](iterations.md#bay-bridge-workday-at-full-resolution) still
needs connected corridor tests, worker comparisons and performance
measurements at representative loads.
