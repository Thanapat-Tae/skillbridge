# Phase 2.1 · What belongs in the first 80 characters?

18 December 2026 · [Frozen protocol](preview-v1-protocol.md) at `0a99ffc` · SkillBridge v0.7.0

**Put the deciding detail first when two skills look alike.** All three
readers using the revised descriptions met the 95/100 first-decision target
on this synthetic set. Leave the server's prefix rule and fallback intact.

## How to apply the result

Use the opening sentence to name the audience, input type, direction or
exclusion that separates neighboring skills. Keep the rule meaningful even
if the next sentence is cut off. For example, two travel expense skills
originally showed the same preview.

> Check itemized travel reimbursement claims against the supplied company rules a…

Moving their existing second sentences to the front gave these two previews.

| Skill | Revised preview |
| --- | --- |
| `expense-check` | Handle international trips only. Check itemized travel reimbursement claims aga… |
| `expense-review` | Handle domestic trips only. Check itemized travel reimbursement claims against … |

For skills you maintain, check the compact result, then try a positive and
a near-miss query for each skill. Inspect the order as well as the previews.
Keep full descriptions available when uncertain. Use actual invocation policy
for manual-only behavior. Wording alone cannot enforce a restriction.

## Results on the new fixture

| Condition | First correct / 100 | Full expansions | Compact lookups after search | Discovery bytes |
| --- | ---: | ---: | ---: | ---: |
| Compact, original | 78 | 22 | — | 567,632 |
| Compact, scope first | 100 | 0 | — | 433,344 |
| Search 1, original | 76 | 24 | 88 | 585,772 |
| Search 2, original | 78 | 22 | 86 | 564,536 |
| Search 1, scope first | 100 | 0 | 77 | 389,622 |
| Search 2, scope first | 100 | 0 | 77 | 389,622 |

- Each row represents a different blinded reader. Every first-pass miss was
  a deferral. All six reached 100/100 after expansion. Each had 20 correct
  final abstentions, four valid explicit requests and 80 successful synthetic
  loads on replay. No incorrect load or restricted automatic choice occurred.
- The original readers all deferred ten clear and twelve overlapping tasks.
  One also deferred grading a student's work and transcribing a podcast.
  The descriptions of the grading and audio tools themselves were unchanged.
  Reader variation can contribute to the differences.
- The five duplicated preview pairs concerned release audiences, travel
  jurisdictions, book formats, plant locations and volunteer experience.
  The variant eliminated all five duplicates. In both conditions, 36 skills
  were eligible out of 41, with two manual, two restricted and one uncertain
  entry excluded. The 80-code-point ceiling and trailing ellipsis stayed fixed.
- On 76 automatic positives the expected name ranked first 48 times and
  appeared in the top five 68 times. All eight top-five misses were flagged.
  Both catalogs gave the same order and the same 77 fallback hints or empty
  results across 96 searches. Four explicit requests bypassed discovery.
  The extra compact lookups came from readers asking for more information.
- Compact and full responses stayed at 4,514 and 6,104 bytes respectively.
  The 96 search responses totaled 42,044 bytes in both conditions.
  Reconstructed discovery traffic fell 23.7% in compact mode and 31.0–33.5%
  in search mode because readers requested fewer follow-up lists. These are
  minified structured UTF-8 bytes, excluding transport, prompts and loads.
  No token usage or billing was measured.

## Why this stays an authoring recommendation

In the [older regression set](selection-v1-results.md), four duplicated
pairs became distinct. Top-five hits stayed at 67/76 and fallback stayed at
73/96. But top-one hits fell from 42 to 41. For task 092, moving a sentence
joined “time” to “Convert” across a period. The new phrase matched the
query in the wrong direction of a time conversion. The expected skill
moved from first to second. This is a reason to test both directions before
changing source text. The earlier model ballots were not re-scored as new
predictions on changed previews.

The independent fixture author was asked to include five pairs with long
shared openings and short distinguishing second sentences. That design
isolates this problem and favors the proposed intervention. Each reader
worked through one shuffled batch with a shared preview dictionary.
Shortlist scope was enforced for choices, though seeing the dictionary
could influence judgments. Readers came from the same model family.
The results do not estimate the prevalence of this pattern, predict live
chat performance or justify rewriting third-party descriptions automatically.

## Reproduction

Install the same [v0.7.0 wheel](https://github.com/Thanapat-Tae/skillbridge/releases/tag/v0.7.0)
in an isolated environment. The [experiment](../benchmarks/preview_v1.py)
uses temporary synthetic skill trees only. The [new key](../tests/preview_v1.txt)
and [six ballots](../tests/preview_v1_votes.txt) are now regression material.

```sh
python -I -B benchmarks/preview_v1.py --regression
python -I -B benchmarks/preview_v1.py --prepare packets
python -I -B benchmarks/preview_v1.py --score tests/preview_v1_votes.txt
python -m pytest -q tests/test_preview_v1.py tests/test_selection_v1.py
```

The first command compares retrieval on the old fixture. The second emits
the new packets. The third replays recorded choices without invoking a
model. A leading question mark in the ballot preserves a deferral followed
by the second choice. A dash denotes abstention. First-ballot checksums
matched before and after expansion.

Scoring on Linux Python 3.12.16 with MCP 1.29.0 and Windows Python 3.11.18
with MCP 1.26.0 produced identical LF-normalized JSON. Its SHA-256 was
`c9dd6eb46a73a34e8a5905b3818e123a78da480c72416e009245e943a499dc68`.
The original Phase 2 scoring output still matches its published digest.
