# Transferring a live lane reservation in Rust

For the [Bay Bridge workday](iterations.md#bay-bridge-workday-at-full-resolution),
a worker may take over a queue after a lane change has started. If the
original lane becomes free one step too early, a follower can take a gap
that does not exist. This experiment moves nine vehicles to a different
worker while two of them still occupy two lanes apiece.

[Open Rust handoff](../prototypes/milestones/README.md#follow-a-handoff-in-rust)
or run the native check below. It uses the same 30 synthetic trips and
front-to-back decisions as [Busy merge](busy-merge.md).

## Which worker moves the car?

The **executor** performs the step. The **owner** at commit takes
responsibility for the next step. Positions below are in map units.

| Step | Car 0 position | Fixed executor → owner | Shifted executor → owner | Car 0 lanes | Car 3 lanes |
| --- | ---: | --- | --- | --- | --- |
| 238 | 373.736 | A → A | A → A | 1 and 2 | 3 and 2 |
| 239 | 375.458 | A → A | A → B | 1 and 2 | 3 and 2 |
| 240 | 377.182 | A → A | B → B | 1 and 2 | 3 and 2 |

The fixed boundary stays at 420. In the lower run, the boundary moves to
180 at the end of step 239. Of the 19 active vehicles, A keeps ten and B
takes nine. The other 11 trips are waiting to enter. Neither car gives up
its source lane because of the transfer. Car 3 releases it at step 265
and car 0 at 273.

## What Rust checks

The coordinator assigns consecutive vehicles in front-to-back order
to their current worker for each decision and movement phase. Each
worker runs on a dedicated Rust thread. It returns the slots it processed.
The coordinator waits for each batch before sending the next one so a
follower sees the same leader state in all three schedules.

Workers share an authoritative in-memory state. The transfer changes
write responsibility at commit. Each vehicle keeps its ID, motion,
pending lane change and reservations. The engine checks visits and
continuity between steps. Reading another worker's vehicles does not
require a subscription or a local copy. A position boundary is one way
to exercise reassignment here. The driver rules do not depend on it.

Run from the repository root with stable Rust and a fresh output path.

```powershell
cargo build --release --frozen -p traffic-case
$out = Join-Path $env:TEMP ("handoff-" + [guid]::NewGuid())
.\target\release\traffic-case.exe --handoff-check $out --seed 42
Get-Content (Join-Path $out 'summary.json')
```

The standalone binary runs all three schedules without a Python
coordinator. It compares the two-worker streams against one worker
byte for byte with the [long replay comparator](long-replay.md).
Each schedule writes a committed JSONL stream and a separate
`*.audit.json` with worker activity and timings. The latter are
excluded from traffic equality. For a single schedule use
`traffic-case --handoff shifted --seed 42 --audit NEW_FILE`.
The turns go to standard output. Substitute `one` or `fixed` for
the other schedules.

With seeds 42 and 7, all 764 records matched in each schedule on
Windows and in an isolated Linux run. Each matched the Python reference.
All 30 trips finished and all claims cleared. The count of 776 covers
vehicle-steps with two claims across the entire run.

For an independent check, run
`python -B prototypes/milestones/native_handoff_study.py --seed 42 --inject`.
The Python audit checks the worker records against the committed vehicles
and the reference history. The test drops one source lane from a copy of
the selected car's step 239 receipt. The audit reports the missing claim
even though the original traffic bytes still match. The viewer lets you
test either car. Use `--check PATH` with the window's saved turns for a
fresh comparison or `--export NEW_DIRECTORY` to keep all three runs.

## Cost of ordered execution

Nine fresh Windows release processes per schedule, seed 42, on an
Intel Core i7-13700H with 14 cores and 20 logical processors. The first
schedule rotated between trials. Each output matched the reference.

| Schedule | Median total (ms) | Total range (ms) | Median slowest full tick (ms) |
| --- | ---: | ---: | ---: |
| One worker | 4.801 | 4.195–16.863 | 0.237 |
| Two, fixed | 17.514 | 15.015–19.363 | 0.606 |
| Two, shifted | 14.053 | 11.862–15.643 | 0.662 |

The timer covers admission, dispatch, decisions, motion, state checks,
ownership commit and in-memory capture. Each run has 63 full groups of
12 steps and an eight-step tail. Total time includes that tail. The
slowest full tick excludes it. Worker creation and joining, later JSON
encoding, disk writes, stream comparison and the viewer are outside
the timer.

Only one batch runs at a time. One worker was fastest on this case.
These measurements test the cost of preserving order under reassignment.
They cannot predict parallel throughput, validate real traffic or
establish a budget for 231,000 trips. Scaling remains on #0077 and
isolating trace overhead on #0115.
