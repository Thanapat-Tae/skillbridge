"""Evaluate a user-supplied JSON array of [expected_skill, query] pairs locally.

Set SKILLBRIDGE_ROOTS as for the server. Does not print queries, paths or skill
metadata. Run with the candidate installed, or set PYTHONPATH to its src folder.
"""

from dataclasses import asdict
import json
import os
from pathlib import Path
import statistics
import sys

from skillbridge.catalog import list_skill_metadata
from skillbridge.library import configured_roots
from skillbridge.search import MAX_ERRORS, MAX_QUERY, SearchResult, automatic_metadata, preview, rank


def size(value):
    return len(json.dumps(value, ensure_ascii=False, separators=(",", ":")))


def evaluate(cases, roots):
    catalog = list_skill_metadata(roots, preview=automatic_metadata)
    entries = catalog.skills
    eligible = {s.name for s in entries}
    if not cases or any(name not in eligible or not query.strip() or len(query) > MAX_QUERY
                        for name, query in cases):
        raise ValueError("Invalid benchmark or target outside automatic catalog")
    compact = size({"skills": [asdict(preview(s)) for s in entries],
                    "errors": [asdict(e) for e in catalog.errors]})
    first = top5 = fallback = recovered = 0
    misses = []
    sizes = []
    for i, (expected, query) in enumerate(cases, start=1):
        skills, more, hint = rank(entries, query, 5)
        names = [s.name for s in skills]
        first += names[:1] == [expected]
        top5 += expected in names
        if expected not in names:
            misses.append(i)
            recovered += hint
        fallback += hint
        response = SearchResult(skills, more, hint, catalog.errors[:MAX_ERRORS], len(catalog.errors))
        sizes.append(size(asdict(response)))
    return {
        "automatic": len(entries), "errors": len(catalog.errors), "cases": len(cases),
        "top1": first, "top5": top5, "missed_case_numbers": misses,
        "fallback_hints": fallback, "misses_with_hint": recovered,
        "compact_chars": compact, "mean_search_chars": round(statistics.mean(sizes), 1),
        "mean_chars_with_flagged_fallback": round((sum(sizes) + fallback * compact) / len(cases), 1),
    }


if __name__ == "__main__":
    roots = configured_roots(os.environ.get("SKILLBRIDGE_ROOTS"))
    cases = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8-sig"))
    print(json.dumps(evaluate(cases, roots), indent=2))
