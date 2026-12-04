"""Interleaved A/B benchmark of two SkillBridge source trees on one shared fixture.

Both trees serve the very same synthetic library at the very same path, so differences can
only come from the code. Runs alternate A,B / B,A / A,B ... so drift in machine load hits
both sides equally, every run replays one identical request sequence, and a digest of the
whole fixture is re-checked after every server run. Each side's source is identified by git
commit, cleanliness and a digest of its files, and each server process is identified by
its command line and PYTHONPATH, so a report cannot silently describe the wrong code.

    pip install ".[bench]"
    python benchmarks/ab_bench.py --a baseline/src --b src --out ab.json \\
        --expect-a 1f718bf --expect-b 4d2c9e1
"""

import argparse
import hashlib
import json
import os
from pathlib import Path
import random
import shutil
import statistics
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).parent))
from bench_server import (  # noqa: E402
    Server, build_library, expect_commit, provenance, summary, text,
)


def fixture_digest(root: Path) -> str:
    """Digest of every path and file's bytes under `root`; timestamps are not included."""
    digest = hashlib.sha256()
    for path in sorted(root.rglob("*")):
        digest.update(path.relative_to(root).as_posix().encode() + b"\0")
        if path.is_file():
            digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def run_once(src: Path, root: Path, listable: list[str], lists: int, calls: int, seed: int) -> dict:
    """One fresh server: startup, `lists` catalog calls, `calls` loads and reference reads."""
    server = Server(src, root)
    ready = server.initialize()
    identity = server.identify()
    list_times = []
    for index in range(lists + 2):  # The first two calls warm caches and are not reported.
        elapsed, result = server.call("list_skills", {})
        catalog = result["structuredContent"]
        if catalog["errors"] or [s["name"] for s in catalog["skills"]] != listable:
            raise RuntimeError("unexpected catalog")
        if index >= 2:
            list_times.append(elapsed)

    rng = random.Random(seed)  # Same names, same order, on both sides.
    loads, references = [], []
    for _ in range(calls):
        name = rng.choice(listable)
        elapsed, result = server.call("load_skill", {"name": name})
        if not text(result).startswith(f"---\nname: {name}\n"):
            raise RuntimeError("unexpected skill text")
        loads.append(elapsed)
        elapsed, result = server.call("read_reference",
                                      {"name": name, "path": "references/guide-0.md"})
        text(result)
        references.append(elapsed)
    memory = server.memory()
    server.close()
    return {"ready_s": ready, "list_skills": list_times, "load_skill": loads,
            "read_reference": references, "memory": memory, "server": identity}


def bench_size(sources: dict[str, Path], base: Path, count: int, rounds: int, lists: int, calls: int):
    root = base / f"n{count}" / ".claude" / "skills"
    listable = build_library(root, count)
    expected = fixture_digest(root)
    runs = {"A": [], "B": []}
    for round_index in range(rounds):
        order = "AB" if round_index % 2 == 0 else "BA"
        for side in order:
            runs[side].append(run_once(sources[side], root, listable, lists, calls, round_index))
            if fixture_digest(root) != expected:
                raise RuntimeError(f"fixture changed during the {side} run of round {round_index}")

    result = {"skills": count, "root": str(root), "fixture_sha256": expected, "rounds": rounds,
              "order": ["AB" if i % 2 == 0 else "BA" for i in range(rounds)]}
    for operation in ("list_skills", "load_skill", "read_reference"):
        sides = {side: [sample for run in runs[side] for sample in run[operation]] for side in "AB"}
        per_round = [statistics.median(b[operation]) / statistics.median(a[operation])
                     for a, b in zip(runs["A"], runs["B"])]
        result[operation] = {
            "A": summary(sides["A"]), "B": summary(sides["B"]),
            "B_over_A_p50": statistics.median(sides["B"]) / statistics.median(sides["A"]),
            "paired_ratio_median": statistics.median(per_round),
            "paired_ratio_range": [min(per_round), max(per_round)],
        }
    result["ready_ms_p50"] = {side: statistics.median(run["ready_s"] for run in runs[side]) * 1000
                              for side in "AB"}
    result["rss_mib_p50"] = {side: statistics.median(run["memory"]["rss_mib"] for run in runs[side])
                             for side in "AB"}
    result["servers"] = {side: runs[side][0]["server"] for side in "AB"}
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--a", type=Path, required=True, help="source tree A (e.g. the baseline)")
    parser.add_argument("--b", type=Path, required=True, help="source tree B (the change)")
    parser.add_argument("--expect-a", help="abort unless A is at this commit")
    parser.add_argument("--expect-b", help="abort unless B is at this commit")
    parser.add_argument("--sizes", default="10,100,500,1000")
    parser.add_argument("--rounds", type=int, default=10)
    parser.add_argument("--lists", type=int, default=10, help="list_skills calls per server run")
    parser.add_argument("--calls", type=int, default=50, help="load and reference calls per run")
    parser.add_argument("--work", type=Path, help="parent for the synthetic library (default: temp)")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()

    sources = {"A": args.a.resolve(), "B": args.b.resolve()}
    provenances = {side: provenance(src) for side, src in sources.items()}
    expect_commit("--a", provenances["A"], args.expect_a)
    expect_commit("--b", provenances["B"], args.expect_b)
    if provenances["A"]["source_sha256"] == provenances["B"]["source_sha256"]:
        raise SystemExit("A and B have identical source files; there is nothing to compare")

    base = Path(tempfile.mkdtemp(prefix="sba-", dir=args.work)).resolve()
    try:
        report = {
            "python": sys.version.split()[0], "platform": sys.platform, "cpus": os.cpu_count(),
            "started": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "provenance": provenances,
            "sizes": [bench_size(sources, base, count, args.rounds, args.lists, args.calls)
                      for count in map(int, args.sizes.split(","))],
        }
    finally:
        shutil.rmtree(base, ignore_errors=True)
    output = json.dumps(report, indent=2)
    if args.out:
        args.out.write_text(output + "\n", encoding="utf-8")
    print(output)
    for size in report["sizes"]:
        row = size["list_skills"]
        print(f"{size['skills']:>5} skills  list_skills p50  A {row['A']['p50_ms']:.2f} ms  "
              f"B {row['B']['p50_ms']:.2f} ms  B/A {row['B_over_A_p50']:.3f}  "
              f"paired {row['paired_ratio_median']:.3f}", file=sys.stderr)


if __name__ == "__main__":
    main()
