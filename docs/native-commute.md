# Can the bridge run without Python?

Yes, for the bounded 26-trip commute. We ran a static Rust release in
an isolated Linux filesystem with no Python runtime, bindings, helper
scripts, service or external network. It drove traffic in both directions
and wrote the same **1,135 movement records** with one worker and two.
A second isolated run mounted those files read-only and verified them.

The strongest check was restarting while truck 101 straddled the island
boundary during a lane change. One worker saved the crossing and two
continued it from the next movement. We repeated that test in reverse.

| Movement | What to follow in the [2D viewer](../prototypes/milestones/README.md#inspect-the-standalone-commute) |
| ---: | --- |
| 402 | Truck 101 starts moving from W4 to W3 to reach Fremont. |
| 418 | The save captures both lanes on both sides of a section boundary, four claims in all. |
| 419 | A new process advances the same truck with the other worker count. All four claims remain. |
| 458 | Its rear has cleared W4. The truck keeps just one claim on W3. |
| 869 | Three vehicles are stopped on the eastbound deck behind the full Oakland pocket. |
| 967 | Truck 101 reaches Fremont while the Oakland queue remains. |
| 980 | The gate opens for the six remaining trips. |
| 1,134 | All 26 trips have finished. No vehicles, queued trips or claims remain. |

This answers a prerequisite for the [morning peak](iterations.md#standalone-rust-core).
The engine can run a complete small case with the display disconnected.
It uses the [fixed estimated network](native-corridor.md) with synthetic
demand, driver rules and gate commands at seed 42. Four of the 26 trips
use disjoint probe paths. Peak traffic, real-world validation and the
231,000-trip workday remain open.

## Run without Python

On Windows use PowerShell 7 with WSL Ubuntu and Bubblewrap installed.
Prepare stable Rust with the `x86_64-unknown-linux-musl` target and the
locked dependencies on the build machine. From the repository root run
the [offline launcher](../standalone.ps1).

```powershell
$case = ./standalone.ps1
Get-Content -LiteralPath (Join-Path $case 'summary.json')
```

The launcher builds with `--release --frozen` and the bundled Rust
linker. It starts a fresh Bubblewrap namespace with a cleared environment,
private network, a minimal device tree, process information and only
the read-only executable and a new writable results directory. Inputs
are embedded in the binary. The second namespace sees the original
results read-only and writes to a separate new directory. No Python
installation or checkout is mounted in either namespace.

On Linux these are the equivalent isolation steps after building the
static release. Use a filesystem that supports Bubblewrap namespaces.

```sh
set -eu
CARGO_TARGET_X86_64_UNKNOWN_LINUX_MUSL_LINKER=rust-lld \
  cargo build --release --frozen -p traffic-case --target x86_64-unknown-linux-musl
bin="$PWD/target/x86_64-unknown-linux-musl/release/traffic-case"
root=$(mktemp -d)
mkdir "$root/run" "$root/verify"
bwrap --die-with-parent --unshare-all --clearenv --ro-bind "$bin" /case \
  --proc /proc --dev /dev --bind "$root/run" /out \
  /case --commute-check /out/commute
bwrap --die-with-parent --unshare-all --clearenv --ro-bind "$bin" /case \
  --proc /proc --dev /dev --ro-bind "$root/run" /original --bind "$root/verify" /out \
  /case --commute-verify /original/commute /out/comparison
echo "$root/run/commute"
```

For a local run without isolation, use `traffic-case --commute-check NEW_DIR`
on a release build. Linux supplies peak RSS through `/proc/self/status`.
A host without that counter reports unavailable memory. The standalone
command alone cannot certify how its caller isolated it.

## Process and recording checks

The [native supervisor](../crates/traffic-case/src/commute.rs) starts six
fresh processes. Each receives its worker count, its output paths and,
on restart, a checkpoint path. Only the verifier reads the comparison
streams. The [live worker loop](../crates/traffic-case/src/merge/corridor/recovery/commute.rs)
advances one movement at a time. The second worker advances the west
approach while the first advances the east approach. Every step waits
for both before committing local movements, reservations and the ledger
in fixed order. With one worker the approaches run sequentially.

| Files | Check |
| --- | --- |
| `one.jsonl`, `two.jsonl` | Both uninterrupted runs match exactly, including the setup and final newline. |
| `prefix-1.jsonl`, `prefix-2.jsonl` | Each matches the first 419 records through step 418. |
| `save-1.json`, `save-2.json` | Both match the [accepted checkpoint](native-restore.md), including the pending commands and identities. |
| `tail-2.jsonl`, `tail-1.jsonl` | Each starts from the other worker count’s save and matches all 716 records from 419 through 1,134. |

Each complete history is 5,669,878 bytes. The 2,034,556-byte prefix
and 3,635,322-byte continuation cover exactly that interval. The
20,714-byte checkpoint contains live state. Neither future traffic
nor the earlier recording is required to resume. Windows, the isolated
Linux release, the earlier Python reference and the viewer’s independent
recording agreed on the complete history.

Native verification stops on failure. A differing traffic record
retains the first differing pair and a diagnostic in a new directory.
Check exit status before using any output. The reference and saves
also have fixed SHA-256 checks against the previously accepted case to
catch identical regressions in both schedules. A changed model requires
a new reference review. These checks provide regression evidence only.

## Time and memory

The following numbers describe the original synchronous #0094 run.
The [queued trace writer](native-trace.md) now handles turn output in
`--commute-run` and `--commute-check`. For new results, Native sums the
movement intervals through commit. Output sums encoding, enqueue,
post-loop wait and flush plus any checkpoint write. It excludes the
overlapping background write interval. Wall still covers the child
process. These definitions differ from the historical ones below.

One execution per stage on the i7-13700H, Linux x86-64 under WSL,
20 logical processors available, Rust 1.100.1 release with musl.
Both runs wrote synchronous JSONL files to the Windows-mounted output
directory. In this sample each spent more time encoding and writing
output than advancing traffic. Host load and filesystem choice affect
both measurements.

| Process | Workers | Records | Native ms | Output ms | Wall ms | Peak MiB |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Full | 1 | 1135 | 321.03 | 837.54 | 1166.88 | 2.12 |
| Full | 2 | 1135 | 416.77 | 852.39 | 1280.78 | 2.43 |
| Save | 1 | 419 | 104.87 | 286.69 | 403.06 | 2.44 |
| Resume from 1 | 2 | 716 | 279.16 | 519.71 | 813.50 | 2.63 |
| Save | 2 | 419 | 147.28 | 280.23 | 437.96 | 2.41 |
| Resume from 2 | 1 | 716 | 210.84 | 514.98 | 737.83 | 2.69 |

- **Native** covers input initialization or decoding, thread setup and
  teardown, live motion, coordination and ordered in-memory commits.
  The save runs also construct their checkpoint. The initial file open
  and read of a restart file are outside this interval.
- **Output** covers synchronous JSON encoding, writes and final buffer
  flushes. The native timer subtracts those intervals. In this original run a slow write could
  delay the next step.
- **Wall** measures the child process from launch to exit, including
  setup, native work and output. Parent verification, viewer startup
  and drawing are separate. Peak MiB is the child’s reported Linux
  high-water resident set sampled after flushing. It excludes the parent
  and the viewer.

The two-worker schedule synchronizes every movement on a small network.
Use these samples to inspect where time went. The [larger worker sweep](native-scaling.md)
studies scaling on a different workload.
