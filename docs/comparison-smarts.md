# SMARTS comparison evidence

This review covers the University of Melbourne's SmartsDev SMARTS.
The source baseline is the `V1.0` directory at
[67ba1356ecd24c77c7cb8f832bb70f19924013c9](https://github.com/SmartsDev/SMARTS/tree/67ba1356ecd24c77c7cb8f832bb70f19924013c9/V1.0)
(1 December 2022). These are source observations and research questions.
We have not run SMARTS or measured comparative performance.

Kotagiri Ramamohanarao, Hairuo Xie, Lars Kulik, Shanika Karunasekera,
Egemen Tanin, Rui Zhang and Eman Bin Khunayn describe IDM following,
MOBIL lane decisions and virtual impeding objects in the
[2016 author manuscript, sections 3.2.3–3.2.6](https://www.ruizhang.info/publications/TIST2016_SMARTS.pdf#page=8).
This PDF retains placeholder publication metadata. We cite the manuscript
and the later source separately because their behavior may differ.

| Case | Evidence and limits |
| --- | --- |
| Zipper from rest and gaps | MOBIL tests target-lane safety and acceleration benefit, with politeness and incentive thresholds. The paper does not establish alternating zipper priority from a stopped queue. Treat zipper fairness and progress as untested. [Manuscript §3.2.4](https://www.ruizhang.info/publications/TIST2016_SMARTS.pdf#page=9) |
| Braking and lane occupancy | `makeLaneChange` removes the vehicle from one lane list and adds it to the next immediately. The lane lists record a discrete occupancy change. Braking during continuous lateral motion therefore needs a different comparison case. Display interpolation cannot establish physical occupancy. [Simulation.java](https://github.com/SmartsDev/SMARTS/blob/67ba1356ecd24c77c7cb8f832bb70f19924013c9/V1.0/processor/worker/Simulation.java#L72-L109) |
| Yielding and full exits | Conflict arrival times and a configurable safe crossing time can create a stationary obstacle. A separate downstream check holds before a junction when a slow leader leaves insufficient room, subject to rear position and braking-distance conditions. Whether every blocked-exit case succeeds remains untested. [VehicleUtil.java](https://github.com/SmartsDev/SMARTS/blob/67ba1356ecd24c77c7cb8f832bb70f19924013c9/V1.0/traffic/vehicle/VehicleUtil.java#L303-L400) |
| Turn connections | Lane transfer preserves lane index, clamped to the available destination lanes. Turn-lane incentives/restrictions depend on `isUseAnyLaneToTurn` and driving side. This differs from player-authored lane-to-lane connectors. [Simulation.java](https://github.com/SmartsDev/SMARTS/blob/67ba1356ecd24c77c7cb8f832bb70f19924013c9/V1.0/processor/worker/Simulation.java#L253-L261), [MOBIL.java](https://github.com/SmartsDev/SMARTS/blob/67ba1356ecd24c77c7cb8f832bb70f19924013c9/V1.0/traffic/vehicle/MOBIL.java#L88-L118) |

Record step size, driver parameters, demand, driving side and turn settings
before a matched run. Compare occupancy and exit clearance before visual smoothness.

The repository supplies [AGPL version 3](https://github.com/SmartsDev/SMARTS/blob/67ba1356ecd24c77c7cb8f832bb70f19924013c9/LICENSE).
The manuscript carries ACM permission terms. No upstream source, assets,
dependencies or manuscript files are copied or bundled here. Any future reuse
needs a separate review of the exact material and distribution terms.
