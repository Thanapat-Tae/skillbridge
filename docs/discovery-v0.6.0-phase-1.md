# SkillBridge v0.6.0 Phase 1 — responsive discovery

December 18, 2026 · Local candidate based on the [Phase 0 audit](audit-v0.6.0-phase-0.md).
The package still identifies as 0.5.1 until release preparation.

## Decision

Keep the scheduling change for the next candidate. A known skill can load
while a catalog scan is in progress. Continue measuring first access and scan
duration separately. These results do not establish why earlier ChatGPT
connections timed out.

## What changed

The synchronous FastMCP handlers previously occupied the event loop for
the entire scan. Full listing, compact listing and search now share a single
AnyIO worker permit per server. Discovery requests still wait for each other.
Exact loads, reference reads and inspection retain their existing handlers.
These handlers and response encoding can still occupy the event loop.

AnyIO is now a direct dependency because the handlers use its capacity
limiter, worker pool and cancellation checkpoint. Both tested MCP versions
already require AnyIO 4.5 or later. No cache or authorization shortcut was
added. On each platform all five tool definitions compared equal to the
baseline. Clients must correlate overlapping responses by request ID.

An initial worker implementation could return a second response after the
MCP session acknowledged cancellation. A regression test reproduced the
failure. The worker finishes under its permit, then the handler checks for
cancellation before returning or propagating an error. This keeps the
session usable. Cancellation does not stop an in-progress filesystem read.

## Measurements

The table shows median local stdio times in milliseconds. Each run used
200 synthetic skills, 190 eligible, one warm-up and 20 pairs. The baseline
was rerun on the same machines. Queued timing starts just before submitting
a compact list immediately followed by an exact load.

| Metric | Windows baseline | Windows candidate | Linux baseline | Linux candidate |
| --- | ---: | ---: | ---: | ---: |
| Load alone | 1.67 | 1.99 | 1.41 | 1.66 |
| Load behind scan | 204.60 | 2.81 | 100.41 | 3.23 |
| Load behind scan, p95 | 228.95 | 3.43 | 111.06 | 4.84 |
| Concurrent compact list | 203.59 | 222.99 | 99.81 | 98.22 |
| Load completed first | 0/20 | 20/20 | 0/20 | 20/20 |

The change reduces waiting during overlapping requests. A single load was
slightly slower in these samples. A separate comparison used the same
generated root and eight fresh processes in baseline, candidate, candidate,
baseline, candidate, baseline, baseline, candidate order. Each process did
one warm-up and six timed compact lists without competing loads. For the
24 samples per version, Windows medians were 226.17 and 223.29 ms and Linux
medians were 107.76 and 111.53 ms, respectively. The short runs include
system noise. There is no demonstrated general scan speedup.

The in-process profiler measured ten calls after a warm-up. Before the
change, a Windows compact list spent a median 87.74 ms checking paths,
30.31 ms reading manifests, 30.77 ms parsing metadata and 54.34 ms checking
policy. Result conversion and JSON encoding each took under 0.3 ms. A
callback queued just before the scan waited 206.97 ms on the baseline and
0.06 ms on the candidate. That callback measures the first opportunity to
yield. The stdio benchmark measures end-to-end load time. Both listing modes and search moved off
the event loop on both platforms. The profiler adds timing overhead.

## Verification

| Check | Windows | Linux |
| --- | ---: | ---: |
| Tests passed / platform skips | 236 / 4 | 197 / 9 |
| Sequential mixed requests | 1,000/1,000 | 1,000/1,000 |
| Ten batches of ten submitted requests | 100/100 | 100/100 |
| Fresh sessions after interrupting a reference reply | 20/20 | 20/20 |
| Cancel running and waiting scans, then load, search and list | 3/3 | 3/3 |

Linux emitted two dependency warnings. See the Phase 0 report for platform
details and method. Four new tests cover a paused full list, compact list,
search and cancellation. They check overlapping exact reads, traversal
rejection, a policy change during a scan, serialization of discovery and
correct replies after cancellation.

The Windows tunnel client passed a local handshake simulation and three
worker replacements with an explicit fresh handshake. The separate live
test used a dedicated test tunnel, short-lived credential and synthetic
root. The corrected worker answered all five tools through ChatGPT Work
Mode, then answered all five again after forced worker termination. The
tunnel process stayed alive and the worker process changed. The compact
catalog had 198 expected names out of 200. Legacy listing had 199, as
expected for a manifest-only filter. Inspection reported the policy-only
restriction correctly. No production process was restarted.

This checks recovery on subsequent calls. It does not guarantee delivery
of an interrupted request, recovery after losing the entire tunnel client,
normal-chat performance or a particular network latency.

## Reproduction

Use the development and benchmark extras from this checkout. Compare with
the same profiler and the v0.5.1 server source. The measurements above use
the Phase 0 Python and MCP versions. The local stdio commands are below.

```sh
python -m pytest -q -ra
python benchmarks/profile_discovery.py --count 200 --repeats 10
python benchmarks/audit_reliability.py queue --sizes 200 --repeats 20
python benchmarks/audit_reliability.py stress
python benchmarks/audit_reliability.py recovery --repeats 20
```

The phase-specific tunnel launcher and auxiliary measurement scripts stay
outside the package. Candidate source SHA-256 using the audit convention
is `8ac0becbf0dbb3edc6705d763c653a1f5c4e7aa046f6d255fd0b153ad9a9618b`.
