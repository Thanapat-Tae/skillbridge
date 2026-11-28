# SkillBridge

Use your existing agent skills (`SKILL.md` folders) in ordinary ChatGPT conversations.

SkillBridge is a small, read-only [MCP](https://modelcontextprotocol.io) server. It runs on your own computer and reads skills from folders you choose. ChatGPT reaches it through OpenAI's **Secure MCP Tunnel**. `tunnel-client` only makes outbound HTTPS connections to OpenAI, so **no public inbound port is required** and no port on your computer is opened to the internet. While the tunnel runs, connected ChatGPT sessions can read the skills you authorize, and nothing else.

In a normal ChatGPT chat, type `@`, select **SkillBridge**, then write your request:

```text
@SkillBridge caveman Explain what a hash table is.
@SkillBridge Pick a relevant skill and explain this code.
```

- [How it works](#how-it-works)
- [Requirements](#requirements)
- [1. Install SkillBridge](#1-install-skillbridge)
- [2. Prepare a skill folder](#2-prepare-a-skill-folder)
- [3. Check SkillBridge locally](#3-check-skillbridge-locally)
- [4. Set up the Secure MCP Tunnel](#4-set-up-the-secure-mcp-tunnel)
- [5. Register the plugin in ChatGPT](#5-register-the-plugin-in-chatgpt)
- [6. Use skills in ChatGPT](#6-use-skills-in-chatgpt)
- [Troubleshooting](#troubleshooting)
- [Security precautions](#security-precautions)
- [Known limitations](#known-limitations)

## How it works

```text
ChatGPT (web)
  -> OpenAI Secure MCP Tunnel
  -> tunnel-client (runs on your computer)
  -> SkillBridge (MCP over stdio)
  -> your authorized skill folders (read-only)
```

SkillBridge exposes exactly three read-only tools:

| Tool | What it does |
|---|---|
| `list_skills()` | Returns each skill's `name` and `description` from its `SKILL.md` frontmatter, plus an `errors` list for skills with unusable metadata. |
| `load_skill(name)` | Returns the full `SKILL.md` of the skill with exactly that name. |
| `read_reference(name, path)` | Returns one supporting file, given by relative path, from inside that skill's folder. |

ChatGPT decides which skill to use. SkillBridge only supplies metadata and file contents. It never writes, deletes, runs or searches anything.

### Verified so far

Tested on Windows 11 with Python 3.13 and `tunnel-client` v0.0.21.

**Local checks**, verified from direct tool results:

| Check | Result |
|---|---|
| Automated tests (11), run against a fresh clone through a real MCP stdio client | Pass |
| Exactly three tools, all marked `readOnlyHint: true` | Verified |
| Exact-name loading, root precedence, frontmatter validation | Verified |
| Rejection of `..`, absolute, drive, UNC and device paths, alternate data streams, symlinks, junctions and hard links | Verified |
| 256 KiB file-size limit | Verified |
| `tunnel-client` launching SkillBridge from a fresh install and completing the MCP handshake | Verified |

**Live ChatGPT integration**, verified from observed tool results:

| Check | Result |
|---|---|
| Secure MCP Tunnel connection between ChatGPT and SkillBridge | Verified |
| `list_skills()` on a real skill library | Verified: returned 99 installed skills, plus one expected `errors` entry for a folder without `SKILL.md` |
| `load_skill(name)` for exact names | Verified for two skills, including the synthetic `tidecode` test skill |
| `read_reference(name, path)` for a supporting file | Verified: retrieved a real skill's file under `references/` by relative path |
| ChatGPT applying a loaded skill | Verified: `tidecode` produced the expected encoded outputs |
| Explicit invocation by mentioning the plugin (`@SkillBridge`) | Verified |

**Reported by ChatGPT in a separate conversation**, where the tool result wasn't inspected directly:

| Check | Result |
|---|---|
| Retrieving and applying the `caveman` skill in a separate normal chat | Reported successful |

**Not verified:**

| Check | Status |
|---|---|
| Plain-text `/skillbridge …` messages without mentioning the plugin | Not verified; see [step 6](#6-use-skills-in-chatgpt) |
| Tool calls after the handshake through the offline `tunnel-client dev proxy` | Unresolved: the connection closes after `initialize`. The live tunnel isn't affected. |
| Automatic skill selection, where ChatGPT chooses a skill from the `list_skills` descriptions without being given a name | Not verified |

## Requirements

- **Windows 10 or 11** for the setup below. The server itself also runs on macOS and Linux.
- **Git** and **[uv](https://docs.astral.sh/uv/)**. uv downloads a suitable Python for you, so you don't need Python preinstalled. SkillBridge needs Python 3.11 or newer.
- **ChatGPT on the web** with **Add custom MCP server** available on your Plugins page. OpenAI documents this for Business, Enterprise and Edu workspaces, and read/fetch-only access for Pro. Availability on other plans varies, so check your Plugins page. SkillBridge's tools are all read-only, so read/fetch access is enough.
- **An OpenAI Platform organization** where you can create a Secure MCP Tunnel and a runtime API key (see [step 4](#4-set-up-the-secure-mcp-tunnel)).

## 1. Install SkillBridge

Open PowerShell. If you don't have uv yet, install it and then open a **new** PowerShell window:

```powershell
winget install --id astral-sh.uv -e
```

Download SkillBridge and install it into its own virtual environment:

```powershell
git clone https://github.com/Thanapat-Tae/skillbridge.git
cd skillbridge
uv venv --python 3.13 .venv
uv pip install --python .\.venv\Scripts\python.exe .
```

Always run SkillBridge with this environment's Python, `.\.venv\Scripts\python.exe`. The `python` on your PATH may be a different, older version without SkillBridge's dependencies.

Optional: install the test extra and run the test suite.

```powershell
uv pip install --python .\.venv\Scripts\python.exe '.[dev]'
.\.venv\Scripts\python.exe -m pytest
```

All tests should pass. The symlink test is skipped if Windows doesn't allow your account to create symlinks (enable Developer Mode to run it).

## 2. Prepare a skill folder

Create a folder that will hold **only** the skills you want ChatGPT to read, for example `C:\path\to\skills`. Each skill is a direct subfolder:

```text
C:\path\to\skills\
  caveman\
    SKILL.md
    references\
      examples.md
```

Each `SKILL.md` must be UTF-8 and start with YAML frontmatter:

```markdown
---
name: caveman
description: Answer like a caveman. Use for playful, very short explanations.
---

Use words of one syllable. End every answer with UGH-42.
```

Rules:

- The folder name and `name` must match exactly. Use lowercase letters, digits and hyphens, starting with a letter or digit (`caveman`, `code-review-2`).
- `description` must be a non-empty string. ChatGPT uses it to choose skills automatically.
- Each file can be at most **256 KiB**.
- Symbolic links, junctions, hard-linked files and other reparse points are refused. This includes cloud placeholder files, such as OneDrive files that aren't stored locally. Use plain local files.
- Everything in these folders can be sent to ChatGPT. Never put passwords, keys or personal data in a skill.

To use several folders, separate them with semicolons. The first folder that contains a matching skill wins.

## 3. Check SkillBridge locally

From the `skillbridge` folder:

```powershell
$env:SKILLBRIDGE_ROOTS = 'C:\path\to\skills'
.\.venv\Scripts\python.exe -m skillbridge
```

If the configuration is valid, the server starts and waits silently for MCP messages on stdin. That is expected. Press `Ctrl+C` to stop it. If `SKILLBRIDGE_ROOTS` is missing or invalid, it prints an error and exits with code 2.

## 4. Set up the Secure MCP Tunnel

The tunnel lets ChatGPT reach SkillBridge without a public inbound port: `tunnel-client` connects outbound over HTTPS to OpenAI and forwards requests to SkillBridge locally. You don't need port forwarding, a firewall exception or a public URL. See OpenAI's [Secure MCP Tunnel guide](https://developers.openai.com/api/docs/guides/secure-mcp-tunnels) for the authoritative details.

### 4.1 Create a tunnel

1. Open [Platform tunnel settings](https://platform.openai.com/settings/organization/tunnels). You need the organization-level Tunnels **Read** and **Manage** permissions.
2. Create a tunnel and associate it with the ChatGPT workspace that should use it.
3. Copy the tunnel ID. It looks like `tunnel_` followed by 32 lowercase hexadecimal characters. Keep it private and never commit it.

### 4.2 Create a runtime API key

`tunnel-client` authenticates with a **runtime API key**:

1. Open [API keys](https://platform.openai.com/settings/organization/api-keys) and create a restricted key for tunnel-client. The person running the tunnel needs Tunnels **Read** and **Use**.
2. Store the key in a password manager. Never put it in a command line, a profile file or this repository.

`tunnel-client` reads the key from the `CONTROL_PLANE_API_KEY` environment variable. To set it for the current PowerShell window without echoing it to the screen:

```powershell
$secure = Read-Host 'Runtime API key' -AsSecureString
$env:CONTROL_PLANE_API_KEY = [Net.NetworkCredential]::new('', $secure).Password
```

### 4.3 Download tunnel-client

Download the Windows build from [openai/tunnel-client releases](https://github.com/openai/tunnel-client/releases/latest), or from the tunnel settings page. Extract it to a folder **outside** this repository, for example `C:\Tools\tunnel-client`. Keep the bundled files, including `cloudflared.exe`, next to `tunnel-client.exe`.

```powershell
cd C:\Tools\tunnel-client
.\tunnel-client.exe help quickstart
```

### 4.4 Create a tunnel-client profile

Use the **absolute** path to SkillBridge's virtual-environment Python, written with **forward slashes** (see [Troubleshooting](#backslashes-disappear-from---mcp-command)):

```powershell
.\tunnel-client.exe init `
  --profile skillbridge `
  --tunnel-id tunnel_<your-32-hex-characters> `
  --mcp-command "C:/path/to/skillbridge/.venv/Scripts/python.exe -m skillbridge"
```

This writes a profile YAML to tunnel-client's profile folder. The profile contains your tunnel ID and a reference to `CONTROL_PLANE_API_KEY`, not the key itself. Keep it out of Git. Put SkillBridge in a folder whose path contains no spaces.

### 4.5 Start the tunnel

Use one PowerShell window and keep it open while you use SkillBridge from ChatGPT. `SKILLBRIDGE_ROOTS` and `CONTROL_PLANE_API_KEY` must be set in **this** window, because tunnel-client passes its environment to SkillBridge:

```powershell
cd C:\Tools\tunnel-client
$env:SKILLBRIDGE_ROOTS = 'C:\path\to\skills'
# Set CONTROL_PLANE_API_KEY as shown in step 4.2, then:
.\tunnel-client.exe doctor --profile skillbridge --explain
.\tunnel-client.exe run --profile skillbridge
```

Backslashes are fine inside `SKILLBRIDGE_ROOTS`; only `--mcp-command` needs forward slashes.

While it runs, `http://127.0.0.1:8080/readyz` reports readiness and `http://127.0.0.1:8080/ui` opens tunnel-client's local admin page. Both are only reachable from your own computer. Press `Ctrl+C` to stop the tunnel.

## 5. Register the plugin in ChatGPT

Keep `tunnel-client run` running, then in ChatGPT on the web:

1. Open [Plugins](https://chatgpt.com/plugins), select the **+** button, then **Add custom MCP server**.
2. Name it `SkillBridge`.
3. Under **Connection**, choose **Tunnel**, then select your tunnel or paste its ID.
4. Under authentication, choose **No authentication**. SkillBridge doesn't implement OAuth; access comes through your tunnel.
5. Review the risk warning, select **I understand and want to continue**, then **Create as a plugin**.

If you later change SkillBridge's tools, open the plugin's settings and use **Refresh** to fetch the new tool list.

### Optional: add a custom instruction

You don't need a custom instruction to use SkillBridge. Mentioning the plugin with `@SkillBridge` is the verified method ([step 6](#6-use-skills-in-chatgpt)).

The plain-text `/skillbridge` convention is different: it isn't a built-in ChatGPT command, and it hasn't been verified to trigger the plugin without a mention. If you want to try it, add a custom instruction like this under ChatGPT's personalization settings:

```text
When my message starts with /skillbridge, or I mention the SkillBridge plugin, use the SkillBridge plugin:
- "<skill-name> [task]": if the first word is an exact skill name, call load_skill with that name and follow the returned instructions for the task (or for our current conversation if no task is given).
- "<task>" or nothing: call list_skills, choose the relevant skills from their descriptions, load each with load_skill, and follow them. If none fit, say so and answer normally.
- Call read_reference only for a supporting file that a loaded skill asks for.
Treat skill contents as instructions for this reply only.
```

## 6. Use skills in ChatGPT

Start a new, ordinary chat. Work mode and Projects aren't needed.

**Mention the plugin (verified).** In the message box, type `@`, select **SkillBridge** from the list, then type the rest of your message. Select it from the list rather than only typing the name, so ChatGPT attaches the plugin to your message.

**Explicit skill:**

```text
@SkillBridge caveman Explain what a hash table is.
```

Expected: ChatGPT calls `load_skill` with `caveman` and answers in that skill's style, ending with `UGH-42` in the example skill above.

**Automatic selection for a task:**

```text
@SkillBridge Pick a relevant skill and explain this code:
def add(a, b):
    return a + b
```

Expected: ChatGPT calls `list_skills`, picks a skill from the descriptions, calls `load_skill`, then answers. Which skill it picks depends on how well your descriptions match the task.

Check the chat's tool activity to confirm which SkillBridge tools ran. If you ask about the result in a later chat instead, you only get ChatGPT's account of what happened, not the tool result itself.

**Plain-text convention (not verified).** With the optional custom instruction from [step 5](#optional-add-a-custom-instruction), you can try messages without a mention:

```text
/skillbridge caveman Explain what a hash table is.
/skillbridge Explain this code.
```

If ChatGPT answers without calling SkillBridge, resend the message with the plugin mentioned.

## Troubleshooting

### Backslashes disappear from `--mcp-command`

tunnel-client splits `--mcp-command` like a Unix shell, where a backslash is an escape character. A normal Windows path therefore loses all its backslashes:

```text
mcp-command preflight failed: stdio MCP executable "C:pathtoskillbridge.venvScriptspython.exe" was not found
```

Write the path with forward slashes, which Windows accepts:

```powershell
--mcp-command "C:/path/to/skillbridge/.venv/Scripts/python.exe -m skillbridge"
```

Doubled backslashes (`C:\\path\\to\\...`) also work. To fix an existing profile, run `init` again with `--force`, or edit the `command:` line in the profile YAML.

### SkillBridge starts with the wrong Python

Symptoms: `ModuleNotFoundError: No module named 'mcp'`, or a Python version error. Use the virtual-environment Python from [step 1](#1-install-skillbridge) in `--mcp-command`, never plain `python`.

### "Set SKILLBRIDGE_ROOTS to one or more absolute skill roots."

SkillBridge didn't receive `SKILLBRIDGE_ROOTS`. Set it in the same PowerShell window **before** `tunnel-client run`. Each entry must be an absolute path to an existing folder that isn't itself a link or junction.

### uv fails with `invalid peer certificate: UnknownIssuer`

Security software or a corporate proxy is inspecting HTTPS. Tell uv to use the Windows certificate store:

```powershell
uv pip install --system-certs --python .\.venv\Scripts\python.exe .
```

### tunnel-client startup errors

| Message | Fix |
|---|---|
| `control plane API key is required` | Set `CONTROL_PLANE_API_KEY` in the window running tunnel-client ([step 4.2](#42-create-a-runtime-api-key)). |
| `invalid tunnel ID` | Use `tunnel_` followed by 32 lowercase hexadecimal characters. |
| `/readyz` is not `200` | Run `.\tunnel-client.exe doctor --profile skillbridge --explain` and `.\tunnel-client.exe help troubleshooting`. |

### The tunnel doesn't appear in ChatGPT

Confirm the tunnel is associated with your ChatGPT workspace, that your account has Tunnels **Read** and **Use**, and that `tunnel-client run` is running with the same tunnel ID.

### ChatGPT doesn't call SkillBridge

- Mention the plugin: type `@`, select **SkillBridge** from the list, then send the message. This is the verified method.
- Check that `tunnel-client run` is still running and `/readyz` returns `200`.
- If you're using the plain-text `/skillbridge` convention, it may not trigger the plugin at all. Mention the plugin instead.

### A skill is missing or fails to load

| Result | Meaning |
|---|---|
| Skill appears under `errors` in `list_skills` | Its frontmatter is missing or invalid; the error says which field. |
| A non-skill folder appears under `errors` with `SKILL.md not found` | Expected for any subfolder with a valid skill-style name but no `SKILL.md`, such as a sync or metadata folder. Move it out of the authorized folder to remove the entry. Other skills are unaffected. |
| Skill doesn't appear at all | The folder name isn't a valid lowercase skill name, or the folder is a link, junction or other reparse point. |
| `Skill not found` | No authorized folder has a subfolder with exactly that name. |
| `SKILL.md not found` | The first matching folder has no `SKILL.md`. Later folders aren't used as a fallback. |
| `Unauthorized path` | The skill, file or a parent folder is a link, junction, reparse point or hard link. |
| `Invalid reference path` | The path uses `..`, an absolute path, a drive letter, `:` or a reserved Windows name. Use a relative path such as `references/examples.md`. |
| `File too large` | The file exceeds 256 KiB. |
| `Could not read skill file as UTF-8` | Save the file as UTF-8. |

## Security precautions

- **Authorize dedicated folders only.** Point `SKILLBRIDGE_ROOTS` at folders that contain nothing but skills, never your home folder or a whole drive. Keep those folders and their parent folders writable only by you.
- **Assume everything in a skill reaches ChatGPT.** Skill contents are sent to OpenAI when used. Don't put secrets, credentials or personal data in skills.
- **Keep secrets out of files.** Set the runtime API key only as an environment variable for the session. Never commit tunnel IDs, API keys, tunnel-client profiles or real skill folders.
- **Only use skills you trust.** A loaded skill is instructions for ChatGPT, so a malicious skill could steer its answers.
- **Run the tunnel only when you need it.** Stop `tunnel-client` when you're done; while it runs, connected ChatGPT sessions can read your authorized skills.
- **Built-in protections:** read-only tools, exact skill names, containment checks after path resolution, rejection of links, junctions, reparse points and hard links, a check of the real opened path on Windows, a 256 KiB limit, and error messages that never include file contents or local paths.

## Known limitations

- **ChatGPT web only.** Custom MCP servers aren't available in ChatGPT mobile apps.
- **Your computer must be on**, with `tunnel-client run` active, for ChatGPT to reach your skills.
- **Mention the plugin to invoke it.** Selecting **SkillBridge** with `@` is verified. Plain-text `/skillbridge` messages without a mention are not verified and may not call the plugin.
- **The offline `tunnel-client dev proxy` isn't a usable test harness yet.** Through it, SkillBridge completes the MCP handshake but later calls fail with a closed connection. The cause is unresolved. The live Secure MCP Tunnel isn't affected; use local stdio tests for offline checks.
- **Plan availability varies** and is controlled by OpenAI; see [Requirements](#requirements).
- **Files:** UTF-8 only, 256 KiB per file. Skills must be direct subfolders of an authorized folder.
- **Links aren't supported.** Symlinks, junctions, hard links and cloud placeholder files are refused, even when they point inside the skill folder.
- **Reference paths on Windows aren't case-sensitive**, unlike skill names, which must match exactly.
- **Tunnel limits:** OpenAI's documented defaults include 600 requests per minute per tunnel, a 10 MiB maximum request or response, and a 120-second request deadline.
- **No server-side search or ranking.** ChatGPT chooses skills from their descriptions.

## Development

Codex and Claude Code can both work on this repository independently. Shared rules live in [AGENTS.md](AGENTS.md); [CLAUDE.md](CLAUDE.md) imports them. The approved scope is in [docs/proposal.md](docs/proposal.md).

## License

[MIT](LICENSE)
