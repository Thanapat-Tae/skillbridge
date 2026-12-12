"""Benchmark the SkillBridge MCP server end to end over stdio.

Builds a deterministic synthetic skill library, starts `python -m skillbridge` from the
given source tree and talks newline-delimited JSON-RPC to it directly, so timings include
process startup, MCP framing and serialization. Needs the bench extra (psutil).

    pip install ".[bench]"
    python benchmarks/bench_server.py --src src --out result.json

--inspection adds an inspect_skill workload (v0.3.0 and later) over five synthetic shapes:
minimal, typical, complex, maximum (beyond every budget) and adversarial (links and
hidden entries). The legacy workload is unchanged.
"""

import argparse
import hashlib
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


def build_inspection_library(root: Path) -> dict[str, dict]:
    """Synthetic skills for each inspection shape, with the result each must produce."""
    def skill(name, extra="", body="", files=()):
        directory = root / name
        directory.mkdir(parents=True)
        text = f"---\nname: {name}\ndescription: Inspection shape {name}\n{extra}---\n{body}"
        (directory / "SKILL.md").write_bytes((text + LOREM * 20).encode())
        for path, size in files:
            (directory / path).parent.mkdir(parents=True, exist_ok=True)
            (directory / path).write_bytes(b"x" * size)
        return directory

    skill("companion-a")
    skill("companion-b", "disable-model-invocation: true\n")
    skill("minimal")
    skill("typical",
          "metadata:\n  openclaw:\n    requires:\n      bins: [python3, ffmpeg]\n",
          'Call the Skill tool for "companion-a". Then use the `companion-b` skill.\n'
          "```bash\npython3 scripts/run.py --input x\nnpx tool check\n```\n",
          [("scripts/run.py", 2_000), ("scripts/lib/util.py", 1_000), ("references/guide.md", 8_000),
           ("references/api.md", 12_000), ("assets/logo.svg", 3_000),
           ("agents/openai.yaml", 120)])
    (root / "typical" / "agents" / "openai.yaml").write_bytes(
        b"dependencies:\n  tools:\n    - type: mcp\n      value: github\n")
    companions = "".join(f"Use the `missing-{index:02d}` skill.\n" for index in range(12))
    skill("complex",
          "allowed-tools: \"Read, Grep, Bash(git log:*), mcp__github__create_issue\"\n"
          "metadata:\n  openclaw:\n    requires:\n      bins: [node, uv, git, docker, jq]\n",
          companions + 'Dispatch with subagent_type: "review:worker".\n',
          [(f"{folder}/{sub}/f{index:02d}.md", 4_000)
           for folder in ("scripts", "references", "assets") for sub in ("a", "b/c", "d/e")
           for index in range(12)])
    skill("maximum", "", "", [(f"level-{depth}/" * depth + f"f{index:03d}.txt", 100)
                              for depth in (1, 2, 3, 5) for index in range(200)])
    adversarial = skill("adversarial", "", "", [("references/ok.md", 100), (".env", 10),
                                                (".git/config", 10)])
    outside = root.parent / "outside"
    outside.mkdir(exist_ok=True)
    (outside / "secret.txt").write_bytes(b"outside")
    for create in (lambda: os.symlink(outside, adversarial / "dir-link", True),
                   lambda: os.symlink(outside / "secret.txt", adversarial / "file-link"),
                   lambda: os.link(outside / "secret.txt", adversarial / "hard-link")):
        try:
            create()
        except OSError:
            pass
    return {
        "minimal": {"files": 0, "truncated": False},
        "typical": {"files": 6, "truncated": False},
        "complex": {"files": 108, "truncated": False},
        "maximum": {"files": None, "truncated": True},
        "adversarial": {"files": 1, "truncated": False},
    }


def provenance(src: Path) -> dict:
    """Identify the source a server will import, from evidence rather than from the path given.

    Records the git commit and cleanliness of the checkout, a digest of the package's
    Python files, and where a child interpreter started the way the benchmark starts the
    server actually imports `skillbridge` from. Refuses a tree that would import elsewhere.
    """
    package = src / "skillbridge"
    digest = hashlib.sha256()
    files = sorted(package.rglob("*.py"))
    for file in files:
        digest.update(file.relative_to(src).as_posix().encode() + b"\0" + file.read_bytes() + b"\0")

    def git(*args):
        done = subprocess.run(["git", "-C", str(src), *args], capture_output=True, text=True)
        return done.stdout.strip() if done.returncode == 0 else None

    imported = subprocess.run(
        [sys.executable, "-c", "import skillbridge; print(skillbridge.__file__)"],
        env=dict(os.environ, PYTHONPATH=str(src)), capture_output=True, text=True, check=True,
    ).stdout.strip()
    if Path(imported).resolve() != (package / "__init__.py").resolve():
        raise RuntimeError(f"{src} would import skillbridge from {imported}, not from itself")
    status = git("status", "--porcelain", "--", str(package))
    return {
        "src": str(src), "commit": git("rev-parse", "HEAD"),
        "dirty": None if status is None else bool(status),
        "source_sha256": digest.hexdigest(), "python_files": len(files), "imported_from": imported,
    }


