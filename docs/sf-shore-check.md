# San Francisco shore verification (#0066)

This comparison checks the independently drawn [Shore atlas](shore-inventory.md).
It supplies investigation leads, not surveyed lane geometry or a road-data import.
The simulation's single ramp lane and L_E3/L_W3 connections remain estimates.

## Extract and repeatability

Compared on December 20, 2026 UTC using Geofabrik's dated
[Northern California PBF](https://download.geofabrik.de/north-america/us/california/norcal-261218.osm.pbf).
The dated filename is December 18. Server Last-Modified is December 19,
2026, 00:04:40 GMT. File size is 659,497,591 bytes. The publisher's
[MD5](https://download.geofabrik.de/north-america/us/california/norcal-261218.osm.pbf.md5)
is `2c0c39a2a392250784e80821d0cf78b1`.
The complete local file matches that MD5. Its measured SHA-256 is
`257d5c876ca679cd3adacb04a8a1f30dd7c315da05826542feec20863ab1a63c`.

Local PBF, extracted tags and analysis tooling remain in gitignored
`.private/shore66/`. None is shipped or used as simulation input.
The read-only check scans highway ways touching longitude (-122.405,
-122.375), latitude (37.780, 37.798), then examines restriction relations
referencing those ways. Follow shared-node topology and way order with
`oneway` tags. Visual crossings alone do not establish connectivity.
Inspect ramp chains through their mainline endpoints, not just named ways.
Repeat with the same dated PBF and verify its complete checksum first.
The local check uses Python 3.15 and isolated pyosmium 4.4.0.
The PBF header reports a data timestamp of December 18, 2026,
21:21:19 UTC and Geofabrik replication sequence 2946. The scan completed
with 4,360 highway ways and 174 related restriction relations in the
comparison window. These totals include unrelated city streets.

## Comparison findings

- **Direction and connectivity agree at facility level.** The Essex
  approach has a directed ramp chain joining the eastbound bridge
  carriageway. The Fremont/Folsom chain leaves the westbound carriageway
  and divides toward its named streets. The shared-node paths support
  the atlas's directional distinction. They do not establish its individual
  lane connections.
- **Single lanes are abstractions.** The snapshot describes several lane
  sections along each ramp. Essex's ramp chain narrows from three to two
  to one. The Fremont/Folsom exit chain has two-lane sections followed
  by three-lane sections and a destination split. The atlas's single lane
  cannot represent this physical detail. These are comparison leads only.
  The historical agency approach count below does not independently
  validate the full ramp chains or current striping.
- **Turn restrictions need follow-up.** At Essex/Harrison the snapshot
  contains a weekday afternoon/evening conditional left-turn prohibition
  from Harrison into the ramp, plus a separate prohibition from Essex
  into Harrison. These concern street movements beyond the atlas's
  abstract ramp boundary. No restriction relation references the examined
  westbound exit chain, but turn-lane tags describe destination choices.
  That absence does not prove unrestricted movement. Current agency
  confirmation of street turns, access and exact lane permissions remains
  missing.
- **Do not infer a legal L_E3/L_W3 connection.** Agreement on ramp
  direction does not independently establish the atlas's modeled merge
  or diverge lane, or truck, bus and time-dependent permissions.

For repeatable inspection, use Essex ramp way sequence 1122562271,
1122562272 and 27772070. Check shared endpoints with the Essex street
approach and bridge way 661905443. Inspect restriction relations 3762595
and 20319667 around the street boundary. For the westbound exit use
619027325, 110361656, 417400771, 111319423, 27397919 and 712552382,
then its two destination branches 667824727 and 397108538. The incoming
bridge way is 1343738800. These identifiers locate verification evidence
in this snapshot. They are not engine entities or imported road definitions.

## Independent agency evidence

The directly consulted [Caltrans December 8, 2026 notice](https://dot.ca.gov/caltrans-near-me/district-4/d4-news/2026-12-08-i80-sfobb-12hr-ramp-lane-closures)
confirms five lanes in each bridge direction, the eastbound Essex entrance
and westbound Fremont/Folsom exit. It does not establish ramp lane counts,
lane-to-lane permissions or ordinary vehicle restrictions.

The directly retrieved [Second Street Improvement Project SEIR appendices](https://sfplanning.s3.amazonaws.com/sfmea/2007.0347E_Draft%20SEIR_Appx.pdf#page=44),
San Francisco Planning, published February 11, 2015, contain the July 7,
2014 Transportation Impact Study. Printed page 28 (PDF page 44) describes
two lanes toward the eastbound I-80 ramp at Essex's southern terminus.
That historical approach description is not a current count for the entire
ramp or evidence for the modeled L_E3 merge. Keep that distinction visible.
Reviewed PDF SHA-256:
`ef94ffa37a130d3da0afb60999da9a87320373cadd8f3f970b2b414102d3246d`.

## Attribution and limits

[© OpenStreetMap contributors](https://www.openstreetmap.org/copyright),
distributed by [Geofabrik](https://download.geofabrik.de/north-america/us/california/norcal.html)
under [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/).
Consulted the OSM Foundation [verification guidance, question 4](https://osmfoundation.org/wiki/Licence/Licence_and_Legal_FAQ)
and ODbL on December 20, 2026. Use discrepancies to investigate independent
evidence. Do not copy OSM geometry, tags or connectivity into the MIT engine.
Any later data redistribution needs a separate attribution, share-alike and
data-access review. Agency evidence above is used only for factual comparison.
No agency text, diagram or PDF is redistributed.

Missing lane, turn or access tags leave an open question. Agreement with
OSM is not field validation, and a snapshot can omit restrictions or changes.
