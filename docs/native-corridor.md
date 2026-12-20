# What happens when an Oakland exit fills?

Holding the Oakland E3 exit delayed six of 26 trips. An eastbound car
from Essex finished 579 movement steps later. The westbound truck
reached Fremont at the same step in both runs. This gives the
[Bay Bridge workday](iterations.md#bay-bridge-workday-at-full-resolution)
a small, repeatable test of whether a local queue changes the right trips.

[Follow both vehicles in the viewer](../prototypes/milestones/README.md#drive-the-native-corridor)
or run the native binary below. The demand, driver rules and lane
connections are identical. Only the Oakland release changes.

| Seed 42, same 26 trips | Oakland open | Oakland held until step 980 |
| --- | ---: | ---: |
| Peak stopped on deck for the pocket | 0 | 3 |
| Car 0 clears Oakland | 460 | 1,039 |
| Truck 101 clears Fremont | 967 | 967 |
| Waiting steps across trips | 3,135 | 4,696 |
| Travel steps across trips | 16,563 | 18,302 |
| Last rear clears its destination | 977 | 1,134 |
| Completed / scheduled | 26 / 26 | 26 / 26 |

Waiting counts stopped and off-map steps. Travel starts at the request
and includes the completion step. The difference of 1,739 travel steps
includes braking and acceleration. The other 20 trips kept their travel
times. Neither total is a real-world estimate. There are 12 movement
steps per city tick.

## Where the vehicles go

- **Eastbound.** The ten trips from [Exit spillback](spillback.md) keep
  their original motion and IDs. Its local lanes 1 and 2 use E2 and E3
  in the larger diagram. The ramp vehicle joins E3 from Essex. The
  Oakland receiving pocket covers stations 1,280 to 1,355 on E3. A
  rear must clear the gate before a space becomes available. Opening
  the gate at step 980 frees the first space at 994. The next car
  enters at 998.
- **Westbound.** The [two-way trial](two-way-bridge.md) supplies twelve
  trips and a San Francisco gate that opens at 800 in both runs.
  Meter lanes 1, 4, 7, 11 and 14 feed W1 through W5. The truck from
  meter 11 starts in W4. The graph has no direct W4 path to Fremont.
  The driver begins seeking a safe gap at travel distance 710, changes
  lanes at step 402 and releases W4 at 458. At 418, each of the two
  lanes is occupied on both sides of the island section boundary.
- **Other eastbound lanes.** Four [coverage probes](corridor-coverage.md)
  exercise E1, an I-580 exit from E4, an E5 island exit, and an island
  entry onto E5 toward I-880. The island exit precedes the entry.
  Those two vehicles never share pavement. No island street connects
  the ramps.

The [bound network](../prototypes/milestones/fixtures/corridor-v1.json)
freezes the section identifiers, endpoints, lengths, turns and gateways
from #0070. Regenerate the input with
`python -B prototypes/milestones/native_corridor_inventory.py`.
It contains no traffic results. The [Rust loader](../crates/traffic-case/src/merge/corridor/network.rs)
uses petgraph to reconstruct the 37 unique permitted paths over 76
connections. It checks all 24 × 16 gateway pairs in stable order.
The disconnected lower road stays separate. Fixed-lane paths describe
legal turns. Lane changes during driving can change the reachable exit.

Only the selected approaches are drawn. The five lanes in each direction,
gateway assignments, release commands, section distances and ramp
locations are schematic. The [shore review](corridor-shore-check.md)
and [credits](../CREDITS.md#bridge-corridor-check) document the limits.
To retain the accepted driving distances, the two main traffic streams
use 1,500 map units each. Westbound section ends are 220, 600, 740,
1,120 and 1,500 in travel order. Eastbound ends are 380, 760, 900,
1,280, 1,355, 1,430 and 1,500. The four isolated probes retain their
original path distances. The viewer maps those distances onto the shared
diagram. A crossing in the drawing never grants turn permission.

## Reproduce the comparison

Build once from the repository root. The executable embeds the
approved inputs. These examples use fresh paths and byte-preserving
redirection in PowerShell 7.4 or newer.

```powershell
cargo build --release --frozen -p traffic-case
$held = Join-Path $env:TEMP ("held-" + [guid]::NewGuid() + ".jsonl")
$open = Join-Path $env:TEMP ("open-" + [guid]::NewGuid() + ".jsonl")
.\target\release\traffic-case.exe --corridor held 2 > $held
.\target\release\traffic-case.exe --corridor open 1 > $open
python -B prototypes/milestones/native_corridor_study.py --mode held --check $held
```

The [native engine](../crates/traffic-case/src/merge/corridor.rs)
rejects overlapping paths between independently simulated groups.
With two workers, Rust runs westbound motion alongside the eastbound
merge. It combines the bounded histories in step and slot order,
adding the four independent probes. No Python callback drives traffic.
This case retains frames for seeking. It does not test parallel speedup
or move a live vehicle between workers.

The [Python reference](../prototypes/milestones/native_corridor_reference.py)
uses the earlier trials and their own outcomes, including every
front and rear claim. Each gate setting matched byte for byte on
Windows and isolated Linux with one and two workers. That covered
1,135 held and 978 open records, including step zero. The final
ledger includes individual travel, waiting, destination and rear
clearance. Each trip carries a citizen ID separate from its vehicle.
Changing one of the four claims in a copy of step 418 fails the
saved-run comparison at that step. The original recording stays intact.

This is a bounded reference with seed 42. The full-day departure stream,
fresh-process recovery and multicore scaling are separate checks. These
26 trips do not establish capacity or performance for 231,000 trips.

## Storage recheck

The [ADR-0006](adr/0006-live-traffic-state.md) follow-up uses a
[separate example](../crates/state-study/examples/corridor.rs) with
the state study's existing [hecs dependency](../CREDITS.md#entity-storage-study).
It adds no ECS dependency to the traffic engine. Run it on either file.

```powershell
cargo run --release --frozen -p state-study --example corridor -- $held
cargo run --release --frozen -p state-study --example corridor -- $open
```

Both stores reproduce 26 admissions, 26 removals and 256 changes of
section membership for vehicles already in motion. In the held run
there were 19,581 section claims and 5,687 adjacent pairs competing
in a shared section across the recorded steps. Stored components,
sorted section indices and nearest leaders matched at every step.

| Whole recorded history, microseconds | Compact rows | Bulk hecs |
| --- | ---: | ---: |
| Open, storage alone | 35.2 | 45.8 |
| Open, including indexing and lookup | 256.6 | 272.6 |
| Held, storage alone | 44.5 | 63.0 |
| Held, including indexing and lookup | 291.9 | 326.2 |

These are medians of five process medians, each with 11 alternating
release trials on Windows, Intel Core i7-13700H. Timings include store
construction, slot maps, admission, bulk updates and retirement. The
indexed passes also rebuild the ordered claim index and resolve the
nearest leader across held lanes. Parsing, input preparation and exact
comparison are outside timing. Compare columns within a row. The
indexed totals already include storage.

Keep compact rows for now. Both layouts still need explicit stable
slot mapping, membership updates and traffic-specific conflict rules.
Indexing and lookup cost more than the storage pass on this small
workload. It has a single component shape and no parallel writers.
This replays changes of lane ownership by vehicles. It does not time
thread handoff, recovery, or a city-sized working set. Revisit storage
if those cases show pressure or new component joins duplicate work.
