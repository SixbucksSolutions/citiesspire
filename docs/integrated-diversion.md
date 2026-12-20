# Follow a moving vehicle around a closed turn

In #0074, a driver keeps the same identity and the same approach when a
turn closes. The [viewer](../prototypes/milestones/README.md#follow-a-driver-around-a-closed-turn)
and the headless study both use the [shared vehicle loop](../prototypes/milestones/choice_flow.py).
The viewer uses the Rust leader lookup. Python still owns route selection
and motion. [Rust routes](native-route.md)
reproduces these scenarios independently in #0089.

## What to look for

At seed 42, truck 38 has already crossed the fork when car 60 enters
the junction. The restriction takes effect at step 156. The driver
learns about it at 168, before reaching the split. At that instant,
the driver has traveled on `us101` and `junction`. Only the remaining
route can change.

| Case | What happens to car 60 | At the closed gate | Final result | Records |
| --- | --- | --- | --- | --- |
| Original | Enters the freeway at 211 | Both wait | Both finish | 573 |
| Close turn | Enters the surface lane at 213 and merges back | Both wait | Both finish | 573 |
| Close both | No route at 168 | Truck waits alone | One finished, one unserved | 563 |

The gate opens at 520. The truck clears the exit at 562. Where the car
has a legal route, its rear clears at 572. The same gate holds up both
routes long enough to mask the difference in approach time. These two
trips cannot establish a travel-time benefit.

## Inputs and accounting

- The [routing adapter](../prototypes/milestones/diversion_flow.py)
  takes two requests, their creation records and the warning clock from
  the [portable diversion fixture](../prototypes/milestones/fixtures/v1/diversion.json).
  This is a new, synthetic approach with a hard turn restriction. The
  original 90-trip incident and its accepted replay stay separate.
- The first local step is city tick 19, substep 0. There are 12 movement
  steps per tick. The late warning follows tick 32. With `--early` the
  warning follows tick 28 and the driver can act as soon as the restriction
  takes effect. The original case has no restriction.
- The [junction router](../prototypes/milestones/path_rules.py) uses
  the occupied link and the traversed history. The ban spans three links.
  Forgetting the first one would allow the closed turn. The router
  minimizes illustrative link costs and breaks ties by path name.
  Physical travel comes from movement steps. Entering a branch requires
  the actual lane reservation to have cleared.
- A driver with no legal continuation leaves the model at the decision.
  The event preserves the last position and the final ledger retains the
  entered roads with no completed travel time. This experiment does not
  simulate parking or recovery after a failed trip.
- The gate at station 560 holds vehicles on a shared receiving lane.
  Cars cannot pass through the body ahead. A trip finishes only when
  its rear clears station 600. At every step, issued requests equal
  completed plus unfinished plus unserved. Queued trips remain unfinished.

## Reproduce the comparison

From the repository root with Python 3.15 and the stable Rust toolchain,
use a new output file for each run.

```powershell
python -B prototypes/milestones/diversion_study.py --mode original
python -B prototypes/milestones/diversion_study.py --mode detour --inject
python -B prototypes/milestones/diversion_study.py --mode isolated
python -B prototypes/milestones/diversion_study.py --mode detour --early
```

Use `--turns PATH` to export a fresh headless recording and `--check PATH`
to compare a saved turns file for the same inputs. **Check replay** uses
the current window recording. Both paths compare independently computed
leader queries and committed bytes. The seed 42 detour matches all
1,058 queries. Injection changes only a private copy, with the first
difference at `state.sample.route` on step 168. The verifier keeps the
first mismatched pair in the local diagnostics directory.

The [regression tests](../prototypes/milestones/test_diversion_study.py)
also compare the same recordings with two ordered workers. This is a
small deterministic reference for #0056. Corridor coverage, field
calibration and workday throughput remain open.
