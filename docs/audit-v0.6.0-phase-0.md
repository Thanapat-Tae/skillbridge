# SkillBridge v0.6.0 planning audit

December 18, 2026 · Phase 0 · Baseline [v0.5.1](https://github.com/Thanapat-Tae/skillbridge/commit/7201783bfd2961c066ad2644bcf658992f1ea699)

## Decision

Proceed to an isolated experiment on catalog latency. Preserve all five tool
contracts and the existing authorization checks. No server changes are part
of this audit. The local measurements do not establish the cause of earlier
ChatGPT startup timeouts.

On Windows with 200 generated skills, a direct load took 1.75 ms at the
median. Submitting the same load immediately after a compact listing raised
the median to 211.40 ms. The listing completed first in all 20 pairs.
A small request can spend most of its time waiting behind a catalog scan.

## Safety and recovery

| Check | Windows | Linux |
| --- | ---: | ---: |
| Release tests passed / skipped | 229 / 4 | 190 / 9 |
| Added same-session recovery tests | 3 / 3 | 3 / 3 |
| Sequential requests checked | 1,000 / 1,000 | 1,000 / 1,000 |
| Ten batches of ten in-flight requests | 100 / 100 | 100 / 100 |
| Interrupted responses confirmed incomplete | 20 / 20 | 20 / 20 |
| Fresh sessions that listed and loaded correctly | 20 / 20 | 20 / 20 |
| Fresh session median / p95, ms | 694.42 / 766.26 | 454.32 / 526.09 |
| Worker RSS before / after 1,000 calls, MiB | 58.46 / 60.85 | 48.53 / 50.01 |
| Peak resident memory during mixed workload, MiB | 61.11 | 50.71 |

The [safety rules](../AGENTS.md) were checked against synthetic coverage.

- [Authorization](../tests/test_catalog_authorization.py) and [file boundaries](../tests/test_adversarial.py) exercise root changes, links, Windows reparse points, policy lookup failures, directory replacement and inventory limits.
- [Server tests](../tests/test_server.py) cover the five read-only tools, invalid paths, Windows device names, UNC paths, alternate streams, metadata errors, exact size limits and one byte over. [Search](../tests/test_search.py) and [inspection](../tests/test_inspection.py) check policy filtering and bounded metadata. No unexpected access was observed within these tests.
- The legacy full catalog filters manifest flags. Compact listing and search also apply agent policy. Only the latter two should drive automatic discovery. Explicit loading stays available by design.
- [New tests](../tests/test_recovery.py) verify recovery in the same session after a root goes offline and returns, an agent policy becomes malformed then valid, and concurrent good and oversized requests are followed by a repaired file. No restart was needed.
- The mixed workload cycles through all five tools on 20 synthetic skills plus a malformed and an oversized entry. It checks response IDs, unique reference contents, error names and eligible results. Ten in flight means ten requests were submitted before waiting for replies. It makes no claim about parallel execution.
- The recovery probe checks the response ID and a unique marker from a 256 KiB reference before terminating its own local worker. It counts incomplete frames and then starts a fresh server. Timings include process startup, initialization, compact listing and exact load. They exclude failure detection and shutdown. An external supervisor would have to restart the worker. No production tunnel, personal catalog or credential was used.
- Independent review prompted stronger response matching, distinct references and bounded cleanup. The revised mixed and interruption runs are reported here. A separate simulated initialization failure left zero observed test processes on either platform. Sustained memory behavior over days and live tunnel recovery remain open.

Windows skips cover POSIX-only operations or names. Linux skips cover Windows
delete sharing, junctions and installer scripts. Linux also reported two
dependency warnings. An early Linux staging attempt omitted a benchmark
helper. After restoring the released file, the complete baseline and
expanded suites passed.

## Scale measurements

Fresh worker for each row. Startup ends after MCP initialization. The first
listing is timed separately. Median and nearest-rank p95 use 20 further calls
and include local stdio, framing and client JSON decoding. Peak memory covers
the server worker. JSON bytes measure minified UTF-8 structured content.
Wire bytes are the largest complete JSON-RPC reply, including the text copy.
The table reports a single run per size and mode. Other workloads can affect
timing, and runs are not a comparison of operating systems.

| Platform | Created | Eligible | Mode | Startup ms | First ms | Median ms | p95 ms | Peak MiB | JSON bytes | Wire bytes |
| --- | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Windows | 200 | 190 | Full | 718.86 | 1185.82 | 204.63 | 213.68 | 61.5 | 29919 | 67191 |
| Windows | 200 | 190 | Compact | 729.06 | 272.76 | 272.89 | 279.57 | 61.84 | 23014 | 53381 |
| Windows | 1000 | 950 | Full | 705.95 | 5227.29 | 774.23 | 848.21 | 63.28 | 149915 | 336063 |
| Windows | 1000 | 950 | Compact | 650.2 | 1076.86 | 1059.21 | 1133.78 | 64.5 | 114974 | 266181 |
| Windows | 5000 | 4750 | Full | 677.93 | 27888.63 | 3887.99 | 4770.35 | 76.37 | 753714 | 1688061 |
| Windows | 5000 | 4750 | Compact | 654.02 | 5177.58 | 5173.5 | 5294.65 | 78.98 | 574774 | 1330181 |
| Linux | 200 | 190 | Full | 579.34 | 82.45 | 83.63 | 100.48 | 49.38 | 29919 | 67190 |
| Linux | 200 | 190 | Compact | 559.95 | 112.13 | 100.51 | 109.34 | 49.55 | 23014 | 53380 |
| Linux | 1000 | 950 | Full | 685.9 | 408.35 | 390.11 | 415.59 | 53.62 | 149915 | 336062 |
| Linux | 1000 | 950 | Compact | 447.5 | 505.07 | 494.17 | 534.53 | 54.01 | 114974 | 266180 |
| Linux | 5000 | 4750 | Full | 583.99 | 2170.67 | 2041.44 | 2245.13 | 66.9 | 753714 | 1688060 |
| Linux | 5000 | 4750 | Compact | 499.72 | 2800.07 | 2461.03 | 2942.44 | 70.32 | 574774 | 1330180 |

The [fixture generator](../benchmarks/bench_server.py) marks every twentieth
skill manual-only. All catalog calls returned exactly the expected names
with no metadata errors. The descriptions are relatively short. Compact
JSON shrank by about 23% here. Different descriptions can give different
savings. These byte counts cannot establish billed token savings.

Full mode went first on each new library, so the 27.89 s first Windows
listing at 5,000 skills is a warning about initial latency. Comparing it
directly with the 5.18 s compact call would confound mode and order.

### First access and waiting behind a listing

Four additional trials on new 200-skill libraries alternated the initial
mode in full, compact, compact, full order. Each mode used a new process.
No OS cache was flushed. The Windows full-first calls took 913 and 483 ms,
against repeat medians of 158 and 157 ms. Compact-first calls took 526 and
536 ms, against repeat medians of 221 and 207 ms. With the other mode already
run, first calls took 161–238 ms. The initial delay followed the first scan
in both modes. The test does not identify the filesystem or runtime cause.

| 200 skills, 20 pairs | Median load alone | Median compact scan | Median load behind scan | Queued load p95 | Load first |
| --- | ---: | ---: | ---: | ---: | ---: |
| Windows | 1.75 ms | 210.47 ms | 211.40 ms | 234.89 ms | 0 / 20 |
| Linux | 1.44 ms | 98.42 ms | 98.76 ms | 118.23 ms | 0 / 20 |

These measurements reflect when the client receives and decodes each reply.
They cannot distinguish server scheduling from pipe and client overhead.

## Next experiments

1. Measure time spent checking paths, reading manifests, parsing metadata, checking policy and serializing results. Compare a direct load before and after a listing with identical fixtures and dependencies.
2. Test a bounded scheduling change in isolation only if server-side blocking is confirmed. Recheck authorization after policy changes and directory replacement. Reject any change that weakens filtering, leaks paths or breaks ordering.
3. Separately trace first contact, successful polling, MCP initialization and first tool result through the isolated test tunnel. Verify recovery after interruption without changing production. Keep the local and connected results separate.

## Reproduction

Use the same baseline source with the audit additions. Windows used Python
3.13.18, MCP 1.30.0 and PyYAML 6.0.5. Linux used Python 3.12.16, MCP 1.29.0
and PyYAML 6.0.3. Both used psutil 7.2.2. The source digest covers sorted
module filenames and LF-normalized contents of the six Python modules.

```text
3fa083951da1904ac260b2bac6b0404592b4c4634454324ceb354599b89cb1a3
```

From the checkout in a disposable virtual environment with dev and bench
dependencies installed, run the following. The harness creates temporary
libraries under tests and reports aggregate results to stdout. A scale
run can take several minutes.

```sh
python -m pytest -q -ra
python benchmarks/audit_reliability.py stress
python benchmarks/audit_reliability.py recovery --repeats 20
python benchmarks/audit_reliability.py scale --sizes 200 1000 5000 --repeats 20
python benchmarks/audit_reliability.py order --sizes 200
python benchmarks/audit_reliability.py queue --sizes 200 --repeats 20
```
