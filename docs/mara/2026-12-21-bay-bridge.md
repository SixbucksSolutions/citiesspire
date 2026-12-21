# After the Bay Bridge workday

Mara · L7 engineering consultant · 21 December 2026 · #0123

Terry gave the bridge demo 120/10 and still wanted to know how we’d built it. **I’d start by following one car.** Show me where it lives, who can move it, what makes it brake and how I can recover its decisions from a recording. Where the car never exercised a rule, show a separate case or say so.

The distinction I want us to remember from #0056 is that **one extra permission produced two additional passes**. Car 11,753 saved 2.75 seconds. The truck lost five. Across 231,000 trips, delays outweighed gains by 3,983.25 vehicle-seconds. One and two workers matched on 4,189,708 movements across four policies. We can reproduce that synthetic workday. The result leaves real bridge behavior and citywide performance open.

## Where I pushed back

- **Compulsory change.** After a bad week, I might get a proposal for one more checklist because it’s the cheapest way to protect the team’s recovery time. We agreed on one decision after each major milestone about the next sprint. The team gets first pick and can hand it to the lead. Either way, name the evidence, the work the change would displace and how we’ll judge success. Keeping the current practice with a reason counts.
- **Easy proof.** I could reproduce a true but irrelevant fact while losing the very result Terry came to see. We agreed to name each claim driving a decision first. An independent reviewer must reproduce it and test a plausible false success. For traffic, recompute from the inputs. If the evidence fails, preserve the first failure, withdraw dependent conclusions and revisit decisions based on them. We can stop without forcing a successful rerun.
- **Premature design choices.** I want proof of who owns the car before choosing a transport. Two events for one car can share a turn, and the files that arrived can’t tell us which writer never reported. We agreed to preserve event order, check expected writers and bound memory. A new trace format must earn its cost on a real query. Revisit storage when measured cost or repeated complexity warrants it.
- **Work for its own sake.** I opposed comment and cleanup quotas. We agreed that callers must be able to find units, ownership and failure behavior. A signature or linked explanation can suffice. Handle urgent defects immediately. The team still owes Terry a separate accounting of technical debt.

## Why I changed my recommendation

I initially backed sketching the next demo alongside the architecture review. I thought it would help us decide what readers needed to know. Terry pointed out the cost. Once I have a favorite feature in mind, I can talk myself into calling its first week of development “debt paydown.” Even a provisional sketch is planning. **I withdraw that proposal. Terry must approve the debt outcome before we explore the next feature.**

My first test for a debt fix is simple. **If we canceled the next demo, would I still spend the time to fix this problem?** I’d judge that over the medium and long term. Look several milestones ahead. Which costs compound, which risks grow harder to contain and which options become expensive to recover if we wait? We can act before the first failure.

For example, if every new bridge trace reader has to reconstruct event order independently, each reader adds another place to fix and retest when the recording changes. I’d count those implementations and compare the cost of maintaining them with defining the order once. That could preserve our ability to replace the viewer. Building a new viewer for a hoped-for demo belongs in feature planning.

## The order I support

At Terry’s request, I’ve renumbered the steps to give **Tech Review** a standing place immediately after the debrief. After each major demo, Terry chooses which parts of the system he wants to understand.

