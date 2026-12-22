# ADR2119 · Requirement levels in CitiesSpire documentation

**Accepted · 2026-12-21 · Project-wide**

> The key words "MUST", "MUST NOT", "REQUIRED", "SHALL", "SHALL NOT", "SHOULD", "SHOULD NOT", "RECOMMENDED", "NOT RECOMMENDED", "MAY", and "OPTIONAL" in this document are to be interpreted as described in [BCP 14](https://www.rfc-editor.org/bcp/bcp14) [[RFC2119](https://www.rfc-editor.org/info/rfc2119/)] [[RFC8174](https://www.rfc-editor.org/info/rfc8174/)] when, and only when, they appear in all capitals, as shown here.

The number is a reminder. When a reader sees **MUST**, they can stop
the review and ask us to demonstrate it.

## Decision

Use the notice above from [B. Leiba, RFC 8174 §2](https://www.rfc-editor.org/info/rfc8174/#section-2).
Authors SHOULD include it verbatim near the beginning of each document
that uses these keywords normatively, before the first such use. Keep
the links when a specification is read or distributed on its own.
Ordinary prose and historical reports need no notice solely because they
contain words such as “may”.

Use [BCP 14](https://datatracker.ietf.org/doc/bcp14/) to express the
strength of a requirement. [RFC 2119](https://www.rfc-editor.org/rfc/rfc2119.html)
defines the levels. [RFC 8174](https://www.rfc-editor.org/rfc/rfc8174.html)
clarifies capitalization. The keywords below carry those meanings **only
when written in full capitals**. Boldface is optional.

| Prefer | Equivalent wording in BCP 14 | What a reviewer can expect |
| --- | --- | --- |
| MUST | REQUIRED, SHALL | An absolute requirement within the stated scope. A counterexample fails conformance. |
| MUST NOT | SHALL NOT | An absolute prohibition. One occurrence is a violation. |
| SHOULD | RECOMMENDED | Follow this unless a specific reason justifies an exception after weighing the consequences. |
| SHOULD NOT | NOT RECOMMENDED | Avoid this unless the circumstances justify it and the consequences are understood. |
| MAY | OPTIONAL | A genuine choice. Peers with and without the option MUST still interoperate on shared behavior. |

Use the first column in new project prose. For a prohibition, use
**MUST NOT**. Avoid “may not”, which can mean either prohibition or
uncertainty.

## When to use capitals

Use keywords sparingly in decisions, contracts, acceptance criteria and
operating rules. State who acts, when the rule applies and what someone
can check. A condition can limit scope without softening the requirement.
For example, a plugin can be optional while its load checks are mandatory.

| Example | Consequence |
| --- | --- |
| A simulation **MUST** have exactly one seed. | A second independent seed fails [ADR0011](0011-stochastic-driver-replay.md), even if it defaults to the same number. |
| A worker **MUST NOT** treat a missing reply as a clear lane. | A late result can delay the turn. It cannot grant a maneuver. |
| Models **SHOULD** use meters for distance. | [ADR0007](0007-units-and-time.md) allows a documented scale such as integer millimeters for precise movement. |
| A client **MAY** subtract a local rendering origin. | If it does, it MUST retain the inverse transform under [ADR0005](0005-world-elevation.md). |

**Best-effort delivery can fail.** Say what the sender
attempts, what can be lost and what remains protected. An optional feature
can have mandatory behavior when enabled. A recommendation can be
declined for a reason. Neither describes whether a message will arrive.
For instance, a [playtest notice](../../prototypes/milestones/README.md#automatic-playtest-feedback)
can be lost. It MUST NOT change the committed simulation.

## Writing and reviewing a change

- A maintainer **MUST** preserve the force and scope of an existing
  decision during an editorial pass. Changing an obligation requires an
  explicit decision. A missing capital in older prose does not cancel
  an accepted rule.
- For a **MUST** or **MUST NOT**, name the evidence that would reveal a
  violation. Use a test, a worked example, an inspection or an approval
  record as appropriate. A requirement alone promises no current implementation.
- For a **SHOULD** or **SHOULD NOT**, be ready to explain a departure and
  its consequences. Record material exceptions with the review.
- For a **MAY**, describe the fallback and any limits
  when clients differ. Preserve the guarantees common to both.
- Leave observations, possibilities, examples of past behavior, research
  questions and ordinary walkthrough instructions in natural language.
  “The queue may grow” predicts a possibility. It gives nobody permission.
  Keep quoted source text, historical records and literal identifiers intact.

During [Docs Hygiene](../iterations.md#post-milestone-order), read the
changed requirements for meaning. During ADR Review and Groom, check
the evidence for binding decisions and the reasons for material
exceptions. A keyword count cannot do either job.
