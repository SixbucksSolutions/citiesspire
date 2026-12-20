# Oakland bridge connections

[Open the Oakland demo](../prototypes/milestones/README.md#inspect-oakland-connections)
to inspect the plaza side of the [two-way corridor](two-way-bridge.md).
The drawing places the Bay Bridge on the left and Oakland on the right.
The ramp fan is enlarged so the through lines remain visible at the joins.

## What the road shields mean

A bracket groups lanes on one roadway. Select any of the 16 movements
to see its two road names and direction. Gold highlights a selected
branch up to the join. The mint line shows where the through lane
continues. A crossing without a join does not allow a turn.

| Movement in the model | From | To |
| --- | --- | --- |
| L_E1–L_E5 through | I-80 east on the Bay Bridge | I-80 east toward Berkeley |
| Exit 1, 2 or 3 | L_E2, L_E3 or L_E4 respectively | I-580 east toward Oakland and Hayward |
| L_W1–L_W5 through | I-80 west on the Eastshore approach | I-80 west on the Bay Bridge |
| Entry 1, 2 or 3 | I-580 west from Oakland | L_W2, L_W3 or L_W4 respectively |

Entry and exit numbers identify modeled connector lanes. They are not
posted exit numbers. The lane-to-lane assignments in this table are
estimates. The diagram compresses the intervening approach, toll plaza
and weaving sections. It omits I-880 as a drivable branch.

The [SF view](sf-connections.md) uses the same convention. Its through
traffic stays on I-80, which connects with US-101 farther into San
Francisco. Essex Street and Fremont/Folsom Street are separate paths.
A route shield identifies the road at the modeled boundary. It does
not tell us that every car originated on a particular distant freeway.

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

## What is tested

The [shared graph](../prototypes/milestones/shore_graph.py) uses existing
directed links and the accepted deck identities. Its 26 Oakland sections
cover ten deck lanes, ten approach or receiving lanes and six connector
lanes. The layout describes all 19 original source keys. Ten map to
the deck, six reach the I-580 boundary, two SF ramps belong to the
other study and one lower road is explicitly disconnected.

The [Oakland definitions](../prototypes/milestones/oakland_network.py)
place two isolated cars on the middle connector lanes. The
[probe engine](../prototypes/milestones/shore_probes.py) advances
each front by road distance and retains the previous section until the
rear clears it. The two-worker execution submits the probes in reverse
order and commits east then west, as in the serial run.

| Step | Event |
| ---: | --- |
| 87 | The blue car reaches L_W3 from Entry 2 and occupies both sections. |
| 91 | Its rear clears the connector. |
| 271 | The gold car reaches Exit 2 from L_E3. |
| 275 | Its rear clears the through lane. |
| 348 | Both cars finish. The recording includes step zero. |

**Test gaps** removes Entry 2 to L_W3, adds L_E2 to Exit 2 and proposes
a prohibited L_E3 turn to the lower road in a private copy. The real
graph should have zero issues in all three categories. All 16 movements
retain estimated geometry. The [tests](../prototypes/milestones/test_oakland_study.py)
drive each separately, check every ordered pair of distinct endpoints,
compare worker orders and preserve the accepted SF recording at two seeds.

Use Python 3.15 at the repository root with a fresh output path.

```powershell
$turns = Join-Path $env:TEMP 'oakland-0067.jsonl'
python -B prototypes/milestones/oakland_study.py --layout --turns $turns
python -B prototypes/milestones/oakland_study.py --test-gaps --check $turns
```

This verifies the bounded connections. It does not measure real queue
capacity, model competing traffic at the joins or validate travel time.
Combined path coverage remains on #0070.
