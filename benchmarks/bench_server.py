"""Benchmark the SkillBridge MCP server end to end over stdio.

Builds a deterministic synthetic skill library, starts `python -m skillbridge` from the
given source tree and talks newline-delimited JSON-RPC to it directly, so timings include
process startup, MCP framing and serialization. Needs the bench extra (psutil).

    pip install ".[bench]"
    python benchmarks/bench_server.py --src src --out result.json
"""

import argparse
import json
import os
from pathlib import Path
import random
import shutil
import statistics
import subprocess
import sys
import tempfile
import time

import psutil


LOREM = (
    "Follow the checklist in order. Confirm inputs before acting, prefer the smallest change "
    "that satisfies the request, and report what was verified. "
)


def build_library(root: Path, count: int) -> list[str]:
    """Create `count` skills; every 20th is manual-only. Returns listable names."""
    rng = random.Random(count)
    listable = []
    for index in range(count):
        name = f"skill-{index:04d}"
        skill = root / name
        (skill / "references").mkdir(parents=True)
        manual = index % 20 == 19
        header = [
            "---",
            f"name: {name}",
            f"description: Synthetic workflow {index} for benchmarking catalog selection "
            f"across realistic description lengths and wording variant {rng.randint(0, 999)}.",
        ]
        if manual:
            header.append("disable-model-invocation: true")
        else:
            listable.append(name)
        body = "\n".join(header + ["---", f"# {name}", ""] + [LOREM] * rng.randint(30, 60))
        (skill / "SKILL.md").write_bytes((body + "\n").encode())
        for ref in range(rng.randint(1, 3)):
            (skill / "references" / f"guide-{ref}.md").write_bytes((LOREM * 15).encode())
        if index % 4 == 0:
            (skill / "scripts").mkdir()
            (skill / "scripts" / "check.py").write_bytes(b"print('synthetic')\n")
    return listable


class Server:
    def __init__(self, src: Path, root: Path):
        env = dict(os.environ, SKILLBRIDGE_ROOTS=str(root), PYTHONPATH=str(src))
        self.started = time.perf_counter()
        self.process = subprocess.Popen(
            [sys.executable, "-m", "skillbridge"], env=env, stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0,
        )
        self.next_id = 0

    def request(self, method: str, params: dict) -> dict:
        self.next_id += 1
        message = {"jsonrpc": "2.0", "id": self.next_id, "method": method, "params": params}
        self.process.stdin.write(json.dumps(message).encode() + b"\n")
        while True:
            line = self.process.stdout.readline()
            if not line:
                raise RuntimeError("server exited")
            reply = json.loads(line)
            if reply.get("id") == self.next_id:
                if "error" in reply:
                    raise RuntimeError(reply["error"])
                return reply["result"]

    def initialize(self) -> float:
        self.request("initialize", {
            "protocolVersion": "2025-06-18", "capabilities": {},
            "clientInfo": {"name": "bench", "version": "0"},
        })
        ready = time.perf_counter() - self.started
        self.process.stdin.write(b'{"jsonrpc":"2.0","method":"notifications/initialized"}\n')
        return ready

    def call(self, tool: str, arguments: dict) -> tuple[float, dict]:
        start = time.perf_counter()
        result = self.request("tools/call", {"name": tool, "arguments": arguments})
        return time.perf_counter() - start, result

    def memory(self) -> dict:
        # A Windows venv python.exe is a redirector; measure the interpreter it spawns.
        launcher = psutil.Process(self.process.pid)
        info = max((p.memory_info() for p in [launcher, *launcher.children(recursive=True)]),
                   key=lambda m: m.rss)
        peak = getattr(info, "peak_wset", None)
        return {"rss_mib": info.rss / 2**20, "peak_mib": peak / 2**20 if peak else None}

    def close(self):
        self.process.stdin.close()
        self.process.wait(timeout=10)


def summary(samples: list[float]) -> dict:
    ordered = sorted(samples)
    p95 = ordered[min(len(ordered) - 1, int(round(0.95 * len(ordered))) - 1)]
    return {"n": len(ordered), "p50_ms": statistics.median(ordered) * 1000, "p95_ms": p95 * 1000}


def text(result: dict) -> str:
    if result.get("isError"):
        raise RuntimeError(result["content"])
    return result["content"][0]["text"]


def bench_size(src: Path, base: Path, count: int, rounds: int) -> dict:
    root = base / f"n{count}" / ".claude" / "skills"
    listable = build_library(root, count)
    server = Server(src, root)
    server.initialize()
    idle = server.memory()
    rng = random.Random(0)

    lists = []
    for index in range(rounds + 2):
        elapsed, result = server.call("list_skills", {})
        catalog = result["structuredContent"]
        if catalog["errors"] or [s["name"] for s in catalog["skills"]] != listable:
            raise RuntimeError("unexpected catalog")
        if index >= 2:
            lists.append(elapsed)

    loads, references = [], []
    for _ in range(200):
        name = rng.choice(listable)
        elapsed, result = server.call("load_skill", {"name": name})
        if not text(result).startswith(f"---\nname: {name}\n"):
            raise RuntimeError("unexpected skill text")
        loads.append(elapsed)
        elapsed, result = server.call("read_reference",
                                      {"name": name, "path": "references/guide-0.md"})
        text(result)
        references.append(elapsed)

    used = server.memory()
    server.close()
    return {
        "skills": count, "root_parts": len(root.parts), "list_skills": summary(lists),
        "load_skill": summary(loads), "read_reference": summary(references),
        "memory_idle": idle, "memory_after": used,
    }


def bench_startup(src: Path, base: Path, runs: int) -> dict:
    root = base / "startup" / ".claude" / "skills"
    build_library(root, 100)
    ready, first_list = [], []
    for _ in range(runs):
        server = Server(src, root)
        ready.append(server.initialize())
        server.call("list_skills", {})
        first_list.append(time.perf_counter() - server.started)
        server.close()
    return {"initialize": summary(ready), "first_list_skills": summary(first_list)}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--src", type=Path, required=True, help="source tree containing skillbridge/")
    parser.add_argument("--sizes", default="10,100,500,1000")
    parser.add_argument("--startup-runs", type=int, default=20)
    parser.add_argument("--work", type=Path, help="parent for the synthetic library (default: temp)")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()

    base = Path(tempfile.mkdtemp(prefix="sbb-", dir=args.work)).resolve()
    try:
        report = {
            "python": sys.version.split()[0], "platform": sys.platform,
            "src": str(args.src.resolve()),
            "startup": bench_startup(args.src.resolve(), base, args.startup_runs),
            "sizes": [
                bench_size(args.src.resolve(), base, count, 30 if count <= 100 else 10)
                for count in map(int, args.sizes.split(","))
            ],
        }
    finally:
        shutil.rmtree(base, ignore_errors=True)
    output = json.dumps(report, indent=2)
    if args.out:
        args.out.write_text(output + "\n", encoding="utf-8")
    print(output)


if __name__ == "__main__":
    main()
