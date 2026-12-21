"""Read samples from a finished Rust workday without keeping a day of poses."""

import hashlib
import json
from pathlib import Path

from native_peak_study import integer, require, timing

STEPS = 12
MIDNIGHT = 86400 * STEPS
FIELDS = ("requested", "active", "offmap", "waiting", "arrived", "unserved")
SIDES = ("west", "east")
DIRECTION_TOTALS = (117000, 114000)


def total(f, key):
    return sum(c[key] for c in f["counts"])


def empty(networks):
    return {
        "elapsed": 0,
        "cars": 0,
        "trucks": 0,
        "counts": [dict.fromkeys((*FIELDS, "unfinished"), 0) for _ in SIDES],
        "flow": [[[[0, 0] for _ in range(30)] for _ in range(5)] for _ in SIDES],
        "link_counts": [[[0, 0] for _ in net["links"]] for net in networks],
    }


def pair(values):
    a, b = values
    require(integer(a, 0, 231000) and integer(b, 0, a), "Invalid road sample")
    return a, b


def inspect(frame, elapsed, counts, networks):
    require(
        integer(frame["elapsed"])
        and frame["elapsed"] == elapsed
        and integer(frame["cars"], 0, 225040)
        and integer(frame["trucks"], 0, 5960),
        "Invalid day clock or classes",
    )
    require(
        all(len(frame[k]) == 2 for k in ("counts", "flow", "link_counts"))
        and len(counts) == 2,
        "Expected both directions",
    )
    for i, c in enumerate(frame["counts"]):
        require(
            all(integer(c[k], 0, DIRECTION_TOTALS[i]) for k in (*FIELDS, "unfinished"))
            and [c[k] for k in FIELDS] == counts[i]
            and c["active"] + c["offmap"] == c["unfinished"]
            and c["unfinished"] + c["arrived"] + c["unserved"] == c["requested"]
            and c["offmap"] <= c["waiting"] <= c["unfinished"],
            "Unbalanced day counts",
        )
        links = networks[i]["links"]
        on_deck = [[0, 0] for _ in range(5)]
        active = stopped = 0
        for link, value in zip(links, frame["link_counts"][i], strict=True):
            a, b = pair(value)
            active += a
            stopped += b
            parts = link["key"].split(".")
            if parts[1] == "deck":
                lane = int(parts[2].removeprefix("D"))
                require(1 <= lane <= 5, "Invalid deck lane")
                on_deck[lane - 1][0] += a
                on_deck[lane - 1][1] += b
        require(
            active == c["active"] and stopped + c["offmap"] == c["waiting"],
            "Road counts differ",
        )
        for lane, expected in zip(frame["flow"][i], on_deck, strict=True):
            require(
                len(lane) == 30
                and [sum(k) for k in zip(*(pair(v) for v in lane), strict=True)]
                == expected,
                "Heatmap differs from deck ledger",
            )
    require(
        frame["cars"] + frame["trucks"] == total(frame, "requested"),
        "Class counts differ",
    )
    if elapsed >= MIDNIGHT:
        require(
            frame["cars"] == 225040
            and frame["trucks"] == 5960
            and tuple(c["requested"] for c in frame["counts"]) == DIRECTION_TOTALS,
            "Wrong day demand",
        )


def read_report(root):
    with (root / "summary.json").open("rb") as stream:
        raw = stream.read(262145)
    require(len(raw) <= 262144, "Oversized workday summary")
    r = json.loads(raw)
    n = r["steps"]
    receipt = r["receipt"]
    require(
        r["schema"] == "citiesspire.full-day.v1"
        and r["release"] is True
        and r["seed"] == 42
        and r["workers"] == [1, 2]
        and integer(n, MIDNIGHT, 2 * MIDNIGHT)
        and integer(receipt["matched"])
        and receipt["matched"] == n
        and integer(receipt["pose_checks"], 1)
        and integer(receipt["bytes"], 1, 2**31)
        and r["max_bytes"] == 16 * 1024 * 1024
        and r["max_lines"] == 32768
        and integer(receipt["peak_bytes"], 1, r["max_bytes"])
        and integer(receipt["peak_lines"], 1, r["max_lines"])
        and integer(r["peak_active"], 1, 231000)
        and receipt["peak_active"] == r["peak_active"]
        and integer(r["peak_elapsed"], 1, n),
        "Invalid native workday results",
    )
    require(
        type(r["cleared"]) is bool
        and r["cutoff"] is (not r["cleared"])
        and r["passed"] is r["cleared"],
        "Conflicting cutoff state",
    )
    if r["cleared"]:
        require(
            integer(r["clearance_steps"])
            and r["clearance_steps"] == n - MIDNIGHT
            and max(r["last_exit_elapsed"]) == n
            and r["trucks_arrived"] == [3019, 2941]
            and total(r["final"], "arrived") == 231000
            and total(r["final"], "unfinished") == total(r["final"], "unserved") == 0,
            "Invalid clearance",
        )
    else:
        require(
            n == 2 * MIDNIGHT
            and r["clearance_steps"] is None
            and total(r["final"], "unfinished") > 0,
            "Missing cutoff",
        )
    for i, side in enumerate(r["route_counts"]):
        require(
            len(side) == (24, 13)[i]
            and all(integer(x, 1) for x in side)
            and sum(side) == DIRECTION_TOTALS[i],
            "Unbalanced gateway routes",
        )
    require(len(r["route_counts"]) == 2, "Missing gateway group")
    return r


