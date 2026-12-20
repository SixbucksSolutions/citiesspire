# Native passing and exit decisions

[Open Rust weave](../prototypes/milestones/README.md#compare-rust-lane-decisions)
to follow car 0 through two decisions. The four panels across the two
cases all read native observations. A separate verifier compares them
with the accepted [pass](discretionary-pass.md) and [weave](exit-weave.md)
experiments.

## What the experiment changes

- **Pass** keeps the five vehicles, profiles, gate opening and road fixed.
  Only the lower case permits car 0 to pass. The driver waits behind a
  slower leader, observes its cooldown, estimates time saved, checks
  additional room and verifies braking clearance for both neighbors.
  A permission never schedules a maneuver by itself.
- **Weave** changes the arrival of ramp truck 2 from step 0 to 1.
  The car needs room for a 72-unit lane change, its 14-unit length
  and one maximum-speed step before the fork at 480. The last legal
  start is 390.5. At step 226 the upper car accepts the gap. The lower
  car rejects 22 consecutive openings before it passes the cutoff.
  A later gap cannot undo that commitment.

The [scenario definitions](../crates/traffic-case/src/merge/policies.rs)
reconstruct the original inputs and stable creation keys. These are
built-in, bounded experiments. A different seed changes identity, not
arrival times or the network. No Python process, recorded frames or
expected results supply the decisions to Rust.

The [motion loop](../crates/traffic-case/src/merge/motion.rs) extends
the [mandatory merge](native-merge.md). It checks front and rear
neighbors at full precision. Frontmost requests act first with the
lower stable slot breaking equal positions. A reservation immediately
becomes visible in both lane indexes. The vehicle releases its source
lane only after the rear clears. This decision uses traffic state
without reading worker ownership, partition geometry or elapsed host
time. See the [data access design](simulation.md#ownership-data-access-and-scheduling).

## What matched

| Comparison at seed 42 | Without the change | With the change |
| --- | ---: | ---: |
| Pass, car 0 travel in steps | 375 | 346 |
| Pass, braking events across five vehicles | 5 | 8 |
| Weave, car 0 travel in steps | 365 | 366 |
| Weave, car 0 branch | Exit | Through, missed exit |

The pass saves 29 steps for car 0 and 30 for the following cars
combined. The weave runs reach different branches, so their one-step
difference is not a benefit comparison for the same destination.

The [record projection](../crates/traffic-case/src/merge/policy_records.rs)
emits a pair of observations per step in the existing v2 turn format.
It retains the last pre-move gap decision and the post-move lane holds.
A shorter passing run leaves its side empty in later records. The viewer
keeps the last counts visible without duplicating exit events.
Very small nonzero speeds use the reference exponent notation in the
[CLI serializer](../crates/traffic-case/src/main.rs). The verifier
compares every byte, including LF, with no numeric tolerance.

| Case | Seed | Paired records | Bytes |
| --- | ---: | ---: | ---: |
| Pass | 42 | 455 | 971,321 |
| Weave | 42 | 396 | 818,212 |
| Pass | 7 | 455 | 970,866 |
| Weave | 7 | 396 | 817,816 |

The Windows release and static Linux release in an empty Bubblewrap
environment matched Python 3.15 for all four rows. This establishes
replay for these cases. Native routing, worker transfer, scaling, the
broader lane-choice fixture and the complete workday are separate
questions. The comparison makes no speed or real-road calibration claim.

## Reproduce the checks

Build once from the repository root with stable Rust and the locked
dependencies available. Use binary-safe redirection such as PowerShell
7.4 or newer and choose unused filenames.

```powershell
cargo build --release --frozen -p traffic-case
target/release/traffic-case.exe --passing --seed 42 > target/pass-0088.jsonl
target/release/traffic-case.exe --weave --seed 42 > target/weave-0088.jsonl
python -B prototypes/milestones/native_weave_study.py --case pass --check target/pass-0088.jsonl --inject
python -B prototypes/milestones/native_weave_study.py --case weave --check target/weave-0088.jsonl --inject
```

The [verifier](../prototypes/milestones/native_weave_study.py) runs
fresh Rust and Python comparisons. The injected copy loses one
reservation at 306 in Pass and 226 in Weave. Expect the first
difference at the affected vehicle's lane list. The original recording
remains untouched. The verifier retains the first differing pair in
the user's CitiesSpire data directory under `native-weave-differences`.

For the [isolated run](native-inputs.md#reproduce-the-isolated-check),
use the same static build and mount only the executable. Repeat with
`--weave` and alternate seeds.

```sh
bwrap --unshare-all --die-with-parent --clearenv --ro-bind "$bin" /case /case --passing --seed 42
```
