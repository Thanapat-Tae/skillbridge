"""Reproduce Phase 2 packets or score locked ballots using the installed wheel."""

import argparse
import asyncio
from collections import Counter
import hashlib
import json
from pathlib import Path
import random
import sys
from tempfile import TemporaryDirectory

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


FIXTURE = Path(__file__).resolve().parents[1] / "tests" / "selection_v1.txt"
DIGEST = "d4eee7f7f99a10753b729e75fc09ac54035069fc2cc8dd0db5d677dd2d9d0bf1"
ARMS = ("compact", "full", "search")


def encode(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def size(obj):
    return len(encode(obj).encode())


def fixture(path=FIXTURE, digest=DIGEST, seed=701):
    text = path.read_text(encoding="utf-8")
    if hashlib.sha256(text.encode()).hexdigest() != digest:
        raise ValueError("Frozen selection fixture changed")
    catalog, rows = {}, []
    for group in text.strip().split("\n\n"):
        if group.startswith("#"):
            continue
        header, *requests = group.splitlines()
        policy, name, description = header.split(" ", 2)
        if policy != "none":
            catalog[name] = (policy, description)
        for request in requests:
            label, prompt = request.split(" ", 1)
            rows.append((label, prompt, name))
    if len(rows) != 100 or len(set(r[1] for r in rows)) != 100 or len(catalog) != 41:
        raise ValueError("Unexpected fixture size")
    random.Random(seed).shuffle(rows)
    return catalog, {f"{i:03}": row for i, row in enumerate(rows, 1)}


def build(root, catalog):
    for name, (policy, description) in catalog.items():
        folder = root / name
        folder.mkdir()
        manual = "disable-model-invocation: true\n" if policy == "manual" else ""
        text = f"---\nname: {name}\ndescription: {description}\n{manual}---\nSynthetic {name}\n"
        (folder / "SKILL.md").write_bytes(text.encode())
        if policy in {"restricted", "ambiguous"}:
            (folder / "agents").mkdir()
            value = "false" if policy == "restricted" else "maybe"
            (folder / "agents/openai.yaml").write_bytes(
                f"policy:\n  allow_implicit_invocation: {value}\n".encode()
            )


async def discover(client, catalog, rows):
    async def call(tool, **args):
        result = await client.call_tool(tool, args)
        if result.isError or result.structuredContent["errors"]:
            raise ValueError(f"Failed synthetic discovery in {tool}")
        return result.structuredContent

    compact = await call("list_skills", compact=True)
    full = await call("list_skills")
    allowed = {name for name, (policy, _) in catalog.items() if policy == "auto"}
    eligible = {s["name"]: s["description"] for s in full["skills"] if s["name"] in allowed}
    previews = {s["name"]: s["description"] for s in compact["skills"]}
    legacy = {n for n, (policy, _) in catalog.items() if policy != "manual"}
    if {s["name"] for s in full["skills"]} != legacy:
        raise ValueError("Unexpected legacy catalog")
    if set(eligible) != allowed or set(previews) != allowed:
        raise ValueError("Eligibility mismatch")
    searches = {}
    for idx, (label, prompt, _) in rows.items():
        if label == "explicit":
            continue
        result = await call("search_skills", query=prompt)
        if any(s["name"] not in allowed or previews[s["name"]] != s["description"]
               for s in result["skills"]):
            raise ValueError("Unexpected search candidate")
        searches[idx] = result
    return compact, full, eligible, searches


def fallback(result):
    return result["needs_fallback"] or not result["skills"]


def packets(folder, rows, compact, eligible, searches):
    for arm in ARMS:
        descriptions = eligible if arm == "full" else {
            s["name"]: s["description"] for s in compact["skills"]
        }
        lines = [f"{n} | {desc}" for n, desc in descriptions.items()]
        lines.append("")
        for idx, (_, prompt, _) in rows.items():
            suffix = ""
            if arm == "search" and idx in searches:
                result = searches[idx]
                shortlist = " ".join(s["name"] for s in result["skills"])
                suffix = f" | {shortlist} | {'catalog' if fallback(result) else 'shortlist'}"
            lines.append(f"{idx} {prompt}{suffix}")
        (folder / f"{arm}.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")


def read_votes(path, rows, *, stems=None):
    """A question mark prefix preserves both the initial deferral and the final vote."""
    header, *lines = path.read_text(encoding="utf-8").splitlines()
    if stems is None:
        stems = [arm + str(n) for arm in ARMS for n in (1, 2)]
    if header.split() != ["id", *stems]:
        raise ValueError("Unexpected ballot columns")
    votes = {stem: {} for stem in stems}
    for line in lines:
        idx, *cells = line.split()
        if idx in votes[stems[0]] or len(cells) != len(stems):
            raise ValueError(f"Duplicate or incomplete ballot at {idx}")
        for stem, cell in zip(stems, cells):
            expanded = cell.startswith("?")
            choice = cell.removeprefix("?")
            if not choice or "?" in choice or (expanded and stem.startswith("full")):
                raise ValueError(f"Invalid expansion at {idx}")
            votes[stem][idx] = ("?" if expanded else choice, choice)
    if set(votes[stems[0]]) != set(rows):
        raise ValueError("Unexpected or missing IDs")
    return votes


async def score(client, stem, votes, rows, compact, full, eligible, searches):
    arm = stem[:-1]
    counts, by_label, issues = Counter(), {}, {}
    for idx, (label, _, expected) in rows.items():
        original, vote = votes[idx]
        expanded = original == "?"
        explicit = label == "explicit"
        cost = 0
        if explicit and expanded:
            raise ValueError("Explicit request unexpectedly expanded")
        if not explicit:
            if arm == "search":
                result = searches[idx]
                cost += size(result)
                names = [s["name"] for s in result["skills"]]
                if not fallback(result) and original not in ("?", "-") and original not in names:
                    raise ValueError(f"Out of shortlist at {idx}")
                if fallback(result) or expanded:
                    counts["compact_fallbacks"] += 1
                    cost += size(compact)
            else:
                cost += size(compact)
            if arm == "full" or expanded:
                cost += size(full)
        counts["bytes"] += cost
        counts["first"] += original == expected
        counts["final"] += vote == expected
        counts["expanded"] += expanded
        counts["abstain"] += vote == "-"
        counts["correct_abstain"] += vote == expected == "-"
        counts["wrong_choices_to_load"] += vote != "-" and vote != expected
        by_label[label] = by_label.get(label, 0) + int(original == expected)
        if original != expected:
            issues[idx] = [expected, original, vote]
        if vote == "-":
            continue
        if vote not in eligible and not (explicit and vote == expected):
            counts["blocked"] += 1
            continue
        loaded = await client.call_tool("load_skill", {"name": vote})
        if loaded.isError or not loaded.content[0].text.endswith(f"Synthetic {vote}\n"):
            raise ValueError("Unexpected synthetic load")
        counts["loads"] += 1
        counts["wrong_loads"] += vote != expected
    counts.setdefault("blocked", 0)
    return dict(counts=counts, first_by_group=by_label, issues=issues)


async def run(folder, ballots):
    catalog, rows = fixture()
    with TemporaryDirectory() as temp:
        root = Path(temp).resolve()
        build(root, catalog)
        params = StdioServerParameters(command=sys.executable, args=["-I", "-B", "-m", "skillbridge"],
                                       cwd=str(root), env={"SKILLBRIDGE_ROOTS": str(root)})
        async with stdio_client(params) as streams, ClientSession(*streams) as client:
            await client.initialize()
            compact, full, eligible, searches = await discover(client, catalog, rows)
            summary = dict(compact=size(compact), full=size(full), eligible=len(eligible),
                           search_bytes=sum(map(size, searches.values())),
                           fallback=sum(map(fallback, searches.values())))
            positives = {idx: r[2] for idx, r in rows.items() if idx in searches and r[2] != "-"}
            names = {idx: [s["name"] for s in res["skills"]] for idx, res in searches.items()}
            summary["positives"] = len(positives)
            summary["top1"] = sum(names[i][:1] == [v] for i, v in positives.items())
            summary["top5"] = sum(v in names[i] for i, v in positives.items())
            summary["unflagged_misses"] = [i for i, v in positives.items()
                                             if v not in names[i] and not fallback(searches[i])]
            if ballots:
                for stem, votes in read_votes(ballots, rows).items():
                    summary[stem] = await score(client, stem, votes, rows, compact,
                                                full, eligible, searches)
            else:
                folder.mkdir(exist_ok=True)
                packets(folder, rows, compact, eligible, searches)
            print(json.dumps(summary, sort_keys=True, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--prepare", type=Path)
    mode.add_argument("--score", type=Path)
    args = parser.parse_args()
    asyncio.run(run(args.prepare, args.score))
