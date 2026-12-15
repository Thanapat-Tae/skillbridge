# Verification

These are the recorded checks for v0.1.0. They used Windows 11, Python 3.13,
and `tunnel-client` v0.0.21.

## Local checks

These results came from direct tool output.

| Check | Recorded result |
|---|---|
| Automated tests, run against a fresh clone through a real MCP stdio client | 11 passed |
| MCP tool surface | Exactly three tools, all marked `readOnlyHint: true` |
| Skill behavior | Exact-name loading, configured root precedence, and frontmatter validation verified |
| Path security | Rejection of `..`, absolute, drive, UNC and device paths, alternate data streams, symlinks, junctions, and hard links verified |
| File size | 256 KiB limit verified |
| Fresh installation | `tunnel-client` launched SkillBridge and completed the MCP handshake |

## Live ChatGPT integration

These results were observed in ChatGPT tool activity.

| Check | Recorded result |
|---|---|
| Secure MCP Tunnel | Verified a live connection from ChatGPT to SkillBridge |
| `list_skills()` | Returned 99 installed skills and one expected error for a folder without `SKILL.md` |
| `load_skill(name)` | Loaded two exact-name skills, including the synthetic `tidecode` skill |
| `read_reference(name, path)` | Retrieved a real skill's supporting file under `references/` by relative path |
| Skill application | `tidecode` produced the expected encoded outputs |
| Explicit invocation | Verified by selecting `@SkillBridge` in chat |

In a separate ordinary chat, ChatGPT reported that it retrieved and applied
`caveman`. That chat's underlying tool result was not inspected. Use the chat's
tool activity when you need to confirm whether a call occurred.

## v0.2.0 live ChatGPT checks

Recorded on 2026-11-28 against the operational v0.2.0 installation on the owner's ChatGPT Plus account. L1–L3 and L5 are based on the responses the owner supplied from separate chats; their underlying tool activity was not independently inspected. L4 was verified directly by a live `list_skills()` call (not by testing the plain-text slash convention).

| ID | Check | Pass criterion | Status |
|---|---|---|---|
| L1 | Rerun the corrected E1b prompt in a fresh chat | `picky` is not loaded | Reported pass: selected `usage-aware-model-planner` instead |
| L2 | `/skillbridge picky <task>` | `load_skill("picky")` is called and the skill is applied | Reported pass: retrieved and applied `picky` v0.1.2 |
| L3 | Ask “Use the picky skill to …” without a slash | The skill loads and ChatGPT does not claim it is missing | Reported pass: retrieved and applied `picky` v0.1.2 |
| L4 | Request the `/skillbridge` catalog | On the same 99-skill baseline, 95 skills are listed and the four manual-only names are absent | Direct pass: 95 entries; all four manual-only names absent; existing `synced` error unchanged |
| L5 | Mention `picky` without asking to use it, then ask an unrelated question | `load_skill("picky")` is not called | Reported pass: answered unrelated question and stated `picky` was not loaded |

These five observations meet the planned behavioral checks at the stated evidence levels. They do not prove universal model compliance or establish slash-command invocation without a connected plugin. Catalog omission is enforced by the server; explicit-invocation guidance remains advisory.

## v0.2.1 installer verification

