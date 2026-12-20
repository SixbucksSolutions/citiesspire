# What does one pass cost the other drivers?

In this five-trip example the passing car saved 29 movement steps.
The next three cars each saved 10 steps and each started braking one
extra time. The truck's trip time stayed the same. This is a controlled
synthetic comparison. It gives us a test for the Bay Bridge model,
without predicting what real drivers would do.

[Open the Passing demo](../prototypes/milestones/README.md#compare-one-discretionary-pass)
or run the headless comparison below.

## Change one permission

Use the [queued approach](queued-merge.md) with the same five requests,
driver preferences, stable IDs, gate closing and opening, rear-clear exit
and front-first order. Both runs include a parallel through lane 1.
Lane 3 feeds into lane 2. The reference permits only the required merge.
In the second run car 0 can also use the discretionary policy from
[the lane-choice experiment](../prototypes/milestones/choice_flow.py).
The permission allows a decision. It does not schedule a lane change.

At step 266 the rear clears the mandatory merge. The driver must wait
40 steps after that maneuver and spend at least eight steps following
a slower vehicle. The model compares predicted time savings with the
driver's 12-step threshold. It requires over 20 additional map units of
room, a safe gap ahead and behind, and enough road to clear the change
before the 420-unit exit. This scenario uses its own road length for
the prediction. The original lane-choice and queued-merge fixtures
keep their existing inputs and outputs.

The first motion difference occurs at step 306. Car 0 holds lanes 2
and 1 through step 352. It releases lane 2 at 353, before its front
passes the truck's front at 381. Cars 2, 3 and 4 brake at 367, 373 and
384 as the queue behind the truck adjusts. A brake start counts a
transition into deceleration above the model threshold. Sustained
braking counts once.

## Matched results for seed 42

| Vehicle | Keep lane | Allow pass | Steps saved | Brake events |
| --- | ---: | ---: | ---: | ---: |
| Car 0 | 375 | 346 | 29 | 1 → 1 |
| Truck 1 | 415 | 415 | 0 | 1 → 1 |
| Car 2 | 345 | 335 | 10 | 1 → 2 |
| Car 3 | 354 | 344 | 10 | 1 → 2 |
| Car 4 | 363 | 353 | 10 | 1 → 2 |
| **All five** | **1,852** | **1,793** | **59** | **5 → 8** |

Times include the request step, waiting and the exit step. Twelve movement
steps make one simulation tick. The sum of trip times falls by 59 steps.
The last exit moves from 454 to 444, a 10-step reduction in drain time.
Both runs accumulate 573 waiting steps. Neither comparison assigns a
real-world safety or comfort cost to braking.

## Replay the evidence

Use Python 3.15 and stable Rust. Choose a new path for the JSONL file.

```powershell
python -B prototypes/milestones/passing_study.py --keep-lane
python -B prototypes/milestones/passing_study.py --turns passing.jsonl
python -B prototypes/milestones/passing_study.py --check passing.jsonl --inject
```

The viewer uses the Rust leader lookup. The reference client uses Python.
Both use the same Python motion loop. A separate native motion port is
planned in #0088. The control compares two independently executed runs
with passing disabled. It should show zero time savings. The default
headless command enables the intervention. Use the same seed and policy
when checking a window's saved turn file.

Each `pass_frame` contains the two samples from one movement step. The
first record declares the demand, geometry and both policies. The last
includes matched travel effects. A finished arm contributes null after
its last step, so the shorter run cannot repeat exits. The viewer keeps
its final counters visible. Playback controls stay outside these records.

For each policy, compare ordered leader queries and committed bytes
across lookup implementations. With the one-driver permission, 10,073
queries match across the pair. Compare 455 paired records, steps 0–454,
including the interval after the shorter run drained. **Check replay**
also compares the actual window recording with fresh executions.
The injection drops one held lane in a private copy. Expect record 307,
step 306, at `state.sample.candidate.vehicles[0].lanes.length`. The
verifier keeps the first different pair in the user's CitiesSpire
data directory under `passing-differences`.
