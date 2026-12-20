# Following one car between workers

A driver on the Bay Bridge can cross a worker boundary before the rear
of the car clears a lane. Can the next worker continue the maneuver
without losing the reservation or moving the car twice?

[Open Handoff](../prototypes/milestones/README.md#follow-a-car-between-workers)
to watch the same five arrivals with one worker and two. Both use the
[queued merge](../prototypes/milestones/loop_flow.py) and the
[Rust leader lookup](native-leader.md). The approach is synthetic.
Distances are map units.

## The three steps to inspect

Car 0 stops at 94 with lanes 3 and 2 reserved. When the gate reopens,
the car’s front crosses the fixed boundary at 100. Both lanes stay
reserved until the rear clears the maneuver at step 266.

| Step | Front after movement | Moved by | Owner after movement | Lanes |
| ---: | ---: | :---: | :---: | :---: |
| 240 | 99.933 | A | A | 3 and 2 |
| 241 | 101.013 | A | B | 3 and 2 |
| 242 | 102.185 | B | B | 3 and 2 |

These are rounded display positions from the two-worker run. A front
exactly at 100 belongs to B after the step. In the single-worker run,
A owns the car throughout. The ID, positions and reservations match.

## How the handoff works

The [dispatcher](../prototypes/milestones/handoff_workers.py) assigns
one dedicated Python thread to each region using the standard library.
It uses the last committed owner to dispatch both decisions and movement.
Each phase visits drivers front to back, breaking exact ties by slot.
A worker completes its batch before the next one reads the shared vehicle
objects and native lookup index. This preserves same-step updates across
the boundary. The coordinator commits the new owner table once per step.
The same live body carries its ID, speed and lane-change state across.

The dispatcher checks for missing or repeated visits. A second check
reconciles each movement with the trip ledger and the following step's
executor. Exited vehicles have no next owner. Workers, timings and process
memory stay outside the committed simulation records.

## Reproduce the check

From the repository root use Python 3.15 with Rust available. Choose a
new path for the export. Substitute a window recording for the file in
the second command to check that recording instead.

```powershell
python -B prototypes/milestones/handoff_study.py --turns handoff.jsonl
python -B prototypes/milestones/handoff_study.py --check handoff.jsonl --inject
python -B -m unittest discover -s prototypes/milestones -p "test_handoff*.py"
```

The [comparison](../prototypes/milestones/handoff_study.py) checks the
worker runs against one another and the single worker against the
original unpartitioned Python lookup and motion loop. It compares ordered
leader queries, exact committed bytes and the trip ledger. On a difference
it retains the first expected and actual records in the user's
`CitiesSpire/handoff-differences` directory. The injection removes one
lane in a private copy. Expect record 242, movement step 241, at
`state.sample.vehicles[0].lanes.length`.

At seed 42 all 455 records and 5,147 leader queries matched. Each run
made 1,798 vehicle updates. Each of the five trips transferred once
in the split run. Both runs accumulated 1,852 trip steps including
573 waiting steps. The last vehicle cleared the exit at step 454.

## Cost of this example

One paired observation on Windows, Intel Core i7-13700H, Python 3.15.2
and rustc 1.100.1 gave these results.

| Worker threads | Elapsed | Peak process working set |
| ---: | ---: | ---: |
| 1 | 394.6 ms | 31.9 MiB |
| 2 | 481.9 ms | 32.9 MiB |

Each [measurement](../prototypes/milestones/handoff_metrics.py) uses a
fresh process, verifies completed trips and checks the exported digest
against the corresponding displayed run. Elapsed time includes thread
startup, simulation, audit capture and shutdown. It excludes compilation,
export, drawing and comparison. The peak covers the process through the
end of execution, including the interpreter, native index, retained
frames and diagnostics. Timings and memory vary between runs.

The ordered workers take turns on one shared state. The extra dispatch
cost here says little about throughput under parallel load. Moving the
boundary through heavier traffic (#0076), transferring a reservation in
standalone Rust (#0092) and measuring CPU scaling (#0077) remain separate
[Bay Bridge experiments](iterations.md#bay-bridge-stories).
