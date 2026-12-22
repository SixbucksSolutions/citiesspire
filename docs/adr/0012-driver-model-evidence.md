# ADR0012 · Earn trust in the driver behavior catalog

**Accepted · 2026-12-21 · #0127 · Traffic engineering and model review**

> The key words "MUST", "MUST NOT", "REQUIRED", "SHALL", "SHALL NOT", "SHOULD", "SHOULD NOT", "RECOMMENDED", "NOT RECOMMENDED", "MAY", and "OPTIONAL" in this document are to be interpreted as described in [BCP 14](https://www.rfc-editor.org/bcp/bcp14) [[RFC2119](https://www.rfc-editor.org/info/rfc2119/)] [[RFC8174](https://www.rfc-editor.org/info/rfc8174/)] when, and only when, they appear in all capitals, as shown here.

## Decision

A transportation engineer should recognize the models they use, discover
credible alternatives and be able to challenge a single driver's decision.
Our ambition is to match the strongest relevant open-source work in each
behavior and improve on it where a fair comparison supports the claim.

Judge the [catalog](../driver-behavior.md) on three separate questions.

| Test | What a reader should be able to do |
| --- | --- |
| **Breadth** | Find a model by its published name, variant or the decision it explains. See important omissions and which models can actually run. |
| **Depth** | Trace one decision from what the driver knew through parameters, rules and state to an action. Reproduce it, then change one assumption and explain what changes. |
| **Credibility** | Inspect a difficult maneuver, see a plausible failure that a test would catch, and find independent observations supporting each field claim. |

A longer list cannot make up for a visibly impossible maneuver. A good
animation cannot establish the mechanism behind it. A reproducible
trajectory can reproduce a modeling error.

## What earns a model its name

Use [practitioners’ terms](0010-words-matter.md). Name the original
authors, publication, version and equations or decision rules. Identify
the implemented variant, omitted behavior, parameter defaults, units,
valid ranges, update cadence and assumptions about what the driver can
observe. Label local approximations and extensions explicitly. Preserve
[credit and reuse checks](../../CREDITS.md#building-on-this-work).

A model is the rule that proposes behavior. A worker executes that rule.
A different worker layout, parameter preset or label adds no model to
the catalog. Distinguish a published reference, a prototype and a
selectable implementation. Record separately what was verified, what was
calibrated and what was validated, for which conditions. Leave unknowns
visible. An implementation can be useful in a synthetic study before
there is evidence for real-world prediction.

Use the [portable extension contract](../modding.md#language-independent-extensions).
Keep legality, conflict resolution and commitment in the engine. Trace a
rejected proposal as well as an accepted one. Give probabilistic decisions
the [same replay guarantees](0011-stochastic-driver-replay.md) as other
stock behavior. Preserve [ADR0004](0004-plugin-determinism.md) for plugins.

## When a driver does something implausible

Take a practitioner's objection seriously even if the aggregate numbers
look right. Capture the smallest reproducible case with the model version,
configuration, seed, entity, simulation time and surrounding traffic.
Keep the original trace and the objection. Ask three questions.

1. **What could the driver know?** Compare the actual road state, the
   information available to this driver and what the viewer displayed.
2. **Why did the driver act?** Inspect the applicable rule, alternatives,
   constraints and any random draw. Separate the driver's proposal from
   the engine's grant and the vehicle's committed movement.
3. **What would settle it?** Distinguish an implementation defect, a
   display error, a model limitation and a rare but possible action.
   A single surprise can expose an impossible move. Judging the frequency
   of a possible move requires observations across comparable opportunities.

Suspend the affected claim while the discrepancy is unexplained. Keep
the case as a regression check when corrected, or publish the limitation
and the conditions under which the model should be avoided.

## When we can claim improvement

Choose the claim, comparison case, measures and acceptance criteria
before looking at the result. Name the peer release, variant and settings.
Match geometry, trip demand, driver mix, controls, warm-up, measurement
window and fidelity. Disclose differences that cannot be matched. Identical
numeric seeds alone do not match two simulators' populations.

Compare individual trajectories and decisions alongside aggregate outcomes.
Report variability across runs and sensitivity to conditions. A faster
run supports a performance claim. A claim of improved realism MUST show
an improvement against independent, relevant observations. Calibration
and evaluation data MUST remain separate. A tie, a regression or an
inconclusive result belongs in the record. See FHWA on
[variation across runs](https://ops.fhwa.dot.gov/publications/fhwahop18036/chapter6.htm)
and [validation with separate data](https://ops.fhwa.dot.gov/publications/fhwahop13015/fhwahop13015.pdf#page=85).

Use the [four evidence questions](../iterations.md#reporting-simulation-results)
in the study. An independent reviewer challenges the comparison and the
lead MUST narrow or withdraw unsupported claims before Ready For Review.

## Keeping the evidence current

At each #0127 survey, update the [coverage notes](../driver-behavior.md#survey-check)
for material changes and record gaps or a quiet interval. A published
paper, a release note and a matched run support different conclusions.
This costs review time. Reuse linked studies and evidence instead of
maintaining parallel reports. Research alone neither selects a feature
nor authorizes an implementation.
