# One command stream across the viewer and the headless engine

[Replay lab](../prototypes/milestones/README.md#check-the-integrated-replay)
checks whether a change to the camera, playback speed or leader lookup
affects the committed traffic. The seed 42 run contains 3,024 records
and 32,516 leader queries. All matched. The five cases reuse 31 distinct
vehicle IDs. Matched scenarios intentionally reuse the same demand.

## Recorded cases

| Command | Records | Global stop | Local step | What to inspect |
| --- | ---: | ---: | ---: | --- |
| Merge | 455 | 158 | 158 | Five vehicles wait at the merge. Car 0 holds two lanes. |
| Pass | 455 | 784 | 329 | The viewer follows car 0 in the passing run. Both arms are recorded. |
| Detour | 573 | 1,123 | 213 | Driver 60 takes the surface route. |
| No route | 563 | 1,808 | 325 | Driver 60 is unserved while truck 38 waits. |
| Two-way | 978 | 2,471 | 425 | Two trucks pass while changing lanes on separate decks. |

Each command starts an independent case. The global tick is a zero-based
record index. Case steps use the original 12 movement steps per traffic
tick. Distances are schematic map units. The final record is tick 3,023.
The cases exercise a bounded set of rules. They do not represent one
continuous workday or a test at 231,000 trips.

## Reproduce it

From the repository root, use Python 3.15 and the stable Rust toolchain.
Choose unused output paths. The following PowerShell commands write a
portable input file and a reference recording, then compare a fresh
process against it.

```powershell
$commands = Join-Path $env:TEMP 'client-0075.json'
$turns = Join-Path $env:TEMP 'client-0075.jsonl'
python -B prototypes/milestones/client_study.py --seed 42 --write-commands $commands --turns $turns --pairs 4
python -B prototypes/milestones/client_study.py --commands $commands --check $turns --inject
python -B prototypes/milestones/client_demo.py --commands $commands
```

**Check replay** reads the window's actual turns file, including steps
skipped by navigation. It runs both lookups again and checks the file
against the fresh Python reference. **Inject fault** changes car 0's
first held lane from 2 to 3 in a private copy. The first difference at
tick 784 is `state.sample.frame.candidate.vehicles[0].lanes[0]`.
The checker retains the first divergent pair under the local CitiesSpire
`client-differences` directory. **Restore** checks the original recording.

## Input and equality rules

- [The command reader](../prototypes/milestones/client_flow.py) accepts
  the bounded `client-replay-v001` JSON document. Its ordered list
  specifies the merge, pass permission, two diversion modes and bridge.
  The seed and the warning after tick 28 or 32 are the variable inputs.
  Use `--early` when generating commands to select 28. An input file
  supplies both values. Unknown commands, reordered entries, duplicate
  keys, inconsistent clocks and extra fields are rejected.
- The first turn includes the command document and each original
  scenario's setup, demand, layout and motion rules. The pass retains
  the baseline and candidate. In each `client_frame`, the sample stores
  the case, local step, substep and original frame including its events.
  The [tests](../prototypes/milestones/test_client_study.py) compare
  every embedded frame against its standalone committed counterpart.
- The [viewer recording](../prototypes/milestones/client_playback.py)
  and [headless producer](../prototypes/milestones/client_study.py)
  execute separate runs. Both use the shared canonical turn projection.
  The simulation validates moving identities against each case's demand
  manifest. The checker compares ordered lookup results and exact turn
  bytes. Speed, camera, wall time, profiling and host IDs are diagnostic.
  Changing them cannot issue a traffic command.

## Matched costs on the development machine

Four timed pairs at seed 42 gave the medians below in milliseconds.
Both runs used the same serial traffic loop. The Rust column includes
the Python adapter and switches only the nearest-leader calculation.
The full run excludes compilation, drawing, file I/O and verification.
The window defaults to two pairs and displays its own measurements
in microseconds. Each pair reverses the previous execution order.

| Stage | Python lookup | Rust lookup |
| --- | ---: | ---: |
| Simulation, case setup and query logging | 186.9 | 208.7 |
| Extract frame samples | 99.0 | 103.7 |
| Project canonical turn objects | 121.8 | 112.7 |
| Encode JSON Lines | 75.5 | 76.8 |
| **Total** | **485.3** | **504.4** |

Simulation was the largest individual stage for both implementations.
The three recording stages together took more time than simulation.
Total time uses its own median, so the stage medians need not sum to it.
The Rust lookup showed no end-to-end speedup in this sample. These
timings cannot establish the cost of a standalone Rust engine. The [long replay study](long-replay.md) checks memory in a separate native workload.
