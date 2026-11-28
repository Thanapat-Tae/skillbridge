# SkillBridge

Use existing skills in an ordinary ChatGPT conversation through a connected MCP plugin.

| Convention | ChatGPT behavior |
|---|---|
| `/skillbridge` | Select relevant skills for the current conversation. |
| `/skillbridge <task>` | Select relevant skills for the specified task. |
| `/skillbridge <skill-name> [task]` | Apply the exact named skill to the task or conversation. |

A custom instruction can teach ChatGPT these chat conventions. For automatic
selection, ChatGPT calls `list_skills()`, chooses from the descriptions, and
loads the selected skills. A known, exact skill name at the start takes
precedence over task text. The MCP server supplies metadata and files.

## Scope

The local MCP stdio server exposes exactly three read-only tools:

| Tool | Behaviour |
|---|---|
| `list_skills()` | List skill names and descriptions from YAML frontmatter |
| `load_skill(name)` | Exact-name lookup and read of `<root>/<name>/SKILL.md` |
| `read_reference(name, path)` | Read one supporting file inside that same skill directory |

`list_skills()` returns a `skills` array of `name` and `description` objects,
plus an `errors` array with a `name` and an error message for each readable
skill directory whose manifest is missing, unreadable or has invalid metadata.
Both arrays are sorted by name. The first matching directory takes precedence
even when its metadata is unusable. Unsafe directories are excluded.

Skill selection is handled by ChatGPT. Server-side ranking, search, editing,
installation, execution and synchronization are outside the MVP scope.
See [docs/proposal.md](docs/proposal.md).

## Architecture

```text
ChatGPT (web, normal Chat)
  -> OpenAI Secure MCP Tunnel
  -> tunnel-client (local, not part of this repo)
  -> skillbridge MCP server (stdio)
  -> authorized local skill roots (read-only)
```

- Language: Python (3.11+)
- Transport: MCP stdio
- The tunnel client, its configuration and its identifiers are **not** stored in this repository.

## Security requirements

- Read-only. No tool writes, deletes or executes anything.
- Serve only from configured skill roots.
- Validate skill names and relative paths; enforce containment after path resolution.
- Reject symlink, junction and reparse-point escapes.
- Skill files and references have a 256 KiB limit, including catalog reads.
- Never put secrets in skill files or tool results.
- Never commit API keys, credentials, tunnel identifiers, personal skills or machine-specific configuration.

## Local startup

Use Python 3.11 or newer in the repository's `.venv`. From the repository
root, install SkillBridge into that environment and launch it over stdio. For
example, with uv and PowerShell, run

```powershell
uv pip install --python .\.venv\Scripts\python.exe .
$env:SKILLBRIDGE_ROOTS = 'C:\path\to\authorized-skills'
.\.venv\Scripts\python.exe -m skillbridge
```

Set the same environment variable when launching the command from an MCP client.
On macOS and Linux, use a value such as
`SKILLBRIDGE_ROOTS=/path/to/authorized-skills .venv/bin/python -m skillbridge`.
For multiple roots, separate absolute directory paths with semicolons on Windows
or colons on macOS and Linux. Roots are checked in order and the first matching
skill directory wins.

Each root contains skill directories as direct children. A skill directory
contains a UTF-8 `SKILL.md` and any supporting files. For listing, start the
manifest with YAML frontmatter delimited by `---` lines. Include a `name`
matching the directory exactly and a non-empty string `description`.
Pass relative reference
paths such as `docs/guide.md`. Keep authorized roots and their parents under
operator control, and grant the server only the filesystem access it needs.

Install the `.[dev]` extra into the same environment to run the synthetic-fixture
tests. On Windows, run `.\.venv\Scripts\python.exe -m pytest`. The tests launch
the server as an MCP subprocess.

### Launching through tunnel-client

Use the absolute path to the repository's virtual environment Python as the
executable. On Windows it is `<repo>\.venv\Scripts\python.exe`. On macOS and
Linux it is `<repo>/.venv/bin/python`. Pass `-m` and `skillbridge` as arguments
and set `SKILLBRIDGE_ROOTS` in the child environment. The Windows system Python
on PATH is 3.10.11, below SkillBridge's Python 3.11 minimum.

## Development

Codex and Claude Code can both work on this repository independently. Shared rules live in [AGENTS.md](AGENTS.md); [CLAUDE.md](CLAUDE.md) imports them.

## License

[MIT](LICENSE)
