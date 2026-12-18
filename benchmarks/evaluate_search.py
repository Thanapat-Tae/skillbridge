"""Evaluate a user-supplied JSON array of [expected_skill, query] pairs locally.

Use JSON null for no suitable skill. The scan reads full manifests,
ranks only names and descriptions, and never calls load_skill.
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
from skillbridge.library import SkillError, configured_roots
from skillbridge.search import MAX_ERRORS, MAX_QUERY, SearchResult, automatic_metadata, preview, rank


def serialize(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def evaluate(cases, roots):
    if not isinstance(cases, list) or not cases or any(
        not isinstance(row, (list, tuple)) or len(row) != 2
        or (row[0] is not None and not isinstance(row[0], str))
        or not isinstance(row[1], str) or not row[1].strip() or len(row[1]) > MAX_QUERY
        for row in cases
    ):
        raise ValueError("Invalid benchmark cases")
    catalog = list_skill_metadata(roots, preview=automatic_metadata)
    entries = catalog.skills
    eligible = {s.name for s in entries}
    if any(name is not None and name not in eligible for name, _ in cases):
        raise ValueError("Target outside automatic catalog")
    compact = serialize({
        "skills": [asdict(preview(s)) for s in entries],
        "errors": [asdict(e) for e in catalog.errors],
    })
    negatives = negative_hints = negative_suggestions = 0
    simulated_loads = wrong_loads = 0
    total_bytes = 0
    first = top5 = fallback = recovered = 0
    misses = []
    sizes = []
    for i, (expected, query) in enumerate(cases, start=1):
        skills, more, hint = rank(entries, query, 5)
        names = [s.name for s in skills]
        if expected is None:
            negatives += 1
            negative_hints += hint
            negative_suggestions += bool(names)
        else:
            first += names[:1] == [expected]
            top5 += expected in names
            if expected not in names:
                misses.append(i)
                recovered += hint
        # Diagnostic only. A real client must evaluate relevance before loading.
        if names and not hint:
            simulated_loads += 1
            wrong_loads += names[0] != expected
        fallback += hint
        response = SearchResult(skills, more, hint, catalog.errors[:MAX_ERRORS], len(catalog.errors))
        payload = serialize(asdict(response))
        sizes.append(len(payload))
        total_bytes += len(payload.encode("utf-8"))
    total_bytes += fallback * len(compact.encode("utf-8"))
    return {
        "automatic": len(entries), "errors": len(catalog.errors), "cases": len(cases),
        "top1": first, "top5": top5, "missed_case_numbers": misses,
        "fallback_hints": fallback, "misses_with_hint": recovered,
        "no_skill_cases": negatives, "no_skill_hints": negative_hints,
        "no_skill_with_suggestions": negative_suggestions,
        "simulated_unflagged_first_loads": simulated_loads,
        "simulated_wrong_loads": wrong_loads,
        "mean_bytes_with_flagged_fallback": round(total_bytes / len(cases), 1),
        "compact_chars": len(compact), "mean_search_chars": round(statistics.mean(sizes), 1),
        "mean_chars_with_flagged_fallback": round((sum(sizes) + fallback * len(compact)) / len(cases), 1),
    }


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Usage: evaluate_search.py CASES.json")
    try:
        roots = configured_roots(os.environ.get("SKILLBRIDGE_ROOTS"))
        cases = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8-sig"))
        result = evaluate(cases, roots)
    except (OSError, ValueError, SkillError, RecursionError):
        sys.exit("Evaluation failed. Check configured roots and the benchmark cases file.")
    print(json.dumps(result, indent=2))
