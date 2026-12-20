# The last safe start for an exit

A lane can look open and still leave too little room to move into it.
[Exit lab](../prototypes/milestones/README.md#catch-or-miss-an-exit)
compares one car's trip with a one-step change to another driver's arrival.

## What changes

The [engine case](../prototypes/milestones/weave_flow.py) has two parallel
lanes and an entry ramp. White truck #1 requests lane 1 at step 4. Gold
car #0 requests the same lane at step 30 and wants to leave via lane 2.
Blue truck #2 comes from lane 3 and merges into lane 2. Its request is
at step 0 in the upper run and step 1 in the lower run. Only this request
time and its derived creation time differ. All three identities match.
There are twelve motion steps per traffic tick.

Lane 3 ends at 350 map units. The fork is at 480. Lane 1 continues straight
and lane 2 takes the exit. The two paths have equal modeled length and a
rear-clear boundary at 650. A departure records that the vehicle left the
modeled corridor. A driver can depart successfully and miss a destination.

## Why a single step matters

At the first decision, the car travels at 1.8 map units per step.
The [existing lane rule](../prototypes/milestones/choice_flow.py) checks
front and rear clearance. For a vehicle following at speed *v*, it requires
the standing gap plus one step of movement and the modeled stopping distance.

```text
required gap = 7 + v + v² / (2 × 0.32)
             = 13.8625 map units at v = 1.8
```

In both runs there is no follower in lane 2. The front neighbor in that
lane is truck #2. The truck travels 1.8 units less in the lower run by
the time the car tests the gap.

| Step 226, before the move | Earlier truck | Later truck |
| --- | ---: | ---: |
| Gap ahead in target lane 2 | 14.46 | 12.66 |
| Margin over the required gap | +0.60 | −1.20 |
| Gap to the lead truck in lane 1 | 12.06 | 12.06 |
| Decision | Reserve lanes 1 and 2 | Remain in lane 1 |

The upper chart keeps this first test visible. The live following gap
updates **after** each movement and uses the closest leader in any held
lane. The current-lane following rule allows a moving leader to advance.
The lane-entry rule conservatively checks the space before either moves.

A new change also needs 72 units of longitudinal travel, the car's 14-unit
length and a one-step margin of 3.5 units. Its front must start no later
than position 390.5. Car #0 starts at step 226 in the upper run and
releases lane 1 at 273 after the rear clears. In the lower run all 22
eligible checks fail. At step 248 the car is past the cutoff and must
continue in lane 1. The lower car never reserves the exit lane.

## Reading the outcome

The two cars reach the fork at steps 296 and 297 respectively. The viewer
pauses at 345 so the branches are visibly separated. The car brakes first
at step 53 in both runs and again at 277 only in the upper run. The
departures are at 394 and 395. The one-step departure difference says
nothing about how long it would take the driver who missed the exit to
recover downstream. Rerouting beyond the corridor is outside this case.

[The paired recording](../prototypes/milestones/weave_study.py) contains 396
steps, including step zero. Once the upper run drains, its final counts
remain visible without repeating departure events. The playback clock
and camera do not enter committed JSON. **Check replay** compares the
actual recorded bytes with two fresh simulations. A mismatch retains the
first pair under the local `CitiesSpire/weave-differences` directory.

This synthetic test checks decision ordering, braking, clearance and
legal paths. It is neither a field measurement nor a recommended ramp
spacing. For [#0056](iterations.md#bay-bridge-workday-at-full-resolution),
the same constraints need to hold on both shores and under load.
