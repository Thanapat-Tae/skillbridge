# SkillBridge 0.6.0rc1 verification

December 18, 2026. The candidate passed local and isolated connector checks.
Production stayed on 0.5.1. This report records the exact build tested before
the report was added.

## Package identity

The release candidate came from commit `f744afd54567d620a56df1f9e3b2f3fe9de553c9`.
An offline build from the indexed source and a second build via the source
distribution produced identical wheels. The source archive matched all 52
tracked files plus generated package metadata. Both installed packages
passed wheel RECORD checks. Their six Python modules matched the corresponding
Git sources after normalizing line endings.

| Artifact | SHA-256 |
| --- | --- |
| skillbridge-0.6.0rc1-py3-none-any.whl | `52160bab0d875f0154ba996a7cc8dfc48c2a02119c923673e201b0d54ff42925` |
| skillbridge-0.6.0rc1.tar.gz | `c9fce1e53ffe869c720759fb946fcf4e2210c9fdd59844bad2c39e6d7e8f051c` |
| Verified 0.5.1 comparison wheel | `3584eac70fa2da14dd5e5182a570682550f44221be03cc7410697adb51001571` |

The reference tag was `v0.5.1` at `7201783bfd2961c066ad2644bcf658992f1ea699`.
An older local candidate with the same version label had different search
code. Verification rejected it before comparing responses. The production
modules matched the tag. The earlier build was never used for live testing
in this phase.

## Automated checks

| Environment | Passed | Skipped | Scope |
| --- | ---: | ---: | --- |
| Windows, Python 3.13.18, MCP 1.30.0 | 239 | 4 | Source suite, including six Windows installer checks |
| Windows, same interpreter and MCP versions | 233 | 4 | Installed wheel, excluding the source installer suite |
| Linux, Python 3.12.16, MCP 1.29.0 | 200 | 9 | Same wheel, separate virtual environment with host dependencies |

The installed test directories contained no source package. The Windows
source suite and wheel suite overlap. Skips reflect platform differences.
Linux emitted two dependency warnings from the AnyIO pytest integration and
Pydantic settings. Windows dependency checks passed.

## Compatibility with 0.5.1

On each platform, both installed versions ran as isolated stdio processes
against two synthetic roots. Instructions and all five read-only tool
definitions matched. Each platform returned 637 identical tool results.

| Tool | Responses compared per platform |
| --- | ---: |
| list_skills | 5 |
| search_skills | 13 |
| load_skill | 205 |
| inspect_skill | 205 |
| read_reference | 209 |

The primary root contained 205 generated directories. Every fifteenth name
had a shadowed copy in the second root. Cases included folded and Unicode
descriptions, duplicate keys, aliases, manual-only entries, policy changes,
broken YAML, invalid reference paths and missing files. The same session
saw policy values change from false to malformed to true. The Windows
[comparison suite](../benchmarks/compare_servers.py) separately compared 596
responses with no differences or detected fixture leaks.

## Isolated ChatGPT checks

The dedicated test client ran the installed wheel against 200 synthetic
skills. The launcher verified the wheel hash and installed source bytes at
each worker start. Work Mode retrieved 198 compact entries and 199 full
entries. The manual-only entry stayed out of both. The agent-policy-only
entry appeared in the legacy full list and inspection marked it explicit-only.
Neither restricted entry appeared in its own automatic search results.

All five tools succeeded before and after terminating only the isolated
worker. The test client stayed alive and a new worker handled subsequent
requests. In a separate normal chat the user reported that the exact query
`rc1-recovery` returned that name first with `needs_fallback=false`.
The test launcher and its worker were closed and their synthetic root was
removed.

This verifies directed calls and recovery on subsequent requests. Automatic
selection in everyday use, interrupted request delivery, production latency
and the final 0.6.0 packages remain unverified. Changing the package version
requires a fresh build and new checksums.

## Earlier measurements

- [Phase 0 safety and recovery](audit-v0.6.0-phase-0.md)
- [Phase 1 discovery scheduling](discovery-v0.6.0-phase-1.md)
- [Phase 2 scan performance](catalog-v0.6.0-phase-2.md)
