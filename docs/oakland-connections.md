# Oakland bridge connections

[Open Oakland 2](../prototypes/milestones/README.md#inspect-oakland-connections)
and choose **Yield**. In the westbound band, two cars approach one receiving
lane. One slows before the taper. **Merge** shows another conflict closer
to the bridge. The white outlines mark vehicles whose motion is currently
limited by other traffic.

<a id="what-the-road-shields-mean"></a>

## Read the two directions

Oakland is on the right. Lane numbers run from the top down within
each band. Westbound drivers face left, so their left side is down
the page. The gold path follows the selection. Shields and brackets
identify roads at the edges. Entry and Exit numbers are connector
slots in this model, independent of posted exit numbers.

| Traffic | Physical sequence in this scenario | Limits |
| --- | --- | --- |
| Westbound ← | I-580 lands to the driver's left of Eastshore I-80. Traffic spreads through 20 plaza positions, converges to 16 at the meter station and then to L_W1–5. | Plaza numbers run from driver left to right. Every intermediate lane pairing is illustrative. |
| Eastbound → | L_E1–5 widen to eight positions. An I-880 branch leaves before the right three of the six remaining lanes depart for I-580 east. I-80 continues toward Berkeley. | The two I-880 paths, option lanes and exact locations of gains and exits are estimates. |
| Purple branches | A vehicle leaves the I-80 approach on the driver's right and rejoins at L_W1. Other outer paths represent I-880, West Grand and I-580 access. | The three short boundary inputs begin at the plaza. The demo does not simulate individual upstream ramps beyond those boundaries. |

**Scope for #0056.** Keep physical branches, merges and delay. Terry
deferred time-dependent access, occupancy, vehicle exceptions, FasTrak
and toll rules until after #0056. Purple identifies geometry only.
The metering lights are off in this experiment. The station count
includes bypass positions. It does not imply 16 simultaneous green
signals or 20 unrestricted choices.

## Evidence for the lane groups

- The [Bay Area Toll Authority metering project, slide 4](https://mtc.ca.gov/sites/default/files/SFOBB-ML-Upgrade-Project%20Overview-ITS-CA-presentation-2018.pdf#page=4)
  gives the 20, 16 and five cross sections. Its separate HOV-period
  counts describe a different operating condition.
- The [MTC approach inventory](https://mtc.ca.gov/sites/default/files/Current_Conditions.pdf#page=19)
  shows overlapping I-80 and I-580 access. The [2015 approach descriptions](https://mtc.ca.gov/sites/default/files/MTC%20CONOPS%20FINAL%20UPDATE%2020150701_0.pdf#page=108)
  identify left-side I-880 and I-580 access and a separate West Grand
  connection on the right. The [2026 right-side bypass notice](https://www.mtc.ca.gov/news/chp-targets-bay-bridge-approach-stepped-enforcement-campaign)
  describes access from I-80, I-880 and West Grand. The diagram shows
  representative routes through those groups, without a full weave model.
- Alameda CTC describes [eight eastbound lanes by the plaza](https://www.alamedactc.org/wp-content/uploads/2022/11/Northern-Alameda-County-Core-Connections-Plan.pdf#page=32)
  and [the right-side departure after I-880](https://www.alamedactc.org/wp-content/uploads/2021/05/580-DAA_Final-Report_FinalSubmittal3_30_20_MTC.pdf#page=24).
  These are observations at different stations and dates. The intervening
  two-lane divergence is a modeling assumption.
- Street View checks of the [westbound landing](https://www.google.com/maps/@?api=1&map_action=pano&pano=PHzmMWRw9trH-rRque6PIQ&heading=254)
  and [eastbound split](https://www.google.com/maps/@?api=1&map_action=pano&pano=cX8Cb4Hx0chTzZhZCu3RTQ&heading=78)
  corroborate the relative sides. The [October 2025 gantry](https://www.google.com/maps/@?api=1&map_action=pano&pano=rpy8rnXLC6e25GfcNX5Wsg&heading=300)
  illustrates the distinction between HOV, payment and bus signs.
  A sign alone cannot trace a lane through the plaza to a bridge lane.

### Source checks

Caltrans identifies I-80 as the crossing and describes its approach
from US-101 to the East Bay distribution structure in its
[bridge corridor report](https://dot.ca.gov/caltrans-near-me/district-4/d4-programs/d4-transplanning-local-assistance/d4-office-of-system-and-regional-planning/-/media/1f2572ce086c448998519970fbf99667.ashx).
The [state exit list](https://dot.ca.gov/-/media/dot-media/programs/safety-programs/documents/exit/f0017912-80.pdf#page=1)
distinguishes the I-880 and San Francisco exits. Section 1.4.1 of
the [2020 MacArthur Maze study](https://dot.ca.gov/-/media/dot-media/district-4/documents/d4-environmental-docs/80-macarthur-maze-vertical-clearance-project/4k810_pac3compliant-scannedsigpages.pdf#page=18)
describes three lanes on each existing I-580 connector.

On December 20, 2026 we checked Google Maps satellite imagery and
September 2026 Street View captures for context.

- [Eastbound signs](https://www.google.com/maps/@?api=1&map_action=pano&pano=x5kVc5piYCJrQel5PKU5Pg&heading=78&pitch=4&fov=33)
  distinguish I-80 toward Berkeley and Sacramento, I-580 west toward
  San Rafael, I-580 east toward downtown Oakland and Hayward, and
  I-880 south toward Alameda and San Jose. Follow the route direction
  as well as the number. I-580 west shares the Eastshore corridor
  with I-80 east beyond the Maze.
- The [westbound flyover](https://www.google.com/maps/@?api=1&map_action=pano&pano=vnFTRMg55bx5_bBBhgQERA&heading=265)
  shows a three-lane section. The [dated OpenStreetMap check](oakland-shore-check.md)
  found a wider section nearer the plaza. This study models the
  inventoried connector count only.
- [San Francisco signs](https://www.google.com/maps/@?api=1&map_action=pano&pano=gZZiUabJnsdY_V2Bvz6ooQ&heading=230&pitch=2&fov=32)
  separate the US-101 destination from the surface exits. The
  [San Francisco comparison](sf-shore-check.md) and the approach
  imagery do not establish an I-280 origin for a specific deck lane.

The geographic checks identify limitations. No tiles, traced
coordinates or imported map features enter the traffic model.
See [credits and terms](../CREDITS.md#oakland-and-mainline-checks).

## How to reproduce the experiment

The [Oakland graph](../prototypes/milestones/oakland_network.py) uses
`oakland-connections-v002`. Its 82 directed sections have 83 joins and
28 explicit paths. Six connector and ten deck selectors highlight
the relevant sets of paths. All 19 original inventory keys have a
binding or an explicit boundary. Ten deck and six connector identities
are retained. Two SF ramps and a grade-separated lower road stay outside.
This version supersedes the original direct attachments to lanes 2–4
in this experiment. The [inventory](shore-inventory.md), earlier
[two-way corridor](two-way-bridge.md) and [SF study](sf-connections.md)
keep their historical definitions.

The [motion study](../prototypes/milestones/oakland_flow.py) starts nine
vehicles at fixed nonoverlapping positions. Each follows a declared path
using the existing acceleration and braking rule. At a merge, compare the
distance remaining to the first common strip, then use stable slot order
for ties. The following car may approach the taper but must keep its gap
when entering shared space. After a fork, maintain headway until the
leading rear clears the fork by 100 schematic units. Each vehicle holds
both sections while straddling their join. Speeds use the same pre-step
state. One worker handles both directions or two workers run them separately.

**Seed 42.** The eastbound car loses 129 movement steps following a slower
truck through the widening. Two westbound cars lose 18 and 28 steps.
Each comparison drives the same vehicle alone on the same path with the
same starting position. Live delay compares distance reached with solo
progress. Final delay uses actual completion times. All nine finish by
step 857. These synthetic differences isolate interaction in this fixture.
They cannot predict Bay Bridge travel times, merge capacity or safety.

**Test gaps** removes one Entry 2 connection, adds an unsupported
Exit 2 movement and proposes a turn from L_E3 to the lower road in
a copy. **Restore** returns to the live audit. All 28 routes remain
estimates even when the audit is clean. The [tests](../prototypes/milestones/test_oakland_study.py)
drive every path, verify the directional route matrix, check headway
and rear clearance, and preserve accepted SF turn bytes at two seeds.
The [combined shore check](corridor-coverage.md) retains the final
westbound convergence and the eastbound branches.

Use Python 3.15 at the repository root with a fresh output path.

```powershell
$turns = Join-Path $env:TEMP 'oakland-0067-v002.jsonl'
python -B prototypes/milestones/oakland_study.py --layout --turns $turns
python -B prototypes/milestones/oakland_study.py --test-gaps --check $turns
```
