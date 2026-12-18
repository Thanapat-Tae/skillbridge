"""Local-only v0.6 reliability baseline for a SkillBridge source checkout.

Run with Python 3.11+, the project dependencies and psutil installed.
Example: python benchmarks/audit_reliability.py scale --sizes 200 1000 5000
Only generated fixture roots are configured for test servers.
"""
import argparse
import asyncio
from contextlib import asynccontextmanager
from importlib.metadata import version
import hashlib
import json
import math
import os
from pathlib import Path
import statistics
import sys
import tempfile
from time import perf_counter

import psutil

from bench_server import build_library

REPO = Path(__file__).resolve().parents[1]
MIB = 1024 * 1024


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def elapsed(start):
    return (perf_counter() - start) * 1000


def stats(samples):
    ordered = sorted(samples)
    return dict(n=len(samples), median_ms=round(statistics.median(samples), 2),
                p95_ms=round(ordered[math.ceil(.95 * len(samples)) - 1], 2),
                max_ms=round(ordered[-1], 2))


def report(**data):
    print(json.dumps(data, sort_keys=True), flush=True)


class Session:
    def __init__(self, proc):
        self.proc = proc
        self.seq = 0

    def send(self, method, params):
        self.seq += 1
        msg = dict(jsonrpc="2.0", id=self.seq, method=method, params=params)
        self.proc.stdin.write(json.dumps(msg).encode() + b"\n")
        return self.seq

    async def receive(self):
        async with asyncio.timeout(60):
            while True:
                line = await self.proc.stdout.readline()
                require(line, "Unexpected stdio EOF")
                data = json.loads(line)
                if "id" in data:
                    require("result" in data, "Unexpected JSON-RPC error")
                    return data["id"], data["result"], len(line)

    async def initialize(self):
        request = self.send("initialize", {
            "protocolVersion": "2025-06-18", "capabilities": {},
            "clientInfo": {"name": "skillbridge-audit", "version": "1"},
        })
        received, result, _ = await self.receive()
        require(received == request and "tools" in result["capabilities"], "Initialize failed")
        self.proc.stdin.write(b'{"jsonrpc":"2.0","method":"notifications/initialized"}\n')
        await self.proc.stdin.drain()

    def submit(self, tool, **args):
        return self.send("tools/call", {"name": tool, "arguments": args})

    async def call(self, tool, **args):
        request = self.submit(tool, **args)
        received, result, size = await self.receive()
        require(request == received, "Wrong response ID")
        return result, size

    def memory(self):
        info = self.worker.memory_info()
        peak = getattr(info, "peak_wset", None)
        if sys.platform.startswith("linux"):
            lines = Path(f"/proc/{self.worker.pid}/status").read_text().splitlines()
            peak = next((int(s.split()[1]) * 1024 for s in lines if s.startswith("VmHWM:")), None)
        return dict(rss_mib=round(info.rss / MIB, 2),
                    peak_mib=round(peak / MIB, 2) if peak is not None else None)


@asynccontextmanager
async def session(root, *, limit=16 * MIB, repo=REPO):
    env = {k: v for k, v in os.environ.items() if k.upper() in {
        "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "PATH", "HOME", "USERPROFILE",
        "LANG", "LC_ALL", "APPDATA", "LOCALAPPDATA", "SYSTEMDRIVE", "COMSPEC",
    }}
    env.update(SKILLBRIDGE_ROOTS=str(root), PYTHONPATH=str(repo / "src"), PYTHONUTF8="1")
    start = perf_counter()
    proc = await asyncio.create_subprocess_exec(
        sys.executable, "-B", "-m", "skillbridge", cwd=repo, env=env,
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL, limit=limit,
    )
    server = Session(proc)
    launcher = psutil.Process(proc.pid)
    try:
        await server.initialize()
        server.startup = elapsed(start)
        # A Windows venv may put a Python launcher in front of the worker.
        children = launcher.children(recursive=True)
        require(len(children) <= 1, "Unexpected subprocess tree")
        server.worker = children[0] if children else launcher
        require(server.worker.name().lower().startswith("python"), "Unexpected worker")
        yield server
    finally:
        # Initialization can fail before worker discovery. Locate only a direct
        # child of our own venv launcher with this exact module invocation.
        if not hasattr(server, "worker") and launcher.is_running():
            for child in launcher.children():
                try:
                    if (child.name().lower().startswith("python")
                            and child.cmdline()[-3:] == ["-B", "-m", "skillbridge"]):
                        child.kill()
                except psutil.NoSuchProcess:
                    pass
        if proc.returncode is None:
            proc.stdin.close()
            try:
                await asyncio.wait_for(proc.communicate(), 8)
            except TimeoutError:
                # A Windows venv launcher can leave a worker holding the pipe.
                worker = getattr(server, "worker", None)
                if worker is not None and worker != launcher and worker.is_running():
                    worker.kill()
                if launcher.is_running():
                    launcher.kill()
                await asyncio.wait_for(proc.communicate(), 8)
                raise


