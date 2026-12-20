# A ramp merge in standalone Rust

At what point can the car move ahead of the truck without taking away
its stopping space? The [eastbound case](../prototypes/milestones/fixtures/v1/merge.json)
gives car 0 a mandatory move from ramp lane 3 into lane 2. Truck 1 is
already traveling in lane 2. All positions and distances use synthetic
map units. [Open the comparison viewer](../prototypes/milestones/README.md#compare-a-merge-in-rust-and-python)
to inspect both runs at the same step.

## What to watch

| Movement step | Observation |
| --- | --- |
| 42 | The two bodies overlap lengthwise in separate lanes. The car yields while continuing along the ramp. |
| 63 | There are 14.4 units between the car’s rear and the truck’s front. The truck needs 13.8625. Car 0 reserves lanes 3 and 2. |
| 89 | The car’s rear passes the end of its lane change. The ramp reservation clears. |
| 460 and 853 | The car and truck respectively clear the exit with their rears. |
| 938 | All ten trips have exited. Three braking events occurred elsewhere in the fleet. |

Each gap is the difference between the leading vehicle’s rear and the
following vehicle’s front **before** the step. The table in the viewer
reconstructs this from the previous public sample. The required gap is the
standstill gap plus one step of travel and the following vehicle’s braking
distance. It changes when the car overtakes the truck. These figures
describe this pair. The engine checks all occupants of the target lane
at full precision. The held lanes, positions, exits and cumulative fleet
braking counts are the **result** of the step.

## Reproduce the comparison

Use stable Rust and binary-safe output redirection such as PowerShell 7.4
or newer. Choose an unused output path. The executable runs with just
the [validated portable input](native-inputs.md) and writes one JSON
record per movement step, including step zero.

```powershell
cargo fetch --locked
cargo build --release --frozen -p traffic-case
target/release/traffic-case.exe prototypes/milestones/fixtures/v1/merge.json --merge > target/merge.jsonl
```

The external check uses Python 3.15. It also checks the stock run against
the [frozen manifest](../prototypes/milestones/fixtures/references-v1.json).
Use `--inject` to remove lane 2 from a private copy of the first claim.
The first difference should be at record 64, step 63, in
`state.sample.vehicles[0].lanes.length`. The verifier saves the first
differing pair in the user's CitiesSpire data directory under
`native-merge-differences`.

```powershell
python -B prototypes/milestones/native_merge_study.py --check target/merge.jsonl --inject
python -B -m unittest discover -s prototypes/milestones -p "test_native_merge*.py"
cargo test --frozen -p traffic-case merge::
```

Windows Rust, [isolated Linux Rust](native-inputs.md#reproduce-the-isolated-check)
and the Python runner produced identical bytes for each of the following
inputs. For isolation, mount the merge input and run `/case /input --merge`.

| Input | Records | Bytes |
| --- | ---: | ---: |
| Original | 939 | 2,655,194 |
| Request 2 starts in lane 2 instead of lane 1 | 939 | 2,756,735 |

The [motion tests](../crates/traffic-case/src/merge/motion.rs) also put
two ramp drivers beside one opening. Each can take it alone. With both
present the front car claims it first and the truck yields, in either
input order. Exact ties use stable vehicle slots. Admission waits for
entry space, and a blocked driver must stop before the ramp ends.

This ports the project's [eastbound scenario](../prototypes/milestones/east_flow.py)
and [lane motion](../prototypes/milestones/choice_flow.py). The Rust
executable runs independently of the viewer and reference. It supports
this fixed corridor and the one validated lane edit. Matching these cases
does not establish real-world calibration, worker-count independence,
workday throughput or a speed advantage.
