# What does recording cost the traffic loop?

On the [26-trip commute](native-commute.md), adding a controlled delay
to disk output raised the median synchronous loop time to **804.34 ms**.
With a queued writer, the loop finished in **174.55 ms**. The file
still took **622.74 ms** from recorder start through writer shutdown.
The improvement is the time returned to traffic while storage catches up.

Every successful recording contained the same 1,135 JSON lines
(5,669,878 bytes). A controlled write failure left exactly the first
419 complete lines. All 26 trips still finished and the complete stream
generated in memory matched the reference digest. A recording with
716 missing lines cannot be used as a complete replay.

## Reproduce it

Build the locked Rust release. Run from the repository root with
PowerShell. Each check requires a new directory.

```powershell
cargo build --release --frozen -p traffic-case
$case = Join-Path $env:TEMP ("trace-" + [guid]::NewGuid())
./target/release/traffic-case.exe --trace-check 1 $case | Out-Null
if ($LASTEXITCODE) { throw "Check failed" }
python -B prototypes/milestones/native_trace_demo.py "$case"
```

The [optional viewer](../prototypes/milestones/README.md#compare-trace-costs)
runs after the native process exits. Use `2` for two traffic workers.
The queue uses one additional writer thread. A separate two-worker
run of the static release in isolated Linux also passed. Both original
commute worker schedules and both cross-worker restores still matched.

## Measurements

Five consecutive checks on Windows, Intel Core i7-13700H, Rust 1.100.1
release, one traffic worker. Each check starts a fresh process and runs
the same cases in fixed order at seed 42. Each case starts from fresh
traffic state. The slow cases pause the writer for 8 ms before the first
line and every 16 lines thereafter. Actual waits depend on scheduling.
This stresses recording under controlled delays. Device throughput will vary.

| Storage | Native | Encode | Audit | Enqueue | Write | Loop | Drain | Flush | Total |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Off | 171.26 | — | — | — | — | 190.35 | — | — | 190.35 |
| Normal, synchronous | 153.58 | 7.50 | 2.55 | — | 7.26 | 184.57 | — | 7.93 | 192.08 |
| Normal, queued | 153.39 | 7.54 | 2.52 | 2.56 | 9.95 | 178.79 | 0.20 | 7.77 | 189.20 |
| Slow, synchronous | 173.05 | 8.72 | 2.76 | — | 605.44 | 804.34 | — | 9.37 | 818.26 |
| Slow, queued | 149.70 | 8.85 | 2.55 | 0.31 | 609.74 | 174.55 | 441.94 | 10.34 | 622.74 |
| Write failure | 155.73 | 7.63 | 2.50 | 1.15 | 4.27 | 180.10 | 0.01 | — | 180.15 |

Under delayed storage the queue peaked at 831 lines and 5.37 MiB of
charged buffer capacity across the five runs. These peaks can occur at
different steps. The failure row reports a partial file.

Each time is a separate median in milliseconds across the five checks.
Peak queue values are maxima across all five. See [all trials](studies/0115-trace.csv)
for the raw nanoseconds, output counts, queue charge and slowest ticks.
Normal-disk differences can be small or sensitive to run order, OS
buffering and scheduling. The workload takes only 95 city ticks,
including a final seven-step partial tick. Remeasure on concentrated
morning demand before drawing conclusions about the full day.

- **Native** sums intervals from dispatch through in-memory commit,
  including the slowest worker, reservations, ordered decisions and
  the committed in-memory turn. It ends before the recording callback.
- **Encode** constructs an owned LF-terminated UTF-8 line. **Audit**
  measures the extra digest computation in the comparison only.
  **Enqueue** hands the buffer to the writer. All three use the
  foreground thread outside the native timer.
- **Write** measures time spent by the sink, including injected delay.
  It overlaps other work in queued runs. **Loop** measures the actual
  time from starting the commute until the producer stops. It includes
  initialization, scheduling, recording work on the traffic thread,
  callbacks and teardown. Synchronous writes extend this interval.
- **Drain** measures the remaining wait and join after the loop, minus
  **Flush**. Flush calls the sink flush and requests file data sync.
  **Total** runs from recorder setup through writer shutdown. It
  excludes opening the destination, subsequent verification, summary
  reporting and the viewer. Adding overlapping times double counts work.
- `tick_ns` groups the native intervals by twelve movement steps.
  `producer_tick_ns` measures elapsed foreground time through each
  group’s last submission, including setup in the first group. The
  last group is short. Neither group series includes the final drain.

## Completion, failure and capacity

The [commute](../crates/traffic-case/src/commute.rs) now uses the
[bounded FIFO](../crates/traffic-case/src/trace_queue.rs) by default
for new turn files. A single producer hands off immutable bytes in
commit order. The accounting lock never covers storage calls. The
writer can write concurrently but waits for the finish marker before
its final flush. The caller joins it before reporting success.
Python playtest notices use their existing independent live path.

At most 4,096 lines and 16 MiB of owned line-buffer capacity can be
outstanding, including any line currently being written. Either limit
can bind first. The measurement counts allocated vector capacity.
Channel bookkeeping, the current encoder allocation, thread stacks
and OS caches are separate. On write failure the outstanding charge
covers the unconfirmed suffix until shutdown. It can exceed live
allocations after the writer drops those buffers.

If a line cannot fit, the recorder closes admission, drains the
accepted prefix and reports overflow. Simulation continues. A write
failure, incomplete write, failed flush or writer panic also invalidates
the recording. Only complete lines count as written. A real I/O error
may leave a partial last line. A permanently stalled filesystem can
still delay shutdown. This test makes no power-loss recovery guarantee.

For [#0056](iterations.md#bay-bridge-workday-at-full-resolution), use a
bounded queue throughout the workday. Do not accumulate an entire day in
memory. Track the high-water mark, sustained lag, first error and final
flush. If a required recording is incomplete, preserve it for diagnosis,
correct the storage constraint and rerun before accepting replay results.
The [full-day run](full-day.md) tests this policy with smaller lines and a separate line limit.

## Check the files

The [native study](../crates/traffic-case/src/trace.rs) runs a control
with recording off, then `sync`, `queued`, `sync_slow`, `slow` and
`failed`. It checks active and completed counts at every step against
the control. For every recording attempt it checks the full generated
byte digest against the accepted commute. It compares each successful
file directly against the synchronous recording in order and preserves
the first mismatch. These comparisons use the existing replay format
without host, clock or queue data.

The failure case rejects the line for step 419, counting from zero.
The checks expect a write error and a byte-identical 2,034,556-byte
prefix. In `summary.json`, the outer `passed` says all expected outcomes
were observed. The failed recording still has `complete: false` and a
write error. To exercise this exit status separately, run
`traffic-case --trace-run failed 1 NEW_FILE`. The single run returns
nonzero even though traffic finished. Each movement sample contains
native, encoding and enqueue nanoseconds, outstanding lines and capacity
in bytes, successful writes, observed failure, active vehicles and
completed trips. A failure can first become visible during the drain.
