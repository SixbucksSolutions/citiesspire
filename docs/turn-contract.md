# Native port acceptance · Traffic turns v2

> The key words "MUST", "MUST NOT", "REQUIRED", "SHALL", "SHALL NOT", "SHOULD", "SHOULD NOT", "RECOMMENDED", "NOT RECOMMENDED", "MAY", and "OPTIONAL" in this document are to be interpreted as described in [BCP 14](https://www.rfc-editor.org/bcp/bcp14) [[RFC2119](https://www.rfc-editor.org/info/rfc2119/)] [[RFC8174](https://www.rfc-editor.org/info/rfc8174/)] when, and only when, they appear in all capitals, as shown here.

For every shared scenario, an independent engine MUST emit **the exact same
turn bytes** as the reference build. This applies across worker counts,
batch boundaries, save and resume, and eventually at one million residents.
Keep a separate test suite for physics, route legality, conservation, safety
gaps, calibration, responsiveness, memory use and tick deadlines. Two engines
can reproduce the same mistake.

## Use the reference without importing the Python implementation

The [v2 vectors](../prototypes/milestones/port_contract_v2.json) specify
the seed, example IDs, four ordered command lists, byte counts and SHA-256
checksums. Generate the expected streams on the reference side with the
[restore experiment](../prototypes/milestones/README.md#verify-a-saved-turn).
Give the port the same inputs and compare its output with the corresponding
`uninterrupted.jsonl`. Each numbered case follows the order of the vectors.
Checkpoints are private to each engine. The reference turns are outputs,
never inputs to a resumed simulation.

The [frozen v1 vectors](../prototypes/milestones/port_contract_v1.json)
retain the original bare UUIDs. The traffic turn and checkpoint schemas
advance to v2 because their serialized IDs changed. The loader can migrate a
canonical v1 checkpoint in memory. A resumed v2 stream MUST match a fresh v2
run. Compare like versions. The regression suite also reconstructs all four
v1 byte streams from v2 by removing only the new vehicle and segment
prefixes and restoring the v1 schema name.

```shell
python -B prototypes/milestones/compare_turns.py reference.jsonl native.jsonl
```

The [comparator](../prototypes/milestones/compare_turns.py) reads two
64 KiB blocks at a time. It compares bytes directly, including the last
line ending. A mismatch reports the first differing row (one-based),
byte offsets (zero-based) and byte values. A missing byte is null.
The comparator requires a known, complete reference. It checks equality,
not schema validity. An identical stream exits 0, a mismatch exits 1,
and an invalid invocation or file error exits 2.

For the in-process path, [Long replay](long-replay.md) checks exact,
LF-terminated records as two native simulations commit them. That
experiment stores the first differing pair and a bounded preview.
The file comparator above still accepts complete recordings.

## Identity

- Use an immutable creation key scoped to a world, seed and entity type.
  A key is a string, integer or nonempty ordered array of strings and
  integers. The engine MUST NOT derive it from a worker, object address,
  iteration over an unordered collection, current position or wall clock.
- Encode `["entity-v1",world,seed,type,key]` using the byte rules below.
  For compatibility, vehicles in world `peninsula` with integer slots use
  the ASCII string `vehicle-id-v1/{seed}/{slot}` with decimal numbers.
  This original slot mapping is scoped to its demand family.
- Compute BLAKE2s with **16 output bytes**. In zero-based byte 6 set
  the high nibble to 4. In byte 8 set the high two bits to binary 10.
  Keep all other bits. Format in network byte order as lowercase hexadecimal
  groups of 8, 4, 4, 4 and 12 digits joined with hyphens. These are
  deterministic UUIDs with the existing version-4 layout.
- Prefix the UUID text with the lowercase entity kind and an underscore.
  Replace runs of characters outside `a-z` and `0-9` in the lowercased
  kind with one underscore, trimming separators at the ends. Use the
  original kind in the creation key. Both road segment spellings use
  `road_segment_`. The detour contract labels the `fork` type
  `decision_` and derives its key from the bare vehicle UUID and fork
  tick. Use full IDs for all references, including dictionary keys.
  Parse by expected kind, since the prefix itself can contain underscores.
- For a node or link of a map written by hand, encode
  `["named-v1",map,type,name]` instead. A map has no seed. Compute the ID when
  the road is first added and save it beside the name, so that renaming the
  road does not change it.
- In native code each kind has its own [ID type](../crates/citiesspire-id/src/lib.rs),
  which holds only the 16 bytes. The prefix belongs to the type and appears
  when an ID is written out. It takes no part in comparing IDs.
- Store `created_tick` and `created_substep` separately. Restoring a
  citizen, building, segment or vehicle retains both its ID and its
  creation time. Use distinct generations when an entity is replaced.
  See [entity identity and recording time](simulation.md#entity-identity-and-recording-time).

## Bytes and time

1. Emit UTF-8 without a BOM, one compact JSON object per committed tick
   in ascending order, each ending with one LF byte. No spaces between
   tokens. Do not include a preamble or summary in the stream.
2. Sort object keys by Unicode code point. Use string keys. Preserve array
   order for inputs, step histories, arrivals, queues and exits. Sort sets
   by stable key. Write non-ASCII text directly without normalization.
   Escape quotation marks, backslashes and control characters using the
   standard short JSON escapes where available and lowercase Unicode
   escapes otherwise. Leave slashes unescaped.
3. Write integer fields in decimal. For binary64 fields use the shortest
   round-trip decimal representation, choosing the nearest value and ties
   to even. Use fixed notation for decimal exponents −4 through 15 with a
   trailing `.0` for integral floats. Otherwise use lowercase `e`, a signed
   exponent of at least two digits and no redundant fractional zeros.
   Preserve negative zero. Reject infinities and NaNs. The reference
   [encoder](../prototypes/milestones/sim_identity.py) and vectors govern
   edge cases. Do not hide a mismatch with tolerance or display rounding.
4. In the stock worker proof, row 1 is tick 1. Tick 0 builds the roads.
   A command after tick N affects tick N+1. Each row carries the schema,
   seed, scenario, tick, applied commands, creations, events, waiting
   vehicles, road readings, merge and route decisions and all 12 ordered
   substeps. Tick 1 also includes the initial directed segments. In those
   segments, the creation key is the source, destination and road class
   in that order. Creation precedes movement at substep zero.
5. Committed turns MUST NOT include recording IDs, host timestamps, UI state,
   thread counts, job ordering or timing statistics. Preserve them
   separately for diagnosis.
   [Playtest turn exports](../prototypes/milestones/README.md#live-playtest-traces)
   are a different projection with per-demo records. Compare like formats.

## Plugin conformance and consent

These are release acceptance tests for [ADR0004](adr/0004-plugin-determinism.md).
The current v2 vectors cover stock traffic. The plugin suite is planned.

### Replay evidence for authors

For stochastic models, apply the [ADR0011 checks](adr/0011-stochastic-driver-replay.md#evidence-required-for-a-new-stochastic-model).
Each simulation **MUST** have exactly one seed. Fail review if any
component accepts or generates a second seed. Include a case
where an extra draw for one driver MUST leave another driver's traits
and corresponding draws unchanged.

1. Pin the starting snapshot, engine, plugin builds, effective settings,
   dependencies, seed and ordered inputs. Run the same model twice.
   A replacement MAY deliberately make different decisions from stock.
   Compare it with its own reference. An observer MUST leave the original
   committed bytes unchanged.
2. Vary worker count, assignment, batch size and completion order. Restore
   immediately before and after an affected decision. Repeat the cases
   across supported transports. Test identical retries, conflicting
   creations, stale replies and a required reply that never arrives.
3. Compare every committed turn. Keep the first differing pair and report
   the tick, substep, responsible model, stable entity or event key, field
   and both values where available. Record enough inputs to rerun the case.
   Include a deliberately divergent fixture that the harness MUST catch.
4. Publish exactly which cases passed and which were skipped or failed.
   Do not issue a badge for an incomplete required suite. A known
   divergence invalidates the affected evidence even if a later run matches.

### What to persist

In a save and its experiment manifest, identify the engine build, active
plugins and dependencies by ID, version and build fingerprint. Include the
effective simulation configuration, model state versions, seed, ordered
inputs and any external data needed to replay. Record each classification,
the applicable evidence, current replay status and any earlier risk with
its first affected tick and cause. Carry this information into shared
results, including which side of a comparison was affected.

Keep authoritative model state and choices in the simulation contract.
Keep warnings, test reports and local permission decisions outside the
canonical turn bytes. **Permission to load a plugin MUST NOT be serialized.**
Loading a save rechecks the actual installed set against the manifest.

### Loader acceptance cases

| Exercise | Required result in official builds |
| --- | --- |
| Load stock or a verified build within its tested scope | No replay-risk prompt. Preserve the actual classification and scope. |
| Load an unknown or known nondeterministic build with Danger Zone off | Block before any plugin code runs. Identify every affected version, including dependencies. |
| Enable Danger Zone and approve one of two affected plugins | The second still requires approval. Cancel or dismiss leaves the city and original save untouched. |
| Reload an identical save in the same process | Show the blocking warning again for each affected plugin. Prior approvals confer no permission. |
| Change a version, replace a binary under the same version, or change settings outside the tested scope | Reclassify before activation. Require fresh consent for any unknown or known risk. |
| Attempt an unattended restore without fresh approval | Return the affected IDs and reasons. The loader MUST NOT let a flag, imported setting or transport bypass the check. |
| Continue after opting in, save, export and later remove the plugin | Show persistent risk during play. Retain the affected history in the save and results. Never label those runs verified, even after a matching replay. |

## Scale test

The [synthetic population fixture](../prototypes/milestones/population_fixture.py)
streams one tick containing one million citizen creation records. It uses
seed 42, tick 7, substep 0 and key `["household",n // 4,n % 4]` for indices
0 through 999,999. Generate in either order within each 1,000-record batch
and emit by ascending index. The envelope contains `entities` followed by
`tick`. The v2 fixture is 108,000,024 bytes including LF, eight more
bytes per `citizen_` ID than v1.

Run `population_fixture.py` once normally and once with `--reverse` and
compare the binary stdout streams. This exercises identity creation,
ordering and serialization. It does not simulate a million people's
behavior. The byte comparator can also consume files larger than memory.

When an intended behavior change alters a fixture, review the first
difference and version the changed expectation. Preserve the old
vectors so an older engine can still be checked.
