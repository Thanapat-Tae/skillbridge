# SkillBridge 0.5.0 verification

December 18, 2026. Base tag `v0.4.0`.

## Connected checks

After an initial connection failure, the isolated ChatGPT trial completed
with a separate test tunnel. All five tools were discovered. Compact and
full results matched v0.4.0, as did sample inspection, loading and
reference reads. An ordinary ChatGPT conversation returned the expected
top result in a directed search. These tests explicitly selected the plugin.

Two overlapping searches initially encountered an initialization error.
Both succeeded on retry. In a separate loopback simulation, the installed
tunnel client could reject requests during a repeated MCP handshake with
both SkillBridge versions. The original live requests were not traced, so
their exact ordering remains unknown.

With OpenAI tunnel-client 0.0.21 and its optional automatic initialization
notification enabled, 51 live tool calls passed, including 46 searches in
23 overlapping pairs. During rollout one catalog request timed out at
startup and succeeded on retry. A subsequent check passed eight searches
in four overlapping pairs. These are bounded checks of one setup.
See [upgrade and rollback](release-notes-v0.5.0.md#upgrade-and-rollback).

## Local evaluation

## Compatibility

| Check | Result |
| --- | --- |
| Windows baseline, Python 3.13 | 208 passed, 4 skips |
| Windows revised candidate, Python 3.13 | 220 passed, 4 skips |
| Linux source tests, Python 3.12 | 181 passed, 9 skips, 2 dependency warnings |
| Installed candidate wheel over local MCP stdio | Five tools with read-only annotations |
| Four preexisting tool input and output schemas | Identical to v0.4.0 |
| Compact and full catalogs using the same roots | Identical to v0.4.0 |
| Exact-name ranking on an eligible catalog snapshot | All 205 names ranked first without a fallback hint |

One prior metadata error remained in both catalogs. Tests cover manual-only
entries, policy changes between calls, invalid metadata, root shadowing,
hard links, Unicode, strict arguments, bounded output and matches beyond
preview text. The revision adds synthetic cases for word pairs, acronym
plurals, tie breaking, vocabulary, numeric matches and sparse coverage.

## Retrieval

Each positive query had one expected skill. Counts below describe inclusion
in a shortlist. A client still decides whether to use a skill. For the two
mixed sets, first and top-five counts cover positive queries only. Hint
counts include negative queries.

| Set | Expected skill | First | Within five | Hints | Misses with hint |
| --- | ---: | ---: | ---: | ---: | ---: |
| Development | 28 | 21 | 26 | 14/28 | 2/2 |
| Original holdout | 40 | 34 | 38 | 20/40 | 2/2 |
| Historical full prompts | 79 | 60 | 76 | 58/92 | 3/3 |
| Fresh short queries | 32 | 30 | 32 | 25/40 | No misses |

The development set used a single snapshot. The other three sets ran
against the installed wheel over stdio. Each mixed set also checked
catalog stability, unique names and exact preview parity with compact
discovery. The original holdout and historical prompts informed the
revision. They are regression tests now. The fresh short queries were
written by the implementer after the revision, before scoring, and overlap
in topics with earlier cases. These are local English tests. They cannot
establish live client behavior or general accuracy.

On historical prompts the first build put 72 of 79 expected skills within
five and missed two without a hint. The revision retrieved 76 of 79 (96.2%).
The remaining misses involved questioning assumptions, diagnosing a slowdown
and deciding where a module boundary belongs. All three triggered fallback.
The short-query set had 32 of 32 top-five hits in both builds using the
same metadata snapshot. The first-choice count improved from 28 to 30.

All 21 no-skill queries triggered a hint. Of those, 19 still returned at
least one candidate. A fallback hint cannot guarantee correct selection
or abstention. Do not automatically load the first result. For a clearly
unrelated task the client should skip discovery entirely.

## Estimated response size

The compact catalog occupied 24,640 minified JSON characters. The estimate
adds one compact response for each hint, including no-skill cases.

| Set | Mean search | Mean including fallback | Reduction vs compact |
| --- | ---: | ---: | ---: |
| Original holdout | 729 | 13,049 | 47.0% |
| Historical full prompts | 734 | 16,268 | 34.0% |
| Fresh short queries | 652 | 16,052 | 34.9% |

On historical full prompts, the fallback count rose from 39 to 58 of 92.
The first build's estimated reduction was 54.6%. The revision prioritizes
fewer missed skills without warnings. These estimates exclude messages,
protocol overhead, additional client requests and loading chosen skills.
They do not measure billed tokens or shrink native startup catalogs.

## Timing

Hyperfine on Windows measured one process startup and one in-process MCP
call per sample. Each command had one warmup and six measured runs.
Search used a single representative query.

| Command | Mean | Standard deviation |
| --- | ---: | ---: |
| Compact catalog | 1.229 s | 0.206 s |
| Search | 1.138 s | 0.125 s |

Machine load varied. No persistent-session speed improvement is claimed.
See [Reproduce a local evaluation](search.md#reproduce-a-local-evaluation).
Private prompts, catalog data and machine settings are excluded from the patch.
