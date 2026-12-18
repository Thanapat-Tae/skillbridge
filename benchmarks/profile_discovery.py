"""Attribute time in synthetic discovery calls. Run from the source checkout."""
import argparse
import asyncio
from collections import Counter
from contextlib import ExitStack
from pathlib import Path
from statistics import median
import sys
import tempfile
import threading
from time import perf_counter
from unittest.mock import patch

from mcp.server.fastmcp.utilities.func_metadata import FuncMetadata
from mcp.types import CallToolResult

from audit_reliability import REPO, build_library, elapsed, report, require

sys.path.insert(0, str(REPO / "src"))
from skillbridge import catalog, inspection, search
from skillbridge.__main__ import create_server


def timed(fn, name, totals, lock):
    def wrapper(*args, **kwargs):
        start = perf_counter()
        try:
            return fn(*args, **kwargs)
        finally:
            duration = elapsed(start)
            with lock:
                totals[name] += duration
    return wrapper


async def profile(root: Path, count: int, repeats: int):
    names = build_library(root, count)
    server = create_server((root,))
    loop = asyncio.get_running_loop()
    owner = threading.get_ident()
    threads = set()
    lock = threading.Lock()
    totals = Counter()

    def observe(fn):
        def wrapped(*args, **kwargs):
            with lock:
                threads.add(threading.get_ident())
            return fn(*args, **kwargs)
        return wrapped

    # These groups do not nest. Policy includes checking for an absent file.
    groups = [
        (catalog, "find_skill", "paths"), (catalog, "skill_file", "paths"),
        (catalog, "read_text", "read"), (catalog, "frontmatter_metadata", "metadata"),
        (inspection, "split_frontmatter", "metadata"),
        (inspection, "compose_frontmatter", "metadata"),
        (inspection, "document_metadata", "metadata"),
        (inspection, "openai_metadata", "policy"), (inspection, "policy", "policy"),
        (search, "rank", "rank"), (FuncMetadata, "convert_result", "conversion"),
    ]
    with ExitStack() as patches:
        for module, attr, label in groups:
            fn = timed(getattr(module, attr), label, totals, lock)
            if attr == "find_skill":
                fn = observe(fn)
            patches.enter_context(patch.object(module, attr, fn))
        for mode, tool, args in [
            ("full", "list_skills", {}), ("compact", "list_skills", {"compact": True}),
            ("search", "search_skills", {"query": names[0], "limit": 1}),
        ]:
            rows = []
            workers = []
            for i in range(repeats + 1):
                threads.clear()
                totals.clear()
                tick = loop.create_future()
                start = perf_counter()
                loop.call_soon(lambda: tick.set_result(elapsed(start)))
                content, body = await server.call_tool(tool, args)
                encode = perf_counter()
                CallToolResult(content=content, structuredContent=body).model_dump_json()
                totals["json"] = elapsed(encode)
                duration = elapsed(start)
                # Worker intervals overlap. Never subtract their sum from wall time.
                totals["total"] = duration
                totals["first_tick"] = await tick
                expected = [names[0]] if mode == "search" else names
                require(not body["errors"] and [s["name"] for s in body["skills"]] == expected,
                        "Unexpected catalog result")
                if i:
                    workers.append((len(threads), owner in threads))
                    rows.append(totals.copy())
            report(mode=mode, count=count, repeats=repeats,
                   scan_on_event_loop=any(on_loop for _, on_loop in workers),
                   max_scan_threads=max(n for n, _ in workers),
                   phase_times="summed across threads, total is wall time",
                   median_ms={k: round(median(row[k] for row in rows), 3) for k in rows[0]})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--count", type=int, default=200)
    parser.add_argument("--repeats", type=int, default=10)
    args = parser.parse_args()
    if args.count < 1 or args.repeats < 1:
        parser.error("Counts must be positive")
    with tempfile.TemporaryDirectory(dir=REPO / "tests", prefix="sb-profile-") as tmp:
        asyncio.run(profile(Path(tmp).resolve(), args.count, args.repeats))
