# ADR0004 · Make replay risk an explicit choice

**Accepted · 2026-12-19 · Implementation pending in #0053**

> The key words "MUST", "MUST NOT", "REQUIRED", "SHALL", "SHALL NOT", "SHOULD", "SHOULD NOT", "RECOMMENDED", "NOT RECOMMENDED", "MAY", and "OPTIONAL" in this document are to be interpreted as described in [BCP 14](https://www.rfc-editor.org/bcp/bcp14) [[RFC2119](https://www.rfc-editor.org/info/rfc2119/)] [[RFC8174](https://www.rfc-editor.org/info/rfc8174/)] when, and only when, they appear in all capitals, as shown here.

## Decision

Deterministic replay is the default. For a supported stock build, the same
starting state, seed, model versions, configuration and ordered inputs at
the same simulation ticks MUST produce identical committed turns. That
includes save and resume, different worker counts and different execution
orders. A stock mismatch is a defect.

A plugin can add behavior we cannot predict or reproduce. Plugin authors
SHOULD preserve determinism. The planned SDK will help them test it.
Passing a finite suite is evidence for the tested cases. It cannot prove
that arbitrary code will behave deterministically on every input.

## A release requirement for every load

Official CitiesSpire releases MUST enforce this policy in the engine.
Forks may choose a different policy under the [MIT license](../../LICENSE).
The official distribution MUST NOT offer a bypass through a preference, launch
flag, plugin, API, alternate client or unattended job.

The engine checks the complete plugin set, including dependencies, on
activation, update and save load. Read the manifest and test evidence
without executing plugin initialization code. Show the name, version,
classification and reason for any warning. Apply the same rules to the
game, planning clients and headless hosts, across every transport.

| Classification | Default behavior |
| --- | --- |
| Deterministic · passed conformance tests | Allowed by the replay policy for the tested version and configuration. |
| Determinism unknown | Block until explicitly approved. This includes missing, outdated or inapplicable evidence. |
| Known nondeterministic | Block until explicitly approved. A known divergence takes precedence over a passing badge. |

**Advanced Settings → Danger Zone → Allow potentially nondeterministic plugins**
MUST start **off**. Turning it on permits the user to consider a risky load.
It grants no approvals.

**Ask again on every load, even for the same save and identical plugins.**
The approval client MUST show a prominent blocking warning with
**Cancel** as the default. Before activation the engine MUST require
fresh approval for each affected plugin ID and exact version. No
remembered choice, blanket consent or automatic acceptance.

Approval is valid only for this load and the reviewed build and configuration.
Discard it on cancellation, unload, restart or reload, including quick loads
and replays. Recheck dependencies and ask again before activating a changed
build, configuration or newly risky plugin. An update MUST earn its own
classification. An ordinary pause and resume does not reload the city.

If permission is absent, stop before activation. Offer to cancel or review
the plugin list. Do not silently disable a model, substitute stock behavior
or overwrite the save. A headless host MUST obtain fresh operator approval
for that load through a trusted client or return a structured refusal
listing the affected plugins. A saved setting, previous job, save file,
mod pack or remote peer cannot grant permission on a user's behalf.

## During and after play

Keep **Replay at risk** visible while a risky configuration is active.
Make the indicator open the specific causes. If a verified plugin diverges,
surface the first mismatch, withdraw the passing status and require a new
decision before continuing with that risk. Never silently downgrade a run.

Preserve the risk history in saves and reports, including the first affected
tick. Removing a plugin or switching the setting off cannot certify earlier
turns. To produce an unaffected history, return to a clean checkpoint from
before the change and replay with supported inputs. Label affected planning
experiments, comparisons and exports even when a particular replay matches.
An affected run MAY be studied, but it MUST NOT be labeled verified
reproducible. A plugin's badge applies only to its tested scope.

The stock guarantee does not extend to arbitrary extensions. A
**Determinism Verified** badge means the identified build passed the named
suite under the listed conditions. It conveys no security or scientific
validity claim. Authors own their plugin behavior. CitiesSpire owns defects
in the stock simulation and the documented extension boundary.

## How to verify this decision

- [Player and author guidance](../modding.md#plugin-replay-policy) covers
  the warning, badge and SDK.
- [Creation order](../simulation.md#entity-identity-and-recording-time)
  keeps generators independent of scheduling.
- [Replay acceptance](../turn-contract.md#plugin-conformance-and-consent)
  covers refusal, updates, save integrity, divergent runs and result labels.

The current prototypes demonstrate selected deterministic replays and
adapter checks. They do not yet implement the general plugin loader,
Danger Zone setting or badge program.
