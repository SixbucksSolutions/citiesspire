# A day of departures from the Rust clock

For a [Bay Bridge workday](iterations.md#bay-bridge-workday-at-full-resolution),
a comparison of lane rules needs the same people leaving at the same
times. The Rust workday scenario can generate all 231,000 trips or
[load a complete external plan](independent-traffic.md#bridge-compatibility-and-migration)
for the full-day run.
A trip requested at 04:01 can still be waiting to enter at 04:05.
This test ends at the request and makes no claim about travel times,
active traffic, capacity or simulation speed.

[Open the viewer](../prototypes/milestones/README.md#inspect-native-departures)
or generate the requests directly. Run from the repository root.

```powershell
cargo build --release --frozen -p traffic-case
.\target\release\traffic-case.exe --workday 1 --seed 42
.\target\release\traffic-case.exe --workday 2 --seed 42
```

Each command streams 231,000 UTF-8 JSON lines to standard output. Pipe
to a byte-preserving consumer to avoid printing the whole day. For an
automatic three-way comparison and a short report, use
`python -B prototypes/milestones/native_demand_study.py --seed 42`.
Python 3.15 supplies the independent reference for this check. The
Rust executable runs without it.

## What to expect

| Departure period | Westbound | Eastbound |
| --- | ---: | ---: |
| 04:00–10:00 | 43,277 | 26,705 |
| 13:00–19:00 | 37,115 | 46,108 |
| Midnight to midnight | 117,000 | 114,000 |

Hours start at the displayed time and exclude the ending instant.
The morning westbound peak is 9,368 requests from 04:00 to 05:00.
The eastbound peak is 8,542 from 13:00 to 14:00. The [Caltrans
observations](bay-workday.md#what-caltrans-measured) come from different
days. The other hourly weights are synthetic. Of 231,000 requests,
225,040 are cars and 5,960 are trucks. The trucks split 3,019 west
and 2,941 east.

## Stable records

The [workday adapter](../crates/traffic-case/src/workday/source.rs)
uses the same fixed inputs as the [approved Python generator](../prototypes/milestones/day_demand.py).
Integer largest remainders allocate the totals. Earlier hours win ties.
The [legacy scheduler](../crates/citiesspire-traffic-demand/src/sequential.rs)
uses separate draws to choose seconds within the hour and the unique
truck slots. The implementation matches the Python 3.15 selection rule
for these two large populations. Recheck that rule before changing the
population size or truck share. Seeds are integers from −9,007,199,254,740,991
through 9,007,199,254,740,991. The default is 42.

[One worker](../crates/traffic-case/src/workday.rs) generates both
directions locally. With two, the second worker delivers eastbound
proposals through a rendezvous channel. The engine retains the truck
slots and processes bounded batches of proposals by minute, with a
lookahead for each source. It commits each request at its scheduled
second. Equal seconds sort west before east, then by directional slot.
Worker identity and completion order never enter the output.

- Each line gives `second`, `direction`, zero-based `slot`, `class`,
  `vehicle` and `driver`. Each creation contains an ID, type,
  `created_tick` equal to the requested second and `created_substep` zero.
- The vehicle preserves the #0051 key of direction and slot in the
  `bay-workday` world. The `driver` field records who drives this trip.
  Its entity type is `citizen`, with a `citizen_` ID that belongs to
  the [person across travel modes](simulation.md#entity-identity-and-recording-time).
  This fixture creates one citizen per request with the same directional
  key as the vehicle. It does not simulate parking or repeat journeys.
  The [Python adapter](../prototypes/milestones/native_demand_reference.py)
  checks the same identity rule independently.
- The reference adapter keeps the original directional request tuples.
  It merges them into a stream. Rust does not read either tuple.

## Evidence and replay

The [external comparison](../prototypes/milestones/native_demand_study.py)
compares every byte of every line across the three streams, including
line endings. It retains the first mismatched pair, including an empty
side if a stream ended early. It also checks all 48 hourly totals.

The viewer keeps 289 snapshots including midnight. Each covers all
departures before its cutoff. It contains directional counts, the latest
car and truck on each side, and a cumulative SHA-256 digest of request
bytes. Switching the inspected trip leaves the recording unchanged.
**Check replay** regenerates both Rust streams and the reference,
repeats the full comparison and compares the saved snapshot bytes. Use
`--check PATH` on the Python command with the window's saved turns file
for the same check without Tk.

New snapshots declare `driver_type` as `citizen` in their setup inputs.
Changing the creation type also changes the derived UUID. For recordings
with the original setup, the verifier reconstructs the old `driver_`
records after checking the new streams. It compares all original bytes
and leaves the saved file untouched.

Seeds 42 and −7 matched across one and two workers on Windows and
in a Linux environment with only the native executable mounted. The
two extreme supported seeds also matched Python on Windows. These
checks cover the tested schedules and inputs. For code and data
attribution see [workday credits](../CREDITS.md#native-workday-generator).
