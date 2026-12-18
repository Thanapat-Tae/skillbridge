# SkillBridge v0.6.0 Phase 2 — catalog scan performance

December 18, 2026 · Local source candidate compared with Phase 1 at `d854ead`.

## Decision

Keep bounded Windows scans and the optional fast parser for simple headers.
Leave production and the release version unchanged until release checks.

Windows uses up to four threads for catalogs with at least 32 candidate
names. Each thread processes a contiguous slice using the existing root
precedence, path checks, manifest reads and policy checks. The coordinator
merges the slices in name order. There are at most four submitted jobs per
scan. Phase 1 still allows one scan at a time per server. Smaller catalogs
and other platforms stay sequential. No results are cached.

Four-way concurrency was slower in the exploratory Linux trial. On Windows
the median first scan for 200 simple fixtures was 559 ms with one thread,
302 ms with two and 188 ms with four. These initial trials measured the
scan in process. The end-to-end measurements below use the final candidate.

A trial with the C loader on every manifest changed how a manual-only
boolean was represented. The final code limits that loader to two plain
ASCII fields in a fixed order, name and description. Both paths validate
the resulting nodes. Additional fields, quotes, aliases, non-ASCII text and
multiline values keep the existing parser. Optional agent policies always
use the existing parser. If LibYAML is unavailable, everything uses the
portable parser. No extra dependency is required.

## Results

Median local stdio time in milliseconds, Phase 1 → Phase 2. First means
the first compact list against a newly generated library in an initialized
process. Repeat and search run afterwards. Each comparison checks the full
tool response against the baseline, including both text and structured data.

| Platform and library | First compact list | Repeat compact list | Search | Full list |
| --- | ---: | ---: | ---: | ---: |
| Windows, 200 standard | 584.26 → 188.67 | 230.91 → 138.39 | 217.21 → 138.54 | 160.10 → 101.06 |
| Windows, 200 mixed | 602.85 → 212.86 | 235.18 → 160.40 | 229.98 → 159.37 | 164.92 → 112.35 |
| Windows, 1,000 standard | 4,306.91 → 1,000.96 | 1,078.36 → 682.42 | 1,102.49 → 655.93 | 830.71 → 485.15 |
| Linux, 200 standard | 104.93 → 71.29 | 93.29 → 66.14 | 93.28 → 66.96 | 69.94 → 50.77 |
| Linux, 200 mixed | 98.42 → 92.26 | 99.60 → 85.78 | 96.43 → 87.32 | 73.06 → 59.36 |
| Linux, 1,000 standard | 417.46 → 307.10 | 413.90 → 286.23 | 419.12 → 300.19 | 364.54 → 204.54 |

The 200-skill runs used four fresh processes per version, alternating which
version ran first. Each process made three repeated compact lists and three
searches. The standard Windows run was repeated after the test suite finished.
The earlier, partly overlapping run gave 627.43 → 202.83 ms for first access.
The Linux mixed row uses eight rounds of five repeats after four rounds
showed 106.17 → 110.97 ms for first access and 93.58 → 97.63 ms for search.
The smaller gains on this workload may be within normal variation.

Standard fixtures mark every twentieth skill manual-only. Mixed fixtures
also give alternating eligible skills folded descriptions and every fourth
eligible skill a policy file, alternating deny and allow. Windows peak
worker memory for the mixed workload was 61.71 → 62.56 MiB. For 1,000 skills
there were only two fresh processes per version and a single repeat each.
Windows first calls ranged from 3,226 to 5,388 ms before and 977 to 1,025 ms
after. Treat this as a scale check. No OS caches were flushed.

## Safety and reliability

- Windows passed 239 tests with four platform skips. Linux passed 200 with
  nine skips and two dependency warnings. Forced concurrency and portable
  parser checks were also run on the authorization, search and scan tests.
- The parallel test synchronizes four workers, checks hard links and broken
  shadowing entries, compares ordered results with serial scans and changes
  an invocation policy between requests.
- A separate synthetic comparison of all five tools on 120 skills matched
  all 368 baseline responses per platform. The existing Windows comparison
  also matched 596 responses with zero detected leaks.
- Both platforms passed 1,000 sequential and 100 overlapping mixed requests,
  20 fresh sessions after interrupted replies, and three rounds cancelling
  a running and queued scan followed by successful reads and discovery.
  The mixed stress suite uses 20 skills. The queue and cancellation trials
  exercise the larger 200-skill case.
- Exact loads submitted behind compact listing finished first in all 20
  pairs per platform. Median load time was 3.15 ms on Windows and 3.59 ms
  on Linux. Phase 1 recorded 2.81 and 3.23 ms respectively.
- The Windows tunnel client reinitialized after three test worker exits
  against a local simulator. These are local results. Phase 2 has not run through
  ChatGPT or the production catalog. They do not establish connector
  startup latency, billed tokens or performance for every library.

## Reproduction

Install the development and benchmark extras described in the Phase 1 report.
Point `BASE` to a separate checkout of `d854ead`. Run the commands from the
candidate checkout with the same interpreter on both sides.

```sh
python -m pytest -q -ra
python benchmarks/compare_scans.py --baseline "$BASE"
python benchmarks/compare_scans.py --baseline "$BASE" --mixed
python benchmarks/compare_scans.py --baseline "$BASE" --mixed --rounds 8 --repeats 5
python benchmarks/compare_scans.py --baseline "$BASE" --count 1000 --rounds 2 --repeats 1
python benchmarks/audit_reliability.py queue --repeats 20
python benchmarks/audit_reliability.py stress
python benchmarks/audit_reliability.py recovery --repeats 20
python benchmarks/profile_discovery.py
```

The profiler sums phase timings across threads. They can overlap and
exceed elapsed time. The total records wall time. The candidate's normalized
source SHA-256 is `9e482043d86718b9f7854e1b2e4160e99d576698008b686ca8bb850c09d6d826`.