def expect_commit(label: str, record: dict, expected: str | None):
    if expected and not (record["commit"] or "").startswith(expected):
        raise SystemExit(f"{label}: source is at {record['commit']}, expected {expected}")


def is_server_command(command: list[str]) -> bool:
    return any(a == "-m" and b == "skillbridge" for a, b in zip(command, command[1:]))


class Server:
    def __init__(self, src: Path, root: Path):
        env = dict(os.environ, SKILLBRIDGE_ROOTS=str(root), PYTHONPATH=str(src))
        self.src = src
        self.identity = None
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

    def identify(self) -> dict:
        """Find the interpreter that is running the server, never the launcher in front of it.

        A Windows venv python.exe is a redirector that spawns the real interpreter with the
        same command line, so the match is the deepest process running `-m skillbridge`.
        """
        launcher = psutil.Process(self.process.pid)
        tree = [launcher, *launcher.children(recursive=True)]
        matching = [p for p in tree if is_server_command(p.cmdline())]
        leaves = [p for p in matching
                  if not any(q.pid != p.pid and q in matching for q in p.children(recursive=True))]
        if len(leaves) != 1:
            raise RuntimeError(f"cannot identify the server process among {[p.pid for p in tree]}")
        process = leaves[0]
        try:
            pythonpath = process.environ().get("PYTHONPATH")
        except (psutil.AccessDenied, psutil.ZombieProcess, NotImplementedError):
            pythonpath = None  # Not readable here; the command line match still holds.
        if pythonpath is not None and Path(pythonpath).resolve() != self.src.resolve():
            raise RuntimeError(f"server pid {process.pid} runs with PYTHONPATH={pythonpath}")
        self.identity = {
            "pid": process.pid, "launcher_pid": launcher.pid, "exe": process.exe(),
            "cmdline": process.cmdline(), "created": process.create_time(),
            "pythonpath_verified": pythonpath is not None,
        }
        return self.identity

    def memory(self) -> dict:
        if self.identity is None:
            self.identify()
        info = psutil.Process(self.identity["pid"]).memory_info()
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
        "memory_idle": idle, "memory_after": used, "server": server.identity,
    }


def bench_inspection(src: Path, base: Path, calls: int) -> dict:
    root = base / "inspection" / "skills"
    shapes = build_inspection_library(root)
    server = Server(src, root)
    server.initialize()
    idle = server.memory()
    report = {}
    for name, expected in shapes.items():
        samples = []
        for index in range(calls + 2):
            elapsed, result = server.call("inspect_skill", {"name": name})
            if result.get("isError"):
                raise RuntimeError(result["content"])
            inspection = result["structuredContent"]
            if inspection["truncated"] != expected["truncated"] or (
                    expected["files"] is not None and len(inspection["files"]) != expected["files"]):
                raise RuntimeError(f"unexpected inspection of {name}: {len(inspection['files'])} files, "
                                   f"warnings {inspection['warnings']}")
            if "outside" in json.dumps(inspection):
                raise RuntimeError(f"inspection of {name} disclosed an outside entry")
            if index >= 2:
                samples.append(elapsed)
        report[name] = {**summary(samples), "files": len(inspection["files"]),
                        "result_bytes": len(json.dumps(inspection).encode())}
    report["memory_idle"], report["memory_after"] = idle, server.memory()
    server.close()
    return report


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
    parser.add_argument("--expect-commit", help="abort unless the source tree is at this commit")
    parser.add_argument("--inspection", type=int, metavar="CALLS", default=0,
                        help="also time CALLS inspect_skill calls per synthetic shape")
    args = parser.parse_args()
    source = provenance(args.src.resolve())
    expect_commit("--src", source, args.expect_commit)

    base = Path(tempfile.mkdtemp(prefix="sbb-", dir=args.work)).resolve()
    try:
        report = {
            "python": sys.version.split()[0], "platform": sys.platform,
            "source": source,
            "startup": bench_startup(args.src.resolve(), base, args.startup_runs),
            "sizes": [
                bench_size(args.src.resolve(), base, count, 30 if count <= 100 else 10)
                for count in map(int, args.sizes.split(","))
            ],
        }
        if args.inspection:
            report["inspection"] = bench_inspection(args.src.resolve(), base, args.inspection)
    finally:
        shutil.rmtree(base, ignore_errors=True)
    output = json.dumps(report, indent=2)
    if args.out:
        args.out.write_text(output + "\n", encoding="utf-8")
    print(output)


if __name__ == "__main__":
    main()
