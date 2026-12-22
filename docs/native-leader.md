# Does a Rust lookup change the traffic?

> The key words "MUST", "MUST NOT", "REQUIRED", "SHALL", "SHALL NOT", "SHOULD", "SHOULD NOT", "RECOMMENDED", "NOT RECOMMENDED", "MAY", and "OPTIONAL" in this document are to be interpreted as described in [BCP 14](https://www.rfc-editor.org/bcp/bcp14) [[RFC2119](https://www.rfc-editor.org/info/rfc2119/)] [[RFC8174](https://www.rfc-editor.org/info/rfc8174/)] when, and only when, they appear in all capitals, as shown here.

**Seed 42 produced identical traffic.** All 121,501 ordered leader queries
and all 672 committed records matched. On the test laptop, replacing the
lookup reduced median elapsed time for the four-policy simulation from
356.8 to 323.0 ms, about 9.5%. One of the ten pairs was slower with Rust.
The result covers the 28-trip [Lane lab](../prototypes/milestones/README.md#compare-lane-changes)
fixture on one machine. It does not predict a full workday speedup.

[Run the comparison](../prototypes/milestones/README.md#compare-python-and-rust)
to inspect individual queries, test a mismatch or repeat the timing.

## Why this calculation

Before adding a native hook, four profiled repetitions of the accepted
Python study made 486,004 calls to `choice_flow.ahead`. This function
ranked first by self time. A repeat with the new hook disabled measured
0.302 seconds of self time and 0.585 seconds including children out of
1.181 profiled seconds for one study. The profiler adds overhead. We
measured elapsed performance separately.

The [Python rule](../prototypes/milestones/choice_flow.py) and the
[Rust function](../crates/traffic-case/src/leader.rs) answer the
same question. Given a vehicle, the current occupants and a lane, which
other vehicle is immediately ahead?

- Exclude the caller. Consider only vehicles occupying the requested
  lane whose front is at or beyond the caller's front. During a lane
  change a vehicle reserves both lanes until rear clearance.
- Select the lowest front position, then the smallest stable vehicle
  slot to resolve an exact tie. An empty result means the lane is clear
  ahead of this vehicle.
- Positions are unrounded binary64 map units. The function compares them
  directly. Neither backend converts them to display decimals. The native
  row uses a binary64 position, a signed 64-bit slot and an unsigned
  64-bit lane mask. A mask bit at the lane number indicates occupancy.
- [The binding](../prototypes/milestones/native_leader.py) owns one buffer
  per trial. It refreshes rows after admissions and updates them after
  individual reservations, moves and departures. A later query in the
  same step sees earlier changes. Rust returns a row index or −1. Python
  translates that answer back into the existing vehicle object. No index
  or pointer becomes a simulation ID.

The rest of this simulation still runs in Python. The
[Python buffer adapter](../prototypes/milestones/native_leader.rs) and
the [standalone reader](native-inputs.md) share the safe search module.
Native lab still builds the adapter without any third-party crates.

## What is compared

[The audit](../prototypes/milestones/native_study.py) runs the default
Python study, the Python rule behind the new interface and the Rust rule.
It compares the ordered inputs identifying each query and its result in
all four policies. For driver #0's solo run it also captures the positions
and lane memberships at query time. This distinction matters during the
merge, when positions can change within a step.

The three studies MUST produce byte-identical committed JSON at every
step. A genuine difference retains the first pair of conflicting records
in the shared `scaling-differences` evidence directory.
The report identifies the step and differing field. Timings, run IDs,
camera controls and compiler details stay outside the committed data.

**Inject mismatch** adds one map unit to a private copy of a position at
step 190. The checker finds `state.sample.solo.vehicles[0].x` changing
from 293.8771665 to 294.8771665. Neither original changes. Another
regression test deliberately alters a raw input by approximately
10⁻¹² map units. The rounded records still match, but the query evidence
exposes the difference.

For future portable fixtures, consider scaled integers only for fields
with an agreed resolution. For example, 2938771665 at a scale of 10⁻⁷
represents 293.8771665 map units. Specify the unit, exponent, signed
range, rounding rule and overflow behavior in the schema. Retain exact
input diagnostics when differences below that resolution matter.
This experiment keeps the accepted recording format.

## Timing protocol

Recorded with [the initial leader lookup](https://github.com/SixbucksSolutions/citiesspire/commit/aa6037be7eaec15342c332716d82bffdb7288b4e)
on Windows x86-64, Intel Core i7-13700H, Python 3.15.2 and
`rustc 1.100.1` (20ddd0171, LLVM 23.1.5, x86_64-pc-windows-msvc).
Rust edition 2024, `cdylib`, optimization level 3, no fast-math option.

[The benchmark](../prototypes/milestones/native_lab.py) warms up each
implementation once, then alternates which runs first. Each timed sample
constructs one complete simulation study across four policies. The
Python path uses the original lookup. Rust timings include maintaining
the native copy and crossing the language boundary. Compilation, the
profiler, query recording, drawing, JSON serialization and verification
are outside the clock. Every timed run MUST reproduce the same inputs,
frames and outcomes. The CLI also reports raw samples in nanoseconds.

| Pair | Python (ms) | Rust lookup (ms) |
| ---: | ---: | ---: |
| 1 | 355.98 | 312.02 |
| 2 | 349.15 | 330.65 |
| 3 | 336.38 | 325.20 |
| 4 | 358.33 | 323.32 |
| 5 | 361.27 | 320.92 |
| 6 | 351.51 | 310.67 |
| 7 | 373.44 | 322.96 |
| 8 | 357.64 | 323.11 |
| 9 | 365.18 | 313.08 |
| 10 | 348.77 | 366.38 |
| **Median** | **356.81** | **323.03** |

Timing varies with background load. The separate backend commands produced
the same SHA-256 for the newline-terminated canonical stream,
`4308cedb64f55d70795e79f67f7cdcb77b88cfe18fea4fdcb3372457ecc72161`.
The comparison checks bytes directly. The hash is provided for repeat runs.