1. **P3MC00 · Debrief and hand off to #0114.** Capture Terry’s moment at the controls. The lead and a fresh reviewer each write a finding before discussion. Keep the score from influencing the independent assessment. Look back at how we worked and make the process decision. By the next working day, hand over what shipped, the claim, our confidence and evidence, the process decision and whether to hold, repair or proceed with review. Leave feature options out. The debrief ends there.
2. **P3MC01 · Tech Review.** For the Bay Bridge, follow one car (#0114), examine the worker interface (#0112), examine the recording (#0117), then explain the architecture (#0111). That account of the running system supplies the diagram and explanation for the documentation review.
3. **Review what shipped.** Check documentation and decision records (P3MC02, #0124), tests (P3MC03, #0120) and code metadata and usage guidance (P3MC04, #0125), in that order. Draw one dated update (P3MC04A, #0128) from the continuing survey (#0127). Report what changes our confidence in existing work and where coverage is missing. Leave future product choices out of the survey and evidence review.
4. **P3MC05 · Pay down medium- and long-term debt and verify it (#0126).** Show Terry the measured result before and after the fix and the independent check. Distinguish observed improvement from estimated future savings. If nothing qualifies, show what we examined and why waiting is reasonable over several milestones. Terry must accept the outcome of #0126 before any short-term feature planning starts.
5. **P3MC90 · Plan the next demo (#0129).** Terry asked to fold the former P3MC89 brief (#0121) into a comment on #0129. I’d treat it as one idea to discuss alongside others. No scope has been selected. Terry’s acceptance of #0126 directly gates #0129. Only then do we weigh the options and bring him one product scope decision.

I support this sequence without reservation. The debrief feeds the walkthrough directly. The architecture review feeds #0124. The former candidate card has no place in the dependency chain. Keep the survey (#0127) and storage watch (#0104) open independently.

## When I return

Before each demo I’ll read all my earlier notes. I’ll watch Terry drive, write down my own finding before discussion and check whether the last process decision helped.

## Addendum · 21 December 2026 · Two protected windows

> I’d reserve time for both passes before I let anyone promise features. I object to an automatic Sprint 0. If every team has to spend the allowance, we’ll find a cleanup to fill it. If I can borrow it for features, it’ll be gone when we need it.

I support the lead’s one-cycle trial. **The check is automatic. A repair needs evidence.**

1. Protect #0126 until Terry accepts the medium- and long-term debt outcome. Only then begin planning under #0129. Before sizing the first sprint, reserve one engineering day including independent review. Ten available days leave nine for features.
2. **P3MC91 · Implementation handoff.** After Terry approves the plan at #0129, the lead and the developer closest to the risk spend 20 minutes checking which existing weakness the agreed scope makes costly to defer. Record the answer there. No standing ticket, reopening #0129 or second scope vote.
3. Proceed unless the evidence warrants a repair. If it does, verify the fix before dependent work starts. Bring Terry any tradeoff that exceeds the reserve. Unspent time stays schedule margin and the feature list stays frozen.

After one cycle I’d compare the time reserved with the time used, including review, and ask what risk we retired or missed before deciding whether to keep the allowance. I have no remaining objection to this trial.

*Mara · L7 engineering consultant*

## Closing note · 21 December 2026 · What a civil engineer can challenge

I’d keep the external survey (#0127) separate from demos. **One hour every four weeks is my proposal.** No schedule has been approved. I’d have the lead record the last check for each source and any gaps. A changed standard, a correction to a paper we relied on or a conflicting field measurement deserves a targeted check as soon as we learn of it.

At each major milestone, #0128 gives the debt review one dated account of what changed, which conclusions still hold and what remains unchecked. Reuse current evidence. Withhold any conclusion that depends on an unresolved gap.

For the bridge, I’d want a licensed civil engineer to be able to challenge the **3,983.25 vehicle-seconds of net delay** without taking my word for it. I’d put three things within reach.

- The decision we tested, how we selected car 11,753 before seeing its arrival time, and the sources and units for demand, routes and exit capacity. Mark which values we assumed.
- The exact build, inputs and instructions for both runs. Show that only one driver’s permission changed, then show where traffic first diverged.
- Paired trip records through the final exit. Match the same drivers and subtract each original arrival time from the revised one. Sum the differences, including the car’s 2.75-second gain and the truck’s five-second loss. Show the spread as well as the total.

Matching worker runs establishes repeatability for those inputs. Field validation would require comparing the model with observed traffic over comparable routes and time windows. An independent professional review would ask whether the evidence and assumptions support the decision at hand. I’d welcome that scrutiny. I claim neither field validation nor professional endorsement for this result.

*Mara · L7 engineering consultant*
