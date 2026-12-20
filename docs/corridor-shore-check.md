# Corridor comparison and island limits (#0070)

This report checks the assumptions behind the bounded workday.
It checks San Francisco's two ramps, Oakland's freeway groups and the four
Yerba Buena Island (YBI) entry/exit movements. Exact lane pairings remain
synthetic. Local streets, current toll policy and complete vehicle/time
restrictions are outside this model.

## Snapshot and repeatability

Rechecked December 20, 2026 against the existing dated
[Geofabrik Northern California PBF](https://download.geofabrik.de/north-america/us/california/norcal-261218.osm.pbf).
The complete file is 659,497,591 bytes. Measured MD5
`2c0c39a2a392250784e80821d0cf78b1` matches the retained publisher checksum.
Measured SHA-256
`257d5c876ca679cd3adacb04a8a1f30dd7c315da05826542feec20863ab1a63c`
matches both prior shore reports. Header data time is December 18, 2026,
21:21:19 UTC, replication sequence 2946.

The original PBF and prior comparison files remain in ignored
`.private/shore66/` and `.private/shore67/`. New read-only tools and results
remain in ignored `.private/shore70/`. The engine uses none of these files. Reuse the
isolated Python 3.15.2/pyosmium environment, verify the complete checksums,
then rerun the prior-chain check and the bounded YBI scan. The latter selects
highway ways touching longitude (-122.38, -122.35), latitude (37.800, 37.830),
plus restriction relations referencing them. Inspect shared nodes in directed
way order, including intermediate ramp pieces. A crossing on a drawing alone does not establish a connection. Missing lane, access or restriction information leaves
an open question.

## Shore reconciliation

- Re-reading the private San Francisco comparison confirms the connected
  eastbound Essex entrance and westbound Fremont/Folsom exit chains documented
  in [#0066](sf-shore-check.md). The changing ramp section counts and conditional
  street restrictions remain unresolved beyond the short synthetic boundary.
  This adds no evidence for a particular bridge lane pairing.
- Re-reading the private Oakland comparison confirms the connected I-580
  chains and their changing section counts recorded in [#0067](oakland-shore-check.md).
  The eastbound branches have separate destinations. Westbound probes
  start at the final meter lanes. The three upstream feeder groups stay
  in the separate Oakland study.
- The [Oakland independent evidence](oakland-connections.md#evidence-for-the-lane-groups)
  supports approach widening and broad convergence. A final modeled 16-to-5
  fan-in is a synthetic station choice. Historical Caltrans descriptions count
  a 12-to-5 reduction at a different boundary. The precise contemporary merge
  tree and counting boundary remain unverified. Passing model connectivity
  tests cannot settle that real-world question.

## Island map comparison

The completed bounded scan found 780 highway ways and 13 related restriction
relations, including unrelated island roads. Examining the ramp chains in
private confirms directed connections for all four facility movements: the
westbound exit leaves the eastern-span approach, the westbound entrance
returns toward San Francisco, the eastbound exit leaves after the tunnel,
and the eastbound entrance joins toward Oakland. One entrance joins inside
a longer mainline way. Checking only way endpoints would miss it.

The snapshot's ramp sections have changing lane counts and some missing
counts. A single lane at each synthetic boundary does not represent every
physical ramp section. The five-lane mainline sections are consistent with
the existing bridge comparison, but establish no stable lane identity through
an island junction. No exact lane pairing has been taken from this check.

A restriction relation at the westbound ramps' local-road interface prohibits
a direct reversal between exit and entrance. This is outside the short model
boundaries. No other restriction relation references the inspected freeway
ramp pieces. That absence cannot establish unrestricted access. Vehicle,
lane, time and local circulation rules remain unverified. Local streets and
loop-back routes are excluded from the test network.

## Independent island evidence

The December 20, 2026 review used the following agency accounts.

- SFCTA confirms the westbound on- and off-ramps connecting the islands to the
  eastern span opened in 2016. This supports both westbound facility movements,
  without supplying exact lane pairings. [SFCTA East Side Ramps](https://www.sfcta.org/projects/i-80-east-side-ramps-project).
- SFCTA's June 14, 2024 project account describes reconstruction of both
  eastbound on- and off-ramps. This independently supports both eastbound
  facility movements. [SFCTA Southgate project account](https://www.sfcta.org/blogs/southgate-road-project-wins-interchange-project-year).
- Caltrans locates the replacement eastbound island exit on the right after
  the lower-deck tunnel. Its 2023 opening notice describes the former left exit
  as a temporary transition. Do not model that older left exit as a second
  current movement. [Caltrans eastbound exit](https://dot.ca.gov/caltrans-near-me/district-4/d4-projects/eb80-yerba-buena-exit).

The four short single-lane island boundaries in this experiment are synthetic
entries/exits. These sources support their direction and existence, not their
length, lane counts throughout, exact current striping, queue storage, full
local circulation, vehicle classes or lane-specific legality. No agency
geometry, text, map or diagram is copied into the model.

## Attribution and limits

[© OpenStreetMap contributors](https://www.openstreetmap.org/copyright),
provided by [Geofabrik](https://download.geofabrik.de/north-america/us/california/norcal.html)
under [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/).
Follow [OSMF verification guidance, question 4](https://osmfoundation.org/wiki/Licence/Licence_and_Legal_FAQ)
and the [project source policy](iterations.md#corridor-and-ramps). Use map
comparison to identify questions, then require independent evidence for model
corrections. No extracted geometry, literal tags or derived road database is
committed or distributed here. Future redistribution requires a separate
license review. Agreement with this snapshot is not field validation, proof
of unrestricted access or proof of current legal lane-by-lane movements.
