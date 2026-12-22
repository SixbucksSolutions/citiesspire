# Portable detour binding prototype

> The key words "MUST", "MUST NOT", "REQUIRED", "SHALL", "SHALL NOT", "SHOULD", "SHOULD NOT", "RECOMMENDED", "NOT RECOMMENDED", "MAY", and "OPTIONAL" in this document are to be interpreted as described in [BCP 14](https://www.rfc-editor.org/bcp/bcp14) [[RFC2119](https://www.rfc-editor.org/info/rfc2119/)] [[RFC8174](https://www.rfc-editor.org/info/rfc8174/)] when, and only when, they appear in all capitals, as shown here.

This #0049 experiment implements a stateless rule and a read-only observer in
JavaScript without importing the engine. It selects no product language,
required transport, packaging or whole-model interface. Use only trusted
local peers. The plugin controls its direct child and does not isolate
descendants. No networking is used.

The future host MUST check [per-load replay consent](adr/0004-plugin-determinism.md)
before starting a peer. A valid message, acknowledgment or previous run ID
can never authorize a load. The prototype has no such loader yet.

For the release contract decisions see [ADR0002](adr/0002-rest-openapi.md)
and [ADR0003](adr/0003-game-logic-messages.md). The examples below are
executable prototype fixtures. They do not define the complete 1.0 API.

## Run the examples

Use standard Python **3.15** and Node.js (tested with **26.13.0**) on PATH.
No packages are needed. From the repository root, PowerShell can run:

```powershell
$cases = Get-Content prototypes/milestones/binding_examples.json -Raw | ConvertFrom-Json
$cases[0].request | ConvertTo-Json -Depth 10 -Compress | node prototypes/milestones/binding_rule.mjs
python -B -m unittest discover -s prototypes/milestones -p test_binding_rule.py
```

[binding_examples.json](../prototypes/milestones/binding_examples.json) contains
complete requests and expected replies for every operation/model. The first
returns `surface` with reason `timely blockage report`. The second returns
`freeway` with reason `Surface count 1 exceeds limit 0`. The observer returns
only `seen: surface`. Fixture vehicle and decision IDs are derived for seed 42,
slot 60, tick 30 using the host identity functions described below.

## Measured cost of this example

On the Windows development laptop, setup used two existing runtimes
(CPython 3.15.2 and Node.js 26.13.0), one 134-line JavaScript file and
no package installation, broker or engine edits. The same host can invoke
another trusted executable. These are integration steps and file counts.
We did not measure authoring time for an independent developer.

Run `python -B prototypes/milestones/binding_study.py --seed 42 --mode all`.
One local run measured the following medians of three trials per batch size.
Other work on the machine can change these times.

| Decisions | Python callback loop (ms) | JavaScript via pipes (ms) | Pipe path per decision (µs) |
| ---: | ---: | ---: | ---: |
| 1 | 0.0019 | 62.07 | 62068 |
| 64 | 0.0178 | 64.46 | 1007 |
| 1,024 | 0.2505 | 115.73 | 113 |
| 4,096 | 1.1356 | 271.72 | 66.3 |

Each JavaScript batch pays for conversion, validation, a new Node process
and pipes. The Python loop calls the stock policy directly. A larger batch
amortizes startup. The largest still took longer than the prototype's
250 ms budget for an entire 4× tick. These synthetic fork decisions do
not measure full simulation throughput or isolate language performance.
Test a persistent peer and smaller messages before considering this
transport for high-frequency work. Keep timing outside simulation state.

## Framing and envelope

Send one UTF-8 JSON object through stdin to a new process. The peer returns one
object on stdout and MAY append a newline. There are no logs on stdout. Duplicate
JSON keys, decimal/exponent numbers, non-UTF-8 bytes and unknown fields are invalid.
The Node reader additionally bounds input to 4 MiB and nesting to 20 levels.
Its failure exits nonzero, emits no stdout and writes `invalid request` to stderr.

Requests and replies share the following fields.

| Field | Meaning |
| --- | --- |
| `schema` | Exactly `citiesspire.detour.v2` |
| `run` | `run_` followed by a lowercase canonical UUIDv7, newly generated per host adapter generation |
| `batch` | Positive integer, starting at 1 and increasing for every attempt, including errors |
| `operation` | `decide` or `observe` |
| `model` | `stock.v1` / `limit0.v1` for decide; `observer.v1` for observe |
| `items` | Array of 0–4096 items |

Replies MUST echo all envelope fields except `items` exactly. All numbers are
integer tokens in 0–2147483647 unless a positive minimum is stated. Booleans are distinct
from integers. UUIDs use the RFC variant (`8`, `9`, `a` or `b` at its variant digit).
Correlation fields, implementation names, timing and diagnostics MUST NOT enter
committed simulation records or policy inputs. Restart rotates `run` and resets
the next `batch` to 1.

## Prior protocol and migration

The current v2 envelope requires typed `run_`, `vehicle_` and `decision_`
identifiers in both requests and replies. Bare UUIDs and mismatched prefixes
are rejected; the adapter does not silently accept v1 messages. Policy versions
remain `stock.v1`, `limit0.v1` and `observer.v1` because their behavior is unchanged.

The historical `citiesspire.detour.v1` protocol used bare canonical UUIDv7 runs
and UUIDv4 vehicles and decisions. Its original complete fixtures remain in
[binding_examples_v1.json](../prototypes/milestones/binding_examples_v1.json)
as migration evidence. To migrate those messages explicitly, update the schema
and prefix each ID according to its field. Embedded UUIDs remain unchanged;
the v2 fixtures demonstrate this transformation. The current Node peer only
implements v2.

## Decision data and behavior

A request item contains exactly `id` and `observation`. `id` is `decision_`
followed by a lowercase canonical UUIDv4 generated by
`sim_identity.entity_id(0, "fork", (raw_vehicle_uuid, tick), world="detour-v1")`.
The host strips the `vehicle_` prefix before deriving the decision ID, preserving
the embedded UUID from the v1 protocol.
The peer MUST echo this opaque ID. It need not generate it.
A request MUST NOT repeat an ID.

`observation` contains exactly:

| Field | Type and units |
| --- | --- |
| `vehicle_id` | `vehicle_` followed by a lowercase canonical UUIDv4, stable simulated vehicle identity |
| `slot` | Nonnegative integer scenario demand slot |
| `tick` | Positive integer simulation tick at the fork |
| `report_tick` | Null or nonnegative integer tick when the report was received |
| `known_blocked` | Boolean remembered report, not a query of current conditions |
| `surface_count`, `freeway_count` | Nonnegative vehicle counts already on each link before fork movement; exclude outside waiting trips |
| `city_feed` | Null; this version does not support bulletins |

A reply item contains exactly `id`, `route` (`surface` or `freeway`) and `reason`.
Reasons are 1–160 printable ASCII characters and cannot be all spaces.

`stock.v1` chooses surface only when `known_blocked` is true and `report_tick`
is nonnull and less than `tick`. Its exact reason is `timely blockage report`;
otherwise it chooses freeway with `no timely blockage report`.

`limit0.v1` matches the existing Python `SurfaceLimit(0)` example. If no blockage
is known, choose freeway with `No blockage reported before the fork`. Otherwise,
if surface count N is positive, choose freeway with `Surface count N exceeds
limit 0`; at zero choose surface with `Surface count 0 within limit 0`. This
intentionally different rule does not test report age.

## Read-only events

After applying the actual decision, an observe request item contains exactly
`id` and `event`. The event contains exactly `vehicle_id`, positive `tick`,
`route` and `reason`, with the types above. Its ID is the same decision ID.
The reply item contains exactly `id` and `seen`, which echoes the observed
route. An observer reply MUST NOT contain a route decision or alter a
committed turn. Observer delivery failures are reported separately and
do not change the simulation.

## Matching and failure handling

The Node implementation deliberately reverses reply order. The host MUST match
IDs and restore the original request order before returning decisions. Identical
duplicate replies are idempotent. The host MUST reject the whole batch atomically
for conflicting duplicates, unknown or missing IDs, invalid values or stale
run/batch replies. It MUST NOT silently choose a road after a timeout,
process failure or invalid reply.
Required decision failures abort that attempt. A retry consumes a new batch ID.

The Python `binding_wire.Session` adapter supplies the normal local subprocess
transport and accepts a trusted `exchange(request) -> reply` callable for another
binding. `decide(observations, model="stock.v1")` returns decisions in input order;
`observe(observation, decision)` returns the echoed route; `restart()` starts a
fresh correlation generation. Another language only needs a reader, these
validation rules, and the specified policy or observer behavior. Implement and
test against the fixture objects first, then compare matched committed turns
with the Python reference. Stateful models and checkpointed plug-in state need
a future contract.

## Substitute a transport

Run this example from `prototypes/milestones`. The host supplies the
transport. The same session code enforces the decision contract.

```python
from binding_stdio import StdioTransport
from binding_study import compare
from binding_wire import Session

transport = StdioTransport()
result = compare(42, session_factory=lambda: Session(exchange=transport))
print(result["matches"])
```

Pass trusted executable and peer file paths to `StdioTransport` to exercise
another implementation. To change protocols, supply a callable that takes
one request dictionary and returns the decoded reply dictionary. Preserve
correlation fields exactly. Validate the original wire bytes before a
decoder can discard duplicate keys. Use the same fixture cases and the
same comparison above. The host reads neither commands nor credentials
from a simulation save. See the [1.0 integration targets](modding.md#replaceable-transports).
