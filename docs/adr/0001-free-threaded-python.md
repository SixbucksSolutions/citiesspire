# ADR0001 · Keep the standard Python build for prototypes

**Accepted · 2026-12-19 · No action scheduled**

> The key words "MUST", "MUST NOT", "REQUIRED", "SHALL", "SHALL NOT", "SHOULD", "SHOULD NOT", "RECOMMENDED", "NOT RECOMMENDED", "MAY", and "OPTIONAL" in this document are to be interpreted as described in [BCP 14](https://www.rfc-editor.org/bcp/bcp14) [[RFC2119](https://www.rfc-editor.org/info/rfc2119/)] [[RFC8174](https://www.rfc-editor.org/info/rfc8174/)] when, and only when, they appear in all capitals, as shown here.

## Question

Should CitiesSpire invest in a free-threaded CPython build while Python
is still our temporary traffic simulation prototype?

## Decision

The standard CPython 3.15 build MUST remain our sole Python test target.
Do not add a no-GIL benchmark, second interpreter, CI matrix entry or
threaded rewrite to the backlog. Keep the current process experiments
and deterministic reference runs.

## Why

Free threading lets independent Python threads execute in parallel.
It cannot partition a serial turn automatically. Shared state would
still need synchronization, with additional testing for ordering and
replay. See the [Python 3.15 free-threading guide](https://docs.python.org/3.15/howto/free-threading-python.html).

We can already exercise CPU parallelism in separate processes. In the
[local scaling experiment](../local-scaling.md), 16 workers sustained
3.995× at 96 junction pairs on the test laptop. In the
[Roadworks experiment](../iterations.md#accepted-demo--reroute-around-roadworks-under-load),
all 505 committed records matched across one worker and two processes.
Neither experiment compared interpreter builds. We have no measured
reason to maintain a second execution model before the native port.

## When to reopen

Revisit only if a representative workload such as the full weekday
bridge experiment misses a concrete runtime target **and** profiling
identifies process serialization or handoff cost as a material obstacle.
First check whether batching or smaller transfers solve it. If a bounded
threaded comparison then looks worthwhile, hold demand, fidelity and
hardware fixed. Compare end-to-end time, p95 turn time and memory, and
require byte-identical committed turns. Confirm the GIL is actually off.

This decision leaves the native engine language, scheduler and external
model interfaces open.
