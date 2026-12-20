# Can an ECS keep our traffic simulation deterministic?

**All four storage layouts passed this bounded replay test.** The most
useful failure happened when we deliberately awarded one vacancy to
the first claimant visited. Reversing creation order reversed the winner
in every store. With an explicit stable tie-break, the same claimant
won every time. Even a plain vector can leak insertion order into gameplay.

See [the neutral brief](0103-brief.md), [protocol](0103-protocol.md),
[trial data](0103-trials.csv), [study source](../../crates/state-study/src/main.rs)
and [accepted MVP decision](../adr/0006-live-traffic-state.md). This is a
synthetic workload for comparing storage, separate from the accepted
[bridge merge](../native-merge.md) and [worker handoff](../worker-handoff.md).

## Run the demo

Use stable Rust, Python 3.15 and a terminal in the repository root.
On a new checkout, fetch the locked workspace dependencies first.

```powershell
cargo fetch --locked
python -B prototypes/milestones/state_study.py
```

The first table prints two winners for each policy, first after inserting
A then B and again after inserting B then A. Check the stable column.
The next tables show both ways of accessing the same traffic model.

To force failure, use a fresh evidence directory. The second command
should exit with status 1 and print the location of the first mismatched
pair. The injected loss of a second lane at step 9 changes byte offset
942 in this build. Compare the two JSON lines there. Files are created
exclusively. Reusing a path cannot erase an earlier mismatch.

```powershell
cargo run --release --frozen -p state-study -- --prove target/proof-v001
cargo run --release --frozen -p state-study -- --inject target/fault-v001
```

## What we measured

A 13th Gen Intel Core i7-13700H with 14 cores, 20 logical processors and
about 64 GiB of RAM ran the release builds on Windows. We used Rust
1.100.1, Python 3.15.2, hecs 0.11.4 and bevy_ecs 0.20.1 with only its
`std` feature enabled directly. The Rust program does the work. Python
starts fresh processes in rotating order and reads peak working set after
each process exits. Each backend runs both access modes in alternating
order. Worker counts vary in the correctness checks. Timed simulation
uses **one worker** to isolate storage. All measurements are local
observations, with no claim about other CPUs or parallel scaling.

The dense trial updates 65,536 active vehicles for 200 steps in eight
fresh processes per layout. Medians in milliseconds. Square brackets show the min and
max over those eight runs. The tail column is the median of each run's
99th percentile single-step latency.

| Layout | Bulk run [range] | Keyed run | Bulk p99 step | Position sweep | Change and query freight |
| --- | ---: | ---: | ---: | ---: | ---: |
| Rust records | 344 [330–357] | 358 | 2.24 | 15.6 | 19.3 |
| Rust columns | 389 [376–403] | 386 | 2.50 | 12.8 | 12.5 |
| hecs | 408 [396–417] | 600 | 2.79 | 13.4 | 40.4 |
| Bevy tables | 428 [412–433] | 594 | 2.89 | 20.9 | 45.4 |

- **Bulk** gathers the active rows into reusable scratch records, updates
  them, then scatters results using native iteration. **Keyed** performs
  individual reads and writes through a dense slot map. Both include
  ordering and lifecycle work. They use the same staged motion kernel.
  The experiment cannot rank a fully in-place kernel, a library scheduler
  or a different partitioning strategy.
- **Position sweep** uses each native layout directly for 200 independent
  updates. Columns and hecs beat records here. This explains the appeal
  of an ECS for bulk work even though the traffic result went the other way.
- **Freight** changes an optional component on one sixteenth of the cars
  per step and queries all matches. Rust scans preallocated optional
  values. The ECS adapters change component membership. Both are valid
  choices with different costs. A second build put only Bevy freight
  in a sparse set. Its median at this size was 44.2 ms over four trials.
  The smaller mixed case fell from 2.56 to 2.04 ms. Compare within each
  build before attributing changes to a single option.
- Review found that our preliminary gather requested mutable access even
  for reads. We moved gather and capture to read-only queries in every
  layout, kept alternating keyed and bulk order, and reran the full matrix.
  The preliminary bulk medians for records and hecs were 394 and 404 ms.
  The movement in the baseline makes precise speed ratios poor forecasts.
