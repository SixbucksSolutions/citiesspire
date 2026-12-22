# Long replay with bounded memory

> The key words "MUST", "MUST NOT", "REQUIRED", "SHALL", "SHALL NOT", "SHOULD", "SHOULD NOT", "RECOMMENDED", "NOT RECOMMENDED", "MAY", and "OPTIONAL" in this document are to be interpreted as described in [BCP 14](https://www.rfc-editor.org/bcp/bcp14) [[RFC2119](https://www.rfc-editor.org/info/rfc2119/)] [[RFC8174](https://www.rfc-editor.org/info/rfc8174/)] when, and only when, they appear in all capitals, as shown here.

Can we catch a one-step traffic change near the end of a long replay
without keeping every previous frame? For the [Bay Bridge workday](iterations.md#bay-bridge-workday-at-full-resolution),
the test needs to identify the driver and the first changed step even
when most of a run is identical.

## Result at seed 42

| Measurement | Short run | Double run |
| --- | ---: | ---: |
| Demand waves | 16 | 32 |
| Trips per simulation | 160 | 320 |
| Matching steps, one worker vs two | 7,680 | 15,360 |
| Bytes compared per stream, including LF | 15,547,467 | 31,155,333 |
| Median process peak working set | 5.55 MiB | 5.68 MiB |
| Range of process peaks | 5.50–5.62 MiB | 5.56–5.76 MiB |
| Saved preview steps | 9 | 9 |
| Preview bytes | 18,970 | 19,039 |
| Native manifest bytes | 739 | 741 |

Both clean runs finished all trips. The comparison checked **every
turn byte**, including line endings. Only nine steps were saved for
the viewer. This experiment bounds retained history as time increases.
The peak also depends on how many drivers are active and on the size of
each turn. Ten vehicles per wave do not characterize a full commute.

### Change one input

The reference gate opens at movement step 230 in each wave. The
candidate changes only the eastbound opening in the final wave from 230
to 231. The two runs agree through global step 15,109.
At **step 15,110** (record 15,111, city tick 1,259, substep 2), the
reference queue starts moving while five vehicles stay stopped in the
other run. The first differing field is
`state.sample.east.counts.queued`, with values 0 and 5. The first car's
speed is 0.1033202 versus 0 map units per step. For example, car 0
retains ID `vehicle_5faa779a-1fa3-40ea-aeb5-47fc9c358b0c` in both records.

The comparator stops there. The prefix matches, the pair differs, and
the tail is unchecked. Both raw lines, the first field, byte offset,
vehicle attribute, affected IDs and values are retained. A separate
test drives the complete changed plan with both worker counts to
distinguish the gate effect from worker scheduling.

## Workload and comparison

- [Native producer](../crates/traffic-case/src/merge/stream.rs) runs the
  [passing approach](native-weave.md) independently in each direction.
  Every wave covers 480 movement steps, including the empty tail after
  rear clearance. The next wave starts fresh only after both roads drain.
  The simulation assigns new IDs from the seed, wave, direction and slot.
- One worker advances east then west. The second simulation launches
  west then east on two workers, preserving east then west in each
  committed observation. Directions have separate state. This experiment
  does not transfer ownership or measure speedup.
- [Motion](../crates/traffic-case/src/merge/motion.rs) advances one
  step at a time. Each direction can queue one result. Each complete
  stream can queue one encoded turn. Producers wait for space and stop
  if their reader goes away. The comparator holds the current pair,
  counters and fixed-size evidence. The preview retains up to nine
  reference records. No history is indexed by tick in the native run.
- [Comparison](../crates/traffic-case/src/stream_compare.rs) checks
  equality directly. Matching rows MUST have the expected v2 header,
  position, JSON syntax and LF framing. Success also requires the correct
  number of rows and simultaneous end. The caller supplies trusted native
  turns. This is not a general schema validator for arbitrary files.
- The [native command](../crates/traffic-case/src/replay.rs) reads
  strictly bounded inputs. The manifest records both plans, worker
  counts, engine version, turn schema, wave length and comparison.
  Future gate commands stay in these inputs until they affect motion.
  Each turn's `tick` is the zero-based movement step, following the
  passing demo. The explicit `city_tick` and `created_tick` use groups
  of 12 movement steps. Arrival records carry the creation substep.
- The [window](../prototypes/milestones/stream_demo.py) selects real
  steps from native output. Before a difference, both panels use the
  already matched bytes. At a difference they use the two saved records.
  The short and double cases keep nine steps each. The delayed case
  stops at the fifth. **Check replay** reruns both simulations from the
  recorded plans and checks the window's saved preview against new
  observations. A reproduced mismatch stays a mismatch.

## Measurements

Five fresh Windows release processes per clean length on a 13th Gen
Intel Core i7-13700H (14 cores, 20 logical processors). Runs alternated
which length went first. The Windows process high-water mark includes
startup, both producers, the comparator and native evidence output.
The Python launcher, compilation and Tk viewer are outside it. On
Linux the measurement uses VmHWM when available. Unavailable readings
remain unavailable.

| Median elapsed time | Short run | Double run |
| --- | ---: | ---: |
| Reference production and projection | 352.27 ms | 692.98 ms |
| Reference JSON encoding | 29.93 ms | 60.41 ms |
| Exact byte equality | 1.56 ms | 3.11 ms |
| Matching record validation | 17.90 ms | 36.19 ms |
| Complete comparison process | 422.27 ms | 812.20 ms |

Intervals overlap across threads and include timer overhead. Do not sum
the medians. Production includes constructing the observation and excludes
waiting to send an encoded row. Byte equality excludes validation,
producer work and writing evidence. The final row includes subprocess
startup, synchronization and output. These numbers describe this
replay harness. Measuring simulation through commit separately from
trace storage is still #0115.

Windows one-worker output matched isolated Linux two-worker output
for all 15,360 steps under each corresponding command. Python 3.15
tests independently compare the simulated positions, speeds, lane
reservations, queues and events for both gate times in a small wave.

## Reproduce

Use stable Rust with the locked crates available. From the repository
root, run the [interactive walkthrough](../prototypes/milestones/README.md#compare-long-replays)
or the headless study.

```powershell
python -B prototypes/milestones/stream_demo.py --seed 42
python -B prototypes/milestones/stream_study.py --seed 42 --waves 16
```

The study creates a unique directory under the local CitiesSpire
`stream-replay` directory, or under `--directory`. Its JSON result
reports the directory. The three input files are `short.json`,
`double.json` and `delayed.json`. Each case has `manifest.json` and
`preview.jsonl`. The delayed case also has a unique difference directory
with `expected.jsonl`, `actual.jsonl` and `summary.json`. The top-level
`study.json` records the executable fingerprint and measurements separately
from simulation turns. To check the viewer's sparse turn file, use the
same seed and wave count and pass `--mode short|double|delayed --check FILE`.

For native-only replay, the double-plan input is exactly

```json
{"model":"stream-replay-v1","seed":42,"waves":32,"gate":{"direction":"east","wave":31,"open_step":230}}
```

Use UTF-8 without a BOM. The gate wave index is zero-based. Use an
unused output directory name each time. In the directory holding the
plans, with the release binary on PATH, run

```powershell
traffic-case double.json --replay double.json clean-result
traffic-case double.json --replay delayed.json changed-result
```

The first command exits successfully on full agreement. The second
intentionally exits nonzero after saving the mismatch. The study wrapper
checks that expected failure as a negative control. To emit every
canonical line to a binary consumer, use `traffic-case double.json --stream 1`
or `--stream 2`. Full export is optional and outside the memory experiment.