def load(root):
    r = read_report(root)
    n = r["steps"]
    receipts = r["receipt"]
    duration = (n + STEPS - 1) // STEPS
    metrics = {
        name: timing(r["metrics"][name], parallel=name == "two", start=0, end=duration)
        for name in ("one", "two")
    }
    path = root / "day.jsonl"
    require(path.stat().st_size == receipts["bytes"], "Recording size changed")
    digest = hashlib.sha256()
    frames = []
    networks = []
    with path.open("rb") as stream:
        for tick in range(n):
            raw = stream.readline(262145)
            require(
                len(raw) <= 262144 and raw.endswith(b"\n"), "Invalid workday record"
            )
            digest.update(raw)
            elapsed = tick + 1
            regular = (
                elapsed % (3600 if elapsed <= MIDNIGHT else 720) == 0 or elapsed == n
            )
            if not regular and elapsed != r["peak_elapsed"] and tick:
                continue
            row = json.loads(raw)
            require(
                row["tick"] == tick
                and row["substep"] == tick % STEPS
                and row["schema"] == "citiesspire.turn.v2"
                and row["scenario"] == "full_day"
                and row["seed"] == 42
                and row["event"] == "day_frame",
                "Wrong movement header",
            )
            if tick == 0:
                setup = row["setup"]
                networks = setup["networks"]
                require(
                    setup["model"] == "gateway-day-v1"
                    and setup["route_policy"] == "slot-routes-v1"
                    and setup["steps_per_tick"] == 12
                    and setup["day_seconds"] == 86400
                    and len(networks) == 2,
                    "Wrong workday setup",
                )
                for i, net in enumerate(networks):
                    require(
                        len(net["paths"]) == (24, 13)[i]
                        and all(
                            isinstance(x["key"], str)
                            and x["key"].startswith(SIDES[i] + ".")
                            for x in net["links"]
                        ),
                        "Unexpected network",
                    )
                frames.append(empty(networks))
            if not regular and elapsed != r["peak_elapsed"]:
                continue
            sample = row["state"]["sample"]
            frame = sample["view"] if regular else r["peak"]
            inspect(frame, elapsed, sample["counts"], networks)
            if elapsed == MIDNIGHT:
                require(frame == r["midnight"], "Changed midnight report")
            if elapsed == n:
                require(frame == r["final"], "Changed final report")
                require(sample["peak"] == r["peak"], "Changed peak map")
            if elapsed == r["peak_elapsed"]:
                require(
                    frame == r["peak"] and total(frame, "active") == r["peak_active"],
                    "Changed peak report",
                )
            require(
                all(frame[k] >= frames[-1][k] for k in ("cars", "trucks"))
                and all(
                    total(frame, k) >= total(frames[-1], k)
                    for k in ("arrived", "requested")
                ),
                "Reversed traffic ledger",
            )
            frames.append(frame)
        require(
            not stream.read(1) and digest.hexdigest() == receipts["sha256"],
            "Full-day recording changed",
        )
    require(
        max(total(f, "active") for f in frames) == r["peak_active"],
        "Peak count disagrees",
    )
    return r, networks, metrics, frames


class Study:
    seed = 42

    def __init__(self, directory):
        self.root = Path(directory)
        try:
            self.report, self.networks, self.metrics, self.frames = load(self.root)
        except (KeyError, TypeError, IndexError, RecursionError) as exc:
            raise ValueError("Malformed full-day evidence") from exc
        self.end = len(self.frames) - 1
        ix = {f["elapsed"]: i for i, f in enumerate(self.frames)}
        self.holds = {
            "Start": 0,
            "AM rush": ix[5 * 3600 * STEPS],
            "Peak active": ix[self.report["peak_elapsed"]],
            "PM rush": ix[14 * 3600 * STEPS],
            "18:00": ix[18 * 3600 * STEPS],
            "Midnight": ix[MIDNIGHT],
        }
        if (
            MIDNIGHT + 5 * 60 * STEPS in ix
            and ix[MIDNIGHT + 5 * 60 * STEPS] != self.end
        ):
            self.holds["+5 min"] = ix[MIDNIGHT + 5 * 60 * STEPS]
        self.holds["Last exit" if self.report["cleared"] else "Cutoff"] = self.end

    def sample(self, step):
        if not integer(step, 0, self.end):
            raise ValueError("Invalid day sample")
        return self.frames[step]

    def verify(self):
        try:
            require(
                load(self.root)
                == (self.report, self.networks, self.metrics, self.frames),
                "Evidence changed since opening",
            )
        except (KeyError, TypeError, IndexError, RecursionError) as exc:
            raise ValueError("Malformed recording") from exc
        return {
            "passed": self.report["cleared"],
            "matched": self.report["steps"],
            "total": self.report["steps"],
        }
