# CitiesSpire credits

Thank you to the researchers, public agencies, open-source developers and
modders who make this work possible. CitiesSpire is independent. Credit here
does not imply sponsorship or endorsement.

## The San Francisco map

The [SFCS13 profile](docs/adr/0005-world-elevation.md#san-francisco-horizontal-grid)
for future maps uses the City and County of San Francisco's
[Record of Survey 8080](https://sfpublicworks.org/sites/default/files/8080_Conformed%20Copy_040414.pdf)
and the [metric parameters presented by McGee Surveying Consulting](https://geodesy.noaa.gov/heightmod/2014.11CCSFNOAA-v1.pdf#page=25).
CitiesSpire records those parameters in its own versioned JSON definition.
No survey files, control-point datasets or conversion grids are bundled.

The [First road terrain](prototypes/milestones/first_terrain.py) is an
original illustration using a fixed coastline and simulated hills. The
geography is approximate. It uses no external imagery or survey data.

The [map distributed with the prototype](prototypes/milestones/peninsula.png)
is our rendering of two geographic sources. The simulated roads and traffic
are schematic. We use the underlying street grid for orientation.

| Source | Contribution and terms |
| --- | --- |
| U.S. Geological Survey, [3D Elevation Program](https://www.usgs.gov/3d-elevation-program/about-3dep-products-services) | Terrain relief. USGS-produced data are generally in the U.S. public domain. [USGS credit guidance](https://www.usgs.gov/information-policies-and-instructions/acknowledging-or-crediting-usgs) |
| U.S. Census Bureau, [2025 TIGER/Line® Shapefiles](https://www.census.gov/geographies/mapping-files/time-series/geo/tiger-line-file.2025.html) | Street and water geometry. The Bureau permits reproduction and requests credit. TIGER/Line® is its registered trademark. [Source terms, chapter 1](https://www2.census.gov/geo/pdfs/maps-data/data/tiger/tgrshp2025/TGRSHP2025_TechDoc.pdf) |

The PNG identifies [Matplotlib](https://matplotlib.org/stable/project/citing.html)
3.11.2 as its rendering tool. Thanks to John D. Hunter and the Matplotlib
contributors. The map uses UTM zone 10N at 20 meters per pixel. The original
elevation tile IDs and acquisition dates were not recorded in the repository.

## Bay Bridge lane inventory

California Department of Transportation (Caltrans), District 4, State of
California. The [Shore atlas](docs/shore-inventory.md) uses these agency facts.

- [December 8, 2026 bridge maintenance notice](https://dot.ca.gov/caltrans-near-me/district-4/d4-news/2026-12-08-i80-sfobb-12hr-ramp-lane-closures).
  We used the nominal five lanes per direction and the names, directions
  and functions of two San Francisco ramps. Temporary closures are excluded.
- [MacArthur Maze Vertical Clearance Project, February 2020](https://dot.ca.gov/-/media/dot-media/district-4/documents/d4-environmental-docs/80-macarthur-maze-vertical-clearance-project/4k810_pac3compliant-scannedsigpages.pdf#page=18),
  4K810/0417000363, section 1.4.1. We used the existing directional I-580
  connector descriptions and lane counts.

We checked those passages and the [Caltrans conditions of use](https://dot.ca.gov/conditions-of-use)
on December 20, 2026 UTC. Caltrans generally places its information in the
public domain unless marked otherwise. We found no separate restrictions
on these agency facts. We reproduce no photos, maps, drawings, agency text,
code or third-party material. The diagram, slot labels, illustrative
connections and grade-separation test are original to CitiesSpire.

## San Francisco shore check

The [SF ramps study](docs/sf-connections.md) uses the Caltrans facts
above and cross-checks the ramp directions against the San Francisco
County Transportation Authority and SFMTA
[SoMa Phase 2 report](https://www.sfcta.org/sites/default/files/2019-07/Item%208%20-%20SoMa%20Ramps%20Phase%202%20Final%20Report.pdf#page=3)
(July 2019 board materials, PDF page 3). San Francisco Planning's
[Second Street study appendix](https://sfplanning.s3.amazonaws.com/sfmea/2007.0347E_Draft%20SEIR_Appx.pdf#page=44)
provides historical context for the Essex approach. Only factual
observations were used. No diagrams, original text or data files
from those publications are included.

Thanks to [© OpenStreetMap contributors](https://www.openstreetmap.org/copyright)
and [Geofabrik](https://download.geofabrik.de/north-america/us/california/norcal.html)
for the independent map comparison. The source database is licensed under
[ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/).
The [verification record](docs/sf-shore-check.md) identifies the extract,
checksums, review method and limitations. No OSM extract, map features or
geometry are included in the simulation. All drawing coordinates and
test movements are independently authored.

We also checked [Google Maps](https://www.google.com/maps/search/?api=1&query=Essex+Street+and+Harrison+Street%2C+San+Francisco%2C+CA)
and Google Street View (September 2026 captures) on December 20, 2026.
The satellite view credited Airbus, Maxar Technologies and Vexcel
Imaging US, Inc. We used those views for visual comparison only.
No screenshots, traced features or Google map data ship with the
project. See the [Google Maps terms](https://www.google.com/help/terms_maps/).
For the separate bus connection we consulted the
[Transbay Joint Powers Authority's 2019 peer review materials](https://www.tjpa.org/files/2019/05/Item12_APTA-Peer-Review-Report-%2B-PPT.pdf#page=101),
the section on the bus ramp. We used only the description of its
function and location, with no reproduction of text or drawings.

## SpatialOS and worker ownership

Terry's engineering experience and Improbable's [SpatialOS demonstration](https://www.youtube.com/watch?v=XXhxI4dKU_E)
informed the [discussion of worker locality](docs/simulation.md#ownership-data-access-and-scheduling).
CitiesSpire treats geographic grouping as an optional optimization and
requires deterministic access across workers. The design is independent.
No SpatialOS source, footage or assets are included.

## Oakland and mainline checks

For Oakland v002 we consulted the Metropolitan Transportation Commission
and Bay Area Toll Authority [metering upgrade overview, 2018](https://mtc.ca.gov/sites/default/files/SFOBB-ML-Upgrade-Project%20Overview-ITS-CA-presentation-2018.pdf#page=4),
[approach conditions](https://mtc.ca.gov/sites/default/files/Current_Conditions.pdf#page=19),
[July 2015 approach inventory](https://mtc.ca.gov/sites/default/files/MTC%20CONOPS%20FINAL%20UPDATE%2020150701_0.pdf#page=108)
and [September 2026 bypass notice](https://www.mtc.ca.gov/news/chp-targets-bay-bridge-approach-stepped-enforcement-campaign).
Alameda County Transportation Commission's [2020 I-580 assessment](https://www.alamedactc.org/wp-content/uploads/2021/05/580-DAA_Final-Report_FinalSubmittal3_30_20_MTC.pdf#page=24)
and [2022 Core Connections Plan](https://www.alamedactc.org/wp-content/uploads/2022/11/Northern-Alameda-County-Core-Connections-Plan.pdf#page=32)
describe the eastbound departure order and lane counts. We used facility
facts only. The lane pairings, curves, traffic and delay experiment are original.

The [Oakland study](docs/oakland-connections.md) uses the Caltrans
MacArthur Maze study credited above. We checked section 1.4.1 against
the proposed construction sections to distinguish observed connector
counts from design alternatives. Caltrans District 4's June 2017
[I-80 bridge corridor report](https://dot.ca.gov/caltrans-near-me/district-4/d4-programs/d4-transplanning-local-assistance/d4-office-of-system-and-regional-planning/-/media/1f2572ce086c448998519970fbf99667.ashx)
and the [state exit list](https://dot.ca.gov/-/media/dot-media/programs/safety-programs/documents/exit/f0017912-80.pdf)
provided road names and regional context. Reviewed December 20, 2026.
Only factual observations were used. No source drawings or text were
reproduced. The schematic and route symbols are CitiesSpire originals.

Thanks to [© OpenStreetMap contributors](https://www.openstreetmap.org/copyright)
and [Geofabrik](https://download.geofabrik.de/north-america/us/california/norcal.html).
The [comparison record](docs/oakland-shore-check.md) gives the
December 18 snapshot, SHA-256, checks and limitations. The source
database is licensed under [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/).
Google Maps satellite imagery and 2025–2026 Google Street View
were consulted for visual context on December 20, 2026. The
[Google Maps terms](https://www.google.com/help/terms_maps/) apply to
those views. Neither map provider's linework, tiles, imagery nor datasets
are distributed with the engine or used as model inputs.

## Bridge corridor check

The [island and corridor verification](docs/corridor-shore-check.md)
uses the San Francisco County Transportation Authority's
[East Side Ramps project](https://www.sfcta.org/projects/i-80-east-side-ramps-project)
and [Southgate project account](https://www.sfcta.org/blogs/southgate-road-project-wins-interchange-project-year),
and [Caltrans District 4's eastbound ramp notice](https://dot.ca.gov/caltrans-near-me/district-4/d4-projects/eb80-yerba-buena-exit).
We used the directions and existence of facilities, with original schematic
paths and estimated lane assignments. No agency artwork or text is bundled.

Thanks to [© OpenStreetMap contributors](https://www.openstreetmap.org/copyright)
and [Geofabrik](https://download.geofabrik.de/north-america/us/california/norcal.html)
for the December 18 Northern California comparison extract under the
[ODbL](https://opendatacommons.org/licenses/odbl/1-0/). The report records
the checksums and the comparison limits. Only verification used this
extract. No OSM geometry or extracted database is distributed.

## Caltrans Bay Bridge counts

Thanks to the **California Department of Transportation, Division of
Traffic Operations**, for the [Traffic Census Program](https://dot.ca.gov/programs/traffic-operations/census).
The [Bay Bridge workday](docs/bay-workday.md#what-caltrans-measured)
uses selected numerical facts from the 2024 traffic volumes, truck AADT
and peak hour reports. That source record links the original workbooks,
station, rows and definitions. The [generator](prototypes/milestones/day_demand.py)
combines the counts with original hourly estimates, truck assignments
and arrival times. Caltrans did not supply or validate the simulation.

Reviewed the workbook prefaces and [Caltrans conditions of use](https://dot.ca.gov/conditions-of-use)
on 2026-12-19. The agency generally treats its own information as public
domain except where indicated. We found no special restriction on these
agency counts. No workbook, illustration, third-party content or code is
redistributed. The project's MIT license covers our original code.

| Caltrans 2024 workbook | SHA-256 of reviewed edition |
| --- | --- |
| Traffic volumes | `d118fd9cbbca0d7200b569a53bd6987f23584ddb4fab9c6b988a1eb3fc072363` |
| Truck AADT | `c3c0a4f0169585f9d9f0019972c365c078e5adc68c71007c405db1492a5d4e0b` |
| Peak hours | `f655af6d4451fe9b65cfa890b4e7aefa51fc72ef593c63fe3d50327acfbec657` |

## Native workday generator

The [Rust workday](docs/native-demand.md) reuses the [Caltrans counts](#caltrans-bay-bridge-counts)
and our own hourly weights. Thanks to the Python Software Foundation
and CPython contributors for the [Python 3.15 random module](https://docs.python.org/3.15/library/random.html).
We implemented the sampling behavior independently for the two fixed
populations. No CPython source is bundled or translated.

The [independent generator](crates/citiesspire-traffic-demand/src/lib.rs) uses a
per-trip draw for new profiles. The [legacy scheduler](crates/citiesspire-traffic-demand/src/sequential.rs)
retains the Python-compatible sequence for the [bridge scenario](crates/traffic-case/src/workday/source.rs).
We use [rand_mt 6.1.0](https://docs.rs/rand_mt/6.1.0/rand_mt/struct.Mt.html)
by the rust-mersenne-twister developers and Ryan Lopopolo, and
[RustCrypto sha2 0.11.3](https://docs.rs/sha2/0.11.3/sha2/) by the
RustCrypto contributors. Array seeding and exact 32-bit output let us
reproduce the reference draws. SHA-512 expands each short seed label.
The algorithm serves reproducible simulation sampling. No security
decision uses these draws.

The unmodified crates are pinned without default features. This adds
eight locked packages including six transitive packages. Using these
libraries avoids maintaining a generator or hash implementation. The
boundary fixes byte order and rules for repeated draws. Check all
requests after any version or target change. We verified the selected
source archives and their license files against the locked packages.
See [third-party notices](THIRD_PARTY_NOTICES.txt) for exact revisions,
copyright holders, license texts and target scope. Retain those notices
in distributed builds and in `traffic-case --notices`.

## Standalone Rust reader

The [native input reader](docs/native-inputs.md) uses unmodified
[serde_core](https://crates.io/crates/serde_core/1.0.230) and
[serde_json](https://crates.io/crates/serde_json/1.0.157) for JSON parsing
and output. It uses [blake2s_simd](https://crates.io/crates/blake2s_simd/1.0.5)
for variable-length BLAKE2s and input fingerprints. The
[`uuid` crate](https://crates.io/crates/uuid/1.29.3) applies the existing
version-4 layout to deterministic entity bytes, formats UUIDs and generates
version-7 recording IDs. Thank you to the Serde, BLAKE2 SIMD and UUID
contributors and the maintainers of their dependencies.
CitiesSpire defines the traffic schema and stable creation keys.

See [third-party notices](THIRD_PARTY_NOTICES.txt) for upstream revisions,
copyright holders, package checksums, license texts and the distinction
between runtime dependencies and packages present only in the lockfile.
Keep those notices and [LICENSE](LICENSE) with distributed executables.
The reader also exposes them through `--notices`.

## Native route choice

Terry cited the lane connectors in [Traffic Manager: President Edition](https://github.com/CitiesSkylinesMods/TMPE)
and his experience splitting road segments for closures at Waze as
design influences. The [history-sensitive fork](docs/native-route.md)
also builds on the junction rules credited in
[path_rules.py](prototypes/milestones/path_rules.py). The Rust implementation
uses no third-party road data, code from those projects or copied artwork.

Thanks to bluss, mitchmindtree and the
[petgraph contributors](https://github.com/petgraph/petgraph) for
[petgraph 0.8.3](https://crates.io/crates/petgraph/0.8.3). We use its
unmodified `DiGraph` and `all_simple_paths` through Cargo. The upstream
algorithm credits NetworkX. CitiesSpire has copied no NetworkX source.
Our traffic costs, road identities, restriction checks and complete-path
ranking are original. We compare total path cost first, then the lexical
sequence of road names and lane numbers. The result is independent of
traversal and hash iteration order. Replay parity remains a required integration check.

The library supplies maintained graph storage and traversal. Enumeration
is restricted to this fixed five-link directed acyclic graph. The iterator can
enumerate factorially many paths on general graphs. This choice makes no
city-scale performance claim. Larger or user-supplied networks require a
separate bounded routing design and measurements.

The exact dependency disables petgraph defaults and enables only `std`.
Its normal/build closure adds fixedbitset 0.5.9, hashbrown 0.15.5 and
0.17.2, foldhash 0.1.5, indexmap 2.15.0 and equivalent 1.0.3 on both
Windows MSVC and Linux musl. Several were already locked for state-study;
they now also belong to the production reader's notice inventory.
These portable Rust packages add no native system library or external data.
We reviewed the archived manifest and path iterator source, verified each
archive SHA-256 against Cargo.lock, and preserved every supplied top-level
license text in [THIRD_PARTY_NOTICES.txt](THIRD_PARTY_NOTICES.txt).
MIT is selected where offered and Zlib for foldhash. The packages are
unmodified. Retain the notices with packaged builds and `--notices`.

Pinning and the narrow feature set make upgrades reviewable and limit the
transitive dependencies. The review covers provenance, license obligations
and the bounded algorithm use. A full security audit remains outside its scope. Recheck upstream maintenance,
advisories, target features and replay behavior before upgrades or expanding
the graph. The exact source revisions and checksums are in the notices.

## Entity storage study

The [developer experiment](docs/studies/0103-results.md) uses the
[hecs contributors' crate](https://github.com/Ralith/hecs) 0.11.4 and
[Bevy contributors' standalone ECS](https://github.com/bevyengine/bevy)
0.20.1, along with Serde, serde_json and BLAKE2s SIMD. Thank you to
the authors and maintainers. We use the libraries unmodified, with
original adapters and a synthetic traffic model. The experiment is a
separate workspace member outside the default build. Neither ECS library
is a dependency of the traffic engine.

The [study notices](crates/state-study/THIRD_PARTY_NOTICES.txt) record
exact packages, sources, revisions, credit, license choices and notices
for the resolved workspace graph. Include these notices and the
[project license](LICENSE) alongside any distributed study executable.

## Tools and inspiration

The optional [Native lab](docs/native-leader.md) uses the local toolchain
from the [Rust project](https://www.rust-lang.org/) and Python's standard
`ctypes` interface. Thanks to the Rust and Python contributors. The
[leader search](crates/traffic-case/src/leader.rs) is an original
implementation of CitiesSpire's existing rule. The
[Python adapter](prototypes/milestones/native_leader.rs) compiles that
module directly without external crates.

The prototype runs on the player's installation of [Python](https://www.python.org/)
and uses [Tkinter and Tcl/Tk](https://docs.python.org/3/library/tkinter.html)
for the overhead view. We distribute the map image and Python source without
bundling those runtimes or Matplotlib.

Colossal Order and the *Cities: Skylines* modding community inspired our
approach to customization. See [the original game and trademark acknowledgment](README.md#inspiration-and-acknowledgment).
[Waze for Cities](https://www.waze.com/partners/wazeforcities) inspired
[Connected Roads](docs/traffic.md#connected-roads). Our [feed comparison](prototypes/milestones/README.md#compare-connected-roads)
simulates its own reports, timings and prices. It uses no live partner feed.

Thanks to the USA Wazeopedia contributors for their
[Junction Style Guide/Interchange](https://www.waze.com/discuss/t/junction-style-guide-interchange/378140).
Their discussion of ramp forks, hybrid layouts and driver guidance informed
our [freeway junction plans](docs/simulation.md#junction-types).
No guide text, diagrams or map data are bundled with the game.

The Australia Wazeopedia contributors' [Junction Boxes](https://www.waze.com/discuss/t/junction-boxes/375456)
inspired the [multi-junction experiment](docs/iterations.md#active-demo--control-a-movement-across-multiple-junctions).
Our independent [routing implementation](prototypes/milestones/path_rules.py)
checks the sequence of directed road segments, including the approach already
taken when replanning. Players select a movement directly on a synthetic map.
No map data, diagrams or implementation from Waze are included.

Thanks to the Wikipedia contributors to [Interchange (road)](https://en.wikipedia.org/wiki/Interchange_%28road%29)
for a starting list of layouts and terms for the [junction catalog](docs/iterations.md#tagged-backlog).
The Texas Department of Transportation's [Roadway Design Manual, chapter 15](https://www.txdot.gov/content/txdotoms/us/en/manuals/des/rdw/chapter-15-grade-separations-and-interchanges-.html)
informed the [Ramp lab](prototypes/milestones/README.md#test-a-missing-freeway-ramp)
question about missing movements. The two levels, legal lane connections,
synthetic detour, traffic and schematic are original CitiesSpire examples.
No external drawing, dimensions, code or traffic data were imported.

## Simulation interoperability

Thanks to [MAK Technologies and the VR-Link team](https://www.mak.com/mak-one/tools/vr-link)
for the precedent of one simulation API across DIS and HLA. This informed
our [transport plugin design](docs/modding.md#replaceable-transports).
CitiesSpire's versioned detour messages, Python adapter and JavaScript peer
are original implementations. No MAK software, headers or example code are
included. The prototype uses the user's own Node.js installation.

## Teaching traffic analysis

The [traffic flow reading guide](docs/traffic-references.md) pairs our
experiments with Ismail Chabini and Amedeo R. Odoni’s
[MIT 1.225J, Transportation Flow Systems](https://ocw.mit.edu/courses/1-225j-transportation-flow-systems-fall-2002/pages/lecture-notes/),
including Richard W. Rothery’s [Car Following Models](https://ocw.mit.edu/courses/1-225j-transportation-flow-systems-fall-2002/resources/carfollowinga/),
and the University of Washington’s [CEE 320 route choice slides](https://courses.washington.edu/cee320ag/Lecture/Route_Choice.pdf#page=2).
The guide links to these teaching materials. The worked examples use
CitiesSpire recordings.

Our [road network terms](docs/words-that-matter.md#what-do-the-roads-look-like-to-the-engine)
also draw on the Zephyr Foundation's [General Modeling Network Specification](https://github.com/zephyr-data-specs/GMNS),
the [Eclipse SUMO documentation](https://sumo.dlr.de/docs/Networks/SUMO_Road_Networks.html)
and the Federal Highway Administration's [microsimulation guidelines](https://rosap.ntl.bts.gov/view/dot/43570/dot_43570_DS1.pdf)
and [multiresolution modeling guidebook](https://rosap.ntl.bts.gov/view/dot/60726/dot_60726_DS1.pdf).
We use their vocabulary. No code or data is included.

The reading guide's note on Bay Area freight regions relies on this source.
No FAF6 data is included in CitiesSpire or used by the simulation.

> U.S. Department of Transportation, Bureau of Transportation Statistics
> (BTS). (2022) Freight Analysis Framework, FAF6 [datasets].
> <https://doi.org/10.21949/fhgm-g335>

The [traffic measures exercise](docs/traffic-measures.md) draws on the
Federal Highway Administration's [Traffic Analysis Toolbox](https://ops.fhwa.dot.gov/trafficanalysistools/tat_vol3/sect6.htm)
and the Virginia Department of Transportation's [I-495 NEXT analysis](https://495next.vdot.virginia.gov/documents/studies/2022-01-14_final_signed_copy_of_i-495_next_ijr_addendum.pdf#page=16).
The example results come from our own synthetic bridge experiment.

## Traffic signals

Audi and Traffic Technology Services described [time-to-green forecasting
in Düsseldorf](https://www.audi-mediacenter.com/en/press-releases/audi-networks-with-traffic-lights-in-duesseldorf-12516/download#page=2).
The Federal Highway Administration explains [actuated controller parameters](https://ops.fhwa.dot.gov/Publications/signal_timing/04.htm)
and [phase timing](https://ops.fhwa.dot.gov/publications/fhwahop08024/chapter5.htm).
These informed our [signal experiment](prototypes/milestones/README.md#inspect-the-city-feed).
CitiesSpire uses its own simplified rules, synthetic detector data and
simulated time. There is no connection to a vehicle or a municipal network.

The Federal Highway Administration's [Travel Time Data Collection Handbook,
chapter 6](https://www.fhwa.dot.gov/ohim/handbook/chap6.pdf#page=4) describes
estimating speed from traffic counts and detector occupancy. It informs how
we distinguish measured speeds from estimates in the navigation design.

Google DeepMind's [traffic prediction research](https://deepmind.google/blog/traffic-prediction-with-advanced-graph-neural-networks/)
describes combining historical traffic patterns and live observations. It
informs our [navigation forecast design](docs/traffic.md#navigation-forecast-design).
The proposed local sampling experiment is our own. We use no Google routing
code, traffic data or trained models.

## Road and lane representations

These references inform the [proposed segment and lane design](docs/simulation.md#road-segments-and-lanes).
The prototypes use original code and synthetic networks.

- The [Eclipse SUMO team](https://sumo.dlr.de/docs/Networks/SUMO_Road_Networks.html)
  and [OpenTrafficSim team](https://opentrafficsim.org/docs/latest/manual/03-network/lane-level/)
  describe lanes within road links. [CityFlow](https://cityflow.readthedocs.io/en/latest/roadnet.html)
  describes connections through intersections at both levels.
- [ASAM OpenDRIVE 1.8.0](https://publications.pages.asam.net/standards/ASAM_OpenDRIVE/ASAM_OpenDRIVE_Specification/1.8.0/specification/11_lanes/11_03_lane_sections.html)
  describes sections along a road where the lane count is fixed.
- Fabian Poggenhans and coauthors describe [Lanelet2](https://www.mrt.kit.edu/z/publ/download/2018/Poggenhans2018Lanelet2.pdf)
  and its [lane-level primitives](https://github.com/fzi-forschungszentrum-informatik/Lanelet2/blob/master/lanelet2_core/doc/LaneletPrimitives.md).
- Jun Zhang and coauthors describe the [MOSS map builder](https://arxiv.org/pdf/2405.12520#page=4)
  that translates editable road descriptions into detailed lane connectivity.

## Traffic simulators

[Eastbound](prototypes/milestones/README.md#follow-the-eastbound-crossing)
combines CitiesSpire's own Ramp lab movement rules and Lane lab motion
model. The schematic shores, bridge and vehicles are original drawings.
It uses no survey geometry, external artwork or Caltrans traffic records.

[Lane lab](prototypes/milestones/README.md#compare-lane-changes)
uses an independent CitiesSpire [approach model](prototypes/milestones/choice_flow.py).
It extends the [Driving lab distance check](docs/driving-comparison.md)
to a moving stream, retains two lanes until the rear clears and adds
seeded patience, gain thresholds and cooldowns. The driver rules, synthetic
requests and drawing are original. The referenced simulators below supply
research context. No third-party code, data or assets were imported.

The [Driving lab](docs/driving-comparison.md) draws on release-specific
documentation and implementation research. Thanks to the Eclipse SUMO
contributors and DLR, the Delft OpenTrafficSim team, and the University
of Melbourne SMARTS researchers. The evidence notes link each behavior
to its primary source and describe the limits of the comparison.

- [Eclipse SUMO 1.24.0](docs/comparison-sumo.md)
- [OpenTrafficSim 1.8.1](docs/comparison-ots.md)
- [SmartsDev SMARTS V1.0 at 67ba1356](docs/comparison-smarts.md)

These projects inform our design. We have incorporated no code, assets or
datasets from these simulators. The links identify their repository licenses.
Check the specific files and version before any future reuse.

| People and project | What we are studying | Upstream license |
| --- | --- | --- |
| Delft University of Technology and the [OpenTrafficSim contributors](https://github.com/averbraeck/opentrafficsim) | [Mandatory and voluntary lane changes](https://opentrafficsim.readthedocs.io/en/stable/06-behavior/lane-change/), cooperation and gap acceptance | [BSD 3-Clause](https://github.com/averbraeck/opentrafficsim/blob/main/LICENSE) |
| The [Eclipse SUMO team and contributors](https://github.com/eclipse-sumo/sumo) | [Junction priority and zipper merges](https://sumo.dlr.de/docs/Simulation/VehicleSpeed.html) and [rerouting with live travel times](https://sumo.dlr.de/docs/Demand/Automatic_Routing.html) | [EPL 2.0](https://github.com/eclipse-sumo/sumo/blob/main/LICENSE) |
| Kotagiri Ramamohanarao and colleagues at the University of Melbourne, [SMARTS](https://github.com/SmartsDev/SMARTS) | [Dividing a road network among workers](https://www.ruizhang.info/publications/TIST2016_SMARTS.pdf) and exchanging traffic at the boundaries | [AGPL 3.0](https://github.com/SmartsDev/SMARTS/blob/main/LICENSE) |
| Huichu Zhang and coauthors, [CityFlow](https://github.com/cityflow-project/CityFlow) | [Multithreaded traffic simulation](https://arxiv.org/abs/1905.05217) and experiments controlled from Python | [Apache 2.0](https://github.com/cityflow-project/CityFlow/blob/master/LICENSE.txt) |
| Dustin Carlino, Yuwen Li, Michael Kirk and [A/B Street contributors](https://github.com/a-b-street/abstreet) | [Editing streets and observing the consequences](https://a-b-street.github.io/docs/software/abstreet.html) | [Apache 2.0](https://github.com/a-b-street/abstreet/blob/main/LICENSE) |

## Driver behavior and field observations

These are research references. We don't distribute the reports or observations
or claim that the current prototype reproduces measured driving behavior.

- **Lane choice.** Wouter J. Schakel, Victor L. Knoop and Bart van Arem
  published the [lane-change model with relaxation and synchronization](https://doi.org/10.3141/2316-06)
  studied in [our merge design](docs/traffic.md#what-drivers-know). Their work
  connects decisions about changing lanes with the way drivers follow traffic.
- **Freeway merging.** The Federal Highway Administration's NGSIM team
  recorded [I-80 traffic in Emeryville](https://rosap.ntl.bts.gov/view/dot/38708).
  The [federal catalog](https://catalog.data.gov/dataset/next-generation-simulation-ngsim-vehicle-trajectories-and-supporting-data)
  lists the vehicle trajectories and supporting data under
  [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/).
  Treat these as a separate validation source. Our MIT license does not cover them.
- **Everyday lane changes.** Suzanne E. Lee, Erik C. B. Olsen and Walter W.
  Wierwille of the Virginia Tech Transportation Institute studied
  [naturalistic lane changes](https://www.nhtsa.gov/sites/nhtsa.gov/files/documents/lane_change_final.pdf)
  for the National Highway Traffic Safety Administration (NHTSA).
- **Conflicts and near misses.** G. M. Fitch and colleagues at Virginia Tech
  examined [lane-change crashes and near-crashes](https://www.nhtsa.gov/sites/nhtsa.gov/files/811147.pdf)
  for NHTSA. These observations help distinguish emergency reactions from
  everyday decisions.
- **Emergency braking.** Mike Shulman and Richard K. Deering describe
  [Crash Avoidance Metrics Partnership research](https://www.nhtsa.gov/sites/nhtsa.gov/files/campii.pdf)
  on when drivers brake or steer at the last moment.
- **Navigation.** Angshuman Guin and coauthors investigated
  [how smartphone apps influence route choice](https://rosap.ntl.bts.gov/view/dot/60067).
  Their work informs the questions in [our traffic design](docs/traffic.md#what-drivers-know).

## Building on this work

Our default is to implement published methods independently in the engine's
chosen language. Name the authors and original work here and beside each
model. Describe what we changed and link to evidence for any improvement.
Our [source review checklist](AGENTS.md#source-review-and-credits) also
covers material we copy, adapt or ship under separate terms.
