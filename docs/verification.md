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

Recorded on 2026-12-13 on Windows 11 with Python 3.13.18. The baseline was
v0.2.2 at `cf1f79efcae609d8f238a7685d2ff1781fd543f8`, where the suite passed
48 tests with no skips. This section covers local checks only. Linux CI,
independent review and live ChatGPT checks of `inspect_skill` are still pending.

- **Automated tests:** 108 passed. Two skips, both POSIX-only: one test needs a
  FIFO, and one needs filenames Windows cannot create. They cover functional
  cases F01–F10, dependency cases D01–D13, enumeration and directory-swap
  races, symlink, junction and hard-link omission, hidden and non-UTF-8 names,
  hostile YAML, a directory with more than 10,000 entries, secret-bearing MCP
  metadata, and a check that no script ever runs.
- **Legacy parity:** `benchmarks/compare_servers.py --allow-added-tool inspect_skill`
  compared 596 responses with v0.2.2. It found no differences and no leaks
  apart from the single additive `inspect_skill` entry in `tools/list`.
  Inspecting all 27 adversarial names produced no leaks and the same errors as
  `load_skill`.
- **Legacy performance:** `benchmarks/ab_bench.py` interleaved A/B, 10 rounds,
  sizes 10–1,000. Median and p95 ratios stayed between 0.91 and 1.04 for
  `list_skills`, `load_skill` and `read_reference`. Server readiness changed
  between −1.4% and +2.6%, and idle RSS by at most +0.8 MiB. A 30-round rerun
  at 10 skills gave `list_skills` a median ratio of 1.004.
- **Inspection latency:** `benchmarks/bench_server.py --inspection 200`, warm
  caches.

  | Shape | p50 | p95 | Files | Result |
  |---|---|---|---|---|
  | Minimal | 8.7 ms | 10.6 ms | 0 | 133 B |
  | Typical | 18.3 ms | 22.8 ms | 6 | 1.2 KiB |
  | Complex | 63.5 ms | 76.0 ms | 108 | 12.3 KiB |
  | Maximum (beyond every budget, truncated) | 53.8 ms | 66.4 ms | 128 | 11.8 KiB |
  | Adversarial (links and hidden entries omitted) | 10.0 ms | 12.2 ms | 1 | 232 B |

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
