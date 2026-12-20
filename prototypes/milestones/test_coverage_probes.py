"""Physical seam observations and dispatch invariance for coverage probes."""

import unittest
from types import SimpleNamespace

from coverage_probes import Probe, drive
from path_rules import Network
from shore_graph import Section


def corridor():
    links = {
        key: Section(
            key,
            str(i),
            str(i + 1),
            1,
            8,
            identity=f"road_segment_{key}",
            points=((i * 600.0, 0.0), ((i + 1) * 600.0, 0.0)),
        )
        for i, key in enumerate(("entry", "deck", "exit"))
    }
    return SimpleNamespace(
        links=links,
        graph=Network(dict(links), {"entry": ("deck",), "deck": ("exit",)}),
    )


class CoverageProbesTests(unittest.TestCase):
    def test_rear_gate_and_observed_history(self):
        c = corridor()
        p = Probe(c, ("entry", "deck", "exit"), 7)
        self.assertEqual(len(p.rows), p.end)
        self.assertEqual(p.outcome["path"], ["entry", "deck", "exit"])
        self.assertEqual(p.request["created_substep"], 0)
        self.assertEqual(p.request["created_tick"], 0)
        self.assertEqual(p.rows[-1]["held"], [c.links["exit"].id])
        self.assertLess(p.rows[-1]["rear"][0], 1800)
        self.assertGreaterEqual(p.rows[-1]["front"][0], 1800)
        self.assertEqual([e["event"] for e in p.events(p.end)], ["complete"])
        for source, target in (("entry", "deck"), ("deck", "exit")):
            enters = [
                i
                for i in range(p.end)
                for e in p.events(i)
                if e["event"] == "enter" and e["target"] == target
            ]
            releases = [
                i
                for i in range(p.end)
                for e in p.events(i)
                if e["event"] == "release" and e["source"] == source
            ]
            self.assertEqual(len(enters), 1)
            self.assertEqual(len(releases), 1)
            self.assertLess(enters[0], releases[0])
            self.assertEqual(
                p.rows[enters[0]]["held"], [c.links[source].id, c.links[target].id]
            )
            self.assertEqual(p.rows[releases[0]]["held"], [c.links[target].id])

    def test_identity_and_worker_order(self):
        c = corridor()
        paths = [("entry", "deck", "exit"), ("deck", "exit")]
        one, two = drive(c, paths), drive(c, paths, workers=2)
        for a, b in zip(one, two, strict=True):
            self.assertEqual(a.rows, b.rows)
            self.assertEqual(a.outcome, b.outcome)
            self.assertEqual(list(a.events(a.end)), list(b.events(b.end)))
        shifted = Probe(c, paths[0], 99)
        self.assertEqual(one[0].request["id"], shifted.request["id"])
        self.assertNotEqual(one[0].request["id"], one[1].request["id"])

    def test_invalid_paths_and_workers(self):
        c = corridor()
        for path in ((), ("missing",), ("exit", "entry"), ("entry", "exit")):
            with self.subTest(path=path), self.assertRaises(ValueError):
                Probe(c, path, 0)
        c.graph.moves["entry"] = ()
        with self.assertRaises(ValueError):
            Probe(c, ("entry", "deck"), 0)
        for workers in (True, 0, 3):
            with self.assertRaises(ValueError):
                drive(c, [], workers=workers)

    def test_full_precision_and_oriented_curve(self):
        c = corridor()
        c.links["entry"] = Section(
            "entry",
            "0",
            "1",
            1,
            8,
            identity="road_segment_entry",
            points=((0.0, 0.0), (300.0, 127.123456789), (600.0, 0.0)),
        )
        p = Probe(c, ("entry", "deck"), 0)
        self.assertNotEqual(p.rows[0]["front"][1], round(p.rows[0]["front"][1], 7))
        self.assertGreater(p.rows[0]["front"][1], 0)


if __name__ == "__main__":
    unittest.main()
