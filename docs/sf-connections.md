# San Francisco bridge connections

[SF ramps](../prototypes/milestones/README.md#inspect-san-francisco-connections)
tests the San Francisco boundary of the [shore inventory](shore-inventory.md).
It answers two questions. Can each modeled city lane reach its assigned
deck or receiving lane? Can a car drive each route continuously until
its rear clears the far boundary?

## What is connected

| Source | Destination | Movements |
| --- | --- | ---: |
| City-side eastbound approaches | L_E1 through L_E5, matching lane numbers | 5 |
| Essex Street entrance | L_E3 | 1 |
| L_W1 through L_W5 | City-side receiving lanes, matching lane numbers | 5 |
| L_W3 | Fremont/Folsom Street exit | 1 |

The [graph builder](../prototypes/milestones/sf_network.py) reuses the
[two-way corridor](two-way-bridge.md) lane identities, deck edges and
ramp attachments. Each directed strip is one link of the existing
[path router](../prototypes/milestones/path_rules.py). A turn requires an
explicit connection. Diagram crossings do not create junctions.

The exported layout has 22 oriented sections and 12 movements. Its
`source_boundaries` table accounts for all 19 original inventory keys.

- Ten deck keys map to directional lanes ending at the Oakland study boundary.
- Two San Francisco ramp keys map to the named street boundaries.
- Six Oakland connector keys belong to the separate [Oakland study](oakland-connections.md).
- The lower road is explicitly grade separated, with no deck access.

The two ramps and all ten city-side continuations have **estimated
geometry**. Each displayed ramp stands for one modeled path. The drawing
uses the existing third diagram slot in each direction. Those slot numbers
do not indicate actual lane numbering, striping or legal lane assignments.

### Read the lane groups

The shields and brackets label the local mainline as I-80. On the SF
side it continues toward US-101 westbound. Selecting **Essex entry**
highlights the branch while L_E3 stays visible through the join. The
Fremont/Folsom exit similarly branches from the continuing L_W3.
The [source notes](oakland-connections.md#what-the-road-shields-mean)
explain why these road names cannot identify a vehicle's earlier trip
origin. The labels do not change the SF recording.

## Drive both routes

The [study](../prototypes/milestones/sf_study.py) asks the router for each
probe path. The probes travel on separate carriageways without competing
traffic. The gold car drives from Essex toward Oakland. The blue car drives
from the eastern deck boundary to Fremont/Folsom. Each is a passenger
car. No freight, weaving, gap acceptance or adjoining city streets are
evaluated here.

The engine advances a car along its polyline using distance traveled
and the shared acceleration rule. Each body is 14 schematic units long.
Front and rear positions use the same path. Both sections remain occupied
while the car straddles the join. The bridge begins at station 380 on
the diagram. Route distance includes the curve, so it differs from that
horizontal coordinate.

| Step | What to inspect |
| ---: | --- |
| 128 | The eastbound front enters L_E3. Its rear still occupies the Essex ramp. |
| 132 | The eastbound rear clears the ramp. |
| 271 | The westbound front enters the Fremont/Folsom ramp. |
| 275 | The westbound rear releases L_W3. |
| 390 | Both cars have fully cleared the outer endpoints. |

The engine orders the records east then west, even when the two probes
are submitted in reverse order on separate worker tasks. The window can
highlight a different movement without rerouting either probe. The
[regression tests](../prototypes/milestones/test_sf_study.py) also drive
each of the 12 movements separately and check every directed endpoint
pair, physical continuity, identity and rear clearance.

## Reproduce the coverage check

From the repository root use Python 3.15 and an unused output path.

```powershell
$turns = Join-Path $env:TEMP 'bridge-sf-0066.jsonl'
python -B prototypes/milestones/sf_study.py --layout --turns $turns
python -B prototypes/milestones/sf_study.py --test-gaps --check $turns
```

Coverage compares the concrete graph with the required movements from
the inventory and lane-preserving through connections. On the original
graph, all three issue counts are zero. **Test gaps** checks an altered
copy and leaves the live movement paths and recording intact.

- **Missing** means the required Essex entrance to L_E3 is gone.
- **Extra** identifies an additional same-direction connection from
  approach 2 to L_E3 that the inventory does not specify.
- **Illegal** flags an attempted turn from L_W3 to the grade-separated
  lower road.

**Restore** returns to the actual graph audit. **Check replay** compares
the saved 391 records, including the opening step, with a fresh one-worker
execution. The first differing pair is retained in the local diagnostics
directory.

## Evidence and limits

The [Caltrans bridge notice](https://dot.ca.gov/caltrans-near-me/district-4/d4-news/2026-12-08-i80-sfobb-12hr-ramp-lane-closures)
supports the two ramp directions and five lanes per deck. The
[SoMa ramp study](https://www.sfcta.org/sites/default/files/2019-07/Item%208%20-%20SoMa%20Ramps%20Phase%202%20Final%20Report.pdf#page=3)
places the eastbound entrance by Essex and Harrison and the westbound
exit on Fremont between Howard and Folsom. The [dated map and agency
check](sf-shore-check.md) records the remaining lane-count, connectivity
and restriction questions, including the historical Essex approach.
See [credits and sources](../CREDITS.md#san-francisco-shore-check).

The coverage result measures agreement with the declared model. Real
lane permissions, exact ramp dimensions, capacity and travel time still
need independent validation. See the [combined shore check](corridor-coverage.md).

### What the schematic compresses

We visually checked Google Maps satellite imagery and the September
2026 Street View sequences on December 20, 2026. Elevated roadways
obscure parts of the approach from above. Two details matter when
interpreting the single route drawn for each probe.

- At [Essex and Harrison](https://www.google.com/maps/@?api=1&map_action=pano&pano=ApfsUk-luY69p_KqgTxDRQ&heading=132),
  both approach lanes show straight arrows. The right lane also shows a
  right turn. [Farther along](https://www.google.com/maps/@?api=1&map_action=pano&pano=8_e9rBPUdUjjekLrf4dckA&heading=79)
  a single lane is visible between barriers. The Essex probe tests one
  continuous route. It cannot tell us how two queues combine.
- On the westbound exit, a sign separates authorized buses from the
  Fremont/Folsom movement. A [Transbay Joint Powers Authority report](https://www.tjpa.org/files/2019/05/Item12_APTA-Peer-Review-Report-%2B-PPT.pdf#page=101)
  independently describes inbound buses using the Fremont exit before
  joining a dedicated ramp near Harrison. [Farther toward the city](https://www.google.com/maps/@?api=1&map_action=pano&pano=a5PeCmWjheLAAogSAEo4YA&heading=289),
  the signs distinguish Fremont and Folsom. The model ends at the
  combined passenger-car boundary. It cannot test the bus branch or
  individual destination choices.

These observations do not establish L_E3 or L_W3 as real lane
assignments. No Google imagery or traced geometry is included.
