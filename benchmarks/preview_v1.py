"""Paired synthetic authoring experiment. No user roots, server changes or API keys."""

import argparse
import asyncio
from collections import Counter, defaultdict
from contextlib import asynccontextmanager
from importlib.util import module_from_spec, spec_from_file_location
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


SPEC = spec_from_file_location("selection_v1", Path(__file__).with_name("selection_v1.py"))
trial = module_from_spec(SPEC)
SPEC.loader.exec_module(trial)
KEY = trial.FIXTURE.with_name("preview_v1.txt")
DIGEST = "543a5a91479dab464d11e1ea06930004772b4e35ace3360d9123a739c0bddca6"
READERS = ("compact1", "search1", "search2")
GROUPS = ("original", "variant")
STEMS = [group + "_" + reader for group in GROUPS for reader in READERS]


def prefix(text):
    return text if len(text) <= 80 else text[:79] + "…"


def frontload(catalog):
    """For the reviewed synthetic pairs only. Never parse or rewrite a user's files."""
    by_preview = defaultdict(list)
    for name, (policy, text) in catalog.items():
        if policy == "auto":
            by_preview[prefix(text)].append(name)
    result = dict(catalog)
    for names in by_preview.values():
        if len(names) < 2:
            continue
        texts = [catalog[name][1] for name in names]
        sentences = [text.split(". ") for text in texts]
        if any(len(parts) != 2 for parts in sentences):
            continue
        leads = {lead for lead, _ in sentences}
        tails = {tail for _, tail in sentences}
        if (len(leads) != 1 or len(tails) != len(names) or len(next(iter(leads))) < 79
                or any(len(tail) > 79 or not tail.endswith(".") or not tail[:-1].strip()
                       for tail in tails)):
            continue
        for name, (lead, tail) in zip(names, sentences):
            result[name] = ("auto", f"{tail} {lead}.")
    return result


def inputs():
    original, rows = trial.fixture(KEY, DIGEST, 702)
    _, earlier = trial.fixture()
    if Counter(r[0] for r in rows.values()) != Counter(r[0] for r in earlier.values()):
        raise ValueError("Changed category counts")
    if {r[1].casefold() for r in rows.values()} & {r[1].casefold() for r in earlier.values()}:
        raise ValueError("Repeated prompt")
    return original, rows


@asynccontextmanager
async def session(catalog):
    with TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        trial.build(root, catalog)
        params = StdioServerParameters(command=sys.executable, args=["-I", "-B", "-m", "skillbridge"],
                                       cwd=str(root), env={"SKILLBRIDGE_ROOTS": str(root)})
        async with stdio_client(params) as streams, ClientSession(*streams) as client:
            await client.initialize()
            yield client


async def measure(original, rows, packets=None, votes=None):
    variant = frontload(original)
    stats = {"changed": sorted(n for n in original if original[n] != variant[n])}
    ranks, hints = {}, {}
    targets = {i: n for i, (label, _, n) in rows.items() if label != "explicit" and n != "-"}
    for group, catalog in zip(GROUPS, (original, variant)):
        async with session(catalog) as client:
            compact, full, eligible, searches = await trial.discover(client, catalog, rows)
            previews = {s["name"]: s["description"] for s in compact["skills"]}
            expected = {n: text for n, (policy, text) in catalog.items() if policy == "auto"}
            if eligible != expected or previews != {n: prefix(t) for n, t in expected.items()}:
                raise ValueError("Description or preview mismatch")
            if packets:
                folder = packets / group
                folder.mkdir(parents=True, exist_ok=True)
                trial.packets(folder, rows, compact, eligible, searches)
            ranks[group] = {i: [s["name"] for s in res["skills"]] for i, res in searches.items()}
            hints[group] = {i for i, res in searches.items() if trial.fallback(res)}
            stats[group] = {
                "top1": sum(ranks[group][i][:1] == [n] for i, n in targets.items()),
                "top5": sum(n in ranks[group][i] for i, n in targets.items()),
                "unflagged_misses": sorted(i for i, n in targets.items()
                                           if n not in ranks[group][i] and i not in hints[group]),
                "fallback": len(hints[group]),
                "eligible": len(eligible),
                "duplicate_groups": sum(v > 1 for v in Counter(previews.values()).values()),
                "compact_bytes": trial.size(compact),
                "full_bytes": trial.size(full),
                "search_bytes": sum(map(trial.size, searches.values())),
            }
            if votes:
                for reader in READERS:
                    ballot = votes[group + "_" + reader]
                    stats[group][reader] = await trial.score(
                        client, reader, ballot, rows, compact, full, eligible, searches
                    )
    stats["rank_changes"] = sorted(i for i in ranks["original"]
                                   if ranks["original"][i] != ranks["variant"][i])
    stats["top5_losses"] = sorted(i for i, n in targets.items()
                                  if n in ranks["original"][i] and n not in ranks["variant"][i])
    stats["hint_changes"] = sorted(hints["original"] ^ hints["variant"])
    return stats


async def main():
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--prepare", type=Path)
    mode.add_argument("--score", type=Path)
    mode.add_argument("--regression", action="store_true")
    args = parser.parse_args()
    catalog, rows = trial.fixture() if args.regression else inputs()
    votes = trial.read_votes(args.score, rows, stems=STEMS) if args.score else None
    stats = await measure(catalog, rows, args.prepare, votes)
    print(json.dumps(stats, sort_keys=True, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
