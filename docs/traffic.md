# Traffic, navigation and municipal investment

The city knows a bridge is closed. A commuter may find out at breakfast, at
the last exit, or at the back of a queue. That difference should affect where
traffic goes and what the player can do about it.

## What drivers know

Keep the actual state of the street, the navigation service's estimate and
each driver's knowledge distinct. A driver can respond to a stopped car ahead
even if the navigation service still thinks the street is clear.

| Decision | Example |
| --- | --- |
| Route | Choose a crossing based on expected travel time. Reconsider it when a delay becomes known. |
| Lane | Move toward an upcoming exit early, or pass a stopped vehicle when a gap opens. |
| Movement | Brake, yield and leave room for traffic to clear the intersection. |

For the first merge experiment, study [Schakel, Knoop and van Arem's model](https://doi.org/10.3141/2316-06)
and [OpenTrafficSim's implementation](https://opentrafficsim.readthedocs.io/en/stable/06-behavior/lane-change/).
It distinguishes a driver's need to change lanes from a preference for a
faster one. We want to make it possible to [swap a rule and measure its effects](modding.md#an-experiment-outside-the-game).
See [the model authors and research sources](../CREDITS.md#traffic-simulators).

Give each driver a tendency to use navigation. Trip familiarity can influence
whether they turn it on. Some check once before leaving, others accept live
updates. Drivers can ignore a suggestion that saves too little time or sends
them down a road they distrust.

Track three different rates — how many drivers use live navigation, how often
they use it on a trip and how often they accept a diversion. A starting workload
of 30% of active vehicles using live guidance is a test assumption. Survey
responses about using an app on a commute address a different question.
[Trip routing research, chapter 1, figures 1-8 and 1-12](https://rosap.ntl.bts.gov/view/dot/60067/dot_60067_DS1.pdf)

The [guidance adoption experiment](../prototypes/milestones/README.md#compare-guidance-adoption)
holds the stock acceptance rule and warning time fixed. It varies enrollment
and measures how many drivers reach the fork with useful information, how
many switch roads and who saves time. The seed also determines the vehicle
mix, so compare enrollment levels within a seed.

## Connected Roads

The player can opt into sharing municipal traffic data with the navigation
service. Without the feed, the service learns from driver reports, observed
speeds and historical patterns. Reports can arrive late or become stale.

With the program enabled, new roads cost more to equip with sensors and
communications. Existing roads can be retrofitted. The city pays for a traffic
operations center and ongoing IT, reporting and maintenance. Show the upfront
cost and recurring budget impact when the player considers an investment.
Prices, coverage and reporting intervals are tuning questions.

The city could publish scheduled closures and reopenings, snowplow positions,
observed segment speeds and signal timing plans. A plow's position tells us
where it is. A report of completed work tells us which road has been cleared.
The real-world inspiration is municipal data sharing through
[Waze for Cities](https://www.waze.com/partners/wazeforcities) and its
[partner feeds](https://support.google.com/waze/partners/answer/10618039?hl=en).
CitiesSpire would simulate its own service and decide how these reports affect routing.

The [Connected Roads experiment](../prototypes/milestones/README.md#compare-connected-roads)
isolates the timing of one closure report. A fixed illustrative equipment
budget buys a shorter reporting delay. The dashboard compares the cost
with the change in total travel time for matched trips. A faster report
can increase delay when many drivers choose a longer detour.

## How far can a driver see?

The optional [signal experiment](../prototypes/milestones/README.md#inspect-the-city-feed)
models a local controller and a separate information service. Stopped
vehicles and detector calls affect who gets green. The controller publishes
the current phase and the range of possible change times. A competing
approach can request service while vehicles on the green approach extend it.
Once a switch is committed, a fixed clearance interval narrows the estimate.

Treat timing data like fog of war. A signal can advertise a finite number
of upcoming service windows. This prototype uses **one** at the next
junction. For later windows, distant lights, expired data or an unknown
switch time, use segment history or a free-flow estimate. An unknown wait
is different from a forecast of zero. Re-evaluate at the next legal choice.
Drivers never see future simulation samples, even during a replay.

**Prediction target.** Try a favorable-green threshold of **80% probability
of green on arrival**. Separately measure the probability of clearing the
queue during that green. A percentile of travel time answers a different
question. Record forecasts before the outcome, validate them on held-out
seeds and report sample counts and calibration by time horizon. Until then
the demo shows intervals and qualitative advice only. A favorable light is
one input to expected travel time, never a reason to ignore a queue.

For a larger network, share one forecast per signal across approaching
drivers, refresh it when calls change and benchmark the cost before expanding
coverage. The prototype uses one controlled junction.

## What did the investment buy?

| Player question | Measure |
| --- | --- |
| Did navigation help its users? | **Nav Advantage** — estimated net driver-minutes saved against the routes those drivers would have taken without guidance. |
| What did the municipal feed add? | Time to detect disruptions, drivers warned before the last diversion, and estimated additional minutes saved over crowdsourced guidance alone. |
| Who else felt the effects? | Travel times for drivers without guidance, neighborhood through traffic, bus delays and citywide person-hours spent traveling. |
| Was it worth the money? | Construction and operating costs, coverage and cost per additional hour saved when the estimated benefit is positive. |

For a sample of journeys, keep the alternative route and estimate its travel
time using observed conditions as the trip unfolds. Count each journey once,
even after several reroutes. A 31-minute trip against an estimated 47-minute
alternative contributes 16 minutes. A detour that costs four minutes subtracts
four. Show the sample size and label estimates.

For the municipal comparison, keep ordinary navigation available in both
cases. A trip estimate uses traffic that already reflects everyone's choices.
To study changes to the whole network, try running the same morning twice
from the same saved state with the same initial demand and random seed.
Switch only the municipal feed and let traffic evolve independently. Compare
outcomes by district as well as across the city.