- Checkpoint capture and JSON encoding took 18.4, 18.6, 19.0 and 19.0 ms
  respectively in table order. In-memory decode and reconstruction took
  22.7, 22.1, 25.8 and 27.3 ms. Process peaks during this comparison include
  scratch, multiple temporary images and validation. They are unsuitable
  for estimating steady-state traffic memory.

### Active and passive records

With 4,096 active vehicles, median bulk times over 200 steps were
26.0 / 28.6 / 29.1 / 30.1 ms in the same order. With another 131,072
passive records, times were 25.7 / 28.3 / 29.0 / 30.0 ms. All four
layouts skip passive entities when moving cars. No workday concurrency
is inferred from the daily 231,000 trip target.

We ran a **separate residency probe** with 4,096 active cars, 3,746,928
resident rows and 1,248,976 building rows. This totals five million records.
Each process touched the passive data and ran the sweep and freight tests.
It skipped traffic, serialization and comparison images. Four trials each.

| Layout | Median peak working set (MiB) | Median build (ms) |
| --- | ---: | ---: |
| Rust records | 197.7 | 73.2 |
| Rust columns | 197.7 | 73.5 |
| hecs | 268.5 | 167.6 |
| Bevy | 522.1 | 300.7 |

The passive payloads are 32 and 48 bytes. The two plain stores use
vectors without equivalent passive lookup and lifecycle services.
The ECS worlds also maintain entity metadata. This comparison does
not include production UUID maps, histories, routes, assets or indexes.
It cannot predict the RAM needed by a real city or five million cars.

## What replay actually proved

- The small case uses 193 active slots, 127 passive records and 96 steps.
  Compare all four stores against a canonical reference with four execution
  variants per store. Rebuild each store from the reference's step 9
  checkpoint and check the remaining 87 steps. This gives
  `4 × (4 × 96 + 87) = 1,884` exact JSON comparisons in each build.
- Inputs include reversed insertion, handle reuse, a partial last corridor,
  changes of component membership and 1, 2, 3 or 4 workers. Only independent
  groups run concurrently. Resume reconstructs a new world in the same
  process. A generation and slot identify a synthetic incarnation. No
  engine save format or new public identity scheme is introduced.
- The timed runs check final keyed and bulk JSON against each other and
  compare a BLAKE2s digest of the sweep/churn ledger and final JSON across
  stores. The dense run recorded 116,779 exits and replacements, 610,962
  change starts and 600,643 releases. These are fixed-population runs with
  active maneuvers remaining at cutoff. The residency probe checks population
  counts and a scalar ledger only.
- The model uses permanent groups of up to 32 slots, two lanes, integer
  motion, a periodic gate, front-first reservations and distance-based
  release. It measures within-group sorting. It **does not** measure
  dynamic grouping across roads, full graph routing, arbitrary extension
  code, merge contention across workers or durable recovery. Vehicle slots
  never leave their group. Cold rows have no evolving relationships.
  The shared kernel provides controlled comparisons. Independent tests
  also check clearance, retirement, stale keys and checkpoint integrity.

## Reproduce the matrix

Use new output paths. Compare per-trial observations in the CSV with
the JSON files produced below. `traffic_us` is bulk elapsed time.
The sparse build changes only the Bevy freight component's storage.
The runner treats unsupported peak-memory platforms as unavailable.

```powershell
cargo build --frozen --release -p state-study
python -B prototypes/milestones/state_study.py --trials 8 --case 4096 0 200 --case 4096 131072 200 --case 65536 0 200 --output target/table.json
python -B prototypes/milestones/state_study.py --resident --trials 4 --case 4096 4995904 200 --output target/resident.json
cargo build --frozen --release -p state-study --features sparse-freight
python -B prototypes/milestones/state_study.py --executable target/release/state-study.exe --trials 4 --case 4096 131072 200 --case 65536 0 200 --output target/sparse.json
```

The [dependency inventory](../../crates/state-study/THIRD_PARTY_NOTICES.txt)
covers the locked registry graph conservatively. The existing engine
does not depend on either ECS crate. Keep the notices with any distribution
of the study.
