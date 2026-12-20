"""Compare prescribed movements, routed paths and observed front/rear crossings."""

from collections import Counter
from itertools import groupby, pairwise, product

from coverage_network import parts, prescribed_pairs
from path_rules import Network
from shore_graph import ESSEX, LOWER, through


def fault_copy(corridor):
    """Corrupt a private adjacency table only, leaving physical traffic intact."""
    graph = Network(corridor.links, corridor.graph.moves)
    del graph.moves[ESSEX]
    graph.moves[through("east", 2)] += (parts("east", 3)[0],)
    graph.moves[parts("west", 3)[2]] += (LOWER,)
    return graph


def inspect(corridor, graph):
    """Exhaust every declared gateway pair in this bounded acyclic inventory."""
    prescribed = set(prescribed_pairs())
    actual = Counter((a, b) for a, bs in graph.moves.items() for b in bs)
    illegal = []
    extra = []
    for pair, count in sorted(actual.items()):
        a, b = pair
        if (
            LOWER in pair
            or not graph.legal(pair)
            or graph.links[a].direction != graph.links[b].direction
        ):
            illegal.append(pair)
        else:
            extra.extend([pair] * (count - int(pair in prescribed)))
    missing = sorted(prescribed - actual.keys())
    expected = set(corridor.paths)
    allowed = {(p[0], p[-1]) for p in expected}
    found = set()
    denied = []
    wrong = []
    for a, b in product(corridor.sources, corridor.sinks):
        paths = graph.paths(a, b)
        chosen = graph.route(a, b)
        if chosen != next(iter(paths), None):
            wrong.append((a, b))
        found.update(paths)
        if (a, b) not in allowed and not paths and chosen is None:
            denied.append((a, b))
    # A disconnected lower road is outside the gateway matrix. Probe in both
    # directions at every deck section so a visual crossing cannot grant access.
    separated = [
        pair
        for key in sorted(corridor.links)
        if ".deck." in key
        for pair in ((key, LOWER), (LOWER, key))
    ]
    leaks = [pair for pair in separated if graph.route(*pair) is not None]
    inaccessible = sorted(allowed - {(p[0], p[-1]) for p in found})
    disconnected = sorted(set(corridor.sinks) - {p[-1] for p in found})
    used = {k for p in found for k in p}
    problems = {
        "missing": missing,
        "extra": extra,
        "illegal": illegal,
        "unreachable": inaccessible,
        "disconnected": disconnected,
        "missing_paths": sorted(expected - found),
        "unexpected_paths": sorted(found - expected),
        "route_mismatches": wrong,
        "grade_leaks": leaks,
        "unused": sorted(graph.links.keys() - used - {LOWER}),
    }
    return {
        "passed": not any(problems.values()),
        "connectors": len(prescribed),
        "pairs": len(corridor.sources) * len(corridor.sinks),
        "routes": len(found),
        "rejected": len(denied),
        "denied_pairs": denied,
        "grade_checks": len(separated),
        **problems,
    }


def observations(corridor, probes):
    """Reconstruct each journey from observed sections, independent of route requests."""
    errors = []
    visits = Counter()
    identities = set()
    for slot, (path, probe) in enumerate(zip(corridor.paths, probes, strict=True)):
        identity = probe.request["id"]
        history = tuple(k for k, _ in groupby(r["key"] for r in probe.rows))
        if identity in identities or any(
            r["id"] != identity or r["slot"] != slot for r in probe.rows
        ):
            errors.append((slot, "identity"))
        identities.add(identity)
        if (
            history != path
            or tuple(probe.outcome["path"]) != history
            or probe.outcome["status"] != "completed"
            or probe.end != len(probe.rows)
        ):
            errors.append((slot, "observed path"))
        edges = list(pairwise(history))
        events = [
            (step, e) for step in range(probe.end + 1) for e in probe.events(step)
        ]
        for kind in ("enter", "release"):
            crossed = [
                (step, (e["source"], e["target"]))
                for step, e in events
                if e["event"] == kind
            ]
            if [edge for _, edge in crossed] != edges:
                errors.append((slot, kind))
            for step, (a, b) in crossed:
                ids = [corridor.links[key].id for key in (a, b)]
                before = probe.rows[step - 1]["held"] if 0 < step <= probe.end else []
                now = probe.rows[step]["held"] if step < probe.end else []
                if (before, now) != (
                    (ids[:1], ids) if kind == "enter" else (ids, ids[1:])
                ):
                    errors.append((slot, f"{kind} hold at {step}"))
        visits.update(edges)
    return {
        "completed": sum(p.outcome["status"] == "completed" for p in probes),
        "crossings": sum(visits.values()),
        "covered": len(visits),
        "unobserved": sorted(set(prescribed_pairs()) - visits.keys()),
        "unexpected": sorted(visits.keys() - set(prescribed_pairs())),
        "mismatches": errors,
        "movements": [
            {"source": a, "target": b, "crossings": count}
            for (a, b), count in sorted(visits.items())
        ],
    }
