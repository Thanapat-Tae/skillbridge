"""Stateless lexical search over automatic skill metadata only."""

from collections import Counter
from collections.abc import Iterator
from itertools import pairwise
from dataclasses import dataclass
from math import log
from pathlib import Path
import re
import unicodedata

from .catalog import SkillMetadata, SkillMetadataError, list_skill_metadata
from .inspection import Invocation
from .library import SkillError

PREVIEW_LENGTH = 80
MAX_QUERY = 512
MAX_LIMIT = 20
MAX_ERRORS = 5


@dataclass
class SearchResult:
    skills: list[SkillMetadata]
    has_more: bool
    needs_fallback: bool
    errors: list[SkillMetadataError]
    error_count: int


def automatic_metadata(skill: Path, name: str, text: str) -> SkillMetadata | None:
    # Use the same manifest and optional agent policy for both discovery paths.
    decision = Invocation(skill, name, text, discovery=True)
    return decision.metadata if decision.invocation == "automatic" else None


def preview(entry: SkillMetadata) -> SkillMetadata:
    text = entry.description
    if len(text) > PREVIEW_LENGTH:
        text = text[:PREVIEW_LENGTH - 1] + "…"
    return SkillMetadata(entry.name, text)


_STOP = frozenset("""
a an and are as at be by can could do does for from have help how i in into is it
me my of on or our please should so that the their these this to use using we
what when where which will with would you your
about after any before between give like need now same take then was were
s m d re ve ll t no not without already while if has had here there up
""".split())

# Common vocabulary variants. Never map a phrase to a particular skill.
_GROUPS = (
    "doc docs document documented documenting documentation readme prose",
    "write writing written",
    "remove removing removed",
    "strip stripping",
    "dependency dependencies prerequisite prerequisites",
    "agent agents assistant assistants",
    "pause pausing stop checkpoint handoff",
    "resume resuming continue continuing restore",
    "codebase repository repo",
    "map mapping overview orient",
    "application applications app apps webapp",
    "localhost local",
    "perf performance",
    "regression regressions regressed",
    "bug bugs defect defects",
    "js javascript",
    "ts typescript",
    "py python pyproject",
    "lint linter linting",
    "clarity clear clearer readable readability concise wordy",
    "mutant mutation mutants mutations mutate mutated surviving survived",
    "test testing tests tested",
    "fail failure failures fails failing broken",
    "reproduce reproduction diagnose diagnosis diagnosing troubleshoot debug debugging",
    "migrate migration migrating",
    "new create creating initialize initialization",
    "fix fixing repair",
    "decision decisions decide deciding choice choices",
    "browser browsers",
    "verify verification validate validation",
)
_ALIAS = {word: group.split()[0] for group in _GROUPS for word in group.split()}
_WORD = re.compile(r"[^\W_]+", re.UNICODE)


def _tokens(value: str) -> Iterator[str]:
    for match in _WORD.finditer(unicodedata.normalize("NFKC", value)):
        raw = match.group()
        word = raw.casefold()
        if word in _STOP:
            continue
        if word in _ALIAS:
            yield _ALIAS[word]
            continue
        if len(word) > 5 and word.endswith("ies"):
            word = word[:-3] + "y"
        elif len(raw) >= 3 and raw.endswith("s") and raw[:-1].isupper():
            word = word[:-1]
        elif len(word) > 4 and word.endswith("s") and not word.endswith(("ss", "us", "is")):
            word = word[:-1]
        yield _ALIAS.get(word, word)


def _terms(value: str) -> set[str]:
    words = list(_tokens(value))
    # "Strip" can mean a noun. Only share evidence with "remove" when
    # followed by a matching word, and only for the phrase score.
    pairs = (("remove" if a == "strip" else a) + " " + b
             for a, b in pairwise(words) if a != b)
    return set(words).union(pairs)


def rank(
    entries: list[SkillMetadata], query: str, limit: int,
) -> tuple[list[SkillMetadata], bool, bool]:
    """Return previews, whether more matches exist and a conservative fallback hint."""
    exact = query.strip().casefold()
    wanted = _terms(query)
    candidates = []
    frequency = Counter()
    for entry in entries:
        title = wanted.intersection(_terms(entry.name))
        hits = title.union(wanted.intersection(_terms(entry.description)))
        if hits or exact == entry.name:
            candidates.append((entry, title, hits))
            frequency.update(hits)

    weights = {term: log(1 + len(entries) / count) for term, count in frequency.items()}

    def relevance(candidate):
        _, title, hits = candidate
        return sum(weights[t] * (2 if t in title else 1) for t in sorted(hits))

    def order(candidate):
        entry = candidate[0]
        return entry.name != exact, -relevance(candidate), len(entry.description), entry.name

    candidates.sort(key=order)
    fallback = True
    if candidates:
        best, title, hits = candidates[0]
        # One stray word in a longer task is weak evidence. A tie at the
        # cutoff can also leave a relevant peer just beyond the shortlist.
        tied = (
            len(candidates) > limit
            and order(candidates[limit - 1])[:2] == order(candidates[limit])[:2]
        )
        # Pairs and numbers can rank results but are not independent evidence.
        words = {t for t in hits if " " not in t and not t.isdecimal()}
        matched = len(words)
        word_count = sum(" " not in t for t in wanted)
        # When a description alone covers less than half the query, look
        # for a word that sets it apart from the next four candidates.
        # Keep this check independent of the requested result limit.
        ambiguous = False
        name_hit = bool(title & words)
        if not name_hit and 2 * matched < word_count:
            shared = set().union(*(c[2] for c in candidates[1:5]))
            ambiguous = not words.difference(shared)
        # A tie far below a clear leader need not trigger a second full scan.
        # Compare scores only, never the length/name tie breakers.
        if tied and matched >= 4:
            lead = relevance(candidates[0])
            cutoff = relevance(candidates[limit - 1])
            if lead >= 1.5 * relevance(candidates[1]) and lead >= 3 * cutoff:
                # A tied result might supply an important missing term.
                # Check the whole tied group, including excluded peers.
                tied = any(
                    " " not in term and not term.isdecimal() and term not in words
                    for candidate in candidates if relevance(candidate) == cutoff
                    for term in candidate[2]
                )
        fallback = best.name != exact and (
            tied or ambiguous or matched < (2 if name_hit else 3) or 3 * matched <= word_count
        )
    return [preview(c[0]) for c in candidates[:limit]], len(candidates) > limit, fallback


def search(roots: tuple[Path, ...], query: str, limit: int = 5) -> SearchResult:
    if not query.strip() or len(query) > MAX_QUERY:
        raise SkillError(f"Expected a nonblank query of at most {MAX_QUERY} characters")
    if type(limit) is not int or not 1 <= limit <= MAX_LIMIT:
        raise SkillError(f"Expected an integer limit from 1 to {MAX_LIMIT}")
    catalog = list_skill_metadata(roots, preview=automatic_metadata)
    skills, more, fallback = rank(catalog.skills, query, limit)
    return SearchResult(skills, more, fallback, catalog.errors[:MAX_ERRORS], len(catalog.errors))
