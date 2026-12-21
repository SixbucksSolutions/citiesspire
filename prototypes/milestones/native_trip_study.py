"""Read-only trip replay. Compare the viewer's observations to the headless audit."""

import hashlib
import json
from pathlib import Path

from native_day_study import SIDES, STEPS, load
from native_peak_study import integer, require
from sim_identity import json_bytes

# The approved #0080 stream contains the complete network, all births,
# lifecycle events and the exact peak. Tagging must leave its bytes intact.
DAY_SHA256 = "bd61a9ac50bcef3e3c73450a73ed8797ecf63c6c0589632c2ab1cb56ebe9c851"
LINK_EVENTS = {"admit", "move", "transfer"}
REASONS = {"leader", "seam", "receiver", "crossing", "terminal", "reserved"}


def _frames(source, receipt, birth):
    count = receipt["matched"]
    require(integer(count, 2, 2 * 86400 * STEPS), "Invalid trip duration")
    require(source.stat().st_size == receipt["bytes"], "Trip size changed")
    digest = hashlib.sha256()
    frames = []
    with source.open("rb") as stream:
        for index in range(count):
            raw = stream.readline(1025)
            require(len(raw) <= 1024 and raw.endswith(b"\n"), "Broken trip record")
            digest.update(raw)
            row = json.loads(raw)
            tick = birth["second"] * STEPS + index
            require(
                integer(row["tick"])
                and row["tick"] == tick
                and integer(row["slot"])
                and row["slot"] == birth["slot"],
                f"Wrong clock or slot at movement {tick}",
            )
            frames.append(row)
        require(
            not stream.read(1) and digest.hexdigest() == receipt["sha256"],
            "Trip bytes changed",
        )
    return frames


def _check_pose(pose, path, lengths):
    leg, link, front, speed = pose
    require(
        integer(leg, 0, len(path) - 1)
        and integer(link)
        and link == path[leg]
        and integer(front, 0, lengths[leg] + 12000)
        and integer(speed, 0, 1429),
        "Invalid trip position",
    )


class Trip:
    """One frame per movement. Local indices are independent of the day clock."""

    def __init__(self, root, side, receipt, network):
        self.side = side
        self.network = network
        self.birth = birth = receipt["birth"]
        require(
            birth["direction"] == side
            and integer(receipt["slot"], 0, 116999 if side == "west" else 113999)
            and integer(birth["slot"])
            and birth["slot"] == receipt["slot"]
            and birth["class"] in ("car", "truck")
            and integer(birth["second"], 0, 86399)
            and integer(birth["route"], 0, len(network["paths"]) - 1),
            "Unexpected tagged departure",
        )
        for key, kind in (("driver", "citizen"), ("vehicle", "vehicle")):
            entity = birth[key]
            require(
                entity["type"] == kind
                and isinstance(entity["id"], str)
                and entity["id"].startswith(kind + "_")
                and integer(entity["created_tick"])
                and entity["created_tick"] == birth["second"]
                and integer(entity["created_substep"], 0, 0),
                f"Wrong {kind} creation record",
            )
        self.path = network["paths"][birth["route"]]
        self.keys = [network["links"][i]["key"] for i in self.path]
        self.lengths = [network["links"][i]["length_mm"] for i in self.path]
        self.offsets = []
        self.length_mm = 0
        for length in self.lengths:
            self.offsets.append(self.length_mm)
            self.length_mm += length
        self.frames = _frames(root / f"{side}.jsonl", receipt, birth)
        self.holds = {"Request": 0}
        self.stats = self._observe(receipt["sha256"])

    def _observe(self, digest):
        stopped = braked = maximum = leaders = transfers = 0
        previous = None
        for i, frame in enumerate(self.frames):
            event = frame["event"]
            reason = frame["reason"]
            before, after = frame["before"], frame["after"]
            if event == "wait":
                require(
                    previous is before is after is None and reason == "offmap",
                    "Off-map after entry",
                )
                continue
            _check_pose(before, self.path, self.lengths)
            if event == "admit":
                require(previous is None and before[0] == 0, "Repeated admission")
                self.holds["Admitted"] = i
            else:
                require(
                    previous == before, f"Position discontinuity at {frame['tick']}"
                )
            if event == "exit":
                require(
                    i == len(self.frames) - 1
                    and before[0] == len(self.path) - 1
                    and after is None
                    and reason == "exit",
                    "Exit before destination",
                )
                self.holds["Arrived"] = i
                break
            require(event in LINK_EVENTS and reason in REASONS, "Unknown motion")
            _check_pose(after, self.path, self.lengths)
            room = frame["limit_mm"]
            leader = frame["leader_slot"]
            require(
                (room is None if reason == "reserved" else integer(room, before[2]))
                and (leader is None or integer(leader, 0, 116999))
                and type(frame["following"]) is bool,
                "Invalid movement constraint",
            )
            require(
                after[0] == before[0] + (event == "transfer")
                and self.offsets[after[0]] + after[2]
                == self.offsets[before[0]] + before[2] + after[3],
                "Wrong leg or distance",
            )
            if event == "transfer":
                transfers += 1
                if after[0] == 1:
                    self.holds["On deck"] = i
                elif (
                    ".deck." in self.keys[before[0]]
                    and ".deck." not in self.keys[after[0]]
                ):
                    self.holds["Exit road"] = i
            if before[3] > after[3]:
                self.holds.setdefault("First brake", i)
                braked += 1
                maximum = max(maximum, before[3] - after[3])
            if not after[3]:
                self.holds.setdefault("First stop", i)
                stopped += 1
            leaders += leader is not None
            previous = after
        require(
            "Arrived" in self.holds and transfers == len(self.path) - 1,
            "Trip incomplete",
        )
        self.holds = dict(sorted(self.holds.items(), key=lambda e: e[1]))
        return {
            "direction": self.side,
            "slot": self.birth["slot"],
            "vehicle": self.birth["vehicle"]["id"],
            "driver": self.birth["driver"]["id"],
            "class": self.birth["class"],
            "route": self.birth["route"],
            "path": self.keys,
            "request_tick": self.frames[0]["tick"],
            "admit_tick": self.frames[self.holds["Admitted"]]["tick"],
            "exit_tick": self.frames[-1]["tick"],
            "travel_steps": len(self.frames),
            "offmap_steps": self.holds["Admitted"],
            "stopped_steps": stopped,
            "brake_steps": braked,
            "max_brake_mm": maximum,
            "leader_steps": leaders,
            "transfers": transfers,
            "sha256": digest,
        }


