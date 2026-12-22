# Traffic flow theory · Reading guide

**Start with one car.** Why did westbound car 40,067 brake at movement
347,543? Open [the recorded decision](two-commutes.md#read-a-braking-decision)
alongside [Richard W. Rothery’s *Car Following Models*, PDF page 3](https://ocw.mit.edu/courses/1-225j-transportation-flow-systems-fall-2002/a884475721d0645b8ce2ee8640976caf_carfollowinga.pdf#page=3).
Rothery discusses how much space a follower needs if its leader stops.
In Trip lab, maintaining speed for one more step and then braking
required 27.588 m. Only 27.478 m was available. Can you account for
the 110 mm shortfall using the recorded speeds and braking rule?

## MIT lecture notes by question

[**Transportation Flow Systems · MIT 1.225J**](https://ocw.mit.edu/courses/1-225j-transportation-flow-systems-fall-2002/pages/lecture-notes/)
is a graduate course taught by Ismail Chabini and Amedeo R. Odoni in
fall 2002. The lecture numbers below also work as lookup keys in the
course index if an individual link moves.

| Question | Read | Try it in CitiesSpire |
| --- | --- | --- |
| How many vehicles are still in the system? | [1 · Cumulative counts and time–space diagrams](https://ocw.mit.edu/courses/1-225j-transportation-flow-systems-fall-2002/resources/lecture1/) | In [Day lab](full-day.md#where-the-trips-went), subtract arrivals from requests at 08:11:43.42. Which vehicles are missing if you count only those on the road? |
| What information makes a driver brake? | [3 · Car following](https://ocw.mit.edu/courses/1-225j-transportation-flow-systems-fall-2002/resources/carfollowinga/) | Compare the [car and truck](two-commutes.md#read-a-braking-decision). One faced a leader, the other a merge. |
| Which path may a vehicle take? | [4 · Networks and shortest paths](https://ocw.mit.edu/courses/1-225j-transportation-flow-systems-fall-2002/resources/lec4networks2/) | At the [five-link fork](native-route.md#routing-and-replay-contract), separate legal connections from the cost and tie-breaking rules. |
| How do trips get assigned to paths? | [5 · Traffic assignment](https://ocw.mit.edu/courses/1-225j-transportation-flow-systems-fall-2002/resources/lecture51a/) | Find the [workday’s fixed rotation](full-day.md#what-each-vehicle-does). Which choices could a driver actually make? |
| Where does a queue form when entry is limited? | [7 · Ramp metering](https://ocw.mit.edu/courses/1-225j-transportation-flow-systems-fall-2002/resources/lecture7/) and [8 · Queueing theory](https://ocw.mit.edu/courses/1-225j-transportation-flow-systems-fall-2002/resources/lec8queues/) | Use the [two clocks](words-that-matter.md#when-does-the-clock-start) to separate delay before admission from time spent stopped on the road. |
| What can one simulation run tell us? | [9 · Simulation models](https://ocw.mit.edu/courses/1-225j-transportation-flow-systems-fall-2002/resources/lecture9p/) | Apply the [four evidence questions](iterations.md#reporting-simulation-results) to one driver’s passing permission. Which conclusions need another day of demand? |

**Check your first calculation.** At 08:11:43.42, 61,213 requested trips
minus 52,562 arrivals leaves 8,651 unfinished trips. Of those, 8,379
were on the road and 272 were still waiting to enter. Moving the counting
point changes the answer.

## Where to look next

- **Learning the vocabulary.** Start with the [University of Washington
  CEE 320 slides, page 2](https://courses.washington.edu/cee320ag/Lecture/Route_Choice.pdf#page=2)
  for the difference between generating trips, distributing them and
  choosing a mode and a route. Use [Words That Matter](words-that-matter.md)
  for the definitions and units CitiesSpire uses.
- **Finding US government guidance.** Search the [National Transportation
  Library's repository](https://rosap.ntl.bts.gov/). It keeps federal and
  state transportation reports when an agency page moves or goes offline.
  Start with FHWA's [guidelines for applying traffic microsimulation](https://rosap.ntl.bts.gov/view/dot/43570/dot_43570_DS1.pdf)
  (2019, FHWA-HOP-18-036) and its [multiresolution modeling guidebook](https://rosap.ntl.bts.gov/view/dot/60726/dot_60726_DS1.pdf)
  (2022, FHWA-HRT-22-055).
- **Finding measured US data.** Browse the [Bureau of Transportation
  Statistics](https://www.bts.gov/). Its [Freight Analysis Framework,
  FAF6](https://doi.org/10.21949/fhgm-g335) estimates 2022 freight tonnage
  by origin and destination region. San Francisco and Oakland share one
  region, so it cannot show bridge crossings. Its National
  Transportation Atlas Database maps [the freight road network](https://rosap.ntl.bts.gov/view/dot/67910).
  Both are regional or national. Check the date, coverage and terms of a
  dataset before using it to replace a synthetic input.
- **Finding the academic field.** Search for transportation engineering
  within [civil engineering](https://discovery.berkeley.edu/node/211).
  Compare [UW’s transportation research](https://www.ce.washington.edu/research/transportation)
  with [UCLA’s engineering, planning and policy programs](https://its.ucla.edu/prospective-students/).
- **Choosing a measure.** Try the [Bridge choices exercise](traffic-measures.md#an-example-planning-question).
  Can the plan with the most completed trips differ from the one with
  the shortest average travel time?

These readings suggest questions to ask of our synthetic experiments.
The [study records](full-day.md#what-we-verified) document what ran.
The readings alone establish neither model equivalence nor field accuracy.
See [credits](../CREDITS.md#teaching-traffic-analysis) for attribution.

## Keeping the guide useful

Add a reference when it answers a concrete question. Link the specific
section or lecture and a project example. During [Docs Hygiene](iterations.md#post-milestone-order),
follow the README link, try one example and repair or retire stale entries.
Keep definitions in the glossary and implementation claims in the studies.
