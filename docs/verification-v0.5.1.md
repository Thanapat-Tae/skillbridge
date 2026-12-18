# SkillBridge 0.5.1 candidate verification

December 18, 2026. Compared with tag `v0.5.0` on the same 205 eligible
skills with one unchanged catalog diagnostic. The live connector checks below used a separate synthetic catalog.

## Scope

Search now handles a few more word forms, warns about weak description
matches that share all their evidence with nearby results, and avoids
some extra catalog requests caused by a tie far below a strong leader.
See [the exact rules](search.md#ranking-and-limits).

## Retrieval replay

First and top five count only cases with an expected skill. Hints count
all cases. Each pair shows v0.5.0 followed by the final candidate.

| Set | Positive / total | First | Top five | Hints |
| --- | ---: | ---: | ---: | ---: |
| Development | 28 / 28 | 21 / 21 | 26 / 26 | 14 / 14 |
| Previous holdout | 40 / 40 | 34 / 34 | 38 / 38 | 20 / 18 |
| Historical prompts | 79 / 92 | 60 / 62 | 76 / 76 | 58 / 55 |
| Short queries | 32 / 40 | 30 / 31 | 32 / 32 | 25 / 24 |
| New prompts | 80 / 100 | 64 / 64 | 72 / 72 | 65 / 62 |
| Follow-up | 40 / 50 | 30 / 30 | 37 / 37 | 35 / 33 |
| Total | 299 / 350 | 239 / 242 | 281 / 281 | 217 / 206 |

No previously correct first or top-five result was lost in the final replay.
All 18 top-five misses and 51 no-skill requests triggered hints. Eight
unflagged first results were still wrong. Clients should inspect the
shortlist before loading anything.

Estimated mean response size fell from about 16,291 to 15,490 UTF-8 bytes
per case, assuming a compact request on every hint. This uses minified JSON
without protocol overhead or subsequent loads. Model usage was not measured.

## Evaluation limits

The implementer froze the labels for 100 new English prompts before tuning.
The initial candidate kept 64 first and 72 top-five hits on the 80 positives
and issued 59 hints versus 65. Both versions missed one expected result
without warning. That finding informed the added ambiguity check. A further
50 prompts exposed a word normalization regression, so the broad synonym
was removed. Both sets are now regression cases. Topics overlap. No independent evaluator scored live model decisions on these sets.

On the final 100-case replay, ranking only the same candidates' compact
previews produced 51 first hits versus 64 using full descriptions. Of 20
no-skill cases, 19 still returned suggestions. A simulated client taking every
unflagged first result would make one incorrect choice in 38 attempts,
compared with two in 35 on v0.5.0. This simulation never loaded a skill.

## Independent code review

A separate reviewer reproduced two search regressions. A noun such as
`strip` could supply evidence for `remove`, and a strong leader could hide
a cutoff tie involving a requested keyword absent from that leader.
The revised code limits that synonym to phrase scoring and preserves the
warning if the tied group covers a missing non-numeric term. The review
also prompted fixes for numeric name hits and malformed benchmark rows.

The reviewer confirmed the fixes on synthetic inputs, including 21 search
tests and 680 exact-name checks. The five read-only tool definitions
matched v0.5.0. The reviewer did not judge the private prompt corpus or
live model choices.

## Compatibility

- Windows, Python 3.13, 229 passed and 4 platform skips.
- Linux, Python 3.12, 190 passed, 9 Windows-only skips and two dependency warnings.
- Installed Windows wheel over local MCP stdio, all five read-only tool schemas
  matched v0.5.0. Synthetic listing, explicit loading, inspection, reference
  reads and manual-only search filtering passed. The 100 searches reproduced
  the replay results with previews matching compact discovery.
- All 205 eligible exact names ranked first without a fallback hint.

## Isolated ChatGPT connector

After the review fixes, ChatGPT Work Mode made 14 successful calls through
a separate test tunnel. Its disposable library held 19 automatic skills
and one manual-only skill. Full and compact listings returned the same
19 names and zero errors. Eight searches in four overlapping pairs returned
the expected first result or empty list and fallback flag. These covered
the reviewed edge cases, a strong leader, an exact name, a manual-only
name and an unrelated query. Inspection, two explicit loads (including
the manual-only fixture) and one reference read matched the test files.

The test client was closed after verification. This was directed testing
on a synthetic library. Automatic client selection, routine use, and
ordinary chat remain unverified for this build.

For a private replay, follow [the benchmark instructions](search.md#reproduce-a-local-evaluation).
Keep personal metadata and labeled prompts out of source control.
