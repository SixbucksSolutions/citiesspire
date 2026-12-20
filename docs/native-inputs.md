# Standalone traffic inputs

The Rust executable `traffic-case` reads an [accepted v1 input](portable-cases.md)
and prints the ordered trip requests and the state before admission as
one UTF-8 JSON line. It needs neither a Python installation nor a running
service. [Input lab](../prototypes/milestones/README.md#load-a-case-in-standalone-rust)
is an optional viewer and comparison tool.

## Run a case

On a build machine with stable Rust, populate the cache and build the
[workspace](../Cargo.toml). Keep the [copyright](../LICENSE) and
[dependency notices](../THIRD_PARTY_NOTICES.txt) with distributed copies.
The Windows build uses the normal MSVC runtime linkage.

```powershell
cargo fetch --locked
cargo build --release --frozen -p traffic-case
$reader = ".\target\release\traffic-case.exe"
& $reader prototypes/milestones/fixtures/v1/queue.json
& $reader --probe
& $reader --notices
```

The first command using the reader prints all 148 queue requests. To
inspect a smaller selection in PowerShell, pipe its JSON to
`ConvertFrom-Json` and inspect the `requests` and `initial` fields.

The separate `--probe` command exercises the original
[safe Rust leader search](../crates/traffic-case/src/leader.rs) using
the [Merge lab](queued-merge.md) snapshot at step 158. The merging car
sees truck #1 ahead on lane 2 and no leader on lane 3. Car #2 sees
the merging car #0. This observation is separate from the opening state.
The standalone binary has no dependency on the Python buffer adapter.

## What is compared

The [parser](../crates/traffic-case/src/input.rs) rejects oversized
inputs, duplicate keys, non-integer numbers, invalid text and unsupported
edits. The four fixed v1 vectors each allow one integer intervention.
After checking its range, the validator substitutes JSON null at that
position in a copy and compares a BLAKE2s-256 fingerprint of the compact,
key-sorted UTF-8 JSON without a newline. The fingerprints come from
`fixture_lab.generate` with the same substitution. They describe fixed
inputs. The executable has no embedded request list or expected report.

The [identity code](../crates/traffic-case/src/identity.rs) independently
regenerates every declared ID from its logical key and checks agreement.
It uses a 16-byte BLAKE2s digest and the same version, variant and prefix
rules as [the Python reference](../prototypes/milestones/sim_identity.py).
The peninsula's integer vehicle keys keep their legacy encoding. The other
entity keys use the versioned world, seed, kind and key tuple.

## Stable entity IDs and fresh recording IDs

The Rust [UUID builder](https://docs.rs/uuid/latest/uuid/struct.Builder.html#method.from_random_bytes)
accepts our 16 digest bytes, sets the version and variant bits and formats
the result. Despite the method name, `from_random_bytes` takes its bytes
from the caller. This preserves the version-4 layout and the exact ID on
replay. Keep the digest and creation keys stable when changing libraries.

For recording metadata, the Rust command uses
[`Uuid::now_v7()`](https://docs.rs/uuid/latest/uuid/struct.Uuid.html#method.now_v7).
It prints one new `session_id` and `run_id` pair per invocation. The
desktop recorder continues to use Python's standard library. Neither
recorder puts these values into the simulation report.

To try #0098 after building, compare the same queue request before and
after generating two recording pairs in PowerShell.

```powershell
$reader = ".\target\release\traffic-case.exe"
$case = "prototypes/milestones/fixtures/v1/queue.json"
$before = & $reader $case
& $reader --recording-ids
& $reader --recording-ids
$after = & $reader $case
($before | ConvertFrom-Json).requests[0].id
$before -ceq $after
```

The first request stays `vehicle_6b009084-d5cd-4b46-b9bf-b32b50c4c088`.
The comparison prints `True`. The integration tests also compare the raw
bytes including the final newline.

## Initial state

The output schema is `citiesspire.case-initial.v1`. It preserves the model,
world, original units, seed and input request order. All time-zero road
commands have taken effect. The queue starts with the surface route and
ramp, six directed segments and five road IDs. The freeway order remains
pending. No vehicles have entered. A due slot in a motion case is scheduled
at step zero, before its first movement. Future requests are listed for
comparison and do not count as active vehicles.

| Seed 42 case | Ordered request IDs | Report bytes including LF |
| --- | ---: | ---: |
| Queue | 148 | 30,440 |
| Merge | 10 | 4,744 |
| Lane choice | 28 | 7,341 |
| Diversion | 90 | 19,582 |

The [external comparator](../prototypes/milestones/intake_study.py)
regenerates the accepted inputs with Python and constructs the opening
road graph through the original city model. It compares the entire
canonical report, including all request fields. It preserves the first
differing pair outside the repository. A separate negative test substitutes
a different request's ID in a private copy. The loader returns failure
with empty standard output.

## Reproduce the isolated check

Prepare the reference on a build machine. Use binary output redirection
to preserve the LF terminator. The following example uses a Linux shell
with Python 3.15, Rust and Bubblewrap. Only the host preparing the reference
needs Python.

```sh
rustup target add x86_64-unknown-linux-musl
cargo fetch --locked
CARGO_TARGET_X86_64_UNKNOWN_LINUX_MUSL_LINKER=rust-lld \
  cargo build --release --frozen -p traffic-case --target x86_64-unknown-linux-musl
bin="$PWD/target/x86_64-unknown-linux-musl/release/traffic-case"
input="$PWD/prototypes/milestones/fixtures/v1/queue.json"
python -B prototypes/milestones/intake_study.py --reference queue > target/queue.ref
bwrap --unshare-all --die-with-parent --clearenv \
  --ro-bind "$bin" /case --ro-bind "$input" /input /case /input > target/queue.actual
cmp target/queue.ref target/queue.actual
```

For #0085 the Windows build and the static Linux build in an empty WSL
Bubblewrap filesystem matched the external reference for all four original
cases and their four example interventions. The isolated run exposed only
the binary and the selected input. A second pass also mounted a reference
and ran `/case /input --check /expected`. That mode compares bytes after
loading and reports the first mismatch offset on standard error. Both
builds rejected the four altered-ID files.

This proves initialization for the supported cases. The
[native queue](native-queue.md) and [native merge](native-merge.md) run
through admission, movement and discharge. The standalone
[lane comparisons](native-weave.md) use two built-in driver scenarios.
The [native routing comparison](native-route.md) reads the validated
diversion input and runs the two selected drivers through the fork.
Workday demand, worker handoffs and the full standalone
engine remain [separate stories](iterations.md#standalone-rust-core).
