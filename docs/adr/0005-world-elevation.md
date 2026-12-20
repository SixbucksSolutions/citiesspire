# ADR-0005 · Use UTM and WGS 84 ellipsoidal height for world positions

**Accepted · 2026-12-20 · Applies to georeferenced 3D positions**

## Coordinate contract

Use **WGS 84 (G2296)** as the reference frame for all three coordinates.
Report world positions in this order, in meters.

| Axis | Quantity | Positive direction |
| --- | --- | --- |
| X | UTM easting | Grid east |
| Y | UTM northing | Grid north |
| Z | Signed height from the WGS 84 ellipsoid | Up along the ellipsoid normal |

Choose one UTM zone and hemisphere for each city map. San Francisco and
the Bay Bridge use zone 10, northern hemisphere (10N). Transform incoming
layers into the map's grid. Keep that grid fixed when a vehicle, tile or
worker crosses a zone boundary. A client can subtract a local origin for
drawing and must retain the transform back to world coordinates.

NGA began using G2296 for orbit and clock products on 2024-01-07.
That date identifies the rollout. Record the coordinate epoch separately
to say when the positions apply. A generic WGS 84 label alone does not
identify a realization or an epoch.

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

- Save the realization, coordinate epoch, zone, hemisphere, source
  reference systems and normalized coordinates with the map. Pin the
  transformations and grid versions used on import. Record unknown
  source metadata explicitly. Never guess an epoch for a time-dependent
  conversion. Adopting a newer realization requires a versioned change.
  Loading or replaying a save preserves its original frame.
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
Numeric encoding and renderer axes remain open. No existing level number
acquires a height in meters.

For a future projection check, project two points with the same G2296
latitude, longitude and epoch but different heights into the same zone.
Verify that X and Y match and both heights survive unchanged. A change of
rendering origin must leave all three saved coordinates unchanged.

For a future import test, place a fixed deck at Z = 12 m above terrain
at Z = −3 m. Lower the terrain to Z = −5 m. The deck must stay at 12 m
while its height above terrain changes from 15 m to 17 m. Replay the
same map after updating the installed reference data and verify identical
positions.

## References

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