class Study:
    seed = 42

    def __init__(self, root):
        self.root = Path(root)
        try:
            self._load()
        except (KeyError, IndexError, TypeError, RecursionError, OverflowError) as exc:
            raise ValueError("Invalid trip evidence") from exc

    def _load(self):
        self.report, networks, self.metrics, _ = load(self.root)
        report = self.report
        require(
            report["passed"] and report["receipt"]["sha256"] == DAY_SHA256,
            "Day differs from #0080",
        )
        follow = report["follow"]
        require(
            follow["schema"] == "citiesspire.follow-day.v1", "Unexpected trip format"
        )
        self.trips = [
            Trip(self.root, side, follow[side], network)
            for side, network in zip(SIDES, networks, strict=True)
        ]
        self.starts = [0, len(self.trips[0].frames)]
        self.end = self.starts[1] + len(self.trips[1].frames) - 1
        self.holds = {
            (trip.side, label): start + i
            for trip, start in zip(self.trips, self.starts, strict=True)
            for label, i in trip.holds.items()
        }
        with (self.root / "headless.json").open("rb") as stream:
            raw = stream.read(262145)
            require(len(raw) <= 262144, "Oversized headless receipt")
            headless = json.loads(raw)
        self.observed = {
            "schema": "citiesspire.trip-audit.v1",
            "steps": report["steps"],
            "sha256": report["receipt"]["sha256"],
            "final": report["final"],
            "midnight": report["midnight"],
            "clearance_steps": report["clearance_steps"],
            "trips": [t.stats for t in self.trips],
        }
        require(
            json_bytes(self.observed) == json_bytes(headless),
            "Headless and 2D replay disagree",
        )

    def select(self, step):
        require(integer(step, 0, self.end), "Invalid tagged movement")
        side = int(step >= self.starts[1])
        return self.trips[side], step - self.starts[side]

    def sample(self, step):
        trip, i = self.select(step)
        return trip.frames[i]

    def verify(self):
        fresh = Study(self.root)
        require(
            fresh.observed == self.observed
            and all(
                a.frames == b.frames and a.birth == b.birth and a.network == b.network
                for a, b in zip(fresh.trips, self.trips, strict=True)
            ),
            "The displayed trips changed",
        )
        n = self.report["steps"]
        return {"passed": True, "matched": n, "total": n}
