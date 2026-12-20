# Moving a worker boundary during a merge

[Run Busy merge](../prototypes/milestones/README.md#move-a-boundary-through-a-busy-merge)
and choose **Transfer**. The upper road assigns all 19 active vehicles
to worker A. The lower road assigns ten to A and nine to B. The gold
car keeps its ID, position and both lane reservations. The other 11 trips
are waiting to enter at this step.

[Rust handoff](native-handoff.md) runs the same traffic on native
worker threads and checks the reservations at the transfer.

## What changes at step 239

This experiment adds a burst of 27 requests to the three open-gap trips
from #0069. Nineteen of the 30 trips start on the ramp. All three runs
use the same demand, road, exit deadlines, safe-gap decisions and motion
rules. The [dispatcher from #0063](worker-handoff.md) uses one dedicated
thread per region. Each decision and movement phase follows the last
committed ownership table. Downstream vehicles go first, with stable
slot order for ties. Each batch finishes before the next begins.

The fixed split gives B vehicles with fronts at or beyond 420 map units.
At the end of movement step 239, the second split moves that threshold
upstream to 180. The move was chosen in advance to test two simultaneous
lane changes. It stays there until the run drains.

| Step | Car 0 front | Fixed executor → next owner | Shifted executor → next owner | Car 0 holds | Car 3 holds |
| ---: | ---: | :---: | :---: | :---: | :---: |
| 238 | 373.736 | A → A | A → A | 1 and 2 | 3 and 2 |
| 239 | 375.458 | A → A | A → B | 1 and 2 | 3 and 2 |
| 240 | 377.182 | A → A | B → B | 1 and 2 | 3 and 2 |

The position is rounded for display. Car 0 is still short of 420 at
step 239. Its change of owner comes from moving the boundary. B first
moves it at step 240. The physical lane change ends at 273 when the
rear clears lane 1. Car 3 is merging into lane 2 farther upstream.

## Evidence and limits

- The [simulation](../prototypes/milestones/busy_flow.py) runs a one-worker
  Python reference and two split runs using the existing Rust leader
  lookup. Python owns dispatch and traffic policy in all three.
- The [comparison](../prototypes/milestones/busy_study.py) checks each
  split independently against the reference. At seed 42 each matched all
  10,505 ordered leader queries and 764 committed records, including the
  final trip ledger. All 30 trips finished. The 776 two-lane observations
  count vehicle-step pairs, including repeated steps during each change.
- A separate audit checks the executing thread, next owner, stable ID,
  front position and held lanes at each step. Every through trip changes
  owner exactly once in each split run. Timing and worker identity stay
  outside traffic records. **Check replay** rebuilds all three histories
  and compares the saved window bytes against the fresh one-worker run.
- The [tests](../prototypes/milestones/test_busy_study.py) also reject
  altered ownership, wrong execution, lost reservations and changed IDs.
  Removing a held lane in a private copy first differs at step 239,
  record 240 because the recording starts at step zero.

### Worst full traffic tick

The clock measures 12 movement steps per traffic tick, indexed from zero.
The 63 complete ticks cover steps 0–755. The eight-step tail is reported
separately. Timing includes admission, lookup, ordered worker dispatch,
motion, ownership commits and in-memory frame construction. Compilation,
later fork annotations, replay serialization, display and validation are
outside the timed loop.

Two fresh processes on the review workstation, Python 3.15.2, seed 42,
produced the following wall-clock samples while other checks were running.

| Process | Fixed worst | Shifted worst |
| --- | ---: | ---: |
| Export | 5.797 ms at tick 31 | 6.272 ms at tick 31 |
| Replay | 6.472 ms at tick 35 | 7.129 ms at tick 20 |

The live split improved the vehicle count balance at that instant.
It did not reduce worst tick cost in these samples. Scheduling noise
and the ordered phases limit performance conclusions. Native handoff
belongs to #0092 and scaling across cores to #0077. This small synthetic
burst cannot establish full-day throughput.

## Repeat the check

Use Python 3.15 with Rust on PATH from the repository root. Supply a
fresh export path. The second command preserves the original file.

```powershell
$turns = Join-Path $env:TEMP 'busy-merge-0076.jsonl'
python -B prototypes/milestones/busy_study.py --seed 42 --turns $turns
python -B prototypes/milestones/busy_study.py --seed 42 --check $turns --inject
```

The JSON report includes the worker comparisons, moved slots, holds,
tick timings and first mismatch in the injected copy. A real discrepancy
returns a failing status even when the injected fault was detected.
