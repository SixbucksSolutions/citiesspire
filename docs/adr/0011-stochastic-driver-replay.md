# ADR0011 · Stochastic drivers, deterministic execution

**Accepted · 2026-12-21 · #0114 · Driver behavior and replay**

> The key words "MUST", "MUST NOT", "REQUIRED", "SHALL", "SHALL NOT", "SHOULD", "SHOULD NOT", "RECOMMENDED", "NOT RECOMMENDED", "MAY", and "OPTIONAL" in this document are to be interpreted as described in [BCP 14](https://www.rfc-editor.org/bcp/bcp14) [[RFC2119](https://www.rfc-editor.org/info/rfc2119/)] [[RFC8174](https://www.rfc-editor.org/info/rfc8174/)] when, and only when, they appear in all capitals, as shown here.

## Decision

**A simulation MUST have exactly one seed.** “Which seed does this
component use?” MUST have exactly one answer for that simulation.

- The engine MUST record one authoritative seed value for the simulation.
  Call it `seed` in the public contract. A trace may repeat that value.
- Every stochastic component MUST use that seed through the same
  documented draw rules. A generator, model, worker, client or plugin
  MUST NOT accept a separate seed setting, invent a private seed or
  reseed itself. This includes optional overrides and hidden defaults.
- Replay and restore MUST use the original seed. Reject conflicting
  copies before committing a turn. A separate run may vary the seed.

**We can model the unpredictability of human beings without introducing
the unpredictability of computers.**

A driver may hesitate, take a chance or decline a perfectly legal gap.
A worker finishing earlier must never change that choice. Under
[ADR0004](0004-plugin-determinism.md), a supported stock build with the
same starting state, seed, model versions, configuration and ordered
inputs at the same simulation times MUST produce identical committed
turns. This includes changing worker assignments and resuming a save.

Keep a second promise for controlled comparisons. **Letting one driver
consider a pass MUST NOT reroll another driver's personality.** A single
seeded stream shared by all drivers can replay perfectly in a fixed order
and still break this promise. One extra draw shifts every later draw.

## Give each draw a stable meaning

For new stochastic behavior, address each draw by the decision it serves.
The following describes the information required, independent of language,
transport or random number library.

- Start with the recorded seed, a stable namespace for the
  random process and a versioned rule for deriving and interpreting draws.
  Keep demand, driver traits and individual decisions separate.
- Use a [stable entity or event key](../simulation.md#entity-identity-and-recording-time).
  Sample a persistent trait once for its declared lifetime. A driver's
  disposition might follow the citizen across trips. A trip-specific
  preference belongs to that trip.
- For a changing decision, define the opportunity precisely. For example,
  identify the driver, maneuver and target gap by stable keys, and record
  the simulated event that opened the opportunity. Define what ends it.
  Include tick and substep when the model calls for a fresh decision at
  that cadence. Polling the same opportunity again MUST NOT buy a new draw.
- Give multiple draws within one decision distinct purposes or stable
  local ordinals. Retries reuse the same keys. Exclude host time, thread
  identity, dispatch order, container traversal order and unrelated draws.
- Make intended correlations explicit. For example, a rain event can
  affect many drivers. A shared event key can represent that cause.
  Separate keys alone do not establish statistical independence.

The keys select a draw. They supply no additional randomness. A model
asks for a draw by key and purpose. It need not receive the raw seed.
The shared rule MAY expand the seed into internal generator state.
That state and the position within a sequence are implementation details,
never additional seed inputs. A client supplying observations need not
draw at all.

Pin the algorithm, key encoding, numeric conversion, distributions and
threshold rules. Publish reference inputs and expected draws for other
bindings. Preserve the model version, parameters, sampled traits, pending
decisions and any counters or state needed to resume, or specify how to
reconstruct them exactly. Changing the mapping is a versioned change.
Keep prior recordings interpretable. Do not silently reseed them.

## A gap is one decision

Suppose a hypothetical model assigns a 30% chance of accepting a
particular eligible gap. It accepts when a uniform draw in [0, 1) is
below 0.30. A draw of 0.23 favors accepting. A retry returns 0.23.
A draw of exactly 0.30 declines. These are illustrative values, with
no claim about real drivers or a particular seed.

Drawing again on each of twelve movement updates would give the same
gap twelve chances. With independent draws, the chance of at least one
acceptance would rise to about 98.6% (`1 − 0.7¹²`). Changing the
evaluation cadence would have changed the model.

Even a willing driver may have to wait. The engine checks the current
gap, permissions and competing reservations before committing a move.
A retry must recheck applicable constraints without rerolling the choice.

## Evidence required for a new stochastic model

| Check | What must hold |
| --- | --- |
| Single seed | Inspect configuration, bindings, initialization, plugins and restore. Fail review for a second seed, even optionally. Try a conflicting override and a mismatched restore. Both must fail before a turn commits. |
| Replay | Vary worker count, partitions, batch size and completion order. Restore before and after a decision. Compare every committed turn byte for byte, including across clients. |
| Isolation | Add an unused draw for driver A. Driver B's persistent traits and corresponding draws must match. A diagnostic probe with no behavioral effect must leave committed turns unchanged. |
| Intervention | Give A a passing opportunity. Match unchanged traits and draws by logical key. B may brake if A moves into B's path. Trace the first difference to a changed input or state. Do not demand equal outcomes between policies. |
| Sensitivity | Vary the seed between runs. Check distributions and intended correlations against declared expectations. Report the spread and limits of the comparison. |
| Failure detection | Deliberately perturb a decision and show the comparison catches it. Retain the first mismatch with model version, tick, substep, key and both values. Keep diagnostics outside committed state. |

Changing the seed may change demand as well as behavior. For a paired
policy test, use the same seed and identical demand in both arms of
each pair. For a study that varies behavior alone, hold the trip list
fixed and check all other inputs. Report any remaining differences.

A [plugin](../modding.md#plugin-replay-policy) accepting the seed still
requires the usual evidence. Unknown or nondeterministic plugins retain
all ADR0004 warnings, per-load approvals and risk labels.

## Scope and cost

This decision adds bookkeeping and conformance work. The representation
of the one seed is a separate decision. The [current workday source](../../crates/traffic-case/src/workday/source.rs)
separates arrival and truck selection by purpose and direction. That is
a limited precedent. The [workday entry point](../../crates/traffic-case/src/workday.rs)
still accepts signed seeds with magnitude below 2⁵³. The separate
`u128` investigation (#0132) remains open.

The [legacy lane experiment](../../prototypes/milestones/choice_flow.py)
uses sequential draws for driver traits and initializes a separate
selection stream with `seed + 5519`. It takes one public input but embeds
a local derivation rule. Preserve its replay evidence. Do not carry that
pattern into new models or claim that this prototype passes the isolation
checks. Qualify any replacement separately.

The checks above specify how to qualify future behavior. The accepted
[passing experiment](../lane-policies.md) did not run the 30% example.
Use [ADR0012](0012-driver-model-evidence.md) to judge behavioral credibility.
