# SkillBridge

<img src="assets/logo.webp" alt="SkillBridge cyan bridge logo" width="160" />

Your local agent skill library, live in ChatGPT web conversations.
Reuse existing `SKILL.md` files without uploading or repackaging them when
they change. SkillBridge runs a small read-only server on your computer. You
choose which skill folders it can read. [Model Context Protocol (MCP)](https://modelcontextprotocol.io)

## Testing v1.0.0-rc.1

This prerelease keeps the five [read-only tools](docs/contract-v1.md). It
protects exact lookups when a higher-priority root disappears and checks the
interpreter selected by the Windows launcher. For an isolated trial, see the
[candidate notes and rollback steps](docs/release-notes-v1.0.0rc1.md).

## Windows installation and upgrades in v0.7.0

Use the source archive or a checkout for the Windows installer, local checks
and reversible upgrades. The wheel contains the server only. See the
[local upgrade guide](docs/installation.md#upgrade-the-local-windows-launcher).
The five read-only tools and their schemas are unchanged.

## Faster discovery in v0.6.0

Listing and search run in the background so a client can load a known skill
while a scan is in progress. Windows can check up to four groups of skills
at once. Every scan checks the files and policies again. The five tool
schemas are unchanged. Clients should match overlapping replies by request ID.

## Search

Pass short, non-sensitive keywords to `search_skills`. For example,
`{"query":"Python test fixtures","limit":5}` returns up to five automatic
candidates. The server matches the whole description and returns an
80-character preview. ChatGPT decides which skill applies. Search never
loads a skill into the conversation or runs its instructions.

Use `list_skills(compact=true)` if search returns no matches, sets
`needs_fallback`, or misses something relevant. Use `load_skill(name)` for
an explicit request by exact name. See [search behavior and evaluation](docs/search.md).

## Compact discovery

For general browsing or fallback, use `list_skills(compact=true)` for short previews. The JSON arguments are
`{"compact": true}`. Each preview contains up to 80 Unicode code points,
including a final … when shortened. A preview can omit exclusions or cut a
word. If applicability is unclear, check the full descriptions via
`list_skills()` and keep only candidates present in the compact result.
Verify the selected skill's restrictions before using it.

Compact discovery checks the same invocation policy as inspection, including
`agents/openai.yaml`. It omits ambiguous and explicit-only candidates. An invalid
policy path (for example, a directory named `openai.yaml`) also blocks
automatic selection and is reported as explicit-only by inspection. It
does not inventory supporting files. This extra policy check can increase
listing time. The original no-argument call and `compact=false` return full
descriptions with the legacy frontmatter filter. Both modes retain the same
output shape and report invalid manifest metadata in `errors`.

**Writing descriptions.** If two skills look alike, put the deciding detail
in the first sentence. For example, start with “Handle domestic trips only”
or “Handle international trips only” before the shared expense-review steps.
Check both directions in search after editing. See the
[80-character preview experiment](docs/preview-v1-results.md).

## What works in ChatGPT

- **Verified in an ordinary web chat:** selecting **@SkillBridge**, listing skill
  names and descriptions, loading a named skill, reading a supporting file, and
  applying a synthetic skill to a task.
- **Reported behavior:** automatic selection with the plugin available was
  observed in separate chats, but underlying tool activity was not independently
  inspected.
- **Standalone slash invocation:** plain-text `/skillbridge` without selecting
  the plugin was reported unsuccessful on the owner's account. Select
  **@SkillBridge** to activate the plugin.

ChatGPT handles skill selection and application. SkillBridge serves metadata and
files through OpenAI's Secure MCP Tunnel, which uses an outbound connection.
See the [recorded verification](docs/verification.md#live-chatgpt-integration).

### Available tools

| Tool | What it returns |
|---|---|
| `search_skills(query, limit=5)` | Ranked automatic previews, more-results and fallback flags, and bounded metadata diagnostics. |
| `list_skills(compact=false)` | Full names and descriptions by default. Pass `compact=true` for policy-filtered previews. Both modes report metadata errors. |
| `load_skill(name)` | The full `SKILL.md` for the exact skill name |
| `read_reference(name, path)` | One supporting file at a relative path inside that skill's folder. Path segments starting with `.` are rejected. |
| `inspect_skill(name)` | Metadata about one skill: supporting-file paths, kinds and sizes; the status of companion skills it references; and declared or inferred requirements such as runtimes, CLIs, MCP servers and agents. No file contents. |

All five tools are read-only. None of them runs, installs or probes anything.
See [what the server protects](docs/security.md).

## Quick start

1. **Check your access.** The Windows walkthrough uses Git, uv, and ChatGPT on
   the web with custom MCP access. Check the [full requirements](docs/installation.md#requirements).
2. **Install SkillBridge on Windows (CMD).** With Git and uv installed, run
   these commands from a directory whose path contains no spaces:

   ```cmd
   git clone https://github.com/Thanapat-Tae/skillbridge.git
   cd skillbridge
   install.cmd && check-install.cmd
   ```

   The installer creates a local environment. The optional check starts a
   temporary server with a synthetic skill and tests all five tools.
   For details or manual installation, see the [installation guide](docs/installation.md#install-skillbridge).
3. **Prepare a dedicated skill folder and start the server locally.** Begin
   with the [example skill](docs/installation.md#prepare-a-skill-folder), then
   [check local startup](docs/installation.md#check-skillbridge-locally).
4. **Connect ChatGPT.** [Set up the tunnel](docs/installation.md#set-up-the-secure-mcp-tunnel)
   and [register the plugin](docs/installation.md#register-the-plugin-in-chatgpt).
5. **Try a request.** With the tunnel running, start a chat and
   [mention the plugin](#use-skillbridge-in-chatgpt).

If a step fails, find the symptom in the [troubleshooting guide](docs/troubleshooting.md).

## Use SkillBridge in ChatGPT

Start a new, ordinary chat. You can use it from your regular chat without
creating a Project or switching to Work mode.

Type `@` in the message box and select **SkillBridge** from the list. Selecting
the plugin attaches it to your message. Then type your request.

### Use a named skill

```text
@SkillBridge caveman Explain what a hash table is.
```

ChatGPT should call `load_skill` for `caveman` and answer using those instructions.
The [example skill](docs/installation.md#prepare-a-skill-folder) asks it to end its
answer with `UGH-42`, which gives you a quick way to check the result.

### Use a manual-only skill

Skills with `disable-model-invocation: true` in their YAML frontmatter are
omitted from `list_skills()`. To use one, explicitly ask by its exact name,
for example `/skillbridge <name> …` or `use the <name> skill`. Merely
mentioning the name is not a request to use it. Catalog omission is enforced
by SkillBridge. The instruction to ChatGPT is advisory, and exact-name
loading remains available. See the [security boundary](docs/security.md#data-and-skill-trust).

### Try automatic skill selection

```text
@SkillBridge Pick a relevant skill and explain this code:
def add(a, b):
    return a + b
```

The intended flow is to read the catalog, choose from the descriptions, then
load the relevant skills. If none are relevant, ChatGPT can answer normally.
Automatic selection is [still unverified](docs/verification.md#known-limitations).

Open the chat's tool activity to check which tools actually ran. See
[how the recorded results were verified](docs/verification.md#live-chatgpt-integration).

### Inspect a skill's resources and dependencies

```text
@SkillBridge Inspect the caveman skill. What supporting files, companion skills
and tools does it need?
```

ChatGPT should call `inspect_skill` after it has selected a skill, and only when
supporting files or dependencies matter. Instruction-only skills need no extra
call. The intended workflow:

1. Search by task, browse the compact catalog, or request a skill by exact name.
2. Load it with `load_skill()`.
3. Call `inspect_skill()` when supporting resources or dependencies matter.
4. Read only the supporting text it needs with `read_reference()`.
5. Use existing, authorized execution tools only within the request's scope, and
   report whether the workflow actually completed.

Requirements are labeled `declared` (from the skill's metadata) or `inferred`
(from narrow patterns in its instructions). Neither proves that a tool is
installed or that using it is authorized. Companion skills are resolved one
level deep, and only their status is reported. See [inspection limits](docs/security.md#skill-inspection).

### Try the optional plain-text convention

After selecting the SkillBridge plugin, you can use these optional forms.
They are instructions to ChatGPT, not plugin activation commands.

| Message | Intended behavior |
|---|---|
| `/skillbridge` | Choose relevant skills for the current conversation |
| `/skillbridge Explain this code.` | Choose relevant skills for the task |
| `/skillbridge caveman Explain what a hash table is.` | Load the exact named skill and apply it to the task |

This chat convention has no native slash-command registration. Standalone
invocation was reported unsuccessful on the owner's account; it has not been
independently reproduced. Use a plugin mention to activate SkillBridge. See the [example custom instruction](docs/installation.md#optional-custom-instruction).

## Local upgrades on Windows

If you use `start-skillbridge.cmd` and already have a working `.venv`, update
the checkout to a trusted newer release that contains `upgrade.cmd`. Then
run `upgrade.cmd` in CMD. It builds a separate environment and checks the
tools before and after switching. Use `rollback.cmd` to go back one step.
[Read the upgrade steps](docs/installation.md#upgrade-the-local-windows-launcher)
before switching. A tunnel or other client pinned to a Python executable
keeps using that executable.

## Documentation

| Guide | What you’ll find |
|---|---|
| [1.x public contract](docs/contract-v1.md) | Five-tool compatibility baseline, access rules and error handling |
| [Search](docs/search.md) | Discovery, evaluation, and fallback |
| [v0.5.1 verification](docs/verification-v0.5.1.md) | Ranking, fallback and compatibility checks |
| [v0.4.0 release notes](docs/release-notes-v0.4.0.md) | Compact discovery, compatibility and rollback |
| [Installation](docs/installation.md) | Requirements, Windows commands, a sample skill, and tunnel and plugin setup |
| [Troubleshooting](docs/troubleshooting.md) | Setup errors, missing tools, and skills that fail to load |
| [Security](docs/security.md) | How files are authorized, what data is shared, and how to handle credentials |
| [Verification](docs/verification.md) | Recorded test results, evidence, and known limitations |
| [Proposal](docs/proposal.md) | Approved MVP scope and original acceptance criteria |

## Development

See the [contributor instructions](AGENTS.md) and [local test commands](docs/verification.md#run-the-local-tests).
Claude Code uses the shared rules through [CLAUDE.md](CLAUDE.md).

## License

[MIT](LICENSE)
