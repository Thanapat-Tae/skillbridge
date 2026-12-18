# SkillBridge v1.0.0-rc.1 · Isolated live connector

18 December 2026 · Build `0a756e1f96d26d7e5c8bde97529999daad59f4a5`

The [local verification](verification-v1.0.0rc1.md) records artifact hashes,
test coverage and limitations. This follow-up covers a separate test
connector on Windows. The test used a dedicated key entered locally, a
temporary profile and 200 synthetic skills. Production was left unchanged.

## Method

The starting v0.7.0 installation came from the released Git tag. The
Windows launcher scripts came from the candidate source distribution.
The test harness checked all six installed modules against the corresponding
wheel and verified the interpreter launched by the CMD entry point.
Each worker wrote a new random marker and its selected package version to
a synthetic reference. The harness generates this proof outside SkillBridge.
It is independent of the connector's advertised tool list.

During each switch the test launcher was idle between calls. After a
successful local check, the harness stopped the test server process so
the next connection would select the new runtime. The restart repeated
this step without a version change. The same test tunnel stayed open.

## Work Mode

| Step | Verified package | Tools passed | Compact entries | Catalog errors |
| --- | --- | ---: | ---: | ---: |
| Initial connection | 0.7.0 | 5/5 | 198 | 0 |
| Upgrade | 1.0.0rc1 | 5/5 | 198 | 0 |
| Restart | 1.0.0rc1 | 5/5 | 198 | 0 |
| Rollback | 0.7.0 | 5/5 | 198 | 0 |

Each stage checked the versioned reference, exact search with limit one,
the complete ordered compact name set, inspection metadata and the exact
synthetic manifest. Reference markers changed between workers.
Exact search returned the expected first result with fallback disabled.

On the restarted candidate, separate searches omitted both a manual-only
fixture and a skill with implicit invocation disabled by agent policy.
Inspection classified both as explicit only. Exact loading worked for the
manual fixture. The legacy full list returned 199 entries and no errors.
It included the agent-restricted fixture and omitted the manual fixture,
consistent with the [contract](contract-v1.md).

An unknown query returned no results and requested fallback. A missing
reference raised a tool error. Reading the valid reference again succeeded
with the same worker marker.

## Normal chat and scope

The owner reported the exact post-restart marker from a separate normal
chat using the test connector. This verifies a directed reference read.
It does not establish automatic routing or full five-tool coverage in
normal chat. No private catalog data or credentials are included here.

The test launcher was rolled back before shutdown. The temporary profile
and fixtures were removed. No production changes or publication were made.

**Proceed to hosted CI and planning the ordinary-use trial.** This short
synthetic run does not count toward 7–14 days of ordinary candidate use.
Failure triage and owner approval are still required before stable release.
