"""Drive the Oakland approaches and compare actual merge delay with solo trips."""

from concurrent.futures import ThreadPoolExecutor

import oakland_network
from choice_flow import GAP
from oakland_flow import DEMAND, FORK_CLEARANCE, Probe, drive
from shore_probes import ShoreRun, ShoreStudy, report_cli

__all__ = ["Probe", "Run", "Study", "main"]


class Run(ShoreRun):
    network = oakland_network

    def __init__(self, seed=42, *, workers=1):
        if type(workers) is not int or workers not in (1, 2):
            raise ValueError("Expected one or two workers")
        self.shore = oakland_network.Shore(seed)
        self.seed = seed
        self.routes = self.shore.routes
        self.probes = []
        for key, kind, start in DEMAND:
            (index,) = (row["index"] for row in self.routes if key in row["path"])
            self.probes.append(
                Probe(
                    self.shore,
                    index,
                    seed,
                    kind=kind,
                    initial=start,
                )
            )
        east, _, west, *_ = self.probes
        if workers == 1:
            drive(self.probes)
        else:
            with ThreadPoolExecutor(max_workers=2) as pool:
                jobs = [
                    pool.submit(
                        drive, [p for p in self.probes if p.request["direction"] == d]
                    )
                    for d in ("west", "east")
                ]
                for job in jobs:
                    job.result()
        self.end = max(p.end for p in self.probes)
        bypass_probe = next(
            p for p in self.probes if oakland_network.BYPASS in p.request["path"]
        )
        right = next(p for p in self.probes if "west.plaza.15" in p.request["path"])
        self.holds = {
            "bypass": next(
                i for i, v in enumerate(bypass_probe.rows) if v["front"][0] <= 1900
            ),
            "entry": next(i for i, v in enumerate(west.rows) if v["front"][0] <= 1820),
            "yield": next(
                i
                for i, v in enumerate(right.rows)
                if v["segment"] == "plaza" and v["yielding"] and v["delay"] >= 2
            ),
            "meter": next(
                i for i, v in enumerate(west.rows) if v["segment"] == "meter"
            ),
            "merge": next(
                i
                for i, v in enumerate(west.rows)
                if v["segment"] == "meter" and v["yielding"]
            ),
            "deck": next(
                i
                for i, v in enumerate(west.rows)
                if v["segment"] == "deck" and len(v["held"]) == 1
            ),
            "exit": next(i for i, v in enumerate(east.rows) if v["segment"] == "gain"),
            "plaza": next(
                i
                for i, v in enumerate(east.rows)
                if v["segment"] == "ramp" and len(v["held"]) == 1
            ),
            "final": self.end,
        }

    def setup(self):
        data = super().setup()
        data["inputs"].update(
            policy="projected headway from taper to shared lane",
            signals="inactive",
            minimum_gap=GAP,
            fork_clearance=FORK_CLEARANCE,
            bypass="physical branches only, no access rules or pricing",
            order="east then west, synchronous proposals, nearer front then lower slot",
        )
        return data

    def sample(self, step):
        data = super().sample(step)
        data["requested"] = len(self.probes)
        data["delay"] = {
            d: sum(
                (p.outcome if step >= p.end else p.rows[step])["delay"]
                for p in self.probes
                if p.request["direction"] == d
            )
            for d in ("east", "west")
        }
        return data


class Study(ShoreStudy, Run):
    network = oakland_network
    run_type = Run

    def payload(self, step, index, fault):
        data = super().payload(step, index, fault)
        frame = self.sample(step)
        for p in (self.probes[0], self.probes[2]):
            direction = p.request["direction"]
            row = p.rows[step] if step < p.end else None
            data[direction] = row["segment"] if row else "completed"
            data[direction + "_held"] = len(row["held"]) if row else 0
            data[direction + "_delay"] = frame["delay"][direction]
        data["yielding"] = sum(v["yielding"] for v in frame["vehicles"])
        data["requested"] = frame["requested"]
        return data


def main():
    report_cli(Study, __doc__)


if __name__ == "__main__":
    main()
