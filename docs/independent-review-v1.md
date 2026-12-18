# Phase 3 · Independent readiness review

18 December 2026 · Review input `7440e878ab02522e3cd98a42959c49897f42c0eb`
· Local fixes `b7c33fef55d69a29b82596bd917a69ef1f84a4eb`

**Proceed to preparing a release candidate. Keep stable publication on hold.**
The review found four medium issues and several smaller corrections.
No critical or high-severity issue remained in the reviewed scope.
This is a pre-candidate decision. The final versioned build still needs
its own release checks and owner approval.

## Scope and independence

Five fresh, context-isolated model reviewers covered the five-tool contract,
file and policy checks, reliability, Windows lifecycle and CI, and evaluation
methods. An additional fresh reviewer checked the integrated code changes.
These are independent model contexts from the same model family. No outside
human audit, formal assurance or third-party certification is claimed.

The 82-file review snapshot matched Git tree
`b86adf42ced78a3fd289476cb4c1d72e14f1d76d`.
The server code at that point matched v0.7.0. Reviewers used local source
and synthetic data. The coordinator verified Windows behavior separately
in disposable installations. No live connector or personal skill data was
needed. Production and its credentials were left alone.

## Confirmed findings

| Severity | Finding | Resolution and evidence |
| --- | --- | --- |
| Medium | An unavailable earlier root could switch an exact request to a later copy. Both folders were authorized, but the returned instructions could change silently. | [Root lookup](../src/skillbridge/library.py) now checks that the root is still a directory after a miss. [Recovery tests](../tests/test_recovery.py) cover losing the root between calls and during the final directory check, in-session recovery and valid lookup in a later root. |
| Medium | A multiply linked manifest could qualify a separate ordinary reference although the manifest itself was rejected for loading. | [File validation](../src/skillbridge/library.py) enforces a single link on the prerequisite too. The [stdio regression](../tests/test_server.py) now checks both cases. No unauthorized content read was demonstrated. |
| Medium | A healthy launcher pinned to a previous installation could pass a tool-only upgrade check. | The [managed launcher](../windows_runtime.py) compares its selected executable with the verified checker. The [check](../tests/check_install.py) requires confirmation before accepting a managed switch. A [Windows control](../tests/test_windows_installer.py) that previously returned success now fails the stale switch and verifies restoration. This check assumes a trusted installation. |
| Medium | A pytest parent could use the installed wheel while child servers preferred checkout code. | [Child processes](../tests/test_server.py) follow the parent's import source. Installed runs isolate the interpreter. [CI](../.github/workflows/ci.yml) now checks the installed contract before the source suite. Earlier counts are qualified in the [baseline](audit-v1.0.0-readiness.md). |
| Low | An unreadable companion was classified as invalid, and a nested inventory could read past the single overflow probe. | [Inspection checks](../tests/test_inspection.py) distinguish operational failure from bad encoding and verify no further descent after overflow. |
| Low | Missing inputs to the local search evaluator printed filesystem paths in tracebacks. | The [CLI](../benchmarks/evaluate_search.py) prints a fixed diagnostic on expected input and configuration errors. [Tests](../tests/test_evaluation_cli.py) exercise both missing files and missing roots. |

The listing tool description now explains the default policy filter.
Documentation clarifies preview length, validation error text and memory
limits. No sixth tool, new dependency or search-ranking adjustment was added.

## Evidence after corrections

The following runs used the same patched source or the same local test
wheel. Its version still reads 0.7.0. Never use it as the published v0.7.0
artifact. The local test wheel SHA-256 is
`c9bbe5d763858a2cb14bfc6208cf0477d449db2a1b44f805ef394d8d29418eac`.

| Environment | Run | Passed | Skipped |
| --- | --- | ---: | ---: |
| Windows, Python 3.13.18, MCP 1.30.0 | Full source, including Windows installation and rollback | 278 | 4 |
| Windows, Python 3.13.18, MCP 1.30.0 | Installed wheel, excluding eight source installer tests | 270 | 4 |
| Windows, Python 3.11.18, MCP 1.26.0, AnyIO 4.5.0 | Installed package, contract and recovery subset | 9 | 0 |
| Linux, Python 3.12.16, MCP 1.29.0 | Full source | 237 | 11 |
| Linux, Python 3.12.16, MCP 1.29.0 | Installed wheel | 237 | 11 |

Counts overlap. Windows skipped two FIFO cases, one search-only descriptor
case and a filename case. Linux skipped two Windows delete-sharing checks,
one junction check and eight CMD integration cases. Linux emitted the existing
AnyIO pytest and Pydantic Settings lifespan warnings.

- Before changing the helper, rerunning the original v0.7.0 wheel with the
  checkout source removed gave 230 passes on Linux and 263 on Windows
  Python 3.11, with the same platform skips and Windows installer exclusions.
- After fixing the outage case, an existing case-sensitive lookup regression
  failed on Linux. The correction preserves lookup past an earlier
  differently cased directory while stopping on an unavailable root.
- The [differential check](../benchmarks/audit_contract.py) matched all four
  legacy tool schemas and 612 responses against v0.4.0 on each OS.
  Five-tool installation smoke checks passed on both. Five Linux recovery
  probes confirmed incomplete responses and successful fresh sessions in
  all five. These probes do not establish service uptime or in-flight replay.
- The patched wheel reproduced both [Phase 2](selection-v1-results.md)
  and [Phase 2.1](preview-v1-results.md) synthetic score digests.
  Those runs replay recorded ballots. They provide no new model judgments.
  Shared preview dictionaries, keyed prompts and private labels limit what
  can be inferred from the [installed-catalog trial](live-selection-v1-results.md).
  Two live shortlist checks had supported the selection of a lower-ranked
  candidate. A client should still evaluate all relevant candidates.

## Remaining release gates

1. Record the candidate source commit and bump all package and test version
   references together. Build a uniquely versioned candidate and record hashes.
2. Run hosted Windows and Ubuntu CI on Python 3.11 and 3.13. Repeat local
   installation, rollback, compatibility and connector checks on the exact
   candidate, including a fresh normal chat. Review the delta from this audit.
3. Record failures and recovery during 7–14 days of ordinary candidate use
   without collecting private content. Triage defects, prepare release notes
   and obtain publication approval.

The changed CI workflow has only been exercised locally. No candidate was
tagged, pushed, released or activated during this review.
