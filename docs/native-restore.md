# Resume in the middle of a lane change

A [Bay Bridge workday](iterations.md#bay-bridge-workday-at-full-resolution)
should survive closing the simulator. At step 418 of the [bounded
crossing](native-corridor.md), truck 101 occupies W4 and W3 on both
sides of a section boundary. Losing any of its four reservations could
let another driver use space the truck still occupies.

The native save process stops immediately after that step. A fresh Rust
process resumes at 419 using just the checkpoint. All 716 remaining
turns match uninterrupted execution, down to the final LF byte.
The test covers the 26 synthetic trips from #0091 at seed 42.
It does not establish full-day performance or crash durability.

## Run without Python

Run from the repository root with stable Rust and the locked crates.
The output directory must be new. The command launches separate native
processes and retains the comparison evidence.

```powershell
cargo build --release --frozen -p traffic-case
$exe = Resolve-Path .\target\release\traffic-case.exe
$out = Join-Path $env:TEMP ("restore-" + [guid]::NewGuid())
& $exe --restore-check $out
Get-Content (Join-Path $out 'summary.json')
```

| File | What it contains |
| --- | --- |
| `uninterrupted.jsonl` | Two workers, 1,135 [canonical v2](turn-contract.md) turns numbered 0 through 1,134 |
| `checkpoint.json` | Live state after step 418, before any later movement |
| `resumed.jsonl` | A fresh process, steps 419 through 1,134, 3,635,322 bytes |
| `delayed.jsonl` | Same checkpoint with Oakland release postponed from 980 to 981 |
| `summary.json` | The clean comparison and the first difference for the one-command change |

To run the stages independently, use a byte-preserving shell such as
PowerShell 7.4 or newer. The resume command accepts no reference file.

```powershell
$dir = New-Item -ItemType Directory -Path (Join-Path $env:TEMP ([guid]::NewGuid()))
$save = Join-Path $dir.FullName 'checkpoint.json'
$tail = Join-Path $dir.FullName 'tail.jsonl'
& $exe --save-corridor 418 $save
& $exe --resume-corridor $save > $tail
& $exe --compare-suffix (Join-Path $out 'uninterrupted.jsonl') $tail 419 1134 (Join-Path $dir.FullName 'check')
```

The last two numbers are the inclusive first and last steps of the
reference interval. The [comparator](../crates/traffic-case/src/stream_compare.rs)
validates the skipped prefix's framing and clock, then reads bounded
lines from both files. It checks their original bytes in order. Its
record number is one-based within the resumed portion. Step numbers
remain absolute. Short and extra suffixes fail. A mismatch exits nonzero
and saves both records and a summary in a new difference directory.
The combined command expects and checks the deliberate difference.

## What changes at 980

With `--delay-gate`, the simulator changes one outstanding command
after restore. Both runs agree through 979, or 561 resumed records.
At 980, resumed record 562, the first differing field is
`state.sample.counts.queued`. Three vehicles remain queued with the
original release and six with the delay. Car 0 advances at 0.12 map
units per step in the original. Its speed is zero in the delayed run.
The simulation finishes at step 1,135 in the delayed case. The
comparator stops at the first mismatch.

[The viewer](../prototypes/milestones/README.md#resume-the-native-corridor)
shows the original prefix through 418 followed by the actual resumed
turns. **Delay gate** previews the retained first differing pair.
The preview leaves the clean recording and checkpoint unchanged.
**Check replay** verifies the whole window recording against a fresh
two-worker run, then starts Rust from the sibling `.checkpoint.json`
and checks the resumed bytes against the saved turns. The Python
adapter is optional. The native commands own movement, recovery and
the comparison.

## What the save preserves

The [private checkpoint](../crates/traffic-case/src/merge/corridor/recovery.rs)
is a single canonical JSON line with its own schema and a SHA-256
checksum of the state. It binds the fixed model, layout, seed, ordered
gate commands and the creation manifest. There are no future poses
or recorded traffic turns inside it. The scenario has no ongoing
random draws after setup. Static rules and geometry come from the
matching build.

- The two approaches and four independent probe paths each stop at
  the same commit. The [motion records](../crates/traffic-case/src/merge/motion/checkpoint.rs)
  retain admission order, queued slots, change origins, targets,
  braking and yield history. Binary64 values use 16 hexadecimal digits
  so display rounding cannot alter a later decision.
- Creation IDs and times stay attached to each citizen and vehicle.
  The save also includes section claims, receiver occupancy, wait
  totals and completed trips. The loader reconstructs derived claims
  and validates them against the saved relationships.
- The loader rejects a malformed or incompatible save before advancing.
  A checksum detects accidental changes. It does not authenticate
  arbitrary input. An already released gate cannot be delayed retroactively.
  Timing, process and worker identifiers, playback speed and camera state
  do not enter the save or the committed turns.

The clean suffix also matched the independent #0091 reference. An
isolated Linux process loaded the Windows save and reproduced both the
clean and delayed outputs byte for byte. These results apply to the
tested model and builds. The command writes new files and refuses to
replace existing ones. Automatic recovery from interrupted writes and
a full durability policy remain outside this experiment.
