"""Stream a synthetic identity/serialization load. No resident behavior is modeled."""

import argparse
import sys

from sim_identity import creation, json_bytes


def generate(count, *, reverse=False):
    """Generate bounded batches out of order, then commit by logical index."""
    if count < 0:
        raise ValueError("Expected a nonnegative population")
    yield b'{"entities":['
    for base in range(0, count, 1000):
        keys = range(base, min(base + 1000, count))
        batch = {
            n: creation(42, "citizen", ("household", n // 4, n % 4), created_tick=7)
            for n in (reversed(keys) if reverse else keys)
        }
        if base:
            yield b","
        yield b",".join(json_bytes(batch[n]) for n in keys)
    yield b'],"tick":7}\n'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--count", type=int, default=1_000_000)
    parser.add_argument(
        "--reverse",
        action="store_true",
        help="reverse creation order within each batch",
    )
    args = parser.parse_args()
    if args.count < 0:
        parser.error("choose a nonnegative population")
    sys.stdout.buffer.writelines(generate(args.count, reverse=args.reverse))


if __name__ == "__main__":
    main()
