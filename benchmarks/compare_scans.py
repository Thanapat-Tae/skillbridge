"""Compare first and repeat discovery calls on freshly generated skill roots.

Run python benchmarks/compare_scans.py --baseline /path/to/earlier/checkout
Each sample uses a fresh server. This does not flush OS or filesystem caches.
"""
import argparse
import asyncio
from collections import defaultdict
import hashlib
from pathlib import Path
from statistics import median
import tempfile
from time import perf_counter

from audit_reliability import REPO, build_library, elapsed, report, require, session


def digest(repo):
    paths = sorted((repo / "src" / "skillbridge").glob("*.py"))
    require(paths, "Expected a SkillBridge source checkout")
    result = hashlib.sha256()
    for path in paths:
        result.update(path.name.encode() + b"\0" + path.read_bytes().replace(b"\r\n", b"\n"))
    return result.hexdigest()


def fixtures(root, count, mixed):
    names = build_library(root, count)
    if mixed:
        for i, name in enumerate(names):
            folder = root / name
            if i % 2:
                manifest = folder / "SKILL.md"
                data = manifest.read_bytes().replace(b"description: ", b"description: >-\n  ", 1)
                manifest.write_bytes(data)
            if i % 4 == 0:
                (folder / "agents").mkdir()
                value = "false" if i % 8 == 0 else "true"
                (folder / "agents" / "openai.yaml").write_bytes(
                    f"policy:\n  allow_implicit_invocation: {value}\n".encode())
        return [name for i, name in enumerate(names) if i % 8]
    return names


async def compare(baseline, count, mixed, rounds, repeats):
    timings = {label: defaultdict(list) for label in ("baseline", "candidate")}
    expected = {}
    for i in range(rounds):
        order = ["baseline", "candidate"] if i % 2 == 0 else ["candidate", "baseline"]
        for label in order:
            repo = baseline if label == "baseline" else REPO
            samples = timings[label]
            with tempfile.TemporaryDirectory(dir=REPO / "tests", prefix="sb-scan-") as tmp:
                root = Path(tmp).resolve()
                async with session(root, repo=repo) as server:
                    names = fixtures(root, count, mixed)
                    calls = [
                        ("first", "list_skills", {"compact": True}),
                        ("repeat", "list_skills", {"compact": True}),
                        ("search", "search_skills", {"query": names[0], "limit": 1}),
                        ("full", "list_skills", {}),
                    ]
                    for key, method, args in calls:
                        for _ in range(repeats if key in ("repeat", "search") else 1):
                            start = perf_counter()
                            reply, _ = await server.call(method, **args)
                            samples[key].append(elapsed(start))
                            body = reply["structuredContent"]
                            require(not reply.get("isError") and not body["errors"], "Tool error")
                            if key == "first":
                                require([x["name"] for x in body["skills"]] == names, "Wrong names")
                            if key == "search":
                                require(body["skills"][0]["name"] == names[0], "Wrong first hit")
                            require(expected.setdefault(key, reply) == reply, "Response changed")
                    samples["peak_mib"].append(server.memory()["peak_mib"])
    for label, values in timings.items():
        report(version=label, created=count, mixed=mixed, trials=rounds, repeats=repeats,
               median_ms={k: round(median(v), 2) for k, v in values.items() if k != "peak_mib"},
               peak_mib=max((x for x in values["peak_mib"] if x is not None), default=None),
               first_ms=[round(x, 2) for x in values["first"]])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--count", type=int, default=200)
    parser.add_argument("--rounds", type=int, default=4)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--mixed", action="store_true")
    args = parser.parse_args()
    if args.count < 2 or args.rounds < 1 or args.repeats < 1:
        parser.error("Use at least two skills and positive round and repeat counts")
    base = args.baseline.resolve()
    a, b = digest(base), digest(REPO)
    require(a != b, "Identical sources")
    report(baseline_sha256=a, candidate_sha256=b)
    asyncio.run(compare(base, args.count, args.mixed, args.rounds, args.repeats))
