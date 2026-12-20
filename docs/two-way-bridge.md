# Follow traffic across both bridge decks

The [two-way demo](../prototypes/milestones/README.md#follow-a-westbound-truck)
runs 22 cars and two trucks through the same schematic corridor in opposite
directions. At step 425, both trucks overlap on the horizontal map axis
while changing from lane 4 to lane 3. They can both occupy those rows because
each deck has its own lane identities.

## What changes when the west exit closes?

The [gate test](../prototypes/milestones/test_twoway_study.py) runs the
same demand twice. In the first case, the San Francisco gate stays shut
until step 800. In the second it starts open.

| Measurement at seed 42 | Delayed opening | Open throughout |
| --- | ---: | ---: |
| West truck 101 clears the exit | 967 | 856 |
| East truck 1 clears the exit | 856 | 856 |
| Last trip finishes | 977 | 866 |

Truck 101 finishes 111 movement steps later with the gate shut. The
entire eastbound motion history and trip outcomes stay identical.
At step 740 in the delayed case, 12 westbound vehicles are queued.
Eight eastbound trips have finished and four are moving. The queue
count includes vehicles waiting to enter as well as stopped vehicles.
Queued trips count once toward unfinished demand.

## Corridor contract

- The [engine](../prototypes/milestones/twoway_flow.py) uses the
  [shore inventory](shore-inventory.md) for all ten through lanes.
  Each lane has a stable identifier and endpoints on both shores.
  The eight estimated ramp attachments retain the inventory movement
  and road IDs, direction, shore, station and evidence. No surface
  crossing connects to the deck. The attachments expose the places to
  connect ramps in #0066 and #0067. These trips use through lanes only.
- The westbound group (L_W1–L_W5) appears above the eastbound group
  (L_E1–L_E5). Both retain inventory order D1 to D5. Station increases
  from San Francisco (0) to Oakland (1500). The same deck edges at
  380 and 1280 bound both directions. A vehicle front advances in its
  own travel direction. A westbound front therefore has decreasing
  station. A body spanning a seam retains both lane sections until
  its rear clears. Only rear clearance at the far end finishes a trip.
- Both trucks have a prescribed D3 destination. Starting at local
  distance 710, each requests an adjacent lane change. The shared
  [motion rules](../prototypes/milestones/choice_flow.py) check the
  gap, keep both lanes occupied through clearance and limit speeds
  behind other vehicles. The SF gate is at station 240.
- The two carriageways have no shared conflict point. Each runs a
  separate lane index and vehicle queue. The model can compute the
  directions independently, then commit their states at the same
  movement step in east, west order. A finished direction retains its
  totals and emits no more trips or exit events. One tick has 12 steps.
  Vehicle IDs use the seed, direction and local slot. Camera, speed,
  worker execution order and wall time stay out of the turn stream.

## Check the recording

Use Python 3.15 and stable Rust from the repository root. Choose an
unused path for the reference file.

```powershell
python -B prototypes/milestones/twoway_study.py --turns "$env:TEMP\bridge-0065.jsonl"
python -B prototypes/milestones/twoway_study.py --check "$env:TEMP\bridge-0065.jsonl" --inject
```

The [study](../prototypes/milestones/twoway_study.py) compares the serial
Python reference with two worker tasks submitted in reverse order, each
with its own Rust leader lookup. Python advances the vehicles in both
cases. At seed 42, all 978 records including step zero and all 15,639
leader queries match. Injection flips the west truck's direction in a
private copy at step 425. The first mismatch identifies the direction
field and retains the differing records. **Check replay** compares the
window's saved turns with a fresh reference.

This is a deterministic test of direction, reservations and accounting
for #0056. Distances, gate timing, truck access and demand are synthetic.
The test gives no estimate of real bridge capacity, thread speedup or
throughput for a 231,000-trip workday.
