# SkillBridge v1.0 readiness audit

18 December 2026 · [v0.7.0](https://github.com/Thanapat-Tae/skillbridge/releases/tag/v0.7.0) · Baseline only

**Proceed to contract review. Hold the stable 1.0 release.** The released server
passed the checks below. No candidate has been frozen. This audit did not
independently certify the code, exercise ordinary use over days, or measure
model decisions on unseen prompts.

## Evidence and open decisions

| Area | Evidence | Decision |
| --- | --- | --- |
| Supported test matrix | [Release commit CI](https://github.com/Thanapat-Tae/skillbridge/actions/runs/50318497075) passed on Windows and Ubuntu with Python 3.11 and 3.13. | Repeat for the frozen candidate. |
| File boundaries and invocation | [Authorization](../tests/test_catalog_authorization.py), [server](../tests/test_server.py), [inspection](../tests/test_inspection.py), [adversarial](../tests/test_adversarial.py) and [search](../tests/test_search.py) suites passed on applicable platforms. No unexpected access or policy escape observed in these checks. | Keep the documented [trust boundary](security.md). An exact name is accessible by design. |
| Compatibility | [Differential probe](../benchmarks/audit_contract.py) matched four input/output schemas and 612 responses on each OS against v0.4.0. | Retain all four contracts. Include search and its fallback semantics in 1.x. |
| Windows management | The v0.7.0 archive passed clean setup, v0.6.0 upgrade, and rollback during release. The fresh Windows suite exercised failed activation and recovery. [Live RC1 evidence](verification-v0.7.0rc1.md) covers restart, directed normal chat, and rollback. | No automatic profile changes. A four-to-five tool refresh was not part of that same-schema trial. |
| Reliability | Both operating systems completed 1,000 sequential and 100 overlapping calls. Each recovered in 20 of 20 fresh sessions after a confirmed incomplete response. | This demonstrates recovery on a subsequent connection. In-flight replay and sustained stability remain unproven. |
| Review and defects | No critical or high-severity failure was reproduced by this test set. | Independent review, blocker triage, 7–14 days of candidate use, release notes, and owner approval remain open. |

## What to freeze

All five tools must stay read-only. Preserve exact-name loading, permitted
relative reference reads, bounded inspection, and the default list response.
Compact listing and search must omit manual and agent-restricted skills.
The legacy full list can include agent-restricted names. Only use it to
expand eligible names. Preserve deterministic root precedence, preview
bounds, explicit errors and fresh policy checks.

Include [search](search.md) explicitly. Propose a query of 1–512 characters
with nonblank content, limit 1–20 with default 5, and the existing five
result fields. Up to five errors are returned with their total count.
Keep the fallback flag advisory. Decide whether ranking weights can change
within 1.x. Pin representative input/output schemas and behavioral fixtures
in CI before declaring the contract frozen. Current tests include a
comparison with v0.4.0 in this audit, but CI does not run the two-version
probe. Watch the SDK integration in [create_server](../src/skillbridge/__main__.py),
which accesses private tool metadata to reject extra fields.

## Results

**Phase 3 correction.** The wheel runs below used an installed package in
the pytest parent, but some child processes were configured to prefer
checkout source. Treat these historical counts as mixed. The later
[independent review](independent-review-v1.md) repeated the tests with
source absent and corrected child selection. The two-version comparator
already isolated both interpreters.

See the [aggregate evidence](audit-v1.0.0-baseline.json) for versions,
hashes, timings, resident memory, response sizes and counts. All new server
probes ran locally using temporary synthetic libraries.

- Windows 3.13 source passed 255 with four platform skips. Windows 3.11
  installed wheel passed 247 with the same four skips and eight installer
  cases excluded. MCP 1.26.0 and AnyIO 4.5.0 were pinned for that run.
  The five input/output schemas and read-only flags matched the MCP 1.30.0
  environment. These two combinations do not cover all dependency versions.
- Linux 3.12 installed wheel passed 214 with 11 platform skips. Windows
  skips covered FIFO, POSIX search-only directory and filename cases.
  Linux skipped Windows delete sharing, junction and CMD cases.
  Pydantic Settings warned about a lifespan field on Linux and in the
  lower-bound run. Linux also reported an AnyIO pytest deprecation.
- On each platform the 612 comparisons comprised 6 lists, 203 loads,
  201 inspections and 202 reference reads. These include explicit access,
  missing resources, policy changes and malformed metadata. Search was
  checked separately because v0.4.0 predates it. The Linux comparator used
  the v0.4.0 module files from the tag in an isolated interpreter. On
  Windows installed modules were compared with both tags.
- A direct read sent behind a 200-skill compact listing finished first in
  20 of 20 pairs per OS. Fresh-session recovery p95 was 1,103 ms on Windows
  and 583 ms on Linux. Timing starts with a new process and excludes failure
  detection. A single workload cannot establish a memory trend over days.

| Generated / eligible | Full JSON bytes | Compact JSON bytes | Saved | Windows median ms, full / compact | Linux median ms, full / compact |
| --- | ---: | ---: | ---: | ---: | ---: |
| 200 / 190 | 29,919 | 23,014 | 23.1% | 111 / 140 | 51 / 65 |
| 1,000 / 950 | 149,915 | 114,974 | 23.3% | 515 / 710 | 249 / 375 |
| 5,000 / 4,750 | 753,714 | 574,774 | 23.7% | 2,384 / 3,377 | 1,154 / 2,034 |

The proposed 60% reduction misses on the [standard generator](../benchmarks/bench_server.py).
All eligible names matched with zero metadata errors. Full ran first.
Windows used 10 repeat calls and Linux 20, after the first listing. Other
test work overlapped some timings. Compact also checks agent policy.
The timing comparison does not isolate the cost of any individual step.

For 190 names, empty preview strings already cost 7,434 bytes. A 60% cut
would leave about 24 UTF-8 bytes per preview on average. Shortening the
previews risks losing distinguishing information. One exact-name search
returned 684 bytes. One ambiguous search plus compact fallback returned
23,697 bytes. These are illustrative structured JSON sizes. They do not
measure model tokens, billing, or success on natural-language tasks.

Keep the 80-code-point ceiling pending a blinded selection evaluation.
Freeze a new 100-prompt set and scoring key before running it. Include
ambiguous prompts, negative cases, and policy restrictions. Record the
first decision including abstentions, fallback frequency, bytes for the
whole discovery sequence and incorrect loads. Count a policy breach as a
release blocker regardless of accuracy. [Earlier retrieval results](verification-v0.5.1.md)
are regression evidence only.

## Reproduction

Use isolated interpreters with the same MCP and PyYAML versions within
each comparison. Install dev and bench extras for the harness. Run from
the project root, with the paths below replaced by trusted interpreters.
The scripts write aggregate output to stdout and clean up temporary fixtures.

```sh
python -m pytest -q -ra
python benchmarks/audit_contract.py /path/to/legacy/python /path/to/current/python
python benchmarks/audit_reliability.py stress
python benchmarks/audit_reliability.py recovery --repeats 20
python benchmarks/audit_reliability.py queue --sizes 200 --repeats 20
python benchmarks/audit_reliability.py scale --sizes 200 1000 5000 --repeats 20
```

For a wheel run, install the wheel and test dependencies into a disposable
environment. With the Phase 3 test helper, use
`python -I -B -m pytest -ra -o pythonpath=`. For a wheel-only suite omit
source-building Windows installer tests with
`--ignore=tests/test_windows_installer.py` and run them in the source suite.
When testing interruption recovery, compare `incomplete_frames` with
`fresh_sessions`. A mixed run includes clean restarts in its timing
distribution and cannot establish a percentile for interrupted trials alone.
