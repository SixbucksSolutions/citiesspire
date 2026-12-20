# The first moving queue in Rust

Can the standalone executable carry a driver all the way through a stop
and out of the network with exactly the same results as Python? The
[guided queue input](../prototypes/milestones/fixtures/v1/queue.json) has
148 requests over 60 ticks. At that point 70 trips have left and 78 are
still in the system. Continuing the same run without new requests clears
the last trip at tick 100, substep 7. The final record includes the
remaining substeps of that tick.

## Reproduce the comparison

Build with stable Rust. The executable reads the input file directly.
These commands use a shell with binary-safe native output redirection,
such as PowerShell 7.4 or newer. Choose unused output paths.

```powershell
cargo fetch --locked
cargo build --release --frozen -p traffic-case
$reader = ".\target\release\traffic-case.exe"
$case = "prototypes/milestones/fixtures/v1/queue.json"
& $reader $case --queue > target/queue-60.jsonl
& $reader $case --queue --drain --motion target/motion.jsonl > target/queue-full.jsonl
```

The first run stops at the accepted horizon. The second emits those
same 60 lines plus the drain. The optional `--motion` file must be new.
It contains one observation per movement substep for drawing. Omitting
it leaves the committed output unchanged. Use the [desktop demo](../prototypes/milestones/README.md#follow-the-standalone-rust-queue)
or run the independent Python 3.15 comparison from the repository root.

```shell
python -B prototypes/milestones/native_queue_study.py --check target/queue-full.jsonl
```

**Check replay** compares the window's actual turn file with a fresh
native process. The verifier also compares native output with the
[Python simulation](../prototypes/milestones/fixture_queue.py) through
the last departure and checks the original horizon against the
[pinned manifest](../prototypes/milestones/fixtures/references-v1.json).
A failed comparison identifies the first different field or byte and
saves the corresponding pair under `CitiesSpire/native-queue-differences`
in the local application data directory. The reference and viewer can
be absent when the Rust engine runs.

## What runs in Rust

1. [Load and validate](native-inputs.md) the fixed queue schema and regenerate
   the identifiers. The only editable input is the tick after which the
   freeway opens, from 1 to 59. Reject other cases in queue mode.
2. [Apply orders](../crates/traffic-case/src/queue.rs) after the indicated
   tick. Admit requests from the two connected gateways in stable slot
   order. Retain pending vehicles ahead of later requests.
3. [Advance motion](../crates/traffic-case/src/queue/motion.rs) in twelve
   integer substeps per city tick. Start downstream, move leaders first,
   brake for available space and hold each shared junction until the
   selected head crosses. The outgoing tail can still block both routes.
   Admit new vehicles only where their length and following gap fit.
4. [Measure wait and speed](../crates/traffic-case/src/queue/metrics.rs)
   and credit each visited road once at bridge exit. The [projection](../crates/traffic-case/src/queue/records.rs)
   keeps the rear of a transitioning vehicle on its previous road until it
   clears. A whole turn commits only after all twelve substeps.

The original model counts an exit when the **front** reaches the gate.
This differs from the rear-clear boundary in [Merge lab](queued-merge.md).
Car #233 comes to rest on the surface route at tick 22, then stops one
pixel short of the bridge exit at tick 40. It leaves on the first substep
of tick 41. Both capacity settings offer a slot on the first substep.
Opening the freeway adds a second slot per tick, so observing this one
departure does not establish that the extra capacity caused it.

## Evidence and limits

| Stock case | Ticks | Exited | Still in system | Committed bytes |
| --- | ---: | ---: | ---: | ---: |
| Original horizon | 60 | 70 | 78 | 980,448 |
| Through final departure | 100 | 148 | 0 | 1,530,520 |

All 59 opening times matched Python byte for byte over 5,671 committed
turns on Windows. For the stock case the integration test separately
compares all 1,200 motion samples, including vehicle positions, speeds,
transfers, queue counts and departures. A static Linux build ran with
[only the binary and input mounted](native-inputs.md#reproduce-the-isolated-check)
using `/case /input --queue` and `/case /input --queue --drain`.
Both modes matched the Windows and Python outputs for opening orders
after ticks 1, 40, 44 and 59.

This is a bounded implementation of the original schematic queue and its
stock road milestones. It does not load arbitrary graphs or simulate the
full Bay Bridge workday. The [native merge](native-merge.md) tests lane
reservations on a separate corridor. Routing, worker handoffs and scale
testing remain on the [native roadmap](iterations.md#standalone-rust-core).
Byte equality alone establishes neither field accuracy nor a performance advantage.
