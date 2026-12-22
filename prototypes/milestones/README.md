# Traffic and milestone prototypes

> The key words "MUST", "MUST NOT", "REQUIRED", "SHALL", "SHALL NOT", "SHOULD", "SHOULD NOT", "RECOMMENDED", "NOT RECOMMENDED", "MAY", and "OPTIONAL" in this document are to be interpreted as described in [BCP 14](https://www.rfc-editor.org/bcp/bcp14) [[RFC2119](https://www.rfc-editor.org/info/rfc2119/)] [[RFC8174](https://www.rfc-editor.org/info/rfc8174/)] when, and only when, they appear in all capitals, as shown here.

Use Python 3.15 or newer with Tkinter for native windows. Run commands below
from the repository root. Only the optional JavaScript example requires Node.js.
Replay lab, Two-way, Diversion, Passing, Handoff, Rust merge, Rust queue, Input lab, Native lab, Merge lab and their compiled tests require a Rust toolchain.

### Local window placement

On Windows you can reserve part of the primary screen for demos. Create
`.private/demo-window.json` in the repository root. Git ignores this file.
For example, this puts the window in the right half of a 3840 × 1080 desktop.

```json
{"screen": [3840, 1080], "x": 1920, "y": 0, "width": 1920, "height": 1080}
```

Use screen coordinates including the visible window frame. Scalable demos
center the canvas and preserve its proportions. Older raster maps and fixed
dashboards keep their original size. A missing or invalid layout, or a
different screen resolution, restores the normal startup behavior.
Add `--minimized` to Rust routes, Busy merge, Replay lab, Two-way, Diversion, Passing, Handoff, Rust merge, Rust queue, Exit lab, Input lab, Merge lab, Shore atlas, Reference lab, Native lab, Eastbound, Lane lab, Ramp lab, Bay Bridge workday, Roadworks, Two lefts, Street lab
or Rule lab to start in the taskbar.

## Reading lane diagrams

Follow the pavement through a split. A ramp curves away from the
through lanes and stays separate until a drawn join. The end of a
parallel acceleration lane marks where a merge must be complete.
The diagram shows the network. A driver still needs a legal movement
and a safe gap to change lanes.

- **Exit spillback, Exit lab and Rust weave** keep the split visible
  before a driver reaches it. The ramp levels out downstream.
- **Diversion, Rust routes and Replay lab** show the freeway and
  surface detour separating and then converging at the receiving road.
- **SF ramps** uses dots for the actual modeled joins. **Oakland**
  uses dashed lines for estimated paths. A crossing alone gives no
  access to the other road.
- **Two-way** shows westbound above eastbound. The pink markers are
  attachment locations. This through-traffic study has no ramp trips.
- **Diamond** draws the permitted connectors. The surface avenue
  passes beneath the freeway between the two signalized junctions.

These shapes are schematic. The distances and steps in recordings
come from the simulation.

## Compare four lane policies

[Pass lab](../../docs/lane-policies.md) compares four native runs. Use
Python 3.15 from the repository root and a fresh folder with at least
2 GB free for the recordings. The run and audit can take several minutes.

```powershell
$case = Join-Path $env:TEMP ("passes-" + [guid]::NewGuid())
python -B prototypes/milestones/native_policy_run.py "$case" --slot 11753
if ($LASTEXITCODE) { throw "Check the incomplete comparison before continuing" }
python -B prototypes/milestones/native_policy_study.py "$case"
if ($LASTEXITCODE) { throw "Review the recorded evidence" }
python -B prototypes/milestones/native_policy_demo.py "$case"
```

The runner builds the frozen release and invokes
`traffic-case --policy-day MODE NEW_DIRECTORY WEST_SLOT` separately for
`mandatory`, `mixed`, `all` and `toggle`. Each invocation runs one and two
workers. The optional slot chooses an odd-numbered westbound request.
Use the same slot for all four commands. The toggle case alone changes
permission for that slot. Different slots may produce no pass.

For manual runs use the mode names as subdirectories. Run
`python -B prototypes/milestones/native_policy_reference.py "$case" --save`
once to write the audit after all four succeed. Omit `--save` to audit
again. The study command accepts `--csv NEW_FILE` for a local export of
693,000 matched trip pairs with full IDs. Keep the raw files private.
To reproduce the outcome-blind selection, run
`cargo test --release --frozen -p traffic-case --lib first_morning_opportunity -- --ignored --nocapture`.

1. **Play** pauses at **Before**. The selected car has the same position
   in both runs. **Pull out** shows the two cyan reservations. Use the
   arrows to inspect one 1/12-second movement, or play to **Lane clear**.
2. Compare **Alongside**, **Return** and **Back in**. Each lane change
   holds two lanes for three seconds. The truck is drawn only during
   the observed pass. Other traffic is simulated off camera.
3. At **First exit**, compare the two routes. **Arrivals** shows both
   trips complete. The lower panels always show full-trip outcomes.
   **Midnight** and **Clear** show the four complete ledgers.
4. **Mixed** and **All eligible** compare those policies to required
   maneuvers only. **One driver** compares mixed with the extra permission.
   **Check replay** rereads the four day and policy files against their
   verified receipts. New movement requires a fresh native run.

## Follow two individual trips

[Trip lab](../../docs/two-commutes.md) replays two vehicles at full
movement resolution. From the repository root, use Python 3.15 and
allow about 800 MB for two fresh output folders. If you already have a
completed, untagged #0080 recording, reuse that directory as `$day` and
skip the `--full-day` command.

```powershell
cargo build --release --frozen -p traffic-case
if ($LASTEXITCODE) { throw "Release build failed" }
$day = Join-Path $env:TEMP ("day-" + [guid]::NewGuid())
$case = Join-Path $env:TEMP ("follow-" + [guid]::NewGuid())
./target/release/traffic-case.exe --full-day $day | Out-Null
if ($LASTEXITCODE) { throw "Incomplete baseline" }
./target/release/traffic-case.exe --follow-day $case 40067 83277 | Out-Null
if ($LASTEXITCODE) { throw "Incomplete tagged recording" }
python -B prototypes/milestones/native_trip_reference.py "$case" "$day" --save
if ($LASTEXITCODE) { throw "Inspect the first audit failure" }
python -B prototypes/milestones/native_trip_demo.py "$case"
```

The arguments are zero-based slots in the westbound and eastbound
departure lists. Replace either to follow a different vehicle in a
new run. Valid slots run through 116999 west and 113999 east.
The two trip files contain one record per movement, including waits and
the final exit. The headless command compares the recordings and saves
`headless.json` once. Use `--json` without `--save` to print the receipt
again. Omit both flags to repeat the human-readable report against
existing recordings. Keep the large native files and local playtest logs
out of Git.

1. **Play** moves from **Request** (desired departure time) to **Admitted**
   (actual departure time at network entry). The top clock and step count
   show the start of the current movement. At **Arrived** both show the end
   of the last movement (step 380,754 for the car, after movement 380,753).
   Left and right move a single step.
   Click the speed chart to seek within the trip. Play skips frames over
   longer stretches and pauses at the next marked decision.
2. Choose **First brake** and compare stopping distance with available
   travel. **First stop** shows the 2 m gap behind the morning leader.
   **On deck** and **Exit road** mark real transfers. **Arrived** shows
   the arrival time when the rear clears. The panel below the speed chart
   summarizes the whole recording at every pause. Compare it with the
   headless report. For car 40,067, departure delay (8 steps) plus time
   in the network (35,182) gives elapsed time from desired departure
   (35,190). Stopped time on the road is already in the network figure.
   Both clients show exact steps at 12 per second beside rounded times.
3. Select **Eastbound** and **First brake**. Look for the pending merge,
   then **First stop** and **On deck**. A custom trip may skip stops.
4. Choose **Arrived** and **Check replay**. The viewer rereads the day
   and both tagged trips and compares their evidence to the saved
   headless report. Run the native commands again to recompute movement.

## Follow both commutes

Build and run the headless Rust executable from the repository root.
Use a new directory with at least 400 MB free for the recording.
The two Python 3.15 commands are optional after Rust exits. The first
reconstructs trip histories and checks them against #0051 and #0070.
The second opens the saved [day](../../docs/full-day.md).

```powershell
cargo build --release --frozen -p traffic-case
$day = Join-Path $env:TEMP ("day-" + [guid]::NewGuid())
./target/release/traffic-case.exe --full-day $day | Out-Null
if ($LASTEXITCODE) { throw "Inspect the output directory and error before continuing" }
python -B prototypes/milestones/native_day_reference.py "$day"
if ($LASTEXITCODE) { throw "Check the first reported ledger difference" }
python -B prototypes/milestones/native_day_demo.py "$day"
```

1. **Play** advances through recorded samples to **AM rush**, the
   end of the peak westbound departure hour at 05:00. Each shaded
   block counts vehicle fronts in 240 m of a deck lane. A salmon
   stripe marks at least one stopped vehicle. The ramps have their
   own counts. Vehicles can merge onto their assigned paths.
2. Choose **Peak active** for the exact busiest movement. Compare
   west and east, then select **PM rush** at 14:00 and **18:00**
   to see the afternoon demand reach the bridge.
3. Choose **Midnight**. Departures have stopped. Compare the two
   directions, cars, trucks, unfinished trips and unserved trips.
   Select **+5 min**, then **Last exit** to see the remaining traffic
   clear. A safety cutoff replaces the last exit if clearance fails.
4. **Check replay** rereads the recorded evidence and checks it
   against the native comparison. A fresh simulation needs a new
   directory. The arrow keys move one sample. Samples are five minutes
   apart before midnight and one minute apart afterwards, with extra
   samples at the exact peak and last exit.

## Inspect the morning peak

Run the native simulation from the repository root. Use a new directory
with at least 300 MB free. The release executable runs all three demand
levels without Python. The last two commands run the optional external
comparison and open the 2D viewer after Rust exits.

```powershell
cargo build --release --frozen -p traffic-case
$peak = Join-Path $env:TEMP ("morning-" + [guid]::NewGuid())
./target/release/traffic-case.exe --morning-peak $peak
if ($LASTEXITCODE) { throw "Check the first peak mismatch or recording error" }
python -B prototypes/milestones/native_peak_reference.py "$peak"
if ($LASTEXITCODE) { throw "Check the matched departures and FIFO samples" }
python -B prototypes/milestones/native_peak_demo.py "$peak"
```

1. **Lead-in** starts on empty roads at 03:00. **Play** pauses at
   **Rush starts** at 04:00. **05:00** includes the first full hour of
   morning departures. The cumulative counts include the lead-in.
2. On **100%**, choose **Peak queue**. The map shows actual sampled
   positions in the last 300 m heading west. The full receiving
   section extends farther. Red vehicles have stopped.
3. Choose **50%** and **25%** while keeping the same minute.
   Select **100%** again, then **Cutoff**. Compare both models at
   10:00. Waiting overlaps other counts. Do not add it to unfinished.
4. **Check replay** rereads the saved evidence from all three load
   levels. The native check compared every active position and each
   compact movement record across worker counts during the run.

Arrow keys move one minute. The results show a time series of minute
samples. Use the [method and measurements](../../docs/morning-peak.md)
to interpret the worker times and the FIFO comparison.

## Compare trace costs

Use the Rust release to generate a new measurement directory. Run the
following from the repository root in PowerShell. The Python viewer is
optional. It reads the completed study without running the simulation.

```powershell
cargo build --release --frozen -p traffic-case
$trace = Join-Path $env:TEMP ("trace-" + [guid]::NewGuid())
./target/release/traffic-case.exe --trace-check 1 $trace | Out-Null
if ($LASTEXITCODE) { throw "Trace study failed" }
python -B prototypes/milestones/native_trace_demo.py "$trace"
```

- Start on **Slow disk**. Choose **Play** to advance to the next
  recorded pause. **Checkpoint** shows step 418. Gold counts committed
  movements and cyan counts complete lines written. The vertical gap
  is the number of unwritten records.
- **Peak memory** shows the highest buffer charge. **Last commit**
  stops after all 26 trips finish. **Finish** shows the result after
  the writer joins. No vehicle takes another step.
- **Check replay** rereads the evidence. Compare **Normal disk** with
  **Slow disk**. Each has its own synchronous run with the same storage
  settings. Timings are for the full runs throughout playback.
- **Write failure** jumps to the first missing movement. Select
  **Finish** and **Check replay**. Only the first 419 lines are
  verifiable. The incomplete recording cannot pass as a full replay.

See [timing definitions and limits](../../docs/native-trace.md).
The previous **Rust commute** viewer also accepts new queued runs.
Its Output column measures encoding, enqueue, the remaining wait and
flush, plus checkpoint output where applicable. Concurrent write time
appears separately in the trace study.

## Inspect the standalone commute

Run the [isolated Rust check](../../docs/native-commute.md#run-without-python)
first. The optional viewer opens an existing result directory. It
compares the full runs, both saves and each restored route through the
recording before drawing anything. It never builds or launches Rust.

```powershell
$case = ./standalone.ps1
python -B prototypes/milestones/native_commute_demo.py "$case"
```

1. Start on **1 → 2** with **Truck 101**. Choose **Play** to pause as
   it changes from W4 to W3. **Save** shows the last turn in the first
   process. At 418 the truck has four claims across two lanes and two
   sections. Cyan outlines show the lane change.
2. Choose **Resume** to see step 419 from the new two-worker process.
   Compare **1 worker**, **2 workers** and **2 → 1** at the same step.
   The truck keeps its speed, identity and claims across schedules.
   **Clear W4** shows its rear releasing W4 at 458.
3. Select **Queue** and **Car 0** to see the eastbound backup.
   **Truck exit** marks the Fremont arrival on the opposite deck.
   **Release** opens the Oakland exit. **Final** accounts for all 26.
4. **Check replay** rereads the evidence and compares the viewer’s
   local turn recording to the selected native history byte for byte.
   To rerun the simulation, use a new results directory.

The timeline buttons navigate saved evidence. The worker buttons select
recordings. The bottom table always measures the two uninterrupted runs.
Play speed affects only how quickly the viewer shows the records.

## Compare CPU scaling

Run `python -B prototypes/milestones/native_scaling_demo.py` with Rust
installed. The window opens after a release build, replay checks and
five fresh trials per network and worker count. To retain a local report
or repeat the [seven-trial sweep](../../docs/native-scaling.md), choose
a new file outside the repository and pass it to both commands.

```powershell
python -B prototypes/milestones/native_scaling_study.py --report "$env:TEMP/scale.json" --repeats 7
python -B prototypes/milestones/native_scaling_demo.py --report "$env:TEMP/scale.json"
```

- Start on **Large** with one worker. **Play** visits each measured
  count and pauses at two, the first flat or slower point, the fastest
  point and the maximum in numerical order. Some stops coincide.
- Select **Small** or **Medium** to compare curves. Click a data point
  or use the arrow keys. The speed buttons change chart navigation only.
- **Check replay** compares two fresh Rust schedules. **Test drift**
  changes a copy of one record at movement step 239. Look for the first
  differing field and values. **Restore** repeats the clean check.
  The original timings stay fixed. Find the first differing records
  in `native-scaling-differences` next to the local traces directory.

## Resume the native corridor

With Python 3.15 and stable Rust, run
`python -B prototypes/milestones/native_restore_demo.py`.
Rust builds both branches in separate processes before the viewer opens.

1. **Checkpoint** starts at 418. Truck 101 is moving between two lanes
   while straddling a section boundary. Choose **Play** to see the
   first restored step at 419. The truck retains four claims.
2. Continue to **Clear W4** at 458. The rear clears W4 and only W3
   remains. **Before** shows the last matching step before the gate.
3. Choose **Gate** and **Delay gate** to compare step 980. The preview
   shows the first mismatch. **Restore** returns to the saved command
   at the same step.
4. Choose **Final**, then **Check replay**. Expect 26 completed trips
   and 716 matching steps after the checkpoint.

The saved turns and sibling `.checkpoint.json` stay together. Use
`python -B prototypes/milestones/native_restore_study.py --check PATH`
with the turns file. See [the standalone Rust commands](../../docs/native-restore.md)
for the native check and the first differing pair.

## Drive the native corridor

Run `python -B prototypes/milestones/native_corridor_demo.py` with
Python 3.15 and stable Rust. The fixed seed 42 matches the earlier
crossings. Rust drives all the vehicles. The viewer checks both
settings and worker schedules before opening.

1. Choose **Play**. At **Merge**, car 0 is entering from Essex.
   Follow it to **Island** to see the two section claims.
2. Choose **Weave** and **Truck 101**. At step 418 the truck changes
   from W4 to W3 across a section boundary, holding four sections.
3. Return to **Car 0**. Compare **Receiver** at 738 with **Queue**
   at 869. The exit fills before the queue stops three cars on the deck.
4. Choose **Open exit** at 869. The same clock now shows an empty
   deck queue. **Held exit** switches back. Switching past the end of
   the shorter recording stops at its last frame.
5. Compare **Truck exit** at 967 and **Release** at 980. At **Final**,
   all 26 vehicles have finished. **Check replay** compares the saved
   run against fresh native execution.

See [the limits, standalone commands and storage recheck](../../docs/native-corridor.md).

## Inspect native departures

Run `python -B prototypes/milestones/native_demand_demo.py --seed 42`
from the repository root. The window opens after it compares both
native worker schedules with the Python 3.15 reference.

1. Choose **Play**. **First trips** stops at 00:05 with 263 requests.
   Choose **Truck** and **Eastbound** to inspect the citizen and
   vehicle IDs at the same cutoff. The filters only affect the inspector.
2. Continue to **West peak** at 05:00. The 04:00 bar has 9,368 requests.
   **Morning** totals the six hours starting at 04:00.
3. **East peak** stops at 14:00 after the 8,542-request hour.
   **Evening** totals the six hours starting at 13:00.
4. **Final** shows the full 225,040 cars and 5,960 trucks. Choose
   **Check replay** to repeat the byte comparisons and verify all
   289 saved snapshots. The check runs in the background.

The gray bars show the whole day's profile. Color fills in as the
clock advances. See [the standalone commands and assumptions](../../docs/native-demand.md).

## Follow a handoff in Rust

Run `python -B prototypes/milestones/native_handoff_demo.py --seed 42`
from the repository root with stable Rust and Python 3.15. The upper
road keeps the original worker boundary. The lower road moves it.
Gold marks the selected car, letters identify the owner at commit
and cyan outlines show the lanes the vehicle holds.

1. Choose **Play** to stop at **Peak**. Fourteen vehicles are waiting
   to enter. Continue to **Reserve** to see car 0 hold two lanes.
2. Compare **Before**, **Transfer** and **Receive**. A moves the car
   at step 239 and B takes over in the lower run. At 240, B moves it.
   Both lanes stay held. Select **Car 3** to inspect the other change.
3. **Test loss** removes a claim from a copy of the worker record.
   Check the warning at 239. **Restore** clears it without changing
   the vehicles or the recording.
4. Choose **Final** and **Check replay**. All 30 trips should finish.
   The check runs Rust again, compares each worker history and checks
   the saved traffic against all 764 single-worker turns.

See [the native check and timing limits](../../docs/native-handoff.md)
for a standalone run without the viewer.

## Compare long replays

Run `python -B prototypes/milestones/stream_demo.py --seed 42` from the
repository root with stable Rust and Python 3.15 available. The window
prepares two matched comparisons and one changed command before it opens.
It shows the eastbound approach. Rust checks both directions.

1. Start on **Short run**. Choose **Play** to inspect the stopped
   queue. Play and the arrow keys move between saved observations.
2. Choose **Double run**. Compare 7,680 with 15,360 turns. Both clean
   cases retain nine preview turns. The table shows this launch's
   measured memory and byte-check time.
3. Choose **Delay gate**. Only the last eastbound gate changes in the
   two-worker run. Both queues still match at step 15,109. Click
   **Gate** to see the first differing pair at 15,110. The reference
   starts moving and the other queue stays stopped.
4. Choose **Check replay** to reproduce the difference. **Restore**
   returns to the clean double run. Choose **Final** and **Check replay**
   to verify the longer run and the saved window observations.

A preview contains selected steps. The engine compares the complete turn
stream until a mismatch or simultaneous end. See the
[measurement and manifest guide](../../docs/long-replay.md).

## Check the bridge paths

Run `python -B prototypes/milestones/coverage_demo.py --seed 42` from the
repository root. **Path audit** records one isolated car on each allowed
route and checks every step against a separate headless run.

1. **From SF** starts on Essex Street. Click **Play** at the top. At
   **Join** the front enters L_E3 while the rear still occupies the
   ramp. **Rear clear** releases the ramp four steps later.
2. Press **From Oakland**, then **Exit** to follow a westbound car
   from meter 7 onto the Fremont/Folsom exit. The table compares
   expected sections, the complete headless path and the sections
   entered so far in 2D. The number after a deck lane marks its section.
3. Use the four **YBI** buttons for the short island ramps. **Exit**
   marks the last section entered. **Prev path** and **Next path**
   cycle through all 37 trips. Selecting a path returns to step zero.
4. Choose **From SF**, then **Destinations**. Essex reaches I-80 E3.
   **Test gaps** removes that connection in a copy, adds an extra one
   elsewhere and inserts a forbidden turn to the road below. The path
   count stays the same. **Restore** returns to the clean graph.
5. Click **Show map**, **Final** and **Check replay**. Expect 37 arrivals
   and all 643 steps verified against the recorded file.

The selected view never changes the recorded traffic. See the
[route inventory and reproducible checks](../../docs/corridor-coverage.md).

## Watch a full exit back traffic onto the bridge

Run `python -B prototypes/milestones/spillback_demo.py` with Python 3.15,
Tk and stable Rust. Compare the same ten eastbound trips on one clock.
The narrow road shows the entire route. The cyan line marks the stretch
enlarged directly below it. At the gold line L_E2 curves away from
L_E1. The gate is farther along the exit ramp. This bend is schematic.
The demonstration keeps the assigned paths fixed on the deck.

1. **First stop** shows car 0 at the lower gate. **Exit full** shows
   three occupied spaces before anyone stops on the bridge.
2. Choose **Peak queue**. Cars 5, 7 and 9 wait on the bridge.
   Through traffic on L_E1 can still pass.
3. Compare **Release** and **Space opens**. The first car needs 14
   steps to clear the gate with its rear. **Last entry** shows car 9
   entering the exit.
4. **Final** compares each trip. **Check replay** reruns both cases
   and checks all 1,135 paired turns against the saved window recording.

Use **Play** to advance one checkpoint at a time or the arrow keys to
move a single step. See the [measurement notes](../../docs/spillback.md)
for the native command, headless comparison and limits.

## Compare Rust route decisions

Run `python -B prototypes/milestones/native_route_demo.py` from the
repository root with Python 3.15 and stable Rust available. Rust drives
the vehicles. Python draws the recorded observations and independently
checks every committed record.

For #0056 we need to tell the difference between a driver who is
delayed and one who cannot finish. This comparison keeps the same
vehicle IDs and exit gate while changing which turns remain legal
and when the driver learns about the closure.

1. **Close turn** and **Late 32** open selected. Use **Play** in the
   top bar once per stop. At **Approach** car 60 has entered the
   junction. At **Closure** the freeway turn closes. At **Decision**
   the driver learns of it and reserves both lanes to reach the detour.
2. At **Branch** compare the roads entered with the remaining plan.
   **Waiting** shows two queued vehicles with routes. **Release**
   opens the gate. **Final** shows both finished. Choose **Check replay**
   at the top right for 573 records.
3. Choose **Early 28**, then **Report**. The first observed state
   difference is at city tick 29. **Decision** now comes at step 156
   instead of 168. The gate still determines the final exit times.
4. Choose **Close both**, then **Decision**. Car 60 has no legal turn.
   At **Waiting** only truck 38 queues. At **Final** one trip has
   finished and one is unserved. **Check replay** verifies 563 records.
5. **Original** leaves both turns open. Choose **Branch** to see the
   freeway route. Either warning button returns to a closure case.

Case changes begin a new run in the same session. The [headless check](../../docs/native-route.md)
describes input validation, the graph and the six replay comparisons.

## Compare Rust lane decisions

Run `python -B prototypes/milestones/native_weave_demo.py` with Python
3.15 and the stable Rust toolchain. Both panels show Rust traffic.
The Python cases check the recording independently. Both panels show
the same direction of travel. Gold marks car 0 and blue marks truck 1.
Cyan brackets mark the reserved lanes until the rear clears the change.

**Pass** opens first. Use **Play** in the top bar for one stop at a
time, or select a stop in the second row.

| Stop | Step | What to compare |
| --- | ---: | --- |
| Merge | 266 | Both cars have cleared the required merge from ramp 3. |
| Reserve | 306 | The lower car reserves lanes 2 and 1. The upper car stays behind the truck. |
| Release | 353 | The lower car releases lane 2 only after its rear clears. |
| Brake | 367 | A following car brakes. Compare the tradeoff with car 0’s shorter trip. |
| Overtake | 381 | The lower car gets its front ahead of the truck. |
| Final | 454 | Five trips finish per run. Compare 375 and 346 steps for car 0. |

Choose **Check replay** at the top right to verify all 455 records.

Choose **Weave** near the left end of the second row. Both panels keep
the full 650-unit road in view, including the fork at 480. The lower ramp
truck arrives one movement step later. **Gap** pauses at 226. Compare
the 14.46 and 12.66 openings with the 13.86 required. The upper car
holds both lanes. The lower car waits. At **Cutoff** (248) it has run
out of room to begin the change. At **Fork** (345) watch the upper
car take the exit while the lower car continues through. Choose
**Final** and **Check replay** to verify 396 records.

The time and savings figures refer to the full run. Checking from an
earlier stop verifies the whole recording. Switching cases creates a
fresh run in the same session. See the [Rust comparison notes](../../docs/native-weave.md)
for independent execution and deliberate fault checks.

## Move a boundary through a busy merge

Run `python -B prototypes/milestones/busy_demo.py` with Python 3.15 and
Rust on PATH. The window shows the same eastbound rush twice. The upper
road keeps the worker split fixed. The lower road moves it upstream.
Letters show who owns each vehicle at the end of a step. The gold car
is the focus. Cyan marks both lanes held during a change.

Use **Play** in the top bar to advance one stop at a time. The second row
jumps directly to a stop. For the short version choose **Before**, then
**Transfer**, then **Receive**.

| Stop | Step | What to check |
| --- | ---: | --- |
| Peak | 197 | The queue reaches 14 trips, including vehicles waiting to enter. |
| Reserve | 226 | Car 0 starts changing from lane 1 to lane 2. |
| Before | 238 | A owns the car in both runs. |
| Transfer | 239 | A moved the car. In the lower run B now owns it. The live counts change from 19 and 0 in the fixed run to 10 and 9 in the shifted run. |
| Receive | 240 | B executes the car’s next step. Both lanes are still held. |
| Release | 273 | The rear clears lane 1. |
| Exit | 394 | Car 0 finishes. |
| Final | 763 | All 30 trips finish in both runs. |

Choose **Check replay** at the top right. It reruns all three schedules
and checks the saved window recording against one worker. Expect 764
matching records. The [experiment notes](../../docs/busy-merge.md)
explain the independent ownership audit and worst tick measurements.

## Inspect Oakland connections

Run `python -B prototypes/milestones/oakland_demo.py`. Oakland 2
opens with **Entry 2** selected. The bridge is on the left. Use
**Play** in the top bar for one stop at a time, or pick a stop in
the second row. The 16 lane selectors highlight paths without rerouting cars.

| Stop | Step | What to watch |
| --- | ---: | --- |
| Bypass | 65 | A blue car peels off along the upper edge of the westbound group. |
| Entry | 109 | The selected I-580 car reaches the plaza from the driver's left. |
| Yield | 115 | Plaza lane 15 yields to lane 14 on the driver's right. |
| Meter | 189 | The selected westbound car enters the 16-lane section. |
| Merge | 212 | Meter lanes 11 and 13 compete for L_W4. |
| Deck | 336 | The selected car clears the merge onto the five-lane deck. |
| Exit | 373 | Select **Exit 2**. The eastbound car and truck separate as L_E4 widens. |
| Plaza | 560 | The eastbound car is fully on the I-580 branch beyond the I-880 split. |
| Final | 857 | Nine trips finish. Compare 46 westbound and 129 eastbound steps lost to interactions. |

Choose **Test gaps** for one missing, one extra and one illegal movement
in a private copy. Choose **Restore**, then **Check replay** at top right
for 858 matching records. Pairings are estimates. Access rules, tolls
and active signals are outside this test.

[Route labels, source limits and headless checks](../../docs/oakland-connections.md)

## Inspect San Francisco connections

Run `python -B prototypes/milestones/sf_demo.py`. The window opens
paused with **Essex entry** selected. The third row highlights paths
in the same graph that moves the cars. The Essex branch joins the
continuing L_E3. The shields and endpoint labels distinguish the
I-80 mainline from the named street ramps. Choosing a path pauses playback
without changing either trip.

1. Choose **Play** to follow the gold car to the deck. At **Entry** its
   front reaches L_E3. At **Deck** its rear releases the ramp.
2. Select **Fremont exit**. Continue with **Play** to **Exit** and
   **Street**. Watch the blue car leave L_W3 for the city.
3. Select any through lane to see its full connection. Choose **Test gaps**
   to check a private copy with a missing, extra and illegal connection.
   **Restore** returns to the live graph's coverage results.
4. Choose **Final**, then **Check replay**. The saved turns should match
   all 391 records. Both cars have finished.

[Network, evidence and headless checks](../../docs/sf-connections.md)

## Check the integrated replay

Run `python -B prototypes/milestones/client_demo.py` in the foreground.
The window starts paused. **Play** stops at one event in each case.
The second row jumps straight to those events.

1. Start with **Play**. Try **Pause**, **4×** and **Follow**. The camera
   pauses on the current step. **Overview** returns to the full road.
2. Choose **Pass**. At tick 784, car 0 occupies two lanes during the pass.
   The same instant is local step 329 of this case.
3. Choose **Check replay**. Look for **Window recording**, 3,024 matching
   records and 31 stable vehicle IDs. The stage table compares full runs
   using the two leader lookups. Green marks the slowest individual stage.
4. Choose **Inject fault** to alter one held lane in a copy. Inspect the
   tick and field. **Restore** checks the untouched window file again.

Explore **Detour**, **No route** and **Two-way** in the same recording.
New viewers use `L_E1` through `L_E5` and `L_W1` through `L_W5` for
directional lane labels. Existing inventory keys and recordings stay intact.

[Reproduce the comparison headlessly](../../docs/client-replay.md).

## Follow a westbound truck

Run `python -B prototypes/milestones/twoway_demo.py --seed 42`.
**West truck** selects truck 101, traveling from Oakland to San Francisco.
The top map shows all ten through lanes. The detail below follows the
selected truck. Use **Play** to advance one stop at a time.

1. **Deck** shows the truck's front entering the bridge.
2. At **Claim** and **Crossing**, watch the west truck move from L_W4
   to L_W3 and the east truck move from L_E4 to L_E3.
   Switch to **East truck** and back to **West truck**. Both hold the
   same lane numbers on separate decks at the same instant.
3. At **Receiving**, west truck 101 reaches the San Francisco side.
   **Queue** shows all 12 westbound vehicles waiting and none waiting
   eastbound. **Release** opens the gate.
4. **Final** shows all 24 trips finished. Choose **Check replay** to
   verify 978 records in the saved run.

[Corridor assumptions, independent gate test and headless commands](../../docs/two-way-bridge.md)

## Follow a driver around a closed turn

Run `python -B prototypes/milestones/diversion_demo.py --seed 42`.
The three cases use the same two vehicles. Each change of case starts
a new recording. **Play** advances to the next stop. The second row
also lets you jump straight to a stop in the current run.

1. In **Original**, choose **Fork**. Vehicle 60 enters the freeway.
2. Choose **Close turn**. Use **Play** to see the approach, closure and
   report. At **Fork**, the plan changes. At **Surface**, the gold car
   has taken the detour. Both trips wait for the gate and finish at **Final**.
3. Choose **Close both** and then **Waiting**. Vehicle 60 has no legal
   route. Vehicle 38 still has one and waits for the gate.
4. Choose **Final** and **Check replay**. Look for 563 matching records.
   [Run the same checks headlessly](../../docs/integrated-diversion.md).

## Compare one discretionary pass

Run `python -B prototypes/milestones/passing_demo.py`. Start with **Keep lane**
selected. Both runs have the same five trips and show zero savings.
The right panel separates live traffic from the full-run results.

1. Click **Allow pass** at the left of the second row, beside **Keep lane**.
   Only the gold car in the lower run may pass. Both runs restart paused.
2. Click **Play** in the top bar once per stop. **Queue** at step 158
   shows the same stopped merge in both runs. **Merged** at 266 frees
   the ramp. **Before** at 305 shows the last identical positions.
3. **Claim** at 306 starts the optional move. **Both lanes** at 329
   shows the cyan brackets in lanes 2 and 1. **Release** at 353 frees
   lane 2 before car 0 draws ahead of the truck.
4. **Braking** at 367 marks the first extra brake event. **Alongside**
   at 381 shows the passing car's front just ahead of the truck.
   **Car exit** at 395 leaves the upper car still on the road.
5. **Final** at 454 shows 59 trip steps saved and three extra brake
   starts. Click **Check replay** at top right for 455 matching records.

The second-row stops jump directly to the indicated event. Left and
right arrows move a single step. The [headless comparison](../../docs/discretionary-pass.md)
describes the model, totals, replay and deliberate fault check.

## Follow a car between workers

Run `python -B prototypes/milestones/handoff_demo.py`. The viewer runs
[both configurations](../../docs/worker-handoff.md) and measures them in
separate processes before opening. Gold marks car 0. The letter on a
vehicle shows its owner after this step. The split is at 100 map units.

Click **Play** in the top bar once per stop. The second row jumps
directly to the named stop. Left and right arrows move one step.

1. **Reserve** at 80. The car claims lanes 3 and 2. **Queue** at 158
   shows five stopped vehicles. Car 0 still holds both lanes.
2. **Before** at 240. The car’s front is at 99.933. Worker A owns it.
3. **Transfer** at 241. A moves the car to 101.013. B takes ownership
   in the lower run. Check **Moved by** against **Owner after step**.
4. **Receive** at 242. B moves the same car. Both lanes remain held.
5. **Release** at 266. The rear clears lane 3. **Exit** at 424 marks
   car 0 leaving. **Final** at 454 shows all five trips complete.
6. Click **Check replay** at the top right. Expect 455 identical records
   when checking the saved run against fresh executions.

## Compare live entity storage

Run `cargo fetch --locked` on a fresh checkout, then
`python -B prototypes/milestones/state_study.py`. This terminal demo
checks a contested claim, runs cross-worker and restore comparisons,
and measures four storage layouts in fresh processes. See
[the study](../../docs/studies/0103-results.md) for the full matrix and
how to inject a lost reservation. The benchmark does not start the game.

## Compare a merge in Rust and Python

Start with `cargo fetch --locked` on a fresh machine. Run the optional viewer
with `python -B prototypes/milestones/native_merge_demo.py`. The
[standalone Rust command](../../docs/native-merge.md) needs no viewer.

Click **Play** in the top bar once per stop. The second row jumps directly
to each stop. Left and right arrows step through the recorded positions.

1. **Yield** at step 42. Gold car 0 and blue truck 1 overlap lengthwise
   in separate lanes. The car cannot move over yet.
2. **Reserve** at 63. The gap behind the car is 14.4 map units. The
   truck needs 13.8625. Cyan brackets show the car holding both lanes.
3. **Release** at 89. Only lane 2 remains occupied by the car.
4. **Car exit** at 460 and **Truck exit** at 853 mark rear clearance.
5. **Final** at 938. Check ten exits and three fleet brake events.
   Click **Check replay** at the top right to compare the saved window
   recording with fresh runs. Expect **939 / 939 identical records**.

## Follow the standalone Rust queue

Use [the native queue commands](../../docs/native-queue.md) for a headless
Rust run. For the optional viewer and independent comparison, use the
commands below. On a fresh machine, run `cargo fetch --locked` first.

```shell
python -B prototypes/milestones/native_queue_demo.py
python -B prototypes/milestones/native_queue_study.py
```

Click **Play** once per stop. The second row jumps to a checkpoint.
Left and right arrows move one substep. Gold marks car #233.

1. **Approach** at tick 16, step 8. Find the car on I-280. The freeway
   connection is still dashed.
2. **Queue** at tick 22, step 12. The car has stopped on the surface link.
3. **Gate** at tick 40, step 12. The car is stopped one pixel short of
   leaving the bridge. It takes only one more step to reach **Exit**.
4. **Exit** at tick 41, step 1. The car leaves through an available gate
   slot. The new freeway opens on this tick.
5. **Tick 60** ends the original input horizon. Of 148 trips, 70 have
   exited and 78 remain. The other 40 ticks add no demand.
6. **Final** at tick 100. All trips are accounted for. Click **Check replay**
   at the upper right to compare the recorded file to a fresh native run
   and the Python reference. Expect 100/100 identical turns.

## Catch or miss an exit

Run [Exit lab](../../docs/exit-weave.md) with Python 3.15. The second and
third commands write a new paired recording and check it against fresh runs.
Choose an unused path for the recording.

```shell
python -B prototypes/milestones/weave_demo.py
python -B prototypes/milestones/weave_study.py --turns exit.jsonl
python -B prototypes/milestones/weave_study.py --check exit.jsonl
```

Follow gold car #0. Blue truck #2 enters from the ramp one motion step
later in the lower run. Click **Play** once per stop or jump directly
using the second row. Space toggles playback. Use the left and right
arrows to inspect individual motion steps.

1. **Merge** at 95. Both trucks from the ramp have finished merging.
   Check the speed traces for the car braking behind white truck #1.
2. **Decision** at 226. Compare the gap ahead in lane 2 with the required
   13.86 units. Only the upper car reserves both lanes.
3. **Cutoff** at 248. The lower car has run out of space to start the
   change. The upper car still holds both lanes.
4. **Fork** at 345. Follow the two gold trails after the split.
5. **Final** at 395. Both roads drain. Only the upper car reached the
   requested exit.
6. **Check replay** at the top right compares all 396 recorded steps
   with a new headless simulation of both runs.

## Load a case in standalone Rust

Use [the native reader](../../docs/native-inputs.md) directly or inspect
its output in the optional desktop viewer. On a fresh checkout, first
populate Cargo's local cache.

```shell
cargo fetch --locked
cargo build --release --frozen -p traffic-case
python -B prototypes/milestones/intake_study.py
python -B prototypes/milestones/intake_demo.py
```

1. Start on **Queue**. The 148 requests include future departures.
   The first vehicle is a truck in slot 5, due at tick 1.
2. Click **Check IDs** above the right panel. Compare every ordered ID,
   the tick-zero state and all 30,440 bytes with the Python reference.
3. Click **Bad input** beside it. Rust should refuse a private copy in
   which two different requests share one ID. **Restore** resets the view.
4. Select **Merge**, **Lane choice** or **Diversion** to inspect another
   model. **Next requests** and **Previous requests** page through the list.

## Follow a queued merge

Can a car stop partway through a merge and keep its place in both lanes?
The [shared motion loop](../../docs/queued-merge.md) runs twice, switching
only the leader search. Use the [Native lab prerequisites](#compare-python-and-rust).

```shell
python -B prototypes/milestones/loop_demo.py
python -B prototypes/milestones/loop_study.py
```

Click **Play** in the top bar once per stop. The second row jumps directly
to a checkpoint. Left and right arrows move one step, and Space toggles play.

1. **Reserve** at 80. Gold car #0 starts its merge behind blue truck #1.
   Two cyan outlines show where the car reserves space.
2. **Queue** at 158. All five vehicles are stopped. The car holds lanes
   3 and 2. Compare both columns and watch the queue history.
3. **Release** at 266. The stop line opened at 230. The car's rear has
   now cleared lane 3. Only lane 2 remains occupied by that car.
4. **Exits** at 424. Compare the truck and car departure steps.
5. **Final** at 454. All five have exited. The lower-right totals cover
   both complete simulations, even when the viewer is paused earlier.

**Replay** returns to the beginning of the same pair. To run the models
individually without a window, use the following commands with fresh file
names. The Python-only command works without a Rust compiler.

```shell
python -B prototypes/milestones/loop_study.py --backend python --turns python-merge.jsonl
python -B prototypes/milestones/loop_study.py --backend rust --turns rust-merge.jsonl
```

## Inspect the Bay Bridge lanes

```shell
python -B prototypes/milestones/shore_demo.py
python -B prototypes/milestones/shore_inventory.py
python -B prototypes/milestones/shore_inventory.py --direction east
python -B prototypes/milestones/shore_inventory.py --direction west
```

Shore atlas opens on the five eastbound deck lanes. This is a static
[inventory](../../docs/shore-inventory.md). No vehicles or clock run here.

1. Click **SF ramp** at the left of the second row. Inspect the Essex Street
   entry, its source and the estimated connection to D3.
2. Click **Oakland ramp** in the same row. Compare the three documented
   I-580 lanes with the three estimated attachments.
3. Choose **Westbound** at the top right. The selected ramp becomes an entry.
   Check **SF ramp** again to see the Fremont/Folsom exit.
4. Click **Check crossing** at the right of the second row. Expect zero
   routes in ten checks and a continuous example path through D3.
   Choose **Eastbound** to repeat the test in the other direction.

The unfiltered command emits the versioned inventory with IDs and sources.
The directional commands emit the same route checks that the window uses.

## Replay portable traffic cases

```shell
python -B prototypes/milestones/fixture_demo.py
python -B prototypes/milestones/fixture_lab.py --change diversion
python -B prototypes/milestones/fixture_lab.py --export crossing-bundle
python -B prototypes/milestones/fixture_lab.py --inputs crossing-bundle/inputs
python -B prototypes/milestones/fixture_lab.py --run crossing-bundle/inputs/merge.json
```

1. Click **Replay twice** in the top bar. Each of the four input files
   drives two fresh runs. Compare the two streams and the accepted digest.
2. Select **Diversion** above the table, then **Change input**. Delay the
   warning from tick 28 to tick 32. Look for the first changed record at
   tick 29 and the first change in vehicle movement at tick 30.
3. Click **Restore** to return to the verified results. Select **Lane choice**
   and try **Change input** again. The new threshold appears in the setup
   immediately. Traffic diverges at step 166.

The [portable cases guide](../../docs/portable-cases.md) explains the
input version, editable fields, measurement units and comparison method.
The command-line runner works without a display, a Rust compiler or a
playtest listener. Export to a new directory. The single-case command
writes only the committed JSONL bytes to standard output.

## Compare Python and Rust

Native lab needs `rustc` on PATH with Rust 2024 edition support and a
working linker. The tested Windows target is x86-64 MSVC. Python compiles
the repository's Rust source in a temporary directory on first use.
No Cargo downloads are required. Use the explicit Python command to run
the original reference without a compiler.

```shell
python -B prototypes/milestones/native_demo.py --seed 42
python -B prototypes/milestones/native_lab.py --seed 42 --profile
python -B prototypes/milestones/native_lab.py --seed 42 --backend python
python -B prototypes/milestones/native_lab.py --seed 42 --backend rust
python -B prototypes/milestones/native_lab.py --seed 42 --inject --benchmark 10
```

1. Start on **Behind truck** and switch between **Python** and **Rust**.
   The screen shows inputs at the instant the lookup ran. Both backends
   ran at startup with the same seed. The buttons select recorded calls.
2. Choose **Two lanes**. Driver #0 holds two lanes during the pass.
   This query looks in lane 1. **Open lane** shows a lookup with no leader.
3. **Compare** shows agreement across all four driving policies.
   **Inject mismatch** changes one coordinate in a private copy. Inspect
   the step, field and values. **Restore** returns to the untouched results.
4. **Benchmark** runs four alternating pairs after warm-up. The CLI can
   run more pairs. Measurements exclude building, drawing and JSON checks.
   See [the measured result and method](../../docs/native-leader.md).

## Follow the eastbound crossing

```shell
python -B prototypes/milestones/east_demo.py --seed 42
python -B prototypes/milestones/east_study.py --seed 42 --check
```

Ten vehicles approach a synthetic eastbound bridge. One car enters from a
feeder alongside a truck in the right through lane. Their positions advance
every simulation step, including while both vehicles are outside the view.
The route has two through lanes and one receiving road. There are 12 motion
steps per tick. Distances and speeds are in illustrative map units.

1. Click **Play**. At step 42 the car cannot safely enter the truck's lane.
   It keeps moving on the feeder. Click **Play** again. At step 70 the
   car has pulled ahead and still reserves both lanes during the merge.
2. Click **Far shore** in the camera row, then **Play**. At **Midspan**
   (step 264), compare the two live positions below the empty road. Click
   **Follow** to find the selected vehicle without advancing the clock.
   Switch to **Truck #1** to inspect its ID and position at that same step.
3. Select **Car #0** and then **Exit**. At step 393 the car reaches the
   receiving road while the truck is still on the bridge. **Final** jumps
   to step 938. The rear of the car cleared the gate at step 460, the
   truck at 853. All ten trips finished.
4. Click **Check replay** in the lower right. It reads the window's
   committed JSONL file and compares all 939 step records with a fresh
   headless run. On a mismatch, the first differing pair is saved.
   The headless command reports identity, segment continuity, motion and
   minimum gap checks separately from replay equality.

The [corridor](east_flow.py) checks the two legal entry movements from
[Ramp lab](#test-a-missing-freeway-ramp) and reuses the [Lane lab](#compare-lane-changes)
following and merge rules. The approach, deck and receiving road share one
longitudinal coordinate. Segment and lane IDs describe the current location.
The vehicle ID stays fixed. The model records both occupied segments while
the rear crosses a boundary.

This is a small, uncalibrated experiment with fixed requests. The seed
names the vehicles and network. The window computes the whole trip at
startup, so the camera can inspect any step without changing the traffic.
This tests continuity and deterministic playback. It does not measure
real-time throughput, survey the actual lanes or simulate the full workday.

## Compare lane changes

```shell
python -B prototypes/milestones/choice_demo.py --seed 42
python -B prototypes/milestones/choice_study.py --seed 42 --check
```

Start in **Driver 0 only**. The car in cyan wants to pass a slower truck.
All four policies permit required feeder merges. Each run uses the same
28 vehicles, requests, destinations, lanes and driver preferences.

1. Click **Play** at the top. With seed 42 the car starts moving left
   at step 166. Click **Play** again to pause during the maneuver.
2. At step 190, look for dashed brackets on both lanes. Switch to
   **Required only** and back to **Driver 0 only** above the road.
   The clock stays fixed. Only driver #0's permission to switch changes.
3. Click **Clear** to see when the rear has cleared its original lane.
   **Decision**, **Mid-change** and **Clear** use the same driver's timeline
   from the solo run across all policies. Arrow keys step through the run.
4. **Final** jumps to the last step across all four runs. Compare **Mixed**
   and **All eligible**. These change a group of drivers, so do not attribute
   the resulting network effects to one car. Click **Check replay** at
   bottom right to regenerate all four and compare committed records.

### How to read the result

The strip under the road shows the current step. The lower panels show
complete runs. One tick contains 12 motion steps. The headless JSON uses
steps for times. Positive savings mean less travel time across trips
completed in both runs. Unfinished requests stay visible. Wait includes
off-map time. A braking episode begins when speed falls by more than
0.025 map units per step relative to the preceding step. Consecutive
braking steps count as one episode.

| Seed 42 policy | Optional moves | Braking episodes | Faster / slower | Total vehicle-ticks saved |
| --- | ---: | ---: | ---: | ---: |
| Required only | 0 | 28 | 0 / 0 | 0 |
| Driver 0 only | 1 | 31 | 9 / 1 | 13.08 |
| Mixed | 2 | 34 | 9 / 1 | 20.42 |
| All eligible | 5 | 47 | 13 / 7 | 54.67 |

Driver #0's trip takes 344 steps instead of 464 in the solo experiment.
Of the other drivers, eight save time, one loses nine steps and 18 see no
change. The others save 37 steps in total. All 28 trips finish under each
policy. The fleet benefit and the individual delay can coexist.

### Scope of the approach model

The [simulation](choice_flow.py) covers a synthetic one-way approach with
two through lanes, a feeder merging on the right and a downstream right
exit. The front bumper reaching the assigned gate ends the trip. The exit
stub marks that boundary. The model does not simulate the receiving road.

Drivers on through trips compare a simplified estimate of time to the
exit using the nearest leaders' top speeds. There must be a larger gap in
the target lane. Patience, minimum gain and time since the last change
affect willingness. The target lane must have safe stopping space ahead
and behind. Reservations cover both lanes through rear clearance. Motion
uses the [distance-based check](../../docs/driving-comparison.md) with
a 72-unit transition. A stationary vehicle cannot slide sideways.
The model does not establish human behavior, real travel times or
throughput across the full bridge.

## Test a missing freeway ramp

```shell
python -B prototypes/milestones/diamond_demo.py --seed 42
python -B prototypes/milestones/diamond_study.py --seed 42 --check
```

Ramp lab places one built-in diamond, version 1. No plugins are needed.
The gold line shows the selected path. The elevated freeway passes over
the street between signals A and B. There is no junction in the middle.

1. Click **At fork** in the top bar. Driver #0 from the west uses the outer
   lane to leave the freeway at B. Follow the gold route north.
2. Click **Remove ramp** above the map. The local v2 preview removes the
   eastbound exit and highlights the missing link in red. Compare **Follow
   north**, **Follow south** and **Through** on the right. North remains
   reachable via the next exit. The southbound trip has no legal route.
   Click any gateway pair below the map for its routes and full-run measures.
3. **Cancel** restores the original layout at the paused tick. To try the
   edit, choose **Remove ramp**, **Follow north**, then **Apply edit** in
   the upper right. This restarts the same requests at tick zero.
4. Click **Play** to inspect the approach before the fork, again for the
   edited peak queue, and again to finish. **Final** jumps to the last
   exit across both runs. **Stock** reloads v1. **Check replay** at bottom
   right reruns both versions and checks every committed tick.

Seed 42 requests 60 trips. Six take the next exit, four cannot reach south
from the west and the other 50 keep their route. The 56 trips that finish
in both layouts use 224 fewer ticks in total after the edit. Losing four
trips changes the traffic everyone else encounters. The mean for through
traffic from west to east rises from 43.0 to 65.4 ticks.

The [lane graph](diamond_network.py) uses [directed path rules](path_rules.py)
and [street parts](street_catalog.py). The [flow model](diamond_flow.py)
chooses an approach lane before entry. A crossing reserves space and
occupies a junction for two ticks. Only the two ramp terminals have signals.
Phase lengths are fixed. Cars and trucks have the same size and motion.
The next exit is an illustrative off-site connection to the north.
This experiment tests reachability and finite queues. It does not model
freeway weaving, calibrated travel times or a persistent catalog editor.

The comparison panel covers each whole run. Mean trip time includes
waiting outside the network. Stops count transitions into waiting,
including the initial wait for admission. Spillback counts vehicle-ticks
when a driver at the head of a lane lacks downstream room. No-route trips
never enter. Unfinished trips still have a legal path. The JSON report
includes movement totals, individual lane paths for each movement and
the time difference for trips that finish in both layouts.
See the [design credits](../../CREDITS.md#traffic-simulators).

## Compare a Bay Bridge workday

```shell
python -B prototypes/milestones/day_demo.py --seed 42
python -B prototypes/milestones/day_study.py --seed 42 --check
python -B prototypes/milestones/day_study.py --seed 42 --direction west --lanes 4 --trips west4.jsonl
```

The dashboard computes all eight plans at startup. It opens at one lane
each way. There is no Play step. The [source and results](../../docs/bay-workday.md)
explain the 2024 Caltrans counts, estimated hourly demand and assumed capacities.

1. Click **Midnight** above the graph. Read the remaining vehicles on the right.
2. Select **4 + 4** and then **5 + 5** above the table. Compare the blue
   and red queues. Each graph scales to its own peak. Read the mean trip
   and minutes waiting for the far shore.
3. Select **Eastbound** and **PM peak** at the top. Look at the time saved
   from four to five lanes. The table uses the selected departure cohort.
   The graph covers all departures in the selected direction. The lower
   right always combines both directions over the full day.
4. Compare **3 + 3**, **4 W / 2 E** and **2 W / 4 E** at equal width.
   Click **Clear** above the graph to visit the first sample after the
   last exit in the selected direction.
5. Click **Check replay** at bottom right to rerun the whole experiment.
   Navigation stays outside the committed records. The headless check
   prints JSON. The optional ledger command creates a new file for one
   plan and refuses to overwrite an existing file.

## Preview street access and widening

```shell
python -B prototypes/milestones/street_demo.py --seed 42
python -B prototypes/milestones/street_study.py --seed 42 --check
python -B prototypes/milestones/street_study.py --seed 42 --plan local --no-bypass --check
```

Street lab shows the middle 100 m block of [Two lefts](#restrict-a-u-turn-across-two-junctions).
All proposals use the same 56 requests, two fixed signals and 400-tick
limit. The original 10 m street fits within a 14 m right-of-way. Each
experiment starts from the original property layout. Switching designs
is a fresh comparison, so demolished buildings can return.

1. Click **Local trucks** above the map. Check the proposed route for
   through truck #0 and use **Follow delivery** on the right to inspect
   a truck that keeps access. Click **Apply plan** in the right panel,
   then **Play** in the top bar. The simulation pauses at the first
   vehicle on the block or bypass and at peak queue. **Final** shows
   the result. Seven trucks detour at seed 42.
2. Click **Close bypass** above the map. The proposal now shows seven
   trips without routes. Check the **No route** column before comparing travel
   times. Click **Cancel** on the right to keep the previous run intact.
3. Click **Four lanes**. Select a parcel to see its use and whether the
   work takes land or removes a building. Inspect the sidewalks, cycle
   lanes and median below the map. **Cancel** or Escape returns to the
   same paused tick. **Apply plan** restarts the chosen design at tick 0.
4. Try **Custom JSON** and apply the alternative. Select **Check replay**
   in the lower right to compare every selected-plan record, including
   final trip outcomes. The first mismatch is saved under
   `%LOCALAPPDATA%\CitiesSpire\street-differences`.

The comparison table reports full runs even during preview. **Left** counts
unfinished trips with a route. **No route** counts requests that could not
start because no legal path existed for that vehicle. They remain in the
request total and the JSON field `unserved`. Mean time includes
off-map waiting for completed trips. Faster, slower and net saved compare
only IDs that finished in both plans. Net saved sums original minus
proposed travel times. Compare lost access separately. The map only shows
traffic on this block and its schematic bypass, while counts cover the
entire network. The playback clock stops at the later finish. Each trace
contains only its own committed ticks.

**Fixture assumptions.** Trucks entering from the east and leaving south
are the designated local deliveries. Truck slots 6 and 10 qualify for
seed 42. A driver chooses a permitted lane by stable slot modulo the number
of eligible lane keys in sorted order. Each lane holds three vehicles and
takes four free-flow ticks. The optional bypass holds eight per direction
and takes 14 ticks. These are illustrative capacities. The experiment
models access before entry and lane continuity through the junction.
It omits lane changing, walking and cycling.

### Try a data-defined street

Copy [street_example.json](street_example.json) and pass `--custom PATH`
to either street command. Use the Custom JSON button or `--plan custom`
for the headless run. The applied definition is captured in its trace,
so changing the source file later does not change the in-memory replay.

Use version 1, key `custom`, a name and an ordered `parts` array from
north to south. Every part has a unique key, kind, positive width in metres,
direction and access. Use at most 32 parts, 20 m per part and 32 m overall.

| Kind | Direction | Access |
| --- | --- | --- |
| `travel` | Westbound `ba` and optional `ba2` use `west`. Eastbound `ab` and optional `ab2` use `east`. West comes first. | `all` or `local`. Cars can use both. Only local trucks may use a local lane. |
| `median`, `sidewalk`, `bike`, `shoulder` | `null` | `null` |

The [catalog](street_catalog.py) compares the centered footprint against
14 synthetic parcel and building rectangles. Contact at an edge alone
does not count. New land measures the full 100 m strip beyond the existing
right-of-way. A parcel can lose frontage while keeping its building.
The lanes keep their IDs across designs for this block. A custom street
requires no executable plugin.

## Compare rules across languages

Rule lab uses the same [driver and fork](#compare-detour-policies) as
#0027. Use installed Python 3.15 and Node.js on PATH. There are no
packages to install or services to start. You MUST use only trusted peers.
This prototype runs the peer directly. It has no general plugin loader
or consent dialog. The [release policy](../../docs/adr/0004-plugin-determinism.md)
requires fresh approval on every load for plugins with unknown or
nondeterministic behavior. Passing this demo alone earns no badge.

```shell
python -B prototypes/milestones/binding_demo.py --seed 42
python -B prototypes/milestones/binding_study.py --seed 42 --mode all
```

1. Click **Compare rules** in the dark top bar. The five checks compare
   60 committed turns each. A JavaScript observer sees the chosen route
   after the decision commits. A JavaScript replacement makes the same
   choice as the Python rule. Both leave the stock turn bytes unchanged.
2. Compare the gold and mint routes. The modified rule avoids an occupied
   side street. At seed 42 it sends driver #60 to the freeway at tick 30.
   The remaining checks compare it to the Python equivalent, repeat it
   and restore from a stock checkpoint at tick 29 before attaching the
   stateless rule. The intended change from stock is shown separately.
3. Click **Test replies** in the middle of the three buttons. Watch
   the host restore order and reject batches with missing, conflicting,
   stale, unknown or incompatible replies. A slow reply never selects a
   default route.
4. Click **Batch costs** at the far right. Compare median batch time
   and cost per decision across four synthetic loads. Use Space to rerun
   the current experiment. Keys 1, 2 and 3 select and run each experiment.

Headless `--mode` also accepts `compare`, `faults` and `batch`. It prints
JSON and returns a failure status for an unexpected result. The map's
comparison trace records the two distinct policy outcomes in each
`binding_tick`. Reply tests and batch timings stay outside committed turns.
The first unexpected pair of differing turns is saved in
`%LOCALAPPDATA%\CitiesSpire\binding-differences`.

See the [portable contract and examples](../../docs/detour-wire.md)
and [MAK VR-Link acknowledgment](../../CREDITS.md#simulation-interoperability).
Only the local pipe example is implemented. The target set of first-class
plugins for 1.0 is described in [Modding](../../docs/modding.md#replaceable-transports).

## Restrict a U-turn across two junctions

```shell
python -B prototypes/milestones/path_demo.py --seed 42
python -B prototypes/milestones/path_study.py --seed 42 --side south --check
python -B prototypes/milestones/path_study.py --seed 42 --side north --no-bypass --check
```

**Two lefts** opens with the south return selected. At the bottom of
the avenue, a driver enters from the south and turns left at B. Turning
left again at A would bring the driver back south. The restriction only
applies to that sequence. The map shows the current run. The table and
queue chart preview both full runs before you commit.

1. Click **Apply U-turn ban**, then **Play**. The cyan trip pauses in
   the median at tick 7. With entry history, the new route goes via the
   west bypass. A driver entering the same median from the east can
   still turn left at A. Either left on its own remains legal.
2. Resume to **Peak queue** or use the chart to inspect a particular
   tick. The peak marker refers to the restricted run. Compare the
   same requested movement in the Open and Ban columns. Click a movement
   row to trace that route and follow one of its drivers in either run.
   The highlighted route can change without changing the rule. **Final**
   advances to the later finish. Each trial stops recording when it ends.
3. Select **Close bypass** with the ban applied. Both simulations restart
   on that network. Watch how many trips lose their route entirely.
   **Open bypass** restores access via the detour.
4. Choose the top **ENTER**, then the top **EXIT**, or select **North
   U-turn** to preview the opposite restriction. Only one ban is active
   at a time. Escape cancels a pending selection. **Check replay** repeats
   both plans and compares every committed turn with its own reference.

The same 56 requests run through both plans. A seeded fixture includes
both returns, each separate left and through trips. One driver per end
starts with the direct plan if a legal route exists. On reaching the
median, drivers replan from the segment they occupy with their actual
entry history. Requests with no route stay unserved outside the network.
The [router](path_rules.py) remembers the most recent segments relevant
to bans. After a road edit, `Network.inspect_rules` reports missing links
and broken turns. Repair those rules explicitly. The preview lists simple
paths on this example network. A general road editor is future work.

Mean travel covers completed trips from requested departure to final exit,
including time queued off map. Missing trips have no travel time. The
change column is blanked with a dash if either run fails to serve the
whole group. The table shows five movements and the overall total across
all ten. The JSON includes every movement and actual path. Waiting counts
a stopped vehicle at most once per tick. Spillback measures ticks in
which a leading vehicle finds no available downstream space, even at a
red signal. It can overlap waiting and should never be added to it.

This is a synthetic, single-process test of finite storage. Each link
has one lane. Cars and trucks use the same space and speed. Both signals
alternate eight ticks per phase. One vehicle can occupy each junction
for a two-tick crossing after reserving space beyond it. Link processing
uses stable key order. This fixture does not model real signal clearance
intervals, driver acceleration or calibrated travel times.

Each [trace](#live-playtest-traces) has one `path_frame` per committed
tick, including the initial state, replan events, queues and final trip
outcomes. The replay check compares a fresh simulation against each
in-memory run. The first differing pair goes to
`%LOCALAPPDATA%\CitiesSpire\path-differences`. See the
[Junction Boxes acknowledgment](../../CREDITS.md).

## Reroute around roadworks under load

```shell
python -B prototypes/milestones/roadworks_demo.py --seed 42
python -B prototypes/milestones/roadworks_study.py --seed 42 --check
```

**What happens when there is nowhere to go after crossing?** Both plans
use the original [trip demand](#compare-trip-demand-by-purpose) and the
same signal schedules. The only intervention is closing the entrance to
outbound Bay lane 2 from tick 18 until tick 62.

1. Start **Roadworks** and press **Play**. At tick 18 drivers already
   on the deck can clear. The first selected commuter, #8 on seed 42,
   changes bridges. Compare the two routes in the lower right.
2. Press Space or select **Queue**. The replay pauses at the largest
   number of vehicles held on the bridges during the closure. Check
   receiving spaces and the upstream green light. Toggle **Both lanes open**
   and **Roadworks** at the same tick.
3. **Reopen** goes to tick 62. **Tick 90** compares both plans after
   reopening. **Find handoff** follows the selected vehicle into a
   reserved receiving space. Use the chevrons to inspect other trips.
4. **Final** shows the last arrival for that plan. **Check 2 workers**
   independently replays both plans in two local processes and compares
   every committed turn against the direct run. A mismatch reports the
   first plan and tick and retains both records under
   `%LOCALAPPDATA%\CitiesSpire\roadworks-differences`.

The two chart lines share a time scale. Click to seek, use Left and Right
to step and 1, 2 or 3 to change playback speed. The table always shows
both plans. Counts on the diagram use the committed tick. The vehicles
on the decks also show the twelve recorded movement steps per tick.

### Seed 42 results

| Plan | Done / left at 90 | No route | Peak held through 90 | Mean trip | p95 trip | Last exit |
|---|---:|---:|---:|---:|---:|---:|
| Open | 21 / 51 | 0 | 31 | 122.22 | 209.58 | 252.58 |
| Roadworks | 20 / 52 | 0 | 25 | 122.50 | 205.25 | 250.00 |

Both cases served all 72 trips. Twelve took a different bridge between
plans. Two had already selected the affected lane and switched bridges at
closure. Travel times use ticks from the original request to the final exit.
Throughput at tick 90 counts final exits divided by 90. Unserved requests
stay separate from trips in progress. A lower peak on the bridge can
coexist with a longer average trip.

### How the queue travels upstream

- Each direction has five approach places shared between the two crossings.
  Traffic entering from a signal must reserve a place before entering
  the junction, even on green. Local demand can wait outside this link.
  Vehicles choose using connector times, deck times and current load per
  open lane. Drivers redirected to another bridge pay for the new connector.
  Pre-entry lane choices are abstract. Vehicles stay in lane on the deck.
- A queue on the deck preserves order and following space. Cars require
  0.25 deck lengths of spacing, trucks 0.375. Both routes share five
  receiving places per direction, counted from handoff through the exit
  signal and final departure. When those places run out, vehicles stop
  on the deck. When the queue tail blocks entry, the approach backs up.
  These are deliberately short synthetic links with simplified spacing
  and timed admissions. They have no real-world capacity calibration.
- One partition runs the approaches and decks. The other runs receiving
  links and exit signals. At each turn boundary, newly transferred vehicles
  reserve space before the receiver processes them on the next turn.
  Freed space becomes available to the sender next turn. Both the direct
  and two-process paths follow this rule. Runtime covers worker advancement
  and exchange, excluding startup, layout, rendering and replay comparison.
  A single sample does not establish a speedup.

For a storage sensitivity check, pass `--capacity 1` or `--capacity 72`
to the headless command. The latter has room for every request on each
receiving side. In the earlier bridge and demand experiments this link
had unlimited storage. Compare roadworks against its own open baseline.
This experiment uses local processes only.

## Compare trip demand by purpose

```shell
python -B prototypes/milestones/demand_demo.py --seed 42
python -B prototypes/milestones/demand_replay.py --seed 42 --check
```

**What happens to shoppers when the jobs move?**

1. Select **Tick 90** in the header. Switch from **Original sites** to
   **Move jobs**. Only the job cluster moves north. The two bridges and
   signal schedules stay fixed.
2. Click **Shopping** in the table, then **Find changed route**. Compare
   the two routes and the full trip times for that request. **Find on
   bridge** locates the selected vehicle. Use the arrows beside its
   number to follow another request.
3. Select **Final** and compare the route counts. Try **Move freight**
   for a separate relocation from the original layout. At the end of a
   run, switching layouts compares each one's last arrival. Earlier in
   the run the map keeps the same tick where possible.
4. **Verify replay** finishes the active run and repeats it without the
   map. It compares each canonical turn, including the purpose totals.
   **Start** returns to tick 0. Play pauses at tick 90. Space toggles
   playback, arrows step one tick and keys 1, 2 and 3 select the speed.

### How the requests work

This experiment reuses the [two-bridge network](#compare-bridge-capacity-and-route-choice).
One end of each trip is the shared regional gateway, Away. Half the
commuters leave local homes for jobs outside the city and half come in
to work. Shoppers come in and freight trucks leave the depot. Each
departure is drawn on the 12-step simulation clock.

| Purpose | Requests | Departure ticks, upper bound excluded | Target duration |
|---|---:|---:|---:|
| Commute | 32 | 0 to 18 | 100 ticks |
| Shopping | 20 | 20 to 42 | 105 ticks |
| Freight | 20 | 9 to 33 | 110 ticks |

These are synthetic windows and targets. Sites, requests and vehicles
have separate stable IDs. The local site is three ticks from its nearer
bridge and 17 from the other. The Away connector takes two ticks.
Moving a site swaps its two local connector times. Drivers consider both
connectors, deck travel and the estimated entry queue. Trips can change
routes because other drivers changed theirs.

### Reading the table

- **Bay / Gate** counts assigned routes. A request still approaching its
  decision point has no assigned crossing. **Done**, **Left** and
  **No route** account for every request. Left includes future departures.
  **Late** counts completed trips that missed their target. **Mean** is
  request-to-arrival time for finished trips only. Use Final to compare
  the whole cohort.
- **Wait** counts stopped vehicle-ticks including pending admissions.
  **Spill** counts the subset spent in a continuous stopped queue from
  a stop line back at least 45 map units. This measures exposure to a
  queue at a signal. Connector storage is unlimited in this demo.
  [Roadworks](#reroute-around-roadworks-under-load) adds finite storage.
- The diagram highlights the selected trip's path. Vehicle positions on
  the decks use recorded entry, speed and exit timing. The controller
  can change focus, speed or display time without changing a turn.

| Seed 42, final arrivals | Bay / Gate | Late | Wait | Spill | Mean trip |
|---|---:|---:|---:|---:|---:|
| Original | 41 / 31 | 32 | 3,668.3 | 2,419.9 | 103.48 |
| Jobs north | 37 / 35 | 29 | 3,553.7 | 2,349.2 | 103.58 |
| Freight north | 36 / 36 | 32 | 3,585.8 | 2,576.2 | 101.97 |

All three layouts finished 26 trips by tick 90 and eventually served
all 72. Nine shopping trips changed routes when the jobs moved. Seven
switched to Bay and two switched to Golden Gate. The timing differences
apply to these inputs only. Household growth, prices and zoning are deferred.

### Verifying a recording

The headless check runs the playback controller and independently simulates
each layout again. Use the turn file from a completed desktop run to check
an actual playtest.

```shell
python -B prototypes/milestones/demand_replay.py --verify PATH_TO_TURN_FILE
```

Choose the file under [traces/turns](#live-playtest-traces). The seed
and layout select the stock scenario. The verifier regenerates the full
input record, then checks every turn through the last exit, including
missing or extra records. A mismatch returns a nonzero status and saves
the first differing pair under `%LOCALAPPDATA%\CitiesSpire\demand-differences`.
Compare clients for the same layout. Different layouts can legitimately
produce different turns.

## Compare bridge capacity and route choice

```shell
python -B prototypes/milestones/crossing_demo.py --seed 42
python -B prototypes/milestones/crossing_study.py --seed 42 --check
```

1. Start **Bay baseline**. Press **Play** to pause at the largest entry
   queue through tick 90. Select **Widen Bay** or **Add Golden Gate** to
   compare at the same tick. The highlighted plan is active immediately.
2. Click **Tick 90**. Compare finished trips, queues at bridge entrances
   and vehicles stopped beyond the decks. **Peak after** jumps to the
   largest downstream queue in that window. Click the chart to seek.
3. Select **Add Golden Gate** and **Find on bridge**. The cyan vehicle
   retains its identity across plans. The arrows cycle through requests,
   starting with drivers who used the new crossing. Compare the cost
   estimates at the route decision with the three full trip times below.
4. **Last arrival** takes each plan to its own end. The table always
   compares service by tick 90 and travel times for the same trips through
   their final exits. The route shares also cover the full run.

Space toggles playback. Left and Right step one tick. Keys 1, 2 and 3
set 1×, 2× and 4× playback. The command-line check compares every
committed record with a second run, including route decisions and
substep events. If a tick differs it saves both records for inspection.

### What changed for seed 42

The 64 requests include 32 in each direction. Peak queues below count
stopped vehicles in both directions sampled at tick boundaries through
tick 90. Peaks can occur at different times.

| Plan | Bay / Golden Gate trips | Peak entry | Peak after | Finished / unfinished at 90 | Mean trip (ticks) | p95 (ticks) |
|---|---:|---:|---:|---:|---:|---:|
| Bay, two lanes each way | 64 / 0 | 32 | 10 | 26 / 38 | 102.05 | 166.75 |
| Bay, three lanes each way | 64 / 0 | 28 | 24 | 26 / 38 | 99.71 | 163.08 |
| Both, two lanes each way per bridge | 42 / 22 | 23 | 28 | 27 / 37 | 100.21 | 163.25 |

All 64 trips eventually finished in every plan. A request with no route
counts separately as unserved. Widening saved 150 vehicle-ticks in total.
Opening the second crossing saved 117.5. Individual results varied.
With both bridges, 32 drivers arrived sooner, 24 later and eight tied.

Across seeds 42–57 both alternatives reduced the peak entrance queue
and increased the peak after crossing in all 16 runs. Widening lowered
mean trip time in 15, adding the second bridge in 12. Repeat the headless
command with each seed to check the comparison. These are synthetic
workloads and cannot predict travel times on real bridges.

### Assumptions and limits

- Each direction uses the [connected junction](#measure-local-traffic-scaling)
  traffic engine with [automatic signals](#coordinate-two-traffic-lights).
  Every third request starts at the upstream junction. The rest join
  locally. All drivers in a direction use the same downstream junction
  whichever bridge they choose. Signals stay fixed for all three plans.
- Each driver chooses once. The estimate adds access time, deck time and
  a queue estimate of 7.8 ticks per driver already committed to that
  approach divided by the number of lanes. Drivers still on their way to
  the entrance count toward the estimate. Only stopped drivers count in
  the displayed queue. The estimate ends at the far shore.
- The bridge decks use timed lanes with no overtaking. Bay travel takes
  12 ticks and Golden Gate travel takes 16. The next entry in a lane
  follows a car by at least 7.2 ticks or a truck by 9.6, rounded to the
  nearest movement step. Each tick has 12 steps. These are test settings.
  Deck motion between snapshots uses the recorded entry and exit steps.
- The connecting queues still have unlimited space. A jam after the
  bridge cannot block deck traffic yet. Finite storage and worker
  boundaries are part of the [roadworks experiment](../../docs/iterations.md#iteration-2--reroute-around-roadworks-under-load).
  Construction costs and funding remain separate future work.

## Coordinate two traffic lights

```shell
python -B prototypes/milestones/signal_demo.py --seed 42
```

1. Press **Play**. Follow the cyan ring around car #0. Playback pauses
   when the car leaves A and again when it reaches B. Press Space to
   continue or click **At light B** to jump to the second pause.
2. Drag across the two colored rows to inspect one 24-tick cycle.
   Each band names the approach with green. Blank intervals keep all
   approaches red. Preview hides traffic. Escape restores the applied view.
3. Select **Catch first car**, then **Apply & replay**. This moves B's
   green window to cover the first car's observed arrival. A keeps its
   schedule. **Next vehicle** switches among the four initial A-to-B trips.
4. Click **See results** to advance to tick 90. The table compares
   automatic timing with the applied plan at that horizon by default.
   **Show live** compares both runs at the same playback step instead.
5. Try lengthening **Link stays green**. At 11 ticks, B loses its
   clearance interval. At 12, Link and South overlap. Both edits block
   Apply until corrected. **Discard** cancels the preview. **Automatic**
   stages the original timing for replay.

With seed 42 and 44 identical requests, the ten-tick offset eliminated
the lead car's 5.83 stopped ticks at B. The other link arrivals paid for it.

| At tick 90 | Automatic | B delayed 10 ticks |
|---|---:|---:|
| Link wait at B, vehicle-ticks | 66.75 | 97.50 |
| South wait at B, vehicle-ticks | 112.00 | 57.83 |
| East wait at B, vehicle-ticks | 185.75 | 129.50 |
| Total wait at both lights, vehicle-ticks | 926.08 | 846.42 |
| Stops | 99 | 91 |
| Finished trips | 39 | 37 |
| Unfinished trips | 5 | 7 |

The two fixed-time signals admit one approach at a time. Both incoming
lanes follow the same signal and retain their own turn connections.
A green still requires a free junction and exit space. A vehicle already
in the junction keeps its reservation until the rear clears. **Yield**
on green means a previous approach still owns the junction.

The table counts exits per approach. The corridor total counts each trip
once at its final exit. A stop begins with the first stationary step of a
waiting episode, including pending admissions. Spillback counts time a
standing queue extends 45 map units upstream of a stop line. As in
[local scaling](../../docs/local-scaling.md), a trip leaving A for B
retains its ID and becomes eligible next tick. The handoff queue has
unlimited space. This transit interval is separate from stopped time.
B cannot block traffic at A through this link. The schematic compresses
road lengths and shows committed movement at 12 steps per tick.

Use the traffic slider to seek, the arrow keys to step and 1, 2 or 3
for 1×, 2× or 4× playback. A completed [trace](#live-playtest-traces)
includes the initial state and 1,080 movement samples. Scrubbing and
changing focus leave the turn file unchanged.

## Measure local traffic scaling

```shell
python -B prototypes/milestones/scaling_demo.py --seed 42
```

The desktop sweep starts with 16, 32 and 64 pairs of junctions. Each
load runs on one, four and sixteen local workers. To reproduce the
[larger laptop study](../../docs/local-scaling.md), choose unused paths
for the report and full reference files. Allow several minutes for pacing
and about 230 MB of space for the retained turns plus temporary storage.

```powershell
python -B prototypes/milestones/scaling_study.py --seed 42 --loads 16 48 96 --workers 4 8 16 --pace --turns "$env:TEMP\cities-turns" --output "$env:TEMP\cities-scale.json"
python -B prototypes/milestones/scaling_demo.py --report "$env:TEMP\cities-scale.json"
```

1. Select **96 pairs** and **4×**. Click the **1** worker row and
   check the number of ticks over the 250 ms budget. The panel shows
   the first load to miss the p95 target or the largest tested load.
2. Click **16**. The chart selects that row's slowest tick. Click a
   bar or press ← and → to inspect movement, encoding and coordination
   costs. Check the count of identical turns at the bottom.
3. **Run sweep** repeats the selected report's full load and worker list.
   **Sweep + pacing** also times three real playback rates at the largest
   load. The target buttons change the estimate and budget line only.
   The measured rates at the bottom always name their load and worker count.

The dashboard accepts up to five loads and four worker counts including
the reference. The headless tool emits JSON to stdout if you omit
`--output`. Omit `--turns` to discard the full records after comparison.
Opening a saved report is silent. Each fresh desktop measurement records
diagnostics and sends the usual completion checkpoint when enabled. Its
turn-only trace contains traffic counters for each load. Use `--turns`
for full vehicle states, movement steps and events.

## Compare driving rules

```shell
python -B prototypes/milestones/driving_demo.py --seed 42
```

1. Choose **Zipper merge** and press **Next stop**. Both cars have zero
   forward speed. The left car moves sideways. On the right the driver
   has reserved two lanes but has yet to move.
2. Choose **Brake mid-change**. At the first pause, use the left and right
   arrows to inspect steps 2–4. Watch the yellow path and compare the car's
   footprint with its lane reservation.
3. Choose **Full exit** for the 28-trip junction. Compare the open bridge
   with an obstruction. Inspect the queues before and after one space opens
   per exit lane. **Finish** shows total waiting and spillback.
4. Choose **Late turn**. Follow car #3 with and without permission to turn
   from bridge lane 1 into I-280 lane 1. Compare arrivals and misses.
5. Toggle **Other engines** in each case for documented behavior. The
   [comparison and primary sources](../../docs/driving-comparison.md)
   distinguish those observations from the local measurements.

**Space** plays or pauses. Click a vehicle to follow the same trip on
both sides. Click the timeline to inspect any sample.
**Restart** reuses the measured runs. Reopen the lab for fresh timing.
Each case runs three times per variant and compares all raw frames within
that variant. Results are local to the case and the machine.

For machine-readable output, run the following. The JSON includes the
original demo checks, matched results, repeat timings and any divergence.

```shell
python -B prototypes/milestones/driving_study.py --seed 42 --runs 3
```

The [local trace](#live-playtest-traces) records both sides. Match each
vehicle slot to its UUID and type in the starting demand. Inspect the
pause record for the displayed sample after seeking backward.

## Set lane connections and priority

```shell
python -B prototypes/milestones/lane_demo.py --seed 42
```

Alternatively, pause the [two-way map](#run-cars-and-freight-both-ways)
with all three arms built and select **Open lane controls**. The editor
copies the junction position, seed and closed movements into a separate
experiment. The original map keeps its settings.

1. **Play** or press **Space**. Follow the yellow outline around car #3.
   Early advice gives the driver room to change lanes before the stop line.
   Resume to see the rear of the car clear the junction. **Finish** advances
   to tick 90. **Next stop** jumps to the next pause and the right arrow
   advances up to one tick.
2. Choose **Late** under **Advice for car #3**, then **Apply & reset**.
   Play again. Car #3 approaches in the through lane and misses I-280.
   At the end, 28 vehicles have exited but only 27 reached the right place.
3. With **Bay Bridge** selected, choose **1** in the **Lane 1** row
   under **To I-280**. The turquoise arrow shows the proposed turn from
   the median lane into exit lane 1. Keep **Late** selected. Apply and
   finish. The same driver now takes the turn without changing lanes.
4. Try assigning both incoming lanes to the same exit for that movement.
   The preview marks the conflict in red and prevents applying it.
   Turning both connections **Off** instead previews how many trips will
   lose their route. You can apply an intentional closure.
5. Use **Auto rules** to stage the defaults. Choose a road on the map or in
   the panel and set **Priority**, **Yield** or **Stop**. Try **Fill exit**
   to limit downstream space on the bridge. Apply to repeat the run.
   **Discard** cancels a preview. **Undo** restores the last applied layout.

| Seed 42, tick 90 | Correct arrivals | Missed turns | No route | Wait (vehicle-ticks) | Spillback (ticks) |
| --- | ---: | ---: | ---: | ---: | ---: |
| Automatic, early advice | 28 | 0 | 0 | 272.00 | 31.58 |
| Automatic, late advice | 27 | 1 | 0 | 275.92 | 36.67 |
| Added lane 1 turn, late advice | 28 | 0 | 0 | 274.83 | 31.92 |

**Before** shows the preceding design at the same tick. Each run uses the
original 24 regional trips and four extra trips between the southern roads,
one car and one truck in each direction. All six movements carry demand.
Drivers with no permitted path stay off the map. **Left** includes unfinished
routed trips and future departures. A missed turn can leave the map at
the wrong gateway. Only correct destinations count as **Arrived**.

The [junction](lane_controls.py) keeps a single crossing reservation
until the rear clears. Yielding drivers defer to eligible priority traffic.
A stop requires at least one full tick stationary at the line. Priority
cannot override a full exit. The [driver model](lane_flow.py) measures
spillback as elapsed ticks when at least one contiguous stopped queue
extends from the stop line to the dotted detector 45 map units upstream.
This measures queue reach at one junction. The demo has no signals.

Append `--batch` for JSON results across six scenarios. The [interactive
trace](#live-playtest-traces) records applied rules, matched requests,
both bumper positions, lane reservations, movements and before/after
counters. Every substep is recorded even when you skip ahead.

## Run cars and freight both ways

```shell
python -B prototypes/milestones/first_road.py --two-way --seed 42
```

The map opens paused on a player-built junction at (616, 424). **Always
open** removes the bridge exit obstruction. The four movements are open
and 24 trips are scheduled. **Clear** lets you draw your own connection
with the [road editor](#draw-the-first-road).

1. In **Follow a trip**, select **Car** or **Truck** in either direction.
   A yellow ring follows the selected vehicle. Select the same button
   again to cycle through all six trips in that group. The same vehicle
   stays selected across edits, including when it loses its route.
2. Press **Play** or **Space**. The first pause shows a car coming from
   the bridge. Resume to inspect a truck whose front has left the junction
   while its rear still occupies it. **Next stop** skips to each pause.
3. Select **Finish**. In the **I-280** row, click **Open** under **To bridge**
   to close only that movement. Leave **From bridge** open. Select
   **Finish** again. **Before** compares the prior layout at the same tick.
4. Try **Undo** and close the other direction. **Test full exit** limits
   only the lane leading to the bridge, with one space at tick 18 and the
   full exit at tick 23. The map and close-up mark the obstruction.

| Seed 42 at tick 90 | Finished | Unfinished | No route | Peak queue | Stopped vehicle-ticks |
| --- | ---: | ---: | ---: | ---: | ---: |
| All four movements open | 24 | 0 | 0 | 8 | 139.25 |
| I-280 to bridge closed | 18 | 0 | 6 | 6 | 17.83 |
| Bridge to I-280 closed | 18 | 0 | 6 | 6 | 55.92 |

Each closure removes three car trips and three freight trips. All 12
trips in the opposite direction still finish. Each gateway pair has one
physical path in this layout. There is no legal detour and the shared
outside market, Away, cannot connect missing roads.

The comparison shows cars and trucks separately in each direction. **Left**
counts unfinished routed trips including future arrivals. **No route**
counts excluded trips. **Peak** is the largest simultaneous queue in that
group. Peaks can occur at different times. **Wait** sums stopped time for
arrived trips in vehicle-ticks. The [flow model](first_flow.py) conservatively
grants one vehicle at a time access to the junction until its rear clears.

Append `--batch` for headless JSON results including the four groups.
The interactive [trace](#live-playtest-traces) records the selected trip,
allowed movements, matched group counters, departure IDs and bumper positions.

## Draw the first road

```shell
python -B prototypes/milestones/first_road.py --seed 42
```

1. Start with three disconnected stubs. All 20 requested trips have **No
   route**. Click the **+** at US-101, then the **+** at the Bay Bridge.
   The road snaps into place. Ten trips now have a route.
2. Click the I-280 **+**, then the junction. **Example** builds this same
   layout in one click. For a custom layout, select a stub and click inside
   the grid to place the junction. Connect the other stubs to it. Dragging
   between endpoints also works. Click the junction to move it within the
   grid. **Esc** cancels the current drawing.
3. Press **Space** to play. At tick 17, neither approach can fit a vehicle
   and its gap beyond the box. Resume to tick 22. One space opened at tick
   18 and exactly one driver took it. Everyone else waits outside.
4. The exit fully opens at tick 23. At the next pause the highlighted
   truck's nose has cleared the box. Its rear still occupies the intersection,
   so a request to change to the empty second lane is denied.
5. **Finish** the run. Select **Ban** on the I-280 turn and **Finish**
   again. Compare the same trips at the same tick. Try **Undo** or
   **Always open** to change one condition at a time.

| Layout at tick 90 | Finished | Unfinished | No route | Stopped vehicle-ticks |
| --- | ---: | ---: | ---: | ---: |
| Bare peninsula | 0 | 0 | 20 | 0 |
| Both approaches, exit test | 20 | 0 | 0 | 411.50 |
| I-280 turn banned, exit test | 10 | 0 | 10 | 102.75 |
| Both approaches, always open | 20 | 0 | 0 | 68.83 |

**Before** replays the immediately preceding design at the current tick,
even if the previous run stopped early. **Unfinished** includes routed
trips scheduled for later. Queues and stopped time include only vehicles
that have arrived. Trips without a route never enter the road. The ban
cuts measured waiting by dropping ten trips, including five freight trucks.

Edits require a pause and restart the comparison at tick 0. **Restart**
keeps the current layout. **Clear** removes all constructed roads.
**Next stop** jumps to the next pause or the end. The right arrow steps up
to one tick. Keys **1**, **2** and **3** select 1×, 2× and 4×.

This prototype uses [stylized fixed terrain](first_terrain.py), one
[movable junction](first_network.py) and [northbound demand](first_flow.py)
from the two southern roads to the bridge. The Bay Bridge has two lanes
each way. Both legal movements feed outbound lane 1. Lane 2 is available
for testing late advice. Use [two-way mode](#run-cars-and-freight-both-ways)
to add reverse trips.

Use `--batch` for a headless JSON comparison of the first three layouts.
Each interactive edit starts a fresh [trace](#live-playtest-traces) in
the same window session. Every `road_frame` records vehicle IDs, bumper
positions, reservation owner, lane decisions and matched counters, even
when skipping ahead. [Playtest feedback](#automatic-playtest-feedback)
uses the same numeric counters.

## Compare junction guidance

```shell
python -B prototypes/milestones/junction_demo.py --seed 42
```

1. Press **Space** or **Play**. Follow the blue car in both views. Guidance
   arrives at tick 0 on the left and tick 5 on the right. The driver needs
   120 map units of forward travel to change lanes before the solid line.
2. At the first pause, check which lane each driver reached. The turning
   truck yields to oncoming traffic. Even after that car passes, the truck
   needs space beyond the striped box. The north exit releases at tick 14.
3. Resume to see the early driver turn at the second pause. Press **Finish**
   to compare both drives at tick 65. Try **Always open** to remove the
   blockage and restart the same comparison.

**Next stop** advances to the next pause or the end. **Step +1** or the
right arrow advances up to one tick. Keys **1**, **2** and **3** set
1×, 2× and 4× playback. **Restart** keeps the current exit setting.

| North exit | Guidance | Stopped vehicle-ticks | Finished | Unfinished | Missed turns |
| --- | --- | ---: | ---: | ---: | ---: |
| Blocked until tick 14 | Early | 52.67 | 5 | 2 | 0 |
| Blocked until tick 14 | Late | 35.00 | 6 | 1 | 1 |
| Always open | Early | 22.42 | 6 | 1 | 0 |
| Always open | Late | 6.50 | 6 | 1 | 1 |

The late driver spends less time in the turn queue by missing the turn.
Finished counts vehicles that fully leave the scene, including a driver
who had to continue straight. The [junction model](junction.py) has no
return route. Stopped time sums waiting across all seven vehicles.

This is one fixed, unsignalized junction. The seed determines vehicle
identities. Both views use the same positions, traffic and priority rules.
The gap check reserves both lanes during the maneuver. The car follows
an S-curve as it travels forward. Each step limits combined forward and
sideways travel to the distance its speed allows. Stopping also stops
the lane change. These schematic distances have yet to be calibrated.
The earlier blocked-lane prototype still uses four fixed sideways steps.

For a headless JSON summary, append `--batch` and optionally `--open`.
The window records both drives in a single [trace](#live-playtest-traces)
per comparison. Each `junction_frame` contains the vehicle positions,
speeds, events and counters for both drives at 12 steps per tick. Skipping
ahead preserves every step. Pauses and completion use the existing
[playtest feedback](#automatic-playtest-feedback) setting.

## Compare Connected Roads

```shell
python -B prototypes/milestones/connected_demo.py --seed 42
```

1. Start at **30%** guidance. The closure is requested after tick 12.
   The city report arrives after tick 16 and the crowdsourced report after
   tick 28. The delays are measured from the request. Both reports expire
   after tick 36. Only drivers who have yet to choose a road can divert.
2. Compare the two rows. Select a driver group to see who changed roads
   and how each trip fared. The last row lists the trips excluded from savings.
3. Try **1**, **4** or **12** comparable incidents per month. Each projection
   repeats this single measured incident's benefit at the selected frequency.
4. Try **0%** and **100%** guidance. Each setting reruns both feeds at the
   same adoption level. **Next seed** changes demand for a new paired test.

| Seed 42 at 30% guidance | Crowd | City |
| --- | ---: | ---: |
| Report delay in ticks | 16 | 4 |
| Warned before the fork | 4 | 8 |
| Diverted | 3 | 7 |
| Freeway peak stopped | 4 | 3 |
| Freeway wait in vehicle-ticks | 31.58 | 21.75 |
| Surface road peak stopped | 1 | 1 |
| Surface road wait in vehicle-ticks | 1.50 | 1.83 |

Across 87 completed pairs the city feed saves 5.42 travel ticks in total.
Ten drivers gain time and four lose time. Three unfinished pairs are excluded.
At 0% the effect is zero. At 100% the city feed adds 8.75 ticks even though
freeway waiting falls. Travel time includes moving time and the wait to enter.

**Illustrative budget.** The test installation adds sensors to four new
segments at 3,000 credits each, retrofits six existing segments at 5,000 each
and includes a 78,000-credit operations center. Spread the 120,000 upfront
credits evenly over 60 months and add 1,000 credits of monthly IT expenses.
The resulting 3,000 credits per month are incremental to crowdsourcing.
The test compares the same road geometry under both reporting arrangements.

At four incidents per month the cost is 138.46 credits per net travel tick
saved at 30% guidance. The [budget calculation](connected_study.py) uses
unrounded travel times. It omits the ratio unless savings are positive.
These assumptions describe a game experiment. No real municipal prices,
live traffic feeds or conversion to real minutes are involved.

For headless JSON results run the following.

```shell
python -B prototypes/milestones/connected_study.py --seed 42 --percent 30 --incidents 4
```

The [feed comparison](connected.py) holds the 90 trips, subscriber IDs,
physical incident, stock policy and 60-tick window fixed. Each feed MUST
replay identically with one and multiple workers. The window logs
`feed_tick` records and a final `comparison` with itemized costs, assumptions
and individual outcomes. [Playtest feedback](#automatic-playtest-feedback)
sends a bounded numeric summary when enabled.

## Inspect the city feed

Select **Signal lab** in Connected Roads or start the experiment directly.

```shell
python -B prototypes/milestones/connected_demo.py --signals --seed 42
```

- At **30%** guidance, press **Play** from tick 30. Driver #46 sees the
  surface road's next green narrow from 2–6 seconds to 2 seconds at tick 34.
  The light turns green at tick 36. Use **Step**, **Back**, **Next driver**
  or the recorded phase strip to explore. One tick equals one simulated second.
- **Next seed** shows seed 43. In the separate routing test, segment times
  send driver #46 to the freeway. Accounting for the projected light wait
  sends the same driver to the surface road. Compare the predictions with
  both measured trips. A forecast can be wrong.
- **Signal costs** compares the two feeds with the same actuated controller
  on both runs. **Original** restores the unmetered comparison above. The
  routing test never contributes to the budget calculation.

The [controller](signals.py) reads the preceding lane state before movement.
Either a queue or a vehicle within 100 map pixels of the stop line can call
for service. Both freeway lanes share green. A green lasts at least three
ticks and can extend to eight with competing demand. Without a competing
call there is no fixed end. The prototype combines change and clearance
into one all-red tick, with no separate yellow phase.

The city publishes [segment measurements](city_feed.py) for the last five
completed ticks. Mean speed includes stopped vehicles. Mean on-road travel
time uses completed transits, from admission to exit. Missing samples show
as a dash. Driver guidance uses only the bulletin available at that tick.
The replay strip shows recorded history for the player.

The separate [routing test](signal_eta.py) varies only one driver's choice
between segment estimates and an estimate adjusted for the next signal.
It follows #46 when eligible, otherwise the first warned freeway driver.
It excludes past stops near the light before estimating new delay, allows
two exits per tick, and uses the midpoint of bounded timing estimates.
An arrival beyond the current or next local green falls back to the segment
estimate. No later cycle is extrapolated. “Stopped on red” counts time
stationary near the stop line during red, which can include other congestion.
See [forecast limits and the 80% target](../../docs/traffic.md#how-far-can-a-driver-see).

For JSON output, use `connected_study.py --signals`. Only the city side
publishes driver bulletins. Each `feed_tick` includes the physical signal
state for replay checks. The final comparison contains the city bulletins
and the separate route test.

## Compare guidance adoption

```shell
python -B prototypes/milestones/adoption_demo.py --seed 42
```

1. Compare the **30%** and **100%** rows against the same **0%** run.
   **Users** have live guidance. **Warned** drivers reach the fork while
   the closure report is active. **Diverted** drivers actually change roads.
   A driver already taking the surface road can be warned and stay on it.
2. Select **100%**, then **Stayed on surface road** to see the effect on
   existing users. The unfinished row shows which pairs were excluded.
3. Choose **Next seed** to try seed 43. **Run again** repeats the current
   experiment. **Seed 42** returns to the original inputs.

| Seed 42 | Users | Warned | Diverted | Freeway peak | Surface peak | Travel ticks saved vs 0% |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 0% | 0 | 0 | 0 | 5 | 1 | 0 |
| 30% | 27 | 4 | 3 | 4 | 1 | 9.83 |
| 100% | 90 | 12 | 10 | 4 | 1 | 3.17 |

At seed 42, surface-road stopped time rises from 1.25 to 2.42 vehicle-ticks
between 0% and 100% even though the peak stays at one vehicle. At seed 43,
30% saves 12.17 travel ticks and 100% costs 1.83. The sign changes between
the tested levels. These scenarios cannot locate an exact tipping point.

All 90 trips are eligible. The [assignment model](adoption.py) ranks the
vehicle slots using the seed. The 27 users at 30% stay in the 100% group.
Both roads open at the start. The same right-lane closure is requested after
tick 12 and cleared after tick 36. One report after tick 28 informs guided
arrivals at ticks 29–36. The [stock rule](detour.py) diverts a warned
freeway driver once, at the fork. Every eighth slot normally takes the
surface road. These are [experiment settings](../../docs/traffic.md#what-drivers-know).

Top-line savings include only trips completed at all three levels. The
selected group's table compares trips finished in both that run and the
baseline. Travel time includes waiting to enter. Each road's wait counts
stopped vehicles on the road. Each level MUST replay identically with one
and multiple workers before the dashboard shows savings.

The [headless study](adoption_study.py) prints the JSON comparison with
per-driver decisions and matched outcomes. The native window also logs
each level's movement records and sends one summary per experiment when
[playtest feedback](#automatic-playtest-feedback) is enabled.

```shell
python -B prototypes/milestones/adoption_study.py --seed 43 --workers 4
```

## Compare detour policies

```shell
python -B prototypes/milestones/policy_demo.py --seed 42
```

1. Start with **Empty only**. Both rules receive the blockage report at
   tick 28. At tick 30, one vehicle is on the surface road. The stock rule
   diverts driver #60. The replacement keeps that driver on the freeway.
2. Select **Changed route** and **Stayed on freeway** to see individual
   trip times. Select **Unfinished pairs** to inspect the exclusions.
3. Select **Allow one** to relax the replacement rule. Both policies now
   select the surface road and all 87 completed pairs match in travel time.

| Empty only vs stock, seed 42 | Completed pairs | Faster | Slower | Same | Extra travel ticks |
| --- | ---: | ---: | ---: | ---: | ---: |
| Switched routes | 1 | 0 | 1 | 0 | 0.67 |
| Stayed on the freeway | 72 | 0 | 9 | 63 | 5.25 |
| Stayed on the surface road | 14 | 0 | 0 | 14 | 0.00 |

The [trip report](trip_report.py) pairs IDs across the same 60 ticks and
checks request time, origin, vehicle type and slot. Elapsed time includes
waiting to enter and ends at the first movement step reaching the bridge.
Three of the 90 pairs have an unfinished trip and contribute no savings.
Positive savings favor the replacement. The queue panel separately counts
stopped vehicles and stopped time on each road.

Each rule runs once with one worker and again with four by default.
The comparison is withheld if either replay differs. The window records
per-tick evidence in local JSONL and sends a numeric summary with route
names when [playtest feedback](#automatic-playtest-feedback) is enabled.
For a headless JSON report, run the command below. See the
[callback example](../../docs/modding.md#replace-the-detour-rule) to try your own rule.

```shell
python -B prototypes/milestones/policy_study.py --seed 42 --limit 0 --workers 4
```

## Verify a saved turn

```shell
python -B prototypes/milestones/restore_check.py --seed 42 --tick 30 --workers 16
```

This headless check runs the four [worker replay cases](#replay-across-workers)
twice. The first run uses one worker throughout. The second uses one worker
until the chosen turn, writes a JSON checkpoint, then restores into a new
engine with the requested worker count. The resume path starts at the next
turn. Commands keyed to the saved turn apply before that next turn.

Expect `identical` and every `matching_suffix` to be true. A mismatch returns
exit code 1 and identifies the first turn, field and zero-based byte offset
within that line. To retain the files, specify an unused directory. The
following PowerShell commands also run the saved checkpoint in a separate
process at a third worker count. The writer emits exact bytes to a new file.

```powershell
$out = Join-Path $env:TEMP ("citiesspire-" + [guid]::NewGuid())
python -B prototypes/milestones/restore_check.py --tick 30 --workers 16 --output $out
python -B prototypes/milestones/restore_check.py --resume "$out/case-2/checkpoint.json" --workers 8 --write "$out/remaining.jsonl"
```

Each case has `uninterrupted.jsonl`, `restored.jsonl` and `checkpoint.json`.
The first two MUST match byte for byte. The last command emits turns 31–60
of the blocked-lane case. Use `--trace PATH` instead of `--seed` to supply
commands from a complete original blocked-lane or last-exit recording.

The [checkpoint](traffic_checkpoint.py) keeps vehicles, merge reservations,
warnings, milestone state, rolling road readings, inputs and model settings.
It stores no worker schedule or future results. This experiment supports
stock turn-boundary traffic replays on the same build. Other demos, arbitrary
mods and interactive whole-city loads are outside the current restore scope.

Use the [native port contract](../../docs/turn-contract.md) for the wire
format, fixed inputs and exact file comparison. A match is one acceptance
test. Physical behavior and CPU scaling need independent checks.

## Replay across workers

```shell
python -B prototypes/milestones/replay_demo.py --workers 4 --seed 42
```

The four rows replay open lanes, the blocked lane, and both last-exit
warnings. Each pair uses the same seed, road setup and commands. Construction
is at tick 0. The closure request follows tick 12, clearance follows tick 36,
and the early and late reports follow ticks 28 and 32 respectively.

- Choose **2**, **4**, **8** or **16** to run again with that many threads
  against one. Each green mark represents one matching tick. Select a mark
  to inspect that tick's traffic and elapsed time.
- Look for **240 of 240** matching ticks. Each tick includes all 12 movement
  steps, vehicle positions, merge grants, route choices, arrivals and exits.
  A mismatch highlights the first affected tick and differing field. The
  local trace holds both records for every differing tick.
- Compare the worst tick in each run separately. Small Python workloads can
  spend more time coordinating threads than they save. The worker count
  measures distinct threads executing jobs across the run. It says nothing
  about how many physical cores executed simultaneously.

For a single recorded incident, pass `--trace PATH` instead of `--seed`.
Use a complete JSONL from the blocked-lane or last-exit map. The reader
extracts the seed, initial roads, toggles and delivered report time. Each
worker configuration simulates those inputs anew. The comparison checks
the two replays against each other. Original outcomes, playback controls
and recording IDs are excluded from the inputs.

The [headless runner](replay.py) accepts the same options and prints a JSON
summary per case. A difference returns exit code 1.

```shell
python -B prototypes/milestones/replay.py --workers 16
```

The window writes a [local trace](#live-playtest-traces) for each comparison.
Each `replay_tick` includes the reference state, a candidate state on mismatch
and separate timings in nanoseconds. The final `replay` summary feeds one
automatic checkpoint when playtest feedback is enabled. The headless runner
does not send chat notices.

## Compare early and late warnings

```shell
python -B prototypes/milestones/warning_demo.py --seed 42
```

1. Leave **Early** selected and press **Space**. Both roads lead to the
   bridge entrance. The freeway closure is requested after tick 12 and
   cleared after tick 36 in both runs.
2. At tick **28**, press **Space** to confirm the warning time. Driver #60
   chooses a road at the start of tick 30. At tick **32**, find the blue
   marker. Resume to see when the driver arrives.
3. At tick 60, **Restart** selects the other timing. Start and resume at the
   same pauses. **Late** delivers the report after tick 32, when the driver
   has already passed the fork. The final display compares matched trips
   and both queues. Select either road card for a closer look.

| Seed 42, 90 trips | Early | Late |
| --- | ---: | ---: |
| Driver #60 route | Surface | Freeway |
| Entry tick and movement step | 34, step 5 | 35, step 1 |
| Travel time from fork in ticks | 4.42 | 5.08 |
| Freeway peak stopped | 4 | 5 |
| Surface road peak stopped | 1 | 1 |
| Freeway waiting in vehicle-ticks | 36.92 | 41.75 |
| Surface road waiting in vehicle-ticks | 1.33 | 1.25 |

The early warning saved eight movement steps, or two-thirds of a tick.
Travel time starts at the fork, including any wait to enter the road.
Each road's queue counts stopped vehicles on that road. Network totals
also include vehicles waiting off map.

This [routing experiment](warning.py) gives one driver one report. A known
blockage at the fork triggers a diversion. Other drivers keep fixed routes.
Both approaches share two bridge entries per tick. These are schematic
assumptions for [testing report timing](../../docs/traffic.md#what-drivers-know).

## Watch a zipper merge

```shell
python -B prototypes/milestones/incident_demo.py --seed 42
```

1. Press **Space**. Traffic starts on a two-lane freeway. This experiment
   counts vehicles as they reach the **entrance** to the Bay Bridge.
2. At tick **12**, select **Block right lane** and resume. The crew waits for
   traffic already committed to the work zone to pass. Watch the lower lane
   in the close-up. Use **Slow motion** for quarter speed and **1** to return
   to normal. The tracker highlights a truck until it exits.
3. At tick **36**, look for truck **#62** partway through its merge. Select
   **Clear right lane** and resume. The truck finishes changing lanes before
   the waiting drivers use the gap. Watch the queue drain by tick 60.
4. Select **Restart** and press **Space**. Resume at tick 12 without blocking
   the lane. At tick 60 the comparison opens for the two matched runs.

| Seed 42, same 90 trips | Right lane blocked then cleared | Both lanes open |
| --- | ---: | ---: |
| At bridge entry by tick 36 | 45 | 51 |
| At bridge entry by tick 60 | 87 | 87 |
| Peak queue | 10 | 2 |
| Stopped vehicle-ticks | 96.8 | 10.0 |

The final counts hide the delay. Waiting includes stopped samples on admission
and vehicles held off map. Three trips are still traveling at the end of each run.
The [movement model](incident.py) alternates grants when both lane heads
are waiting. It reserves both lanes during a change. This is a controlled
stop-and-go experiment with simplified demand and a two-vehicle exit limit per
tick. See the [research credits](../../CREDITS.md#driver-behavior-and-field-observations)
for lane-choice research and possible validation data.

## Play the Bay Bridge map

```shell
python -B prototypes/milestones/bridge.py
```

Click a gold **+** on the map or a **Build** button. The first connection
starts a 60-tick run. Try the surface road, connect I-280 and watch the
queue grow. Add the freeway to increase service from one to two vehicles
per tick. Restart repeats the same demand so you can compare strategies.
Space pauses or resumes. Keys 1, 2 and 3 select 1×, 2× and 4×.

For the [accepted Bay Bridge demo](../../docs/iterations.md#accepted-demo--watch-the-queue-reach-the-junction),
add `--demo`. Build both approaches while paused at tick 0. A surface road
with the I-280 connector triggers a pause at tick 40 so you can inspect the
queue and add the freeway. Restart keeps the demo mode and seed.

White cars and longer gold trucks occupy space on the highlighted roads.
Red tail lights mark stopped traffic. Each road has a single line of traffic.
There are twelve movement steps per tick. Distances and speeds use schematic
map units. The street grid in the background is for orientation.

At the junction, drivers compare free-flow travel time and current traffic
on the available links. They keep their choice once they enter a link.
The far end of the bridge releases at most one vehicle per tick with the
surface connection and two after the freeway opens. A queue can block a
junction and spread onto the approaches.

Cars and trucks count as across only when they exit. **Queued** includes
stopped vehicles on the map and vehicles waiting to enter. Each bar shows
the largest queue seen during that tick, including movement steps between
rendered frames. The console experiment below uses the aggregate model.

The offline [base map](peninsula.png) combines [USGS 3DEP elevation](https://www.usgs.gov/3d-elevation-program/about-3dep-products-services)
with [2025 Census TIGER/Line®](https://www.census.gov/geographies/mapping-files/time-series/geo/tiger-line-file.2025.html)
street and water geometry. The north-up map uses UTM zone 10N, 20 meters
per pixel, with its northwest corner at 540000 E, 4186680 N. See
[map credits and source terms](../../CREDITS.md#the-san-francisco-map).

## Compare two mornings

```shell
python -B prototypes/milestones/bridge.py --demo --seed 42
```

1. Build **Surface road** and **I-280 connector**. Press Space. At the tick 40
   pause, turn on **Congestion** and click the Bay Bridge. You should see
   20 of 21 vehicles stopped. Press Space to finish without adding the freeway.
2. After tick 60, select **Restart** and repeat the same setup. At tick 40,
   build **Freeway** before resuming.
3. The comparison opens at tick 60. Look for 50 trips finished in the first
   run and 70 in the second. Click a road to inspect it, then **Compare runs**
   to return to the table.

The window remembers the last finished run across restarts. Abandoning a
partial run keeps that reference. Comparisons require the same seed and the
same trip IDs requested at the same ticks. Both runs cover ticks 1–60.

Click any solid road to see its current queue and mean speed over the last
five ticks, including stops. A vehicle belongs to the road under its front.
Each stopped movement step adds 1/12 of a vehicle-tick of wait. The network
total also includes vehicles waiting off map. Each road gets credit for a
trip that used it once the vehicle exits the bridge. Counting those trips
across roads would count some vehicles more than once.

## Live playtest traces

On Windows the default directory is `%LOCALAPPDATA%\CitiesSpire\traces`.
Map commands that support `--trace-dir PATH` can use another location.
Two streams flush as the run advances.

- The root JSONL records operational diagnostics, including UTC time,
  playback, run IDs and performance. Live playtest notifications use this file.
- The same filename under `turns/` contains committed simulation records
  keyed by tick and substep, with scenario and case information. It starts
  with the first committed sample. Compare its **contents** across runs.
  Timing, recording IDs, tracking selections and pause clicks are excluded.
  A failed turn write leaves diagnostics enabled and records `turn_error`
  at run end.

New sessions and runs use `session_<uuid>` and `run_<uuid>` with
[UUIDv7](https://docs.python.org/3.15/library/uuid.html#uuid.uuid7).
Diagnostic and projected turn records now use v2. Existing v1 recordings
with bare UUIDv4 or UUIDv7 IDs remain readable without rewriting them. To
extract turns from an earlier diagnostic recording, use the following.

```shell
python -B prototypes/milestones/turn_export.py PATH_TO_DIAGNOSTIC_JSONL
```

This projects available samples, including partial runs. Replay comparisons
MUST use the same simulation inputs, event families and turn windows.
A turn export is an observation stream. The [restore check](#verify-a-saved-turn) uses a
separate state snapshot to continue a simulation.

- A window keeps its `session_id`. Restart opens a separate file with a new
  `run_id`. The bridge map also records `previous_run_id`. The file
  name is `<session_id>-<run_id>.jsonl`.
- The default seed is 42. Set `--seed N` to try another city. The same seed
  and departure slot produce the same prefixed vehicle ID across runs, road
  choices and worker counts. Traffic decisions still use the numeric slot
  for ordering. For example, the I-280 truck in slot 5 with seed 42 always
  has ID `vehicle_6b009084-d5cd-4b46-b9bf-b32b50c4c088`.
  Joins by vehicle ID MUST use the whole ID. See the [ID rules](../../docs/turn-contract.md#identity).
- Each `tick_snapshot` captures the end of a simulated tick. Follow a vehicle
  by `id` from `arrivals`, through `vehicles`, to `exits`. The `counters`
  describe that committed state. A vehicle still traveling is in `waiting`
  but only stopped and off-map vehicles count toward `queued`.
- Use `displayed` on a pause or control event to see what the player saw.
  Playback may be partway through a tick. Compare runs by tick and seed,
  ignoring recording IDs, wall time and playback controls.
- On the bridge map, read `road_stats` for the committed tick and
  `displayed.road_stats` for the visible movement step. The `run_end`
  record includes `comparison` with the run IDs, measurement window and
  readings. Before comparing bridge map totals, you MUST verify that
  `complete` and `matched` are true. Other demos can use different fields.
- In the blocked-lane scenario, `incident` distinguishes the requested and
  active closure. Each tick's `lane_steps` records 12 movement samples. Each
  position contains the vehicle ID, front distance and lateral coordinate
  (0 left, 1 right). Map coordinates in vehicle rows include the lane offset.
  Use `rendered_lateral` for the interpolated offset. See `incident_current`
  and `incident_baseline` in the final comparison for the tick 36 counts.
- In the last-exit experiment, `warning` identifies the trip, its report,
  route decision and arrival. Use `displayed.warning` during playback.
  Matched final comparisons include `reference_trip` and `current_trip`,
  each with the peak number stopped on each road.

For a quick check in PowerShell with one window open, read the latest record.

```powershell
$folder = Join-Path $env:LOCALAPPDATA 'CitiesSpire\traces'
$run = Get-ChildItem -LiteralPath $folder -Filter '*.jsonl' |
    Sort-Object LastWriteTimeUtc -Descending | Select-Object -First 1
Get-Content -LiteralPath $run.FullName -Tail 1 | ConvertFrom-Json |
    Select-Object event, tick, seed, run_id, displayed
```

Add `-Wait` to `Get-Content` to follow that run live. After a restart,
follow the new file with the same session prefix. The window title shows
**Trace unavailable** if the game loses write access.

## Automatic playtest feedback

On Windows, the interactive map can send playtest checkpoints to a Codex
chat. This is off by default. You MUST verify the destination thread ID
before enabling feedback. From the intended Codex project thread, run
these PowerShell commands in the repository root.

```powershell
python -B prototypes/milestones/playtest_watch.py enable $env:CODEX_THREAD_ID
python -B prototypes/milestones/playtest_watch.py status
```

Open a new demo window after enabling. The existing watcher checks the
window's JSONL about every 750 ms, including new files on Restart. It
sends the latest pause, completion or early-stop checkpoint for each run
with the session and run IDs, counts and comparison metrics.

Opted-in windows also report left, middle and right button presses inside
the demo, including previews, canceled edits, missed controls and clicks
after completion. A press records the demo, surface, button, position in
local logical pixels, a fixed action code and a small set of state fields.
Street lab reports the previewed plan, selected lot, tracked trip and
access results. A click on the empty map can be a miss. Wait for the
result checkpoint when a button starts a background check.

The separate `clicks/<session_id>.jsonl` under the trace directory keeps
the presses in sequence across restarts. Clicks MUST NOT enter the committed
turn stream. The watcher MUST NOT transmit arbitrary widget text, keyboard
input, screen coordinates, activity in other applications or full vehicle
records.

Chat delivery is best effort for clicks and all checkpoints, including
pauses, completion and early stops. The watcher makes one attempt per
notice. A lost notice MUST NOT affect the simulation.
The watcher groups up to eight consecutive clicks for the same run and can
attach the matching checkpoint. No extra listener is needed.

The setting persists in `%LOCALAPPDATA%\CitiesSpire\playtest-chat.txt`.
Delivery uses the native CLI at `%LOCALAPPDATA%\Programs\OpenAI\Codex\bin\codex.exe`.
The adjacent `playtest-<session_id>.status` records the watcher's latest
activity. A queued message can take time to reach a busy chat.
Turn off future notices for all windows
with `python -B prototypes/milestones/playtest_watch.py disable`. Reopen the
map after changing the destination.

## Scripted milestone demo

Run a scripted San Francisco scenario. The demo prints each check, how many rules ran, the elapsed
microseconds and any newly earned badges.

```shell
python -B prototypes/milestones/demo.py --mod prototypes/milestones/example-mod.toml
python -B prototypes/milestones/demo.py --catalog
```

## Write a milestone

The [stock pack](stock.toml) and [example mod](example-mod.toml) use the same
loader. Add a TOML file with one or more entries like this one.

```toml
[[milestone]]
id = "peninsula.morning-express"
name = "Morning Express"
when = "population >= 10000 and connected('us101', 'bay_bridge', 'freeway')"
```

Pass each additional file with `--mod PATH`, or substitute your own pack for
the stock one with `--base PATH`. IDs MUST be unique across loaded packs.
Use lowercase letters and digits separated by periods, hyphens or underscores.

Use `--catalog` to list counters, queries, operators and scenario IDs. The
loader validates every branch before the demo starts. Conditions support
counter comparisons to nonnegative integers, queries with quoted arguments,
`and`, `or`, `not` and parentheses. They are limited to 1,024 characters.

| Input | What it measures |
| --- | --- |
| `population`, `peak_population` | Current and highest recorded resident counts |
| `exports`, `completed('project')` | Cumulative commercial exports and completion of a named project |
| `connected('a', 'b', 'mode')` | Legal travel in both directions between distinct gateways |
| `any_connected('mode')`, `all_connected('mode')` | Connectivity of at least one pair or every pair, with at least two gateways |

Use `'road'` for any legal road route and `'freeway'` for routes using only
freeways and ramps. A faster surface route can coexist with a qualifying
freeway. A gateway ends a trip, so passing through the outside world never
connects two gateways.

## Simulation hook

Create a `MilestoneSystem` per city. Deliver population changes, completed
exports, completed projects and committed road snapshots through its four
event methods. Each directed link represents a legal move. The transport
model is responsible for encoding one-way roads and turn restrictions.

Call `advance(simulation_second)` on the simulation clock. The first check
evaluates every rule. Later checks evaluate pending rules only when an input
changed. Each unlocked milestone emits once per run. The default interval
is five simulated seconds. Try `--interval 10` to change it.

The evaluator samples the latest network. A connection built and demolished
between checks earns no badge. Population peaks and completed events survive
the gap. Connectivity is computed on first use per network and mode, then
shared across all interested rules.

The demo uses a small scripted network. Timings cover the milestone check
including any lazy graph traversal. Snapshot construction happens separately.

## Traffic run

Run a 60-tick Bay Bridge experiment in a Windows terminal. Space pauses and
resumes. Keys 1, 2 and 3 select 1×, 2× and 4× respectively.
The display compares requested speed with the measured rate over up to
eight completed tick intervals. All progress lives in memory for one run.

```shell
python -B prototypes/milestones/traffic.py --seed 42 --workers 4 --speed 2
```

US-101 gains a surface connection at tick 6, a freeway bypass at tick 11
and an I-280 interchange at tick 21. Trips enter only from connected
gateways. Two vehicles can cross per tick in this small queue model.
The scenario tests ordering and contention. Its throughput says little
about the eventual performance of a full lane simulation.

Copy [turn.toml](turn.toml) and pass the copy with `--graph PATH`. Each
entry names a result, the model that produces it and the inputs it reads.
For example, change the crossings entry to
`crossings = ["freight_first", "eligible"]` to prioritize trucks.
[turn.py](turn.py) lists the available models and input types. The loader
rejects missing inputs, incompatible types and same-turn cycles. See the
[dependency diagram](../../docs/simulation.md#first-turn-graph).

For an unpaced comparison, use `--batch` or run outside a Windows terminal.
Each line records arrivals, crossings, queue length and badges. Changing the
worker count MUST give byte-identical output for the same seed and graph.

```shell
python -B prototypes/milestones/traffic.py --seed 42 --workers 1 --batch
python -B prototypes/milestones/traffic.py --seed 42 --workers 7 --batch
```

## Tests

Run `./lint.ps1` from the repository root in PowerShell for both languages.
Use `-Scope Python` or `-Scope Rust` for just one. The script checks
formatting without editing files and stops if a tool is missing or fails.

### Rust

Use [rustup](https://rust-lang.github.io/rustup/basics.html) to install
or update the stable toolchain. The [project toolchain](../../rust-toolchain.toml)
selects stable with Clippy and rustfmt. Run `rustup update stable` to
advance an existing installation and `rustup check` to check for updates.
The checks themselves don't run an updater. Use `cargo fetch --locked`
once per fresh cache or lockfile change before the frozen checks.

```shell
cargo fmt --all --check
cargo clippy --workspace --all-targets --all-features --frozen -- -D warnings
cargo test --workspace --all-targets --all-features --frozen
python -B prototypes/milestones/native_lab.py --seed 42 --inject
```

The [workspace](../../Cargo.toml) checks the same Rust source that Native
lab compiles directly. Its [Clippy policy](https://doc.rust-lang.org/stable/clippy/usage.html)
adds selected checks for unsafe operations, lossy conversions, float
comparisons, accidental panics, debugging leftovers and unexplained lint
exceptions. [Test code](../../clippy.toml) MAY use `unwrap`, `expect` and
`panic` to fail fixtures. The workspace denies unsafe code by default.
The Python adapter has a local exception for its foreign buffer. The
leader search takes a Rust slice and forbids unsafe code. The Python
integration tests exercise the actual adapter. New workspace members MUST opt in with
`[lints]` and `workspace = true` in their package manifests.

### Python

Prototype tests MUST run on Python 3.15. Run the checks from the repository
root. Ruff and Pyright are development tools. Install Node.js to include
the JavaScript integration tests. The exercises that run the bundled
JavaScript peer skip without Node.

```shell
ruff check .
ruff format --check .
pyright
python -B -m unittest discover -s prototypes/milestones
```

[Project settings](../../pyproject.toml) focus on incorrect calls and types,
optional values, unsafe defaults and closures, unequal iteration lengths,
imports and stale suppressions. Keep invalid-input tests, and explain any
necessary diagnostic suppression on the affected line.
