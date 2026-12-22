# Driver behavior catalog

**Can a transportation engineer find a familiar model, explain one
driver’s action and tell where the evidence runs out?** That is our
[standard for breadth, depth and credibility](adr/0012-driver-model-evidence.md).
Our goal is to meet or surpass the strongest relevant open-source models
for each behavior. The coverage below is a starting point.

## What can I inspect today?

These are local rules in specific prototypes. Follow the study link for
the scenario and reproduction details. None of these entries establishes
field accuracy or equivalence to a published model.

| Driver question | CitiesSpire example | Where its evidence stops |
| --- | --- | --- |
| **Car following.** Why did I slow down? | [Trip lab](two-commutes.md#read-a-braking-decision) · Compare the room behind the leader with the distance needed to stop. | Reconstructs a specific braking decision. The gaps and braking parameters lack field validation. Drivers react at the next movement, 1/12 of a second later, and have no human reaction time (#0150). |
| **Lane changing.** What if I stop halfway across? | [Driving lab](driving-comparison.md#seed-42-results) · Compare a fixed sideways increment with a maneuver constrained by distance traveled. | Tests movement and occupancy. Prescribed releases leave the choice of gap open. |
| **Passing.** Why did I accept this opportunity? | [Pass lab](lane-policies.md#what-counts-as-a-safe-opportunity) · Inspect permission, the truck ahead, room to return and competing reservations. | A narrow rule for cars behind cruising trucks. A selected opportunity on one synthetic day cannot predict a typical gain. |
| **Junctions.** Why did I wait when another driver could cross? | [Driving lab](driving-comparison.md#junction-comparisons) · Compare the same arrivals with an open and a full receiving lane. | One junction and a given priority policy. A vehicle can leave the network through the wrong exit. |
| **Route choice.** Could I legally take the detour? | [Rust route case](native-route.md#routing-and-replay-contract) · Check allowed lane connections, previous approach, cost and ties. | The bounded fork has at most two paths. This does not establish citywide route choice. |

### A credibility test that an average would miss

In [the recorded zipper comparison](driving-comparison.md#seed-42-results),
both rules produced a peak queue of four. The original rule still moved
a vehicle six map units sideways at step 1 while it was stopped. A reviewer
looking only at the peak queue would have missed it. Ask to see the
maneuver, the driver’s available information and the rule that allowed it.
The correction addresses that motion defect. Whether real drivers would
choose the same gaps is a separate question.

## Where to compare

The existing [comparison notes](driving-comparison.md#external-evidence-and-limits)
cover **Eclipse SUMO 1.24.0**, **OpenTrafficSim 1.8.1** and **Melbourne
SMARTS V1.0**. They identify baselines by version. They do not establish
current release coverage or a measured win against any of them.

These are research references only. The names below do not claim a
CitiesSpire implementation. Keep manuscript descriptions separate from
the behavior of a particular release.

| Published model and reference | Question to take into a comparison |
| --- | --- |
| SL2015 · [Eclipse SUMO](comparison-sumo.md#merging-gaps-and-lateral-motion) | Which lateral resolution is enabled, and can a stationary vehicle move sideways? |
| LMRS · [OpenTrafficSim](comparison-ots.md) | How do cooperation, gap acceptance and replanning affect a merge when the driver brakes? |
| IDM and MOBIL · [Melbourne SMARTS manuscript and separate code notes](comparison-smarts.md) | Which decisions govern following and changing lanes? How does discrete transfer affect an occupancy comparison? |

For theory behind the examples, use the [traffic flow reading guide](traffic-references.md).
See [research credits](../CREDITS.md#traffic-simulators) for authors and
reuse boundaries.

## Survey check

For each #0127 survey, look by driver decision as well as simulator name.
Check the most relevant open-source implementations and original papers.
Include less familiar approaches when they explain behavior the current
baseline misses. Record material findings under these headings.

- **Coverage.** Date checked, source, exact version, model and variant,
  what changed, which behavior it covers, and what remains unchecked.
- **Mechanism.** What the driver perceives, what it decides, when it acts,
  and how parameters, memory and [random draws](adr/0011-stochastic-driver-replay.md)
  affect it. Identify assumptions that prevent a fair comparison.
- **Evidence.** Distinguish documentation, code inspection, a reproduced
  run and comparison with held-out observations. Link the smallest case
  that could expose a bad decision. Say which claim should change.
- **Disposition.** Update an entry or link a dated finding on #0127.
  Record unchanged findings briefly. Flag a gap without committing to
  implement it. Keep failed comparisons and dissent visible.

For each implemented variant, link its exact configuration, known
limitations, replay checks and [study record](iterations.md#reporting-simulation-results).
Count a variant once, even if several clients or worker layouts run it.
Compare fidelity and performance separately. The survey and any later
implementation have separate authorization.
