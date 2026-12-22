# ADR0008 · Revisit technical debt from deep dives at P3MC35

**Accepted · 2026-12-21 · #0123 · First example from #0114**

> The key words "MUST", "MUST NOT", "REQUIRED", "SHALL", "SHALL NOT", "SHOULD", "SHOULD NOT", "RECOMMENDED", "NOT RECOMMENDED", "MAY", and "OPTIONAL" in this document are to be interpreted as described in [BCP 14](https://www.rfc-editor.org/bcp/bcp14) [[RFC2119](https://www.rfc-editor.org/info/rfc2119/)] [[RFC8174](https://www.rfc-editor.org/info/rfc8174/)] when, and only when, they appear in all capitals, as shown here.

## Context

During a technical review, a design choice can look expensive to reverse
long before we know whether it hurts us. Interrupting the walkthrough to
fix it costs learning time. Leaving it in a transcript makes it easy to
forget why anyone cared.

## Decision

The engineering lead MUST keep one localswim card per distinct, credible
concern from [P3MC10](../iterations.md#p3mc10--tech-review). Reuse an
existing card when possible. New candidates enter **Backlog at P5** by
default. An explicit priority from Terry takes precedence.
Keep the normal P3 default for other backlog work. The lead MUST escalate
a discovered correctness failure immediately.

Put `#techdebt` and `#p3mc35` in the description. Name the originating
review and link the candidate to it with `references`. The review can
continue while the candidate waits. Label the concern **suspected** if
we can describe a risk, or **established** if we have evidence of a
cost or failure. Include five short entries.

| Entry | Question |
| --- | --- |
| Observation | What did we see, and where can someone check it? |
| Concern | What could become costly or restrict our choices? |
| Alternative | What would we compare with the current approach? |
| Deferral rationale | Why can we safely wait? |
| Revisit trigger | What observation would change the decision? |

## How candidates get a decision

At every [P3MC35 long-term paydown](../iterations.md#post-milestone-order),
the lead finds open cards carrying both tags, including earlier deferrals.
Check the trigger against the evidence gathered through P3MC25 and the
[P3MC30 review](../iterations.md#adr-review-and-groom). Ask
whether we would still fund a repair if the next demo disappeared. For
custom work, ask “What evidence would convince you to abandon your
custom implementation?”

The lead MUST record the outcome and reasoning on the candidate and link
it from that cycle’s paydown card.

- **Act** when the cost or risk justifies a bounded repair. Follow normal
  authorization, dependency and In Progress gates. Verify independently.
- **Defer** when waiting remains sound. Name the risk owner and the
  evidence that should bring the question back.
- **Retire** when the concern no longer applies. Preserve the evidence
  and leave completion to Terry.

Filing a card authorizes no implementation. Planning MUST wait for Terry
to accept the long-term outcome. Keep P3MC90 separate for debt that the
approved scope makes costly to defer.

## Example · #0132

The Bay Bridge [workday generator](../../crates/traffic-case/src/workday.rs)
and [Python reference](../../prototypes/milestones/native_demand_reference.py)
accept signed seeds with magnitude below 2⁵³. A wider seed might help
import a future study. Without a failing case, changing the format would
put replay compatibility at risk for an unproven benefit. A study that
must preserve a larger external seed would give us a concrete comparison.
