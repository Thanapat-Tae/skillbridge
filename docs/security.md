# Security

## Network boundary

```text
ChatGPT on the web
  -> OpenAI Secure MCP Tunnel
  -> tunnel-client on your computer
  -> local SkillBridge over MCP stdio
  -> authorized skill folders
```

`tunnel-client` makes outbound HTTPS connections to OpenAI. The setup needs no
public URL, open inbound port, port forwarding, or inbound firewall exception.
It launches SkillBridge locally over stdin and stdout. SkillBridge implements
no OAuth. ChatGPT access comes through the tunnel. [OpenAI Secure MCP Tunnel guide](https://developers.openai.com/api/docs/guides/secure-mcp-tunnels)

While the tunnel runs, connected ChatGPT sessions can request files inside
authorized skill folders. Stop the client when you finish using it.

## Authorized files

- Point `SKILLBRIDGE_ROOTS` at dedicated skill folders. Keep those folders and
  their parents writable only by you. Avoid authorizing your home folder or a
  whole drive.
- Each skill must be a direct child of an authorized root. Names may contain
  lowercase letters, digits, and hyphens, starting with a letter or digit.
  Catalog entries require YAML frontmatter with a matching `name` and a
  non-empty string `description`. Exact-name loading requires a readable
  `SKILL.md`.
- The first configured root with a matching skill takes precedence. The
  catalog deduplicates skills by name, sorts them by name, and reports bad
  metadata as errors. A later copy cannot replace a first match with missing
  or invalid metadata.
- Skill files and references must be UTF-8 and are limited to **256 KiB per
  file**, including catalog reads.
- References must be relative paths inside the chosen skill directory.
  Traversal with `..`, absolute paths, drive letters, UNC paths, device names,
  and alternate data streams are rejected. On typical Windows filesystems
  references are case-insensitive. Skill names must match exactly.
- Resolved paths must remain within the authorized skill directory.
  SkillBridge rejects symlinks, junctions, hard links, and other reparse
  points, even when they target files inside the skill folder. This includes
  cloud placeholders such as OneDrive files that are not stored locally. Use
  plain local files. On Windows the server also checks the real path of the
  opened file before it reads it.

The MCP tools only read metadata and files. They never write, delete, or
execute skills. Errors from the server's file checks omit file contents
and local paths.

## Data and skill trust

When ChatGPT calls `list_skills()`, the complete catalog of usable skill names
and descriptions from the authorized roots is sent to ChatGPT, subject to root
precedence and deduplication. It also reports manifest or metadata errors for
skill folders it can resolve. It does not include skill bodies or supporting
files. Keep sensitive information out of names and descriptions, even for
skills you do not intend to load.

Treat anything in an authorized skill as material that may be sent to OpenAI
when ChatGPT uses it. Keep passwords, credentials, and personal data out of
skill files. Only authorize skills you trust. A malicious skill can steer
ChatGPT's answers through its instructions.

## Credentials

Keep the runtime API key in a password manager and pass it through
`CONTROL_PLANE_API_KEY` for the client session. Keep it out of command lines
and files. The YAML profile stores the tunnel ID and references the
environment variable.

When `tunnel-client` launches SkillBridge over stdio using its configured
MCP command, the child inherits the client's process environment. This can
include `CONTROL_PLANE_API_KEY` when it is set in that environment. The
inheritance is local to the process launch. SkillBridge's MCP tools do not
return the process environment or forward it to ChatGPT.

Keep tunnel IDs, API keys, profiles, and real skill folders out of Git.
[Runtime API key setup](installation.md#create-a-runtime-api-key)
