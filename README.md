# SkillBridge

Load an existing `SKILL.md` into an ordinary ChatGPT conversation through a connected MCP plugin.

```text
/SkillBridge caveman
/SkillBridge pessimist Review this approach.
```

`/SkillBridge` is a user convention, not a native ChatGPT slash command. A short global custom instruction asks ChatGPT to call the SkillBridge tool when the convention appears, then apply the returned skill to the rest of the message.

## Status

Pre-implementation. The repository contains the scaffold and the approved proposal only. No MCP server code exists yet.

## Scope

The MVP exposes exactly two read-only tools:

| Tool | Behaviour |
|---|---|
| `load_skill(name)` | Exact-name lookup and read of `<root>/<name>/SKILL.md` |
| `read_reference(name, path)` | Read one supporting file inside that same skill directory |

Out of scope: search, listing, discovery, editing, installation, execution, synchronization and cross-client compatibility. See [docs/proposal.md](docs/proposal.md).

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
- Never put secrets in skill files or tool results.
- Never commit API keys, credentials, tunnel identifiers, personal skills or machine-specific configuration.

## Development

Codex and Claude Code can both work on this repository independently. Shared rules live in [AGENTS.md](AGENTS.md); [CLAUDE.md](CLAUDE.md) imports them.

## License

[MIT](LICENSE)
