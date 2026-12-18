# SkillBridge v1.0.0-rc.1 · Local verification

18 December 2026 · Python version string `1.0.0rc1`

Build commit `0a756e1f96d26d7e5c8bde97529999daad59f4a5`

Git tree `462caa381ce28fc256659b0f1dfe6c93025dc2bf`

The [Phase 3 review](independent-review-v1.md) ended at `d262949`.
The five-file candidate delta changes the version in package metadata,
the module and its regression test, plus the README and
[release notes](release-notes-v1.0.0rc1.md). No server logic, launchers,
dependencies or [contract snapshot](contract-v1.md) changed in this delta.
Build from the recorded commit. This evidence was added afterwards.

## Build identity

A clean Git archive with automatic line-ending conversion disabled supplied
the input to an offline Windows build using uv 0.13.8 and Hatchling.
The direct wheel matched the wheel built through the source distribution
byte for byte. Both artifacts retained these SHA-256 hashes on Linux.

```text
568e66f5f394c97c3d9d27077fa73711d0d28e446ba2a7ff13723e122522c01b  skillbridge-1.0.0rc1-py3-none-any.whl
7987578f31550038a528a2d188258193ffa9ec8d0e8702b2e3ae8a10fd2c0960  skillbridge-1.0.0rc1.tar.gz
```

All 85 tracked files matched the source distribution, whose sole additional
file was generated `PKG-INFO`. It matched wheel metadata. The wheel's
license, RECORD entries, file sizes and hashes were checked. All six Python
modules matched the tracked source and the installed Linux copy.

## Local test runs

| Environment | Source passed | Installed passed | Skipped per run |
| --- | ---: | ---: | ---: |
| Windows, Python 3.11.18, MCP 1.26.0, AnyIO 4.5.0 | 278 | 278 | 4 |
| Windows, Python 3.13.18, MCP 1.30.0 | 278 | 278 | 4 |
| Linux, Python 3.12.16, MCP 1.29.0 | 237 | 237 | 11 |

Counts overlap across runs. Windows ran the repository's CMD integration
tests in every full suite. Those tests build separate temporary installations.
Installed runs disabled pytest's source path. Both Windows interpreters also
passed dependency checks and the separate four-test installed package and
contract check. All three installed environments passed the five-tool smoke
check with a synthetic root.

Windows skipped two FIFO cases, a search-only directory descriptor and
filenames unsupported on Windows. Linux skipped Windows delete sharing
(two cases), a junction case and eight CMD tests. Linux reported two existing
dependency warnings from the AnyIO pytest plugin and Pydantic Settings.
The Windows 3.11 runs also reported the Pydantic Settings warning
about the unresolved lifespan annotation.

## Upgrade rehearsal

On an existing Windows host with cached dependencies, a fresh extraction of
the source distribution passed `install.cmd` and `check-install.cmd`.
A separate installation from v0.7.0 (`f91f7fc`) passed its baseline check.
With its environment intact and the candidate source in place, the launcher
passed `upgrade.cmd`, a new check, `rollback.cmd` and a final check.
The selected interpreter and installed package version followed
`0.7.0 → 1.0.0rc1 → 0.7.0`. The rollback point was consumed. Both fresh
and upgraded candidate installations matched the wheel's Python files.

The first rehearsal stopped before switching because the comparison harness
looked for generated `PKG-INFO` in Git. After separately validating it against
the wheel, the harness excluded it from the source overlay and repeated
the entire sequence in new folders. No package change was required.

## Behavior checks

- The [legacy check](../benchmarks/audit_contract.py) matched four schemas
  and all 612 v0.4.0 responses independently on Windows and Linux.
- The Linux comparison with the installed v0.7.0 release matched 637
  synthetic responses across all five tools. The only tool definition
  difference was the revised `list_skills` help text. Instructions matched.
  This sample does not cover every intentionally corrected edge case.
- [Source reliability probes](../benchmarks/audit_reliability.py) verified
  1,000 sequential calls and ten batches of ten overlapping calls on each
  OS. After a confirmed incomplete response, fresh sessions listed and
  loaded correctly in 5/5 Windows and 20/20 Linux trials. Interrupted
  requests still require a retry.
- Scoring the [selection](selection-v1-results.md) and
  [preview](preview-v1-results.md) ballots with the installed Linux wheel
  reproduced both prior score digests. This replays existing decisions.

## Remaining gates

Run the hosted Windows and Ubuntu matrix on Python 3.11 and 3.13.
Verify the isolated test connector in Work Mode and a fresh normal chat,
including reconnect and rollback. Confirm the active candidate before
starting 7–14 days of ordinary use. Record outcomes without private data,
triage any defects and obtain owner approval before publication.
Local checks used synthetic data. No production switchover or live
candidate trial is claimed.