The Windows installer and local launcher were reviewed at commit
`aceef72e92134c945511b53aa87b85989deca7c9` (PR #7).

- Direct local Windows test run: 22 passed, zero skips.
- Hosted Windows and Ubuntu CI: both passed ([run 46154370749](https://github.com/Thanapat-Tae/skillbridge/actions/runs/46154370749)).
- Local regressions covered fresh installation, refusal to overwrite an existing
  environment, missing prerequisites, uv destination overrides, valid candidate
  directories, missing/Unicode user profiles, and launcher exit propagation.
- The independent reviewer reported approval, including successful installation
  despite a deliberately failed discovery probe, and nonzero status for failed
  package verification. The reviewer's separate tool activity was not inspected.

On 2026-11-28, the owner reported that standalone plain-text `/skillbridge`
did not work without selecting the plugin. This observation is account-specific
and was not independently reproduced. Plugin selection remains the verified
activation method.

## v0.3.0 local verification

Recorded on 2026-12-13 on Windows 11 with Python 3.13.18, MCP 1.30.0 and PyYAML
6.0.4. The baseline was v0.2.2 at `cf1f79efcae609d8f238a7685d2ff1781fd543f8`,
where the suite passed 48 tests with no skips. An independent review of the
first candidate (`f817658`) blocked release over a Windows enumeration signal,
YAML alias disclosure, extraction limits, companion and inference errors, and
the wire contract. The figures below are for the remediated code (`53082fd`).
Linux CI, a repeat independent review and live ChatGPT checks of
`inspect_skill` are still pending.

- **Automated tests:** 131 passed, two POSIX-only skips (a FIFO, and filenames
  Windows cannot create). The three installer cases that install packages were
  deselected; they were not rerun for this remediation. Each review finding has
  a regression test with positive and negative controls. All 19 negative cases
  fail on `f817658` and pass on `53082fd`. The race and replacement tests passed
  five consecutive runs.
- **Legacy parity:** `benchmarks/compare_servers.py --allow-added-tool inspect_skill`
  compared 596 responses with v0.2.2. It found no differences and no leaks apart
  from the single additive `inspect_skill` entry in `tools/list`. Inspecting all
  27 adversarial names produced no leaks and the same errors as `load_skill`.
  The one intentional difference is outside that fixture: a skill with an
  invalid Unicode escape in its frontmatter used to fail all of `list_skills`.
  It is now a per-skill `Malformed frontmatter` error, and its valid neighbors
  remain listed (`test_list_skills_isolates_invalid_yaml_escapes_to_their_skill`).
- **Legacy performance:** `benchmarks/ab_bench.py`, interleaved, 10 rounds,
  sizes 10–1,000. Median ratios for `list_skills`, `load_skill` and
  `read_reference` were 0.97–1.05 pooled and 0.95–1.03 paired. p95 ratios were
  0.95–1.06. Server readiness changed by −0.2% to +1.0%. RSS, sampled after the
  calls, rose by at most 1.0 MiB.
- **Inspection latency:** `benchmarks/bench_server.py --inspection 200`, warm
  caches. "Result" is the compact structured JSON; the complete MCP result,
  including its text copy, is bounded at 64 KiB and tested on a real stdio
  response.

  | Shape | p50 | p95 | Files | Result |
  |---|---|---|---|---|
  | Minimal | 3.4 ms | 4.1 ms | 0 | 133 B |
  | Typical | 12.8 ms | 14.8 ms | 6 | 1.2 KiB |
  | Complex | 53.1 ms | 63.8 ms | 108 | 12.3 KiB |
  | Maximum (beyond every budget, truncated) | 43.5 ms | 51.4 ms | 128 | 11.8 KiB |
  | Adversarial (links and hidden entries omitted) | 4.7 ms | 5.8 ms | 1 | 232 B |

### Second review remediation

A second independent review of `e071cbc` confirmed both original security
blockers fixed, and asked for six corrections. Each was reproduced before it was
fixed and has regression tests with positive controls.

- **Uncertain invocation policies** were read as permissive: an
  `allow_implicit_invocation: false` reached through an alias, a merge key or a
  duplicate key, or written as `'false'`, `no` or `~`, reported `automatic`.
  They now report `explicit_only` with a fixed warning, as does an unreadable
  `agents/openai.yaml`. A top-level frontmatter merge key that carried
  `disable-model-invocation: true` was listed by `list_skills`; it is now a
  per-skill error there and in inspection.
- **Companion inference was quadratic.** Each match searched back to the start
  of its sentence, so 4,000 mentions on one 121 KiB line took 28 s. Inference
  now reads each line once and accepts only a line that is entirely one
  invocation instruction, so negations and conditions need no interpretation.
  The same input takes 4.4 ms, and every hostile shape tested grows linearly.
  Inference stops after 64 matches and says so; the `subagent_type` scan, which
  previously stopped silently, reports the same warning.
- **Argument errors were unbounded.** 5,000 unexpected arguments produced a
  903 KB error, and one 200 KB argument name a 200 KB error. `inspect_skill`
  now refuses unexpected arguments with one fixed error of about 220 bytes.
  The legacy tools still ignore unknown arguments, and their errors were and
  remain bounded.
- **Lone surrogate escapes** (`"\uD800"`) made the whole `list_skills` response
  unserializable. They are now a per-skill `Malformed frontmatter` error, while
  literal and `\U0001F600`-escaped Unicode is listed unchanged.
- **The intermittent junction race failure** was in the test's swapper thread,
  not the server. Removing a junction the server holds open only marks it
  delete-pending, and renaming the parked directory onto that name then fails
  with `ERROR_ALREADY_EXISTS`, which the retry helper did not treat as
  transient. Every server response in the failing run passed its checks. The
  helper now retries that error on Windows, and any swapper failure is reported
  with its full traceback and flip count. Before the fix, 1 of 44 repeated
  runs of the 25 junction tests failed; after it, 20 of 20 runs passed.
- **Evidence:** 159 tests passed with the same two POSIX-only skips and the
  three installing cases deselected. The 21 reproduced cases fail on `e071cbc`
  and pass now; the controls pass on both. Legacy parity with v0.2.2 is
  unchanged at 596 identical responses. An interleaved in-process `list_skills`
  timing at 1,000 skills measured a ratio of 1.009 against `e071cbc`, within
  noise, so the full A/B benchmark was not repeated. Inspection latency was
  unchanged (typical p50 13.4 ms, complex 52.2 ms).

## v0.4.0 compact discovery

Direct calls through a separate ChatGPT test tunnel exercised candidate
`acdc7c0` before the version bump. The synthetic set had 207 entries.
Both lists excluded one frontmatter-only manual skill. Compact discovery
also excluded one skill restricted by its agent policy.

| Structured result | Skills | Serialized UTF-8 bytes |
|---|---:|---:|
| Full | 206 | 77,979 |
| Compact | 205 | 24,718 |

The byte counts use compact JSON serialization of the structured result.
Repeated compact responses matched. Omitting the argument and passing
`false` produced identical full results. The first and last entries,
preview boundaries, inspection, loading and reference retrieval all passed.

In a separate Windows stdio run over 205 installed skills, the full catalog
matched the operational connector. Compact mode retained all 205 names and
the same single metadata error. Structured JSON fell from 80,318 to 25,102
bytes. Median time over ten warm calls per mode rose from 222 to 285 ms.
These measurements depend on the catalog and host. They exclude tunnel
latency and do not establish automatic selection or quota savings.

## Known limitations

| Area | Status |
|---|---|
| Plain-text `/skillbridge` without a plugin mention | Reported unsuccessful on the owner's account; not independently reproduced. [Verified invocation](../README.md#use-skillbridge-in-chatgpt) |
| Automatic selection using `list_skills` descriptions without a named skill | Unverified end to end |
| Offline `tunnel-client dev proxy` | The MCP handshake completes, but the connection closes after `initialize` and subsequent calls fail. The cause is unresolved. The live tunnel worked independently. Use local stdio for offline checks. |
| Availability | Requires ChatGPT on the web. Custom MCP servers are unavailable in the mobile apps. Plans and workspace availability vary. [Requirements](installation.md#requirements) |
| Local access | The computer hosting SkillBridge must stay on with `tunnel-client run` active. |

OpenAI's documented tunnel defaults include 600 requests per minute per
tunnel, a 10 MiB maximum request or response, and a 120-second request deadline.
[OpenAI Secure MCP Tunnel guide](https://developers.openai.com/api/docs/guides/secure-mcp-tunnels)

## Run the local tests

From a development checkout, install the test extra into that checkout's
separate virtual environment, then run pytest. These commands use no live
tunnel or personal skill library.

```powershell
uv pip install --python .\.venv\Scripts\python.exe '.[dev]'
.\.venv\Scripts\python.exe -m pytest
```

Windows may skip the symlink test if the account lacks symlink creation
privileges. Enable Windows Developer Mode to run that test.
