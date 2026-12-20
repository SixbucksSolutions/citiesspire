# Bay Bridge lane inventory

Which lanes should connect when we start driving both ways? Shore atlas
records what the evidence supports and makes the remaining guesses visible.
[Run the diagram or inspect its JSON](../prototypes/milestones/README.md#inspect-the-bay-bridge-lanes).

## Boundaries and sources

This first corridor has one entry and one exit per direction. The San
Francisco boundary is the named street ramp. The Oakland boundary is the
I-580 connector at the MacArthur Maze. Intervening approaches are compressed
into the illustrated connections. The inventory omits other ramps, island
access, the toll plaza fan, weaving sections and further local streets.

| Direction | San Francisco | Bay Bridge | Oakland |
| --- | --- | --- | --- |
| Eastbound | Enter I-80 at Essex Street | Five through lanes | Leave I-80 for I-580 east on a three-lane connector |
| Westbound | Leave I-80 at Fremont/Folsom Street | Five through lanes | Enter I-80 west from I-580 west on a three-lane connector |

The [Caltrans bridge notice](https://dot.ca.gov/caltrans-near-me/district-4/d4-news/2026-12-08-i80-sfobb-12hr-ramp-lane-closures)
of December 8, 2026 identifies the mainline count and both San Francisco
ramps. We use the normal count outside the announced work. The
[MacArthur Maze study](https://dot.ca.gov/-/media/dot-media/district-4/documents/d4-environmental-docs/80-macarthur-maze-vertical-clearance-project/4k810_pac3compliant-scannedsigpages.pdf#page=18)
describes both Oakland connectors as they existed in February 2020
(section 1.4.1). These are different observation dates. Current striping,
the intervening geometry and lane-by-lane permissions need separate evidence.
See [source review and credits](../CREDITS.md#bay-bridge-lane-inventory).

## Reading the drawing

- **Sourced** marks a facility or a lane count supported by a dated agency
  description. A named ramp can have an unknown lane count.
- **Estimated** marks an assumption. Each San Francisco ramp gets one
  placeholder lane. The five deck slots D1–D5 run from top to bottom on
  each diagram. R numbers restart at each ramp. These labels belong to the
  drawing. The amber dashes are illustrative, including where two segments
  appear to line up.
- **Absent** marks an explicit exclusion. In the test case a synthetic
  local road runs beneath all five deck lanes. No turn connects the levels.
  A facility outside the inventory remains unknown.

We assume a general passenger car can use the example links. We have not
established truck access, bus or HOV rules, time restrictions, shoulder use,
lane widths or speeds. Confirm these before applying real vehicle rules.
The study tests topology only. No travel time, throughput or safe driving
guidance follows from it.

## What the test proves

In each direction the sample connects the SF ramp to D3 and the Oakland
connector's three lanes to D2, D3 and D4 in traffic order. The positive
control follows SF R1 → D3 → Oakland R2 eastbound and the reverse sequence
on the separate westbound links. No lane changes are modeled here.
Each direction also tests five possible turns to the lower road and five
back. All ten must be unreachable even though the paths cross on screen.

The [headless inventory](../prototypes/milestones/shore_inventory.py) emits
`shore-inventory-v1` with source versions, directed links, explicit
movements, assumed uses and stable IDs created at tick and substep zero.
It reuses the [path engine](../prototypes/milestones/path_rules.py).
The adapter uses unit cost and capacity only to check connectivity.
The diagram and command line share the same checks. UI selection, recording
identity and host time stay out of the inventory.

The [two-way test](two-way-bridge.md) exercises separate decks.
[SF ramps](sf-connections.md) connects the San Francisco side. In new
views east and west slot 3 appear as L_E3 and L_W3. The accepted
inventory keys remain unchanged. The [Oakland study](oakland-connections.md)
uses the same source keys with a separate plaza and merge graph.
Its v002 paths supersede the direct D2–4 connections for that study only. The combined check (#0070) remains open for
[#0056](iterations.md#bay-bridge-workday-at-full-resolution).
