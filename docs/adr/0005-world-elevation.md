# ADR0005 · Use a fixed horizontal grid per map and WGS 84 ellipsoidal height

**Accepted · 2026-12-20 · Applies to georeferenced 3D positions**

> The key words "MUST", "MUST NOT", "REQUIRED", "SHALL", "SHALL NOT", "SHOULD", "SHOULD NOT", "RECOMMENDED", "NOT RECOMMENDED", "MAY", and "OPTIONAL" in this document are to be interpreted as described in [BCP 14](https://www.rfc-editor.org/bcp/bcp14) [[RFC2119](https://www.rfc-editor.org/info/rfc2119/)] [[RFC8174](https://www.rfc-editor.org/info/rfc8174/)] when, and only when, they appear in all capitals, as shown here.

This amendment replaces the UTM-only choice in [the earlier decision](https://github.com/SixbucksSolutions/citiesspire/blob/0aab068dcf36f38f37cc0a549233576483d769dd/docs/adr/0005-world-elevation.md).
Existing maps keep their declared references.

## Coordinate contract

Each map MUST declare a projected horizontal coordinate reference system
(CRS) and a separate height reference. World positions MUST be reported
in this order, in meters.

| Axis | Quantity | Positive direction |
| --- | --- | --- |
| X | Map easting | Grid east |
| Y | Map northing | Grid north |
| Z | Signed WGS 84 (G2296) ellipsoidal height | Up along the ellipsoid normal |

Use **SFCS13** for new San Francisco maps, including the Bay Bridge
corridor. Elsewhere the general default is WGS 84 (G2296) UTM with a
declared zone and hemisphere. A planner can choose another supported
local grid at map creation. Normalize axes and units on import. The grid
MUST stay the same across tiles, workers and both shores. A client MAY
subtract a local rendering origin. If it does, it MUST retain the
inverse transform.

## San Francisco horizontal grid

SFCS13 stands for the **City and County of San Francisco 2013 Coordinate
System**. The “13” identifies the year in the city's name for the grid.

**CitiesSpire SFCS13 v001 (as published 2026-12-20)** is the label for map
details and export metadata. Its [immutable definition](sfcs13-ros8080-m-v001.json)
has ID `sfcs13-ros8080-m-v001`. The publication date and revision apply
to the CitiesSpire definition. The city established SFCS13 in
[Record of Survey 8080](https://sfpublicworks.org/sites/default/files/8080_Conformed%20Copy_040414.pdf),
filed **2014-04-04**, document **2014-J860036**, Book EE of Survey Maps,
pages 147–157. The system name, filing date and coordinate epoch have
different meanings.

Store `profile_revision` as a string of exactly three ASCII digits,
starting with `"001"`. Use the same digits after a lowercase `v` in labels,
IDs and filenames. Ordinary string order then gives `v009`, `v010`, `v011`.
The [original publication](https://github.com/SixbucksSolutions/citiesspire/commit/68b28f4f0638933ed4de2e2732a05aefe8045e23)
preserves the earlier spelling. Padding changes no projection parameters.

| Parameter | Pinned value |
| --- | --- |
| Horizontal reference frame and coordinate epoch | NAD83(2011), 2010.00 |
| Ellipsoid and projection | GRS 80, Transverse Mercator |
| Latitude of origin and central meridian | 37.75° N, 122.45° W |
| Central scale factor | 1.000007 |
| False easting and false northing | 48,000 m and 24,000 m |

The city designed this grid for low distortion within San Francisco.
Measure distortion out to the Oakland approach separately. Keep source
units explicit, especially for surveys in U.S. survey feet.

## Reference frames and time

NGA began using G2296 for orbit and clock products on 2024-01-07.
That date identifies the rollout. Record the coordinate epoch separately
to say when the positions apply. A generic WGS 84 label alone does not
identify a realization or an epoch.

For a WGS 84 latitude, longitude and ellipsoidal height input, retain
the G2296 height at the map's chosen G2296 epoch. Use an appropriate
datum and epoch transformation to obtain NAD83(2011) coordinates at
2010.00 before projecting the horizontal position into SFCS13. A
transformation can require all three coordinates. Keep its intermediate
NAD83 height separate from world Z. The city's SFVD13 elevations use
a distinct vertical datum and require a separate height conversion.

## Vertical coordinate

World Z is signed ellipsoidal height in meters. At each latitude and
longitude, zero lies on the WGS 84 reference ellipsoid. Measure along
the ellipsoid normal, positive outward. A point below the ellipsoid has
negative Z. There is no single global zero point.

A road can store a vertical profile along its centerline. A vehicle can
derive its world position from lane geometry and progress. A bridge and
the road below can share a horizontal location and have different Z.
Changing the terrain underneath a fixed deck leaves the deck's Z alone.

## Import, display and replay

- Save the profile ID, revision, publication date and exact definition
  with the map. Also preserve the horizontal and vertical frames, their
  applicable epochs, source CRSs, units, conversion operations, software
  and grid versions, grid checksums and normalized coordinates. Record
  unknown metadata explicitly. A time-dependent conversion MUST NOT use
  a guessed epoch.
- Published definitions MUST remain immutable. A changed definition MUST
  get a new ID and date. The bare label “SFCS13” cannot select a revision
  on replay. Preserve the saved definition and positions. Reproject only
  as an explicit map revision. Convert at import and export so vehicle
  steps stay in the map's metric coordinates.
- A source labeled only “WGS 84” horizontally does not establish the
  height reference. Preserve unknown elevations as unknown. Require a
  declared vertical reference and known transformation before combining
  elevations from different sources.
- For a global sea-level estimate, use EGM2008 by default. Report the
  model with the result. For compatible heights, orthometric height is
  approximately Z minus the geoid height at that location. Use the
  appropriate transformation for a specified regional or tidal datum.
  Changing the display model leaves world Z untouched.
- Derive height above ground from the difference to the terrain at the
  same horizontal location. For vehicle clearance, compare the roadway
  and the underside of the structure. Local rendering offsets and
  Earth-centered Cartesian Z are different quantities from world height.

## Scope and check

The current 2D prototypes keep their map units and discrete road levels.
The [existing peninsula raster](../../CREDITS.md#the-san-francisco-map)
remains UTM 10N. A future SFCS13 map MUST transform that layer from its
verified source CRS. Numeric encoding and renderer axes remain open.

Implementation is tracked in [#0101](../iterations.md#tagged-backlog).
Check that the projection origin in NAD83(2011) at epoch 2010.00 maps
to (48,000 m, 24,000 m). Verify independent, valid city control points
away from the origin and report round-trip residuals. Change the default
profile and rendering origin, then confirm the saved XYZ and replay bytes
remain identical.

For a future import test, place a fixed deck at Z = 12 m above terrain
at Z = −3 m. Lower the terrain to Z = −5 m. The deck must stay at 12 m
while its height above terrain changes from 15 m to 17 m. Replay the
same map after updating the installed reference data and verify identical
positions.

## References

- San Francisco Public Works documents the [horizontal and vertical
  references](https://sfpublicworks.org/sites/default/files/Datum-H-V%20Simplified%20CCSF%20Version%203.9.pdf)
  and [survey control network](https://sfpublicworks.org/services/ccsf-geodetic-network).
  The [city filing citation](https://media.api.sf.gov/documents/Item_10_Dog_Park_Resolution.pdf#page=8)
  identifies the recorder's document. [McGee Surveying Consulting's
  presentation hosted by NOAA](https://geodesy.noaa.gov/heightmod/2014.11CCSFNOAA-v1.pdf#page=25)
  gives the metric projection parameters.
- [NGA's G2296 announcement](https://earth-info.nga.mil/index.php?action=gnss&dir=gnss)
  dates the change to its orbit and clock products.
- [USGS on UTM coordinates](https://www.usgs.gov/faqs/how-are-utm-coordinates-measured-usgs-topographic-maps)
  and [PROJ on UTM](https://proj.org/en/stable/operations/projections/utm.html)
  describe the grid, zone and hemisphere.
- [PROJ on time-dependent transformations](https://proj.org/en/stable/operations/time_dependent_transformations.html)
  explains the role of the coordinate epoch.
- [NGA's Earth Gravitational Models](https://earth-info.nga.mil/geograv)
  and [NOAA's height conversion guide](https://geodesy.noaa.gov/library/pdfs/converting-gps-to-navd88-with-geoid96.pdf)
  distinguish geoid height from ellipsoidal height.