async def scale(root, count, repeats):
    names = build_library(root, count)
    for compact in (False, True):
        async with session(root) as server:
            samples = []
            sizes = set()
            for i in range(repeats + 1):
                start = perf_counter()
                response, size = await server.call("list_skills", compact=compact)
                duration = elapsed(start)
                body = response["structuredContent"]
                require(not body["errors"], "Unexpected catalog diagnostics")
                require([e["name"] for e in body["skills"]] == names, "Catalog drift")
                sizes.add(size)
                if i:
                    samples.append(duration)
                else:
                    first = duration
            payload = len(json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode())
            report(count=count, eligible=len(names), compact=compact,
                   startup_ms=round(server.startup, 2), first_ms=round(first, 2),
                   structured_bytes=payload, wire_bytes_max=max(sizes),
                   **server.memory(), **stats(samples))


def text_of(result):
    require(not result.get("isError"), "Unexpected tool failure")
    return result["content"][0]["text"]


async def stress(root):
    names = build_library(root, 20)
    skill = root / names[0]
    manual = root / "skill-0019"
    broken = root / "broken"
    broken.mkdir()
    (broken / "SKILL.md").write_bytes(b"Missing metadata")
    oversized = root / "oversized"
    oversized.mkdir()
    (oversized / "SKILL.md").write_bytes(b"z" * (256 * 1024 + 1))
    (skill / "too-large.txt").write_bytes(b"z" * (256 * 1024 + 1))
    tools = ["list_skills", "search_skills", "inspect_skill", "load_skill", "read_reference"]
    faults = {"broken", "oversized"}
    expected = {}
    for name in names:
        guide = root / name / "references" / "guide-0.md"
        guide.write_bytes(name.encode() + b"\n" + guide.read_bytes())
        for rel in ("SKILL.md", "references/guide-0.md"):
            expected[name, rel] = (root / name / rel).read_text(encoding="utf-8")

    def request(i):
        name = names[i % len(names)]
        tool = tools[i % len(tools)]
        args = {"name": name}
        if tool == "list_skills":
            args = {"compact": True}
        elif tool == "search_skills":
            args = {"query": name}
        elif tool == "read_reference":
            args["path"] = "references/guide-0.md"
        return tool, args

    def check(i, result):
        tool, args = request(i)
        require(not result.get("isError"), "Unexpected error")
        data = result.get("structuredContent", {})
        if tool in ("list_skills", "search_skills"):
            require({e["name"] for e in data["errors"]} == faults, "Lost diagnostics")
            returned = [s["name"] for s in data["skills"]]
            require(set(returned) <= set(names), "Ineligible discovery result")
            if tool == "list_skills":
                require(returned == names, "Incorrect catalog")
            else:
                require(returned[0] == args["query"] and not data["needs_fallback"], "Ranking")
        elif tool == "inspect_skill":
            require(data["name"] == args["name"] and data["invocation"] == "automatic",
                    "Inspection mismatch")
        else:
            require(text_of(result) == expected[args["name"], args.get("path", "SKILL.md")],
                    "Wrong text or response mix-up")

    async with session(root) as server:
        for tool, args in [
            ("load_skill", {"name": oversized.name}),
            ("read_reference", {"name": skill.name, "path": "too-large.txt"}),
        ]:
            result, _ = await server.call(tool, **args)
            require(result.get("isError") and "File too large" in result["content"][0]["text"],
                    "Expected size error")
        loaded, _ = await server.call("load_skill", name=manual.name)
        require("disable-model-invocation: true" in text_of(loaded), "Manual access failed")
        durations = []
        memory = [server.memory()["rss_mib"]]
        for i in range(1000):
            tool, args = request(i)
            start = perf_counter()
            response, _ = await server.call(tool, **args)
            durations.append(elapsed(start))
            check(i, response)
            if (i + 1) % 100 == 0:
                memory.append(server.memory()["rss_mib"])
        report(sequential=1000, rss_each_100=memory, **stats(durations), **server.memory())

        batches = []
        for batch in range(10):
            start = perf_counter()
            pending = {}
            for i in range(batch * 10, batch * 10 + 10):
                tool, args = request(i)
                pending[server.submit(tool, **args)] = i
            await server.proc.stdin.drain()
            while pending:
                rid, response, _ = await server.receive()
                check(pending.pop(rid), response)
            batches.append(elapsed(start))
        report(concurrent_batches=10, in_flight=10, **stats(batches), **server.memory())


