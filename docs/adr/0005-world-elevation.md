# ADR-0005 · Reference world Z to the WGS 84 ellipsoid

**Decision · 2026-12-20 · Applies to georeferenced 3D positions**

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

- Use the latest supported WGS 84 realization when creating a new map.
  Record the actual realization, applicable coordinate epoch and source
  reference systems. Pin any transformations and grids used to normalize
  inputs. Keep normalized heights with the map. Opening or replaying a
  save never resolves “latest” again. Reprojection is an explicit map
  revision.
- A source labeled only “WGS 84” horizontally does not establish the
  height reference. Preserve unknown elevations as unknown. Require a
  declared vertical reference and known transformation before combining
  elevations from different sources.
- For a sea-level display, identify the vertical datum and use the
  corresponding transformation. For compatible heights, orthometric
  height is approximately ellipsoidal height minus local geoid height.
  Water levels may use a separate tidal datum. Compare surfaces only in
  a common reference.
- Derive height above ground from the difference to the terrain at the
  same horizontal location. For vehicle clearance, compare the roadway
  and the underside of the structure. Local rendering offsets and
  Earth-centered Cartesian Z are different quantities from world height.

## Scope and check

The current 2D prototypes keep their map units and discrete road levels.
This decision leaves horizontal projection, numeric encoding and renderer
axes open. No existing level number acquires a height in meters.

For a future import test, place a fixed deck at Z = 12 m above terrain
at Z = −3 m. Lower the terrain to Z = −5 m. The deck must stay at 12 m
while its height above terrain changes from 15 m to 17 m. Replay the
same map after updating the installed reference data and verify identical
positions.

## References

The [NGA description of WGS 84](https://earth-info.nga.mil/index.php?action=wgs84&dir=wgs84)
distinguishes the ellipsoid from the geoid. The [NGA reference frame
notice](https://earth-info.nga.mil/index.php?action=gnss&dir=gnss)
illustrates why a map records its realization. Dennis Milbert and Dru
Smith of NOAA's National Geodetic Survey explain [the relationship
between ellipsoidal and orthometric heights](https://geodesy.noaa.gov/library/pdfs/converting-gps-to-navd88-with-geoid96.pdf).
Their example model is illustrative. No conversion grid is selected here.
