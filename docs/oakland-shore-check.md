# Oakland shore verification (#0067)

This comparison checks the independently drawn [Shore atlas](shore-inventory.md).
It supplies investigation leads for the bridge plaza approaches and MacArthur
Maze directional connectors. It does not supply surveyed lane geometry or
simulation input.

## Extract and repeatability

Compared on December 20, 2026 UTC using the existing Geofabrik
[Northern California PBF](https://download.geofabrik.de/north-america/us/california/norcal-261218.osm.pbf).
No second download was made. Its dated filename is December 18. The header
records December 18, 2026, 21:21:19 UTC and replication sequence 2946.
The measured
complete-file SHA-256 is
`257d5c876ca679cd3adacb04a8a1f30dd7c315da05826542feec20863ab1a63c`.

The read-only check uses Python 3.15 and isolated pyosmium 4.4.0. The PBF
stays in gitignored `.private/shore66/`, and Oakland tooling and derived
results stay in gitignored `.private/shore67/`. No project dependency was
added. The scan selects highway ways touching longitude (-122.345, -122.278),
latitude (37.807, 37.842), then restriction relations referencing those ways.
Only the plaza-to-Maze facilities in the declared corridor are assessed.
Other streets in that bounding window are outside this comparison.

Follow shared-node topology and way order with `oneway` tags, including
intermediate ramp pieces. A visual crossing does not establish a movement.
Repeat against the same dated PBF after checking its complete checksum.

## Comparison findings

- **Direction and facility connectivity agree.** The eastbound I-80 exit
  reaches eastbound I-580 through a continuous directed connector. The
  westbound I-580 entrance reaches westbound I-80 toward the plaza. Shared
  endpoints establish these facility paths despite crossings at different
  levels. They do not establish individual lane-to-lane permissions.
- **The three-lane estimate has a boundary.** The eastbound connector is
  tagged three lanes through its checked pieces, then joins a five-lane
  I-580 section with a separate two-lane incoming branch. The westbound
  connector has three-lane pieces, then a four-lane piece before joining
  I-80. A uniform three-lane drawing compresses that widening and the plaza
  approach. Retain the abstraction until independent evidence supports a
  more detailed model.
- **Turn restrictions remain incomplete.** No restriction relation references
  the checked eastbound connector chain or westbound chain through the
  I-80 approach. That absence does not prove unrestricted movement.
  Lane-turn, HOV, vehicle-access and toll tags elsewhere on the approaches
  need independent confirmation before any legal vehicle rules are modeled.
  The plaza includes parallel branches with different lane and access tags.
  A shared-node path alone is insufficient to choose a legally usable lane.

For repeatable connector inspection, follow eastbound ways 123741579,
11197882 and 617898002 into receiving way 123867433. The separate I-580
incoming way is 52826116. Follow westbound ways 119058993, 28413679 and
11197898 into I-80 ways 1059545804, 123741311, 123741303 and 710721717.
Every consecutive pair in each stated chain shares its directed endpoint.
These snapshot identifiers locate comparison evidence, not engine entities.

## Through-lane sources and destinations

The bounded check supports these freeway groups at facility level.

| Bridge traffic | Oakland-side group in this snapshot | Repeatable references |
| --- | --- | --- |
| Eastbound destination | I-80 east / I-580 west toward the Eastshore Freeway | I-80 split 123741318, approach 123741285, Eastshore way 5165991 |
| Eastbound destination | I-580 east toward Oakland and Hayward/Stockton | Connector 123741579 and receiving way 123867433 |
| Eastbound destination | I-880 south toward Alameda/San Jose | Separate pre-Maze branch 4757625, 708593295, 929636329, then 26999891 and 52774476 |
| Westbound source | I-80 west / I-580 east from the Eastshore Freeway | 123741247, 28413687, 123741382 and 619027322 into 1059545804 |
| Westbound source | I-580 west | 119058993, 28413679 and 11197898 into 1059545804 |
| Westbound source | I-880 north | 617897998, then the plaza-bound branches 4757680 and 710721718 |

Directed shared-node traversal connects each listed group to the bridge-side
I-80 within the window. The eastbound bridge-side reference is 839972874.
The westbound reference is 781148922. I-880 is a distinct branch from the
I-580 connector and must not be silently described as the same movement.
These groups describe possible facility sources and destinations, not demand
shares, unrestricted access or a complete origin/destination inventory.
Local ramps, island access and remote junctions remain outside this check.

The snapshot does not trace a stable individual deck lane identity through
merges, diverges or the toll plaza. **L_E1–5 and L_W1–5 remain model labels.**
No evidence here assigns one of those labels to a particular freeway group.
In particular the check does not establish a specific L_E2–4 / L_W2–4
mapping, and it says nothing about I-280 on the San Francisco side. The
five-lane bridge-side sections and changing approach counts are comparison
leads, not permission to extend or correct the independent network from OSM.

## Independent follow-up

The [Oakland v002 study](oakland-connections.md#evidence-for-the-lane-groups)
uses agency counts at multiple stations and marks every lane pairing
as illustrative. It replaces the original middle-three shortcuts with
a widening, separate branches and two merge stages. The dated map check
above remains a comparison record. The exact merge tree, option lanes
and present-day lane restrictions remain unverified.

## Attribution and limits

[© OpenStreetMap contributors](https://www.openstreetmap.org/copyright),
distributed by [Geofabrik](https://download.geofabrik.de/north-america/us/california/norcal.html)
under [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/).
Consulted the OSM Foundation [verification guidance, question 4](https://osmfoundation.org/wiki/Licence/Licence_and_Legal_FAQ)
and ODbL on December 20, 2026. Discrepancies guide independent investigation.
Do not copy geometry, tags or connectivity into the MIT engine. Any later
redistribution needs a separate attribution, share-alike and data-access
review. Missing tags leave an open question. Agreement with this snapshot
is not field validation or proof of current legal access.