async def recovery(root, repeats):
    names = build_library(root, 20)
    known = names[0]
    manifest = (root / known / "SKILL.md").read_text(encoding="utf-8")
    timings = []
    partial = 0
    for index in range(repeats):
        marker = f"recovery-{index:04d}-".encode()
        (root / known / "large.txt").write_bytes(marker.ljust(256 * 1024, b"x"))
        async with session(root, limit=4096) as server:
            rid = server.submit("read_reference", name=known, path="large.txt")
            await server.proc.stdin.drain()
            # Verify that this worker is returning the expected reference.
            # Do not assume the rest of the frame is still in flight.
            prefix = await asyncio.wait_for(server.proc.stdout.readexactly(256), timeout=20)
            require(marker in prefix and b"\n" not in prefix, "Expected reference prefix")
            envelope = json.loads(prefix.split(marker, 1)[0] + b'"}]}}')
            require(envelope.get("id") == rid and "result" in envelope
                    and envelope["result"]["content"][0]["type"] == "text",
                    "Unexpected partial response")
            server.worker.kill()
            remainder, _ = await asyncio.wait_for(server.proc.communicate(), 10)
            partial += not remainder.endswith(b"\n")
            require(server.proc.returncode is not None, "Worker still running")
        start = perf_counter()
        async with session(root) as fresh:
            catalog, _ = await fresh.call("list_skills", compact=True)
            require([x["name"] for x in catalog["structuredContent"]["skills"]] == names,
                    "Fresh catalog mismatch")
            loaded, _ = await fresh.call("load_skill", name=known)
            require(text_of(loaded) == manifest, "Fresh load mismatch")
            timings.append(elapsed(start))
    report(fresh_sessions=len(timings), incomplete_frames=partial, **stats(timings))


async def order_probe(root, count):
    """Counterbalance first mode on four fresh libraries. No filesystem cache flush."""
    for index, compact_first in enumerate((False, True, True, False)):
        folder = root / f"trial-{index}"
        names = build_library(folder, count)
        for compact in (compact_first, not compact_first):
            async with session(folder) as server:
                samples = []
                for _ in range(4):
                    start = perf_counter()
                    result, _ = await server.call("list_skills", compact=compact)
                    samples.append(round(elapsed(start), 2))
                    require([x["name"] for x in result["structuredContent"]["skills"]] == names,
                            "Order probe mismatch")
                report(trial=index, count=count, compact_first=compact_first,
                       compact=compact, first_ms=samples[0],
                       repeat_median_ms=statistics.median(samples[1:]))


async def queue_probe(root, count, repeats):
    """Compare isolated exact loads with loads sent immediately after a compact scan."""
    names = build_library(root, count)
    name = names[0]
    manifest = (root / name / "SKILL.md").read_text(encoding="utf-8")
    alone, queued, scans = [], [], []
    async with session(root) as server:
        await server.call("list_skills", compact=True)
        for _ in range(repeats):
            start = perf_counter()
            response, _ = await server.call("load_skill", name=name)
            alone.append(elapsed(start))
            require(text_of(response) == manifest, "Incorrect single load")
            start = perf_counter()
            listing = server.submit("list_skills", compact=True)
            load = server.submit("load_skill", name=name)
            await server.proc.stdin.drain()
            pending = {listing, load}
            for _ in range(2):
                rid, result, _ = await server.receive()
                duration = elapsed(start)
                pending.remove(rid)
                if rid == listing:
                    scans.append(duration)
                    require([x["name"] for x in result["structuredContent"]["skills"]] == names,
                            "Queue probe catalog mismatch")
                else:
                    queued.append(duration)
                    require(text_of(result) == manifest, "Incorrect queued load")
        report(count=count, alone=stats(alone), queued=stats(queued), scan=stats(scans),
               load_finished_first=sum(a < b for a, b in zip(queued, scans)))


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["scale", "stress", "recovery", "order", "queue"])
    parser.add_argument("--sizes", type=int, nargs="+", default=None)
    parser.add_argument("--repeats", type=int, default=20)
    args = parser.parse_args()
    if args.sizes and args.mode in ("stress", "recovery"):
        parser.error("--sizes is only supported for scale, order and queue")
    sizes = args.sizes or ([200, 1000, 5000] if args.mode == "scale" else [200])
    require(args.repeats > 0 and all(n > 0 for n in sizes), "Expected positive counts")
    digest = hashlib.sha256()
    for path in sorted((REPO / "src" / "skillbridge").glob("*.py")):
        digest.update(path.name.encode() + b"\0" + path.read_bytes().replace(b"\r\n", b"\n"))
    report(source_sha256=digest.hexdigest(), platform=sys.platform, python=sys.version.split()[0], mcp=version("mcp"),
           yaml=version("PyYAML"), psutil=psutil.__version__, mode=args.mode)
    for count in sizes:
        with tempfile.TemporaryDirectory(dir=REPO / "tests", prefix="sb-audit-") as tmp:
            root = Path(tmp).resolve()
            if args.mode == "scale":
                await scale(root, count, args.repeats)
            elif args.mode == "order":
                await order_probe(root, count)
            elif args.mode == "queue":
                await queue_probe(root, count, args.repeats)
            elif args.mode == "stress":
                await stress(root)
            else:
                await recovery(root, args.repeats)


if __name__ == "__main__":
    asyncio.run(main())
