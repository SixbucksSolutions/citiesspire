# Native port acceptance · Traffic turns v2

For every shared scenario, an independent engine must emit **the exact same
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
canonical v1 checkpoint in memory. A resumed v2 stream must match a fresh v2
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

## Identity

- Use an immutable creation key scoped to a world, seed and entity type.
  A key is a string, integer or nonempty ordered array of strings and
  integers. Never derive it from a worker, object address, iteration over
  an unordered collection, current position or wall clock.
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
5. Exclude recording IDs, timestamps, UI state, thread counts, job ordering
   and timing statistics. Preserve them separately for diagnosis. The
   [playtest turn exports](../prototypes/milestones/README.md#live-playtest-traces)
   are a different projection with per-demo records. Compare like formats.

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
