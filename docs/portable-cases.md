# Portable traffic cases

> The key words "MUST", "MUST NOT", "REQUIRED", "SHALL", "SHALL NOT", "SHOULD", "SHOULD NOT", "RECOMMENDED", "NOT RECOMMENDED", "MAY", and "OPTIONAL" in this document are to be interpreted as described in [BCP 14](https://www.rfc-editor.org/bcp/bcp14) [[RFC2119](https://www.rfc-editor.org/info/rfc2119/)] [[RFC8174](https://www.rfc-editor.org/info/rfc8174/)] when, and only when, they appear in all capitals, as shown here.

A new engine can start with the four JSON input files linked below
and compare its own results to a reference stream. The files contain
no expected results. The Python runner executes the accepted models.
An independent implementation MUST still supply the matching model rules.
This first package fixes seed 42 and permits one controlled change per case.

[Run the demo or export a bundle](../prototypes/milestones/README.md#replay-portable-traffic-cases).
The headless runner loads each case twice, constructs fresh simulation
state for each run, compares the committed records byte for byte and checks
length, record count and SHA-256 against the [separate pinned references](../prototypes/milestones/fixtures/references-v1.json).
Two identical but wrong runs fail this check.

| Case | Model and accepted record format | Records | Bytes |
| --- | --- | ---: | ---: |
| [Queue](../prototypes/milestones/fixtures/v1/queue.json) | #0002 Bay Bridge guided build, one `tick_snapshot` per tick | 60 | 980,448 |
| [Merge](../prototypes/milestones/fixtures/v1/merge.json) | #0061 Eastbound car and truck, one `east_frame` per motion step | 939 | 2,655,194 |
| [Lane choice](../prototypes/milestones/fixtures/v1/lane_choice.json) | #0055, all four policies in each `choice_frame` | 672 | 8,327,712 |
| [Diversion](../prototypes/milestones/fixtures/v1/diversion.json) | #0028 early warning, one `traffic-turn.v2` record per tick | 60 | 688,229 |

A complete pass has 1,731 records. Eight runs produce four pairs. The
first three cases retain the [map turn projection](../prototypes/milestones/turn_export.py)
in `citiesspire.turn.v2`. The fourth uses the [traffic turn contract](turn-contract.md).
Do not compare the two formats to each other.

## Input contract

Each file is one UTF-8 object of at most 256 KiB. Its four required fields
are `schema` (`citiesspire.traffic-case.v1`), `case`, `seed` and `body`.
Use the file stem for the case name. The body contains the following fields.

| Field | Purpose |
| --- | --- |
| `creation` | World, entity keys and identity rules. The request manifest is under `inputs.requests` except in diversion, where it is under `creation.requests`. |
| `units` | Time base, spatial units, velocity and rounding semantics. |
| `paths` | Road topology or lane geometry and movement constraints for that model. |
| `order` | Ordered stages of an update. Use the model's specified ordering within each stage. |
| `inputs` | Versioned model, commands, motion parameters, requests or driver policies. |

Inputs are versioned test vectors. The reader checks fixed facts and the
one editable integer against the declared case. It MUST reject unknown schema
versions, extra keys, duplicate keys, unsupported inputs, nonintegers in
numeric fields and out-of-range values. This prevents an older runner from
silently ignoring a rule it cannot simulate. No executable plugin, path to
an answer file, wall time, host, worker assignment or recording ID belongs
in this format. A new layout or supported control needs a new contract or
case. Keep old inputs and reference digests together when evolving one.

Use [the stable entity key rules](turn-contract.md#identity). The queue
and diversion use the peninsula vehicle slot convention. A demand draw
chooses whether a slot is occupied. The draw is separate from ID generation.
Merge and lane choice retain their own world names. Input arrays preserve the
order of requests. Each model decides when the requests enter traffic.

All input numbers are integers in the inclusive range −9,007,199,254,740,991
to 9,007,199,254,740,991. Reject decimal literals, exponent notation, negative
zero, nonfinite numbers and overflow. The motion cases encode nonintegral
constants as a coefficient times ten to an integer exponent. A car's speed
limit of 35 × 10⁻¹ means 3.5 map units per motion step. Convert the exact
decimal value once to nearest binary64, ties to even. Fixed constants
MUST match the versioned model. They are not general tuning controls.
The existing output rounding rules remain unchanged. Keep the
[full-precision lookup comparison](native-leader.md#what-is-compared) for
differences hidden by position rounding.

## Change one input

The runner changes a private copy and simulates it again. It reports the
first differing field in the committed stream and the first difference
in the model state. For diversion the second check examines the physical
substeps only. A record number starts at one. Merge and lane-choice steps
start at zero. Queue and diversion ticks start at one.

| Case | Editable path within `body.inputs` | Allowed values | Demonstration | First change |
| --- | --- | --- | --- | --- |
| Queue | `commands[2].after_tick` | 1 through 59 | 40 → 44 | Freeway absent at tick 41 |
| Merge | `requests[2].lane` | 1 or 2 | 1 → 2 | Setup changes first. Vehicle lane changes at step 226. |
| Lane choice | `requests[0].profile.threshold` | 0 through 10,000 | 8 → 10,000 | Setup changes first. Optional pass absent at step 166. |
| Diversion | `commands[3].after_tick` | 28 or 32 | 28 → 32 | The report differs at tick 29. The driver chooses a different lane at tick 30. |

A command after tick N acts before tick N+1. In the diversion example
the original driver takes the surface road. With the later report the
driver stays on the freeway. The altered stream matches the separately
published [late-warning vector](../prototypes/milestones/port_contract_v2.json).

## Use the bundle

The export destination must be new. Copy `inputs/` to the other client.
Keep `reference/` with the verifier. The reference directory contains a
JSONL file per case and a final `index.json` with byte counts and digests.
The CLI can run one valid file with `--run` without reading any reference
data. Use that mode for a changed case. The four-case check expects the
accepted baseline and fails if any result drifts.

Compare a candidate stream using the existing [byte comparator](../prototypes/milestones/compare_turns.py).
The file names below assume the export command in the demo guide.

```shell
python -B prototypes/milestones/compare_turns.py crossing-bundle/reference/merge.jsonl candidate-merge.jsonl
```

The adapters reuse the original traffic, merge, lane and routing rules.
The [queue snapshot](../prototypes/milestones/queue_record.py) is shared
by the graphical window and the headless runner. Reproducibility is
necessary for a port. These synthetic cases cannot establish field
accuracy, independent language parity or city-scale throughput.
