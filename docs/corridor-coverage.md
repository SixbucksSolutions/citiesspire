# Can every modeled trip reach its intended exit?

A missing connection can make a bridge look faster by excluding a driver.
An extra turn can send a driver to a destination the lane cannot reach.
For the [Bay Bridge workday](iterations.md#bay-bridge-workday-at-full-resolution),
we need to catch both before comparing traffic policies.

## What the audit found

At seed 42, **37 isolated passenger trips** crossed all **76 prescribed
lane connections**. The cars crossed 156 section boundaries in total.
Every trip reached the expected destination and cleared it with its rear.
No required path was lost, no destination was disconnected, and no
unexpected or illegal turn appeared in the clean graph.

| Check | Result |
| --- | --- |
| 24 starting lanes × 16 destination lanes | 384 pairs tested |
| Permitted pairs with one path each | 37 |
| Pairs with no permitted path | 347, including opposite directions |
| Each deck section to the lower road and back | 60 attempts, all rejected |
| One worker vs two workers with reversed submission | 643 of 643 committed steps identical |

The 347 denials follow from **fixed lanes and explicit turns**. They are
expected, separate from missing connections. They do not mean that 347
real trips are impossible. A driver on another lane or using a different
route could have other options.

**Test gaps** makes a private copy. It drops the Essex connection to
L_E3, adds an unsupported turn from I-80 E2 to L_E3, and inserts a turn
from L_W3 to a disconnected lower road. The router rejects the disconnected
turn. The copy still has 37 complete paths. The audit reports the missing
path, its unexpected replacement and the illegal turn independently.
**Restore** switches back to the actual graph. Neither action alters the
recorded journeys.

## Model boundaries

| Place | Included | Limit |
| --- | --- | --- |
| San Francisco | Five through lanes each way, Essex entry and Fremont/Folsom exit from [#0066](sf-connections.md) | Both ramp connections to lane 3 are estimates. The model stops before US-101. |
| Yerba Buena Island | An exit followed by an entry in each direction. Local links attach to L_E5 and L_W1, the right edge in each direction. | The four short links end at independent local boundaries. There is no modeled route through island streets. |
| Oakland | [#0067](oakland-connections.md) supplies 16 westbound meter lanes feeding five deck lanes. Eastbound traffic fans into eight lanes ending at I-80, I-580 and I-880. | The upstream plaza, eligibility rules, remote feeders and interchange detail remain outside this test. |

The [source comparison](corridor-shore-check.md) checks facilities,
directions and discrepancies. It cannot establish every permitted
movement on the real bridge. Lane counts at specific stations, pairing
choices and distances are modeling assumptions. The local ramp paths
and station diagram are original. See [credits](../CREDITS.md#bridge-corridor-check).

## What was compared

The [network](../prototypes/milestones/coverage_network.py) joins the
accepted shore graphs at their shared deck boundaries. Each original
deck lane has three travel-ordered sections with stable IDs and a reference
to the parent lane. The comparison inventory prescribes the turns
separately from the live adjacency table. Both use the existing path
router. An [audit](../prototypes/milestones/coverage_audit.py) compares
direct turns and complete gateway sequences, including duplicates and
unreachable destinations.

The [probes](../prototypes/milestones/coverage_probes.py) use the shared
motion loop. Each car drives alone. The observation clock aligns the
experiments without putting cars from different experiments in the same
lane. A front crossing starts a second section claim. The rear crossing
releases the previous claim. The audit reconstructs the visited path from
successive car positions and checks it against both crossings and releases.
The 2D viewer compares its saved turn stream with a fresh headless run.
Selecting an approach, seeking, changing speed or inspecting a damaged
copy stays outside committed turns.

This checks connectivity and identity, with no estimate of capacity,
queue interactions, worker speedup or real travel times. The Python
reference provides expected paths for the integrated Rust corridor on
#0091. The longer replay and demand studies remain separate.

## Reproduce

Use Python 3.15 at the repository root. Pick an unused path for the turn
file. The detailed report lists every denied pair, lane, path and crossing.

```powershell
python -B prototypes/milestones/coverage_study.py --seed 42 --test-gaps
python -B prototypes/milestones/coverage_study.py --turns "$env:TEMP/bridge-paths.jsonl"
python -B prototypes/milestones/coverage_study.py --detail --check "$env:TEMP/bridge-paths.jsonl"
python -B prototypes/milestones/coverage_demo.py --seed 42
```

For a saved window run, supply its committed turns file to `--check`.
The verifier retains the first differing record. The
[walkthrough](../prototypes/milestones/README.md#check-the-bridge-paths)
starts at Essex Street.
