"""Compare v0.4.0 with the five-tool server on the same synthetic MCP calls.

Pass two trusted Python executables with SkillBridge and the same MCP version
installed. The client needs the project dependencies and the bench extra.
The output contains counts, versions and sizes only. No tunnel is used.
"""
import argparse
import asyncio
from collections import Counter
from contextlib import AsyncExitStack
import json
import os
from pathlib import Path
import subprocess
import tempfile

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from bench_server import build_library

TESTS = Path(__file__).resolve().parents[1] / "tests"
LEGACY = {"list_skills", "load_skill", "read_reference", "inspect_skill"}


def require(ok, label):
    if not ok:
        raise RuntimeError(label)


def identify(exe):
    script = ("import skillbridge, importlib.metadata as m;"
              "print(skillbridge.__version__, m.version('mcp'), m.version('PyYAML'))")
    return subprocess.check_output([str(exe), "-I", "-B", "-c", script], text=True).split()


def size(data):
    return len(json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode())


async def audit(old, new, root, stack):
    before, after = identify(old), identify(new)
    require(before[0] == "0.4.0" and before[1:] == after[1:], "Version mismatch")
    names = build_library(root, 200)
    clients, tools = [], []
    for exe, expected in ((old, LEGACY), (new, LEGACY | {"search_skills"})):
        params = StdioServerParameters(command=str(exe), args=["-I", "-B", "-m", "skillbridge"],
                                       cwd=str(root), env={"SKILLBRIDGE_ROOTS": str(root)})
        quiet = stack.enter_context(open(os.devnull, "w"))
        streams = await stack.enter_async_context(stdio_client(params, errlog=quiet))
        client = await stack.enter_async_context(ClientSession(*streams))
        await client.initialize()
        listed = (await client.list_tools()).tools
        require(len(listed) == len(expected) and {t.name for t in listed} == expected, "Tool set")
        require(all(t.annotations.readOnlyHint is True for t in listed), "Read-only annotations")
        tools.append({t.name: (t.inputSchema, t.outputSchema) for t in listed})
        clients.append(client)
    require(all(tools[0][n] == tools[1][n] for n in LEGACY), "Legacy schema drift")
    counts = Counter()

    async def compare(tool, error=False, **args):
        a, b = await asyncio.gather(*(c.call_tool(tool, args) for c in clients))
        require(a == b and a.isError == error, f"Legacy response mismatch in {tool}")
        require(root.name not in a.model_dump_json(), "Temporary path exposed")
        counts[tool] += 1
        return a

    full = (await compare("list_skills")).structuredContent
    require(full == (await compare("list_skills", compact=False)).structuredContent, "Default")
    compact = (await compare("list_skills", compact=True)).structuredContent
    for catalog in (full, compact):
        require([s["name"] for s in catalog["skills"]] == names and not catalog["errors"], "Catalog")
    require(all(len(s["description"]) <= 80 for s in compact["skills"]), "Preview limit")
    for i in range(200):
        name = f"skill-{i:04d}"
        loaded = await compare("load_skill", name=name)
        require(loaded.content[0].text.encode() == (root / name / "SKILL.md").read_bytes(), "Load")
        await compare("inspect_skill", name=name)
        await compare("read_reference", name=name, path="references/guide-0.md")
    await compare("load_skill", error=True, name="absent")
    await compare("inspect_skill", error=True, name="absent")
    await compare("read_reference", error=True, name=names[0], path="missing.md")
    await compare("read_reference", error=True, name=names[0], path="../outside.md")

    async def search(query):
        result = await clients[1].call_tool("search_skills", {"query": query})
        require(not result.isError, "Search failed")
        return result.structuredContent

    known = await search(names[0])
    require(known["skills"][0]["name"] == names[0] and not known["needs_fallback"], "Known name")
    broad = await search("synthetic workflow")
    require(broad["needs_fallback"] and broad["has_more"], "Ambiguous search")
    require(not (await search("nomatchxyz"))["skills"], "Unexpected search result")
    policy = root / names[0] / "agents" / "openai.yaml"
    policy.parent.mkdir()
    policy.write_text("policy:\n  allow_implicit_invocation: false\n", encoding="utf-8")
    explicit = (await compare("list_skills", compact=True)).structuredContent
    require([s["name"] for s in explicit["skills"]] == names[1:], "Policy omission")
    require((await compare("list_skills")).structuredContent == full, "Full compatibility")
    for name in (names[0], "skill-0019"):
        require(name not in [s["name"] for s in (await search(name))["skills"]], "Search policy")
        await compare("load_skill", name=name)
    for i in range(7):
        folder = root / f"broken-{i}"
        folder.mkdir()
        (folder / "SKILL.md").write_bytes(b"No frontmatter")
    errors = (await compare("list_skills", compact=True)).structuredContent["errors"]
    bad = await search("nomatchxyz")
    require(bad["error_count"] == len(errors) == 7 and bad["errors"] == errors[:5], "Diagnostics")
    floor = {"skills": [dict(name=n, description="") for n in names], "errors": []}
    print(json.dumps(dict(legacy=before, candidate=after, matched=dict(counts), total=sum(counts.values()),
                          full=size(full), compact=size(compact), empty_preview_floor=size(floor),
                          exact_search=size(known), broad_search_plus_compact=size(broad) + size(compact)),
                     sort_keys=True))


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("legacy_python", type=Path)
    parser.add_argument("candidate_python", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(dir=TESTS, prefix="sb-contract-") as folder:
        async with asyncio.timeout(180), AsyncExitStack() as stack:
            # Preserve virtual environment symlinks when spelling interpreter paths.
            await audit(args.legacy_python.absolute(), args.candidate_python.absolute(),
                        Path(folder).resolve(), stack)


if __name__ == "__main__":
    asyncio.run(main())
