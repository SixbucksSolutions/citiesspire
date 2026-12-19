"""Compare a reference stream and a port's JSONL output with bounded memory."""

import argparse
import sys
from pathlib import Path

from sim_identity import json_bytes

BLOCK_SIZE = 65536


def compare_streams(reference, candidate):
    """Compare binary files directly, including order, whitespace and line endings.

    One-based row and zero-based byte offsets work even for a malformed port
    record. Neither a full row nor the history must fit in memory.
    """
    rows = offset = start = 0
    while True:
        a, b = reference.read(BLOCK_SIZE), candidate.read(BLOCK_SIZE)
        if a != b:
            count = next(
                (i for i, (x, y) in enumerate(zip(a, b, strict=False)) if x != y),
                min(len(a), len(b)),
            )
            prefix = a[:count]
            if b"\n" in prefix:
                start = offset + prefix.rindex(b"\n") + 1
            return {
                "identical": False,
                "first_row": rows + prefix.count(b"\n") + 1,
                "byte_in_row": offset + count - start,
                "byte_in_file": offset + count,
                "reference_byte": a[count] if count < len(a) else None,
                "candidate_byte": b[count] if count < len(b) else None,
            }
        if not a:
            if rows == 0 or offset != start:
                raise ValueError("Expected nonempty, LF-terminated JSON Lines")
            return {"identical": True, "rows": rows, "bytes": offset}
        rows += a.count(b"\n")
        if b"\n" in a:
            start = offset + a.rindex(b"\n") + 1
        offset += len(a)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference", type=Path)
    parser.add_argument("candidate", type=Path)
    args = parser.parse_args()
    try:
        with args.reference.open("rb") as a, args.candidate.open("rb") as b:
            result = compare_streams(a, b)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    sys.stdout.buffer.write(json_bytes(result) + b"\n")
    return 0 if result["identical"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
