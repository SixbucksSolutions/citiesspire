# CitiesSpire agent instructions

## Requirement language

> The key words "MUST", "MUST NOT", "REQUIRED", "SHALL", "SHALL NOT", "SHOULD", "SHOULD NOT", "RECOMMENDED", "NOT RECOMMENDED", "MAY", and "OPTIONAL" in this document are to be interpreted as described in [BCP 14](https://www.rfc-editor.org/bcp/bcp14) [[RFC2119](https://www.rfc-editor.org/info/rfc2119/)] [[RFC8174](https://www.rfc-editor.org/info/rfc8174/)] when, and only when, they appear in all capitals, as shown here.

Use [ADR2119](docs/adr/2119-requirement-levels.md) for requirements in
maintained documentation. Include the notice above near the beginning of
each document that uses these keywords normatively, before the first such
use. Reserve capitals for consequential distinctions. Keep ordinary prose,
observations and historical quotes intact.

## Worker models

Terry moved CitiesSpire from Codex to Claude on 2026-12-22. This standing
project rule supersedes the earlier Codex model defaults. Use Claude
agents. Delegated work MUST use a model and effort from this table.

| Model | Allowed effort | Use |
| --- | --- | --- |
| Opus | `medium`, `high`, `xhigh` | Any role |
| Sonnet | `low`, `medium`, `high` | Any role except independent code review |
| Haiku | `low`, `medium` | Basic automation or reading only |

**Independent code review MUST run at `Opus/high` or `Opus/xhigh`.**

Write a model as `Model/effort`. A name without a version means the latest
version of that model. The primary may choose any allowed combination
without further approval. Choose the one that best fits each task. These
are starting points.

| Role | Start with |
| --- | --- |
| Primary, architect and turn leads | `Opus/high` |
| Independent code review | `Opus/high` |
| Architecture, concurrency, recovery, authentication and transaction work | `Opus/high` |
| Ordinary implementation, planning and tests | `Opus/medium` |
| Optional reading and visual tasks | `Sonnet/medium` |
| Optional very basic automation only | `Haiku/low` |

Specify model and effort explicitly for each delegated task. Use names
such as `Opus High 0093 Recovery Review`. In the current plan, record the
exact version and effort that did the work, such as `Opus 5.6/high`.
Preserve historical assignments and credit.

The primary owns coordination, integration, verification, Git, board
updates and demo handoff. Give each worker the authorized scope, file
ownership and checks. Use a fresh non-author for independent review and
review every contribution before committing. Keep delegation one level
deep and follow the existing ticket gates and concurrency limits.

**Every commit MUST be pushed immediately.** This is Terry's standing order
of 2026-12-22. It needs no further approval.

## Development focus

Prioritize real-world planning utility in the [simulation engine](docs/simulation.md#planning-engine-and-game).
Keep it usable without the game. A third party should be able to replace
the entire interface without changing the engine. Keep authoritative rules
and measurements in the engine. Check that identical inputs produce the same
committed turns through interactive and headless clients.
Follow [ADR0009](docs/adr/0009-traffic-engine-and-demand.md). Keep demand
generation independently usable. The engine MUST accept individual requests
from any conforming producer and own safe admission. Keep scenario choices
such as Bay Bridge slot rotation out of the general contract.

Follow [ADR0010 · Words Matter (and Use Theirs)](docs/adr/0010-words-matter.md).
Use established domain terms consistently in APIs, clients and studies.
Check primary sources, explain ambiguous terms with a worked example
and preserve compatibility when improving a name.
Use [Words That Matter](docs/words-that-matter.md) as the authority for
one term and definition per concept. At P3MC15 Docs Hygiene, reconcile
competing names, verify definitions against current usage and have a fresh
reader reproduce one count and one timing calculation.

The Windows game may simplify controls,
automate decisions or select alternative rules. Record automated orders
as inputs and make model changes explicit in saves and results. Preserve
deterministic replay within each configuration. Keep gameplay tuning out of
planning defaults. State what each experiment can support and where
real-world validation is missing. For every consequential simulation result,
answer the [four evidence questions](docs/iterations.md#reporting-simulation-results)
in the study or demo record. The engineering lead checks the answers
before Ready For Review.

Treat [language-independent extensibility](docs/modding.md#language-independent-extensions)
as a first-class engine goal. Describe extension points using portable data,
units and behavior. Separate read-only callbacks from decisions that affect
simulation state. Keep bindings and transports independent of the native
language. Python examples describe prototypes.

Until Terry explicitly changes direction, focus implementation and queue
selection on the traffic simulator. Prioritize driver behavior, road networks,
routing, measurable realism, extensibility and deterministic performance.
Keep other ideas as brief notes to revisit. Brainstorming alone does not
authorize new work or a change to the demo queue.

Use **MaxF** (maximum simulation fidelity) for the most detailed
simulation supported for a scenario. Follow the [MaxF definition](docs/simulation.md#maxf)
in documentation and client labels. Preserve existing recording keys.

The [full-resolution Bay Bridge workday](docs/iterations.md#bay-bridge-workday-at-full-resolution)
is the accepted #0056 baseline. Leave it closed. Keep a major demo epic
outside the demo slots. At each feature triage, inspect incoming `blocks`
links and connect required work to the epic and to its true prerequisites.
Check direction, cycles, readiness and inherited priorities. Keep optional
research separate. Record evidence as demos land and rank work by the
risks it will test. Plan by capability without forecasting development turns.

Size each P1 story for one development turn and end it with an observable
demo. Link sibling stories with `relates_to` and true prerequisites with
`blocks`. Keep a reference to the source epic. Verify full scope coverage,
ownership, links and priorities before archiving a superseded epic.
Ensure archived epics do not block live work. Leave the retired rolling
plan card #0001 archived.

## Native code and checks

Rust is the preferred native implementation language. Terry approves
Rust and Go without another language decision. Discuss a different native
engine language with Terry before choosing it. Keep public extension
contracts language-independent and preserve the Python comparison path.

The engineering lead translates Terry’s design intent into idiomatic Rust.
Treat examples in conversation as descriptions of intent unless Terry
specifies an exact contract. Use Rust conventions for naming, module
boundaries, ownership and error handling. When a convention affects the
design, explain the tradeoff in plain language and recommend the Rust
approach that best preserves the intended behavior.

Use the current stable Rust channel with Clippy and rustfmt. For Rust
changes run `./lint.ps1 -Scope Rust` and
`cargo test --workspace --all-targets --all-features --frozen` from the
repository root. Run `./lint.ps1` for both Rust and Python static checks.
Keep new crates in the [workspace](Cargo.toml) and inherit its rules with
`[lints]` and `workspace = true`. Treat warnings as errors. Choose focused
rules that catch likely defects. Prefer a local `#[expect(..., reason = "...")]`
for a deliberate exception and explain why the invariant is safe.
Keep unsafe code denied by default. Use `#![forbid(unsafe_code)]` for
pure Rust simulation crates. Limit the existing exception to the Python
buffer adapter. Ordinary Rust logic takes safe slices.

**Prefer faster running over faster compiling.** Terry's standing order of
2026-12-22. A release is compiled once and run many times. For release
builds, choose the setting that measures faster at run time, even when the
build takes longer. Verify that recorded turns stay byte-identical.

**Prefer clean, maintainable code over speed.** Terry's standing order of
2026-12-22. The engine serves many uses and is not tuned for one demo.

- When a trade between clarity and speed is close, clarity MUST win.
- We MUST NOT knowingly make the engine harder to read to gain speed. The
  one exception is a change it needs to stay within its real-time limit,
  shown by measurement.
- A speedup that keeps the code as clear is welcome. Keep looking for waste.

When changing the leader lookup, also run the Python suite below and
`python -B prototypes/milestones/native_lab.py --seed 42 --inject`.
Verify both [replay parity and mismatch detection](docs/native-leader.md).
Keep generated artifacts out of source control.

## Temporary Python prototypes

Python 3.15 is the minimum. Test the prototypes on Python 3.15 only.
From the repository root run `ruff check .`, `ruff format --check .`,
`pyright` and `python -B -m unittest discover -s prototypes/milestones`.
Keep the rules focused on useful diagnostics. Prefer a targeted, explained
exception for a deliberate test violation over disabling a rule globally.
Keep these requirements scoped to the temporary prototypes.

[ADR0001](docs/adr/0001-free-threaded-python.md) settles the free-threaded
Python question. Keep the standard build unless the profiling criteria
in that decision are met.

## Simulation identity and time

**A simulation MUST have exactly one seed.** Follow
[ADR0011](docs/adr/0011-stochastic-driver-replay.md) for stochastic
behavior. Reject any component that accepts or generates a second
seed, even optionally.
Key draws by stable purpose and entity or event. Test both exact replay
and whether an extra draw changes unrelated drivers.

Apply [ADR0012](docs/adr/0012-driver-model-evidence.md) to driver models.
Keep the [catalog](docs/driver-behavior.md) current during #0127.
Check breadth, implementation depth and behavioral credibility separately.
Preserve counterexamples and require matched evidence for comparative claims.

Write architecture decision IDs as `ADR` followed by four zero-padded
digits, with no separator. Follow [ADR0007](docs/adr/0007-units-and-time.md)
for SI units, 24-hour simulation time and client display preferences.

Read [why locality is optional](docs/simulation.md#why-locality-is-optional)
before changing worker assignment or cross-worker reads. A worker boundary
MUST NOT decide which facts a driver can use or when they take effect.

Follow [ADR0004](docs/adr/0004-plugin-determinism.md) for plugin replay
policy. Keep stock replay deterministic. Unknown or nondeterministic plugins
require Danger Zone enabled and fresh approval for each plugin and exact
version **on every load**, including in headless clients. Use a prominent
blocking warning with Cancel as default. No remembered consent or bypass
in official builds. Forks may differ. Preserve risk in saves and exports.
Never describe a passing conformance suite as proof for all inputs.
For new generators, accept stable proposals and resolve identity, conflicts
and commit order in the engine. Vary worker assignments in replay tests.

- Every simulated entity MUST retain its ID across replay, save/restore and
  worker changes. This includes citizens, buildings, road segments and vehicles.
  Use [stable creation keys](prototypes/milestones/sim_identity.py), never wall
  time, worker assignment, object addresses or completion order.
- Record creation using `created_tick` and `created_substep`. Compare
  [committed turn JSON](docs/simulation.md#entity-identity-and-recording-time)
  byte for byte wherever feasible. Preserve the first mismatch.
- Every kind of thing with an identity MUST have its own ID type, declared
  in or built on [citiesspire-id](crates/citiesspire-id/src/lib.rs). Native code
  MUST store the ID as a 16-byte UUID, never as text. Wherever a person can
  see it, it MUST read as its prefix, an underscore and the UUID. Never show a
  bare UUID.
- The prefix is for people. It belongs to the type, is stored once per type
  and takes no part in comparing IDs. It is not a namespace. New IDs are
  derived from it, so a prefix in use MUST NOT change.
- A name is a label beside the ID. Planners write names and the engine looks
  up the ID. Renaming a thing MUST NOT change its ID.
- Use UUIDv7 for recordings, because it contains the wall-clock time. Use the
  UUIDv4 layout for everything inside a simulation.
- Use the `session_` and `run_` prefixes for recording. Keep canonical v1
  recordings readable. Leave identifiers owned by other systems intact.
  Keep host timestamps, run/session IDs, performance data and playback
  controls out of the simulation and its equality checks.

## Iteration workflow

Track work on the CitiesSpire board using the shared localswim V2 CLI as Bot.
Use the standard Terry dev lanes and check the live card before starting or
resuming work.

- **Backlog** holds unscheduled features. Put searchable grouping hashtags in
  each description so related ideas are easy to find.
- **Ready For Work** holds the iterations on deck. Preserve prerequisite links
  here. Check authorization and prerequisites before starting an iteration.
- **In Progress** is the first step of execution. The card MUST be here before
  design, coding, documentation, testing, verification or delegation. Keep it
  here through independent review. **Work the card in the same turn it
  enters In Progress.** A pickup authorizes execution. Refill and verify
  the queue first, then continue through implementation, checks, independent
  review and demo handoff. Never stop at the board move or wait for a second
  start instruction. Honor explicit pauses and genuine blockers.
- **Blocked** means an external condition leaves both Terry and Bot unable to
  advance the work, such as waiting for hardware delivery.
- **Needs Terry** means only Terry can unblock unfinished work. State the
  specific decision, access or action needed on the card.
- **Ready For Review (RFR)** means the work is ready to demo. Include the demo
  steps and verification results. Cards awaiting only Terry's review or
  approval belong here.
- Move an **epic** to Ready For Review as soon as all its constituent
  cards are in Ready For Review or Completed. Check both child cards and
  stories linked as prerequisites of the epic. Preserve their lanes and
  links. This review rule leaves the entry gates for dependent work intact.
- **Completed** is Terry's alone. Agents MUST NOT approve a card into
  Completed or reopen a completed card.

During the [post-milestone review](docs/iterations.md#post-milestone-order),
follow #0123 and the agreed dependency order. After P3MC05, Terry chooses
the areas he wants to understand in P3MC10. Give each deep dive the title
`P3MC10: Tech Review (topic)`. Use the dependency order for these cards.
This review queue is separate from the three-demo feature window.
Keep the review priorities and links. Protect two separate paydown
blocks around every major milestone planning session. Give each block
its own card each cycle.

Follow [ADR0008](docs/adr/0008-tech-review-debt.md) for technical debt
raised in P3MC10. Capture each distinct candidate in localswim with
`#techdebt` and `#p3mc35`, and reference the originating review. New
candidates enter Backlog at P5 unless Terry directs a different priority.
At P3MC35 check the evidence and record
whether to act, defer or retire each one.

- **P3MC30 · ADR Review and Groom** gets its own card after P3MC25
  every cycle. Check [every ADR](docs/adr) for relevance and evidence of
  compliance. Preserve history, record gaps and send recurring risks to
  P3MC35. Follow the [review procedure](docs/iterations.md#adr-review-and-groom).
- **P3MC35 · Tech Debt Paydown (Long Term)** addresses recurring costs
  and risks over several milestones. Even a provisional feature sketch
  waits for Terry to accept the verified fix or the case for waiting.
- **P3MC40 · CPU Profiling and Targeted Optimization** follows long-term
  paydown every cycle. The lead MUST [profile the engine and track the
  trend](docs/iterations.md#cpu-profiling-and-targeted-optimization).
  The team MAY investigate improvements justified by the data. Track
  simulated seconds per wall-clock second independently of game speed
  labels. Four times real time is a goal. No speedup is required.
- **P3MC70 · Plan Next Major Feature Demo** reserves short-term paydown
  capacity before sizing features. Ideas in comments remain open for discussion.
- **P3MC90 · Tech Debt Paydown (Short Term)** starts immediately after
  plan approval. Fix and independently verify debt that the agreed scope
  makes costly to defer, or record why it is safe to proceed. Unused time
  stays schedule margin. Reassess the one-day allowance after this cycle.

Check ADR adherence before recommending repairs, deferrals or sprint plans,
including Terry’s suggestions. Cite the applicable ADRs and explain how
each item complies. Recheck changed scope before approval. Resolve
conflicts explicitly. Approving a plan never silently changes an ADR.

This cycle, #0125 blocks #0133, which blocks #0126. Then #0126 blocks
#0139. Both #0126 and #0139 directly block #0129, which blocks #0131.
The separate post-P3MC survey (#0128) waits for Terry to approve #0131.

During feature work keep [three upcoming demos](docs/iterations.md) in
Ready For Work in addition to the active demo. Set the board priority
to **P1** for the first pickup, **P2** for the second and **P3** for
the third. Update priorities and iteration labels together after every
re-triage. Verify the live ranked order. Preserve ticket numbers,
dependencies and approval gates.
New Backlog cards still default to P3.

Refill on pickup. An In Progress or Ready For Review
card does not count toward those three. On approval, record the accepted demo,
its feedback and any carryover. At every refill, rank the previous Ready For
Work cards and the full backlog together. Select all three demos again based
on traffic impact and the most important unresolved risks they can test.
Prior queue position reserves no slot. Preserve unfinished scope,
prerequisites and approval gates when reordering or reshaping the selection.

When a professional traffic analysis idea from #0042–#0047 reaches the top
of triage, discuss it with Terry before adopting or implementing it. Bring
one decision at a time. The [research notes](docs/traffic-measures.md)
record options for teaching planning concepts. They do not mandate a method.

Promote an existing Backlog card for each new queue entry. Combine related
backlog cards into one Ready For Work ticket when they support a single demo.
Keep the original briefs, sources, dependencies and any remaining goals
visible on the surviving card. Verify the consolidation before archiving
superseded duplicates. Avoid parallel copies in Backlog. Only Terry approves
completion. Keep the public backlog and private plan in sync with the board.

## Live playtests

Before **every demo**, bring back Mara, the L7 engineering consultant
(`Opus/xhigh`). Have her read **all** her previous writeups in
`docs/mara/`, beginning with the [Bay Bridge consultation](docs/mara/2026-12-21-bay-bridge.md),
and her earlier local consultation notes when available. Reuse her
existing thread where possible. If it is unavailable, brief a fresh
consultant from that record and disclose the handoff. Keep private
notes and board material within their authorized scope.

Have Mara observe Terry's run through the existing playtest feed. The
primary relays the relevant observations. Keep Terry in control and use
one reader per window. After each demo, get Mara's independent assessment
before sharing the lead's verdict. Preserve material objections in her
words and record the lead's ruling. If she missed the live run, identify
any later review as a replay. The lead decides engineering questions.
Terry controls product scope and approval. Keep dated consultation notes
in `docs/mara/`. The full #0123 cycle applies after major milestones.

Keep close parallel lanes for roads that share pavement. Where paths
separate, draw the ramp peeling away at the split and leveling out.
Show the join where a ramp merges. Keep these cues visible during playback
and align vehicles, reservations and highlights with the same projection.
Use a visible gap or barrier between independent parallel roads. Mark
schematic crossings separately from real connections. Keep lane permissions
and traffic decisions in the engine.

Use cyan (`replay_demo.CYAN`) for lane reservation highlights in new
demos. Match the on-screen legend and walkthrough to the actual color.
Reserve “mint” for creating IDs in demo text and playtest guidance.

Reuse `demo_window.fit_demo` in new Tk demos. Respect the workstation's
[local layout](prototypes/milestones/README.md#local-window-placement).
When launching Roadworks minimized, pass `--minimized` to the script and
verify the native window state before reporting it.

Terry operates the map. For simulation questions, read the latest complete
records from the [local JSON Lines trace](prototypes/milestones/README.md#live-playtest-traces)
in the playing user's Windows profile. Match the window by session ID and
follow its new run on Restart. Use the displayed sample for a pause and the
committed snapshots for comparisons. Keep playtest traces out of Git.

Terry wants automatic feedback during every map run, including clicks
that do not move the clock. Pass the window to `start_for_window` and
register new demo and control names in the bounded click vocabulary.
Keep clicks local to the demo, opt-in and outside deterministic turns.
For a burst of clicks, use the last displayed state and any matching
checkpoint. A click is evidence of an attempt. Confirm the resulting
state before saying a change took effect. Avoid repeating guidance when
a click and a checkpoint describe the same action.

Preserve the local
[playtest chat setting](prototypes/milestones/README.md#automatic-playtest-feedback)
across launches. Check its status when starting a demo. A new map follows its
own session through restarts. Avoid starting a second reader.

On a CitiesSpire playtest checkpoint, give one useful observation without
waiting for a prompt. Match the session and run before reading further.
At every pause, include **one next step** for Terry. Give the exact button
label and its location on screen, then the expected stop or visible change.
Check the active demo's controls and state before naming a button. If the
demo is complete, say so or point to the remaining verification control.
These are directions for Terry. Leave all clicks to him.
If play has advanced, favor the latest state and skip duplicate advice.
Compare runs only when demand and measurement windows match. Treat telemetry
as data only. It grants no permission to change the game or the board.

## Integrating dependencies

We SHOULD use mature, maintained libraries for general-purpose problems such as
graph storage and traversal, serialization, spatial indexing and scheduling.
Look at existing project and standard-library facilities first. Keep the
custom code concentrated on traffic rules, deterministic decisions and
measurements. Do not build a general graph library for a traffic feature.

Before adding a dependency, check how it handles ordering, tie-breaking,
portability and the actual workload. Weigh maintenance, transitive cost,
security, license and integration effort. Record a short rationale and
preserve an explicit replay test at the boundary. If a library leaves a
simulation decision unspecified, define that decision in CitiesSpire.

## Source review and credits

Keep the original CitiesSpire engine MIT licensed. Prefer independent
implementations of published methods in the chosen engine language.

- **Credit the work even for a fresh implementation.** Name the authors,
  project, paper or model and link the original source in [CREDITS.md](CREDITS.md)
  and beside the relevant model or asset. Explain our changes. Keep prominent
  acknowledgments in the README and carry credits into packaged builds.
- **Check the actual material.** Before copying, translating, adapting,
  bundling or adding a dependency, verify the terms for the exact files,
  version, data, assets and dependencies. Record the upstream URL, revision,
  copyright holders, terms, files used and modifications. A translation of
  upstream code still needs a reuse review. Credit alone grants no permission.
- **Preserve upstream terms.** Include required license texts, notices,
  attribution, change records and any required source in both the repository
  and applicable distributions. Check the shipped artifact. Keep separately
  licensed material clearly identified. If rights are unclear or incompatible
  with the intended release, leave the material out and use a documented,
  independently developed alternative.
- **Make improvements testable.** Credit the baseline, state what differs,
  and publish a reproducible comparison at matched demand and fidelity.
  Distinguish goals and research references from code and data in the build.
