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
  and alternate data streams are rejected. `read_reference` also rejects any
  file or directory segment beginning with `.`, such as `.env` or `.git`.
  This is a filename rule and does not detect secrets. Keep credentials out
  of all skill roots. On typical Windows filesystems references are
  case-insensitive. Skill names must match exactly.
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

When ChatGPT calls `list_skills()`, it receives the discoverable skill names
and descriptions from the authorized roots, subject to root precedence and
deduplication. A valid `disable-model-invocation: true` omits the winning
skill's name and description without falling back to a copy in a later root.
The catalog reports manifest or metadata errors for skill folders it can
resolve. A malformed manual-only flag can therefore expose the name in
`errors`, with no description. The catalog does not include skill bodies or
supporting files. Keep sensitive information out of names and descriptions.

| Mechanism | Type | Guarantee and limits |
|---|---|---|
| Catalog omission | Enforced for discovery | A valid manual-only entry is absent from `skills` and `errors`. Exact-name access through `load_skill` and `read_reference` remains available. SkillBridge cannot tell who selected the name. |
| ChatGPT instruction | Advisory | ChatGPT is told to load a manual-only skill only on an explicit request to use it by exact name. The instruction cannot guarantee model compliance. |

Treat anything in an authorized skill as material that may be sent to OpenAI
when ChatGPT uses it. Keep passwords, credentials, and personal data out of
skill files. Only authorize skills you trust. A malicious skill can steer
ChatGPT's answers through its instructions.

## Skill inspection

`inspect_skill(name)` discloses metadata, so it follows the same authorization as
`load_skill`: the skill is resolved through the configured roots, with the same
precedence and errors. It never lists catalogs or other skills.

- **Supporting files.** The server walks the skill folder without following
  links and without reading contents. A directory listing only proposes names;
  before a path or size reaches the response, the server opens the entry itself
  and confirms that it is a plain directory, or a regular file with one link,
  at its exact verified location. On Windows it opens an attributes-only handle
  that never follows a reparse point and compares the handle's final path with
  the expected path. On POSIX it uses no-follow directory descriptors.
  Symlinks, junctions, hard links, reparse points, devices, pipes, hidden names
  and names `read_reference` could not address are omitted entirely. An entry
  replaced during the walk is omitted, never reported from its new target.
- **Budgets.** At most 512 entries examined, 4 path levels, 128 files, 16
  companions, 32 requirements, and a 64 KiB result. A result that reaches a
  budget is marked `truncated`, with a fixed warning.
- **Metadata.** Frontmatter and `agents/openai.yaml` are parsed as YAML nodes,
  without constructing values or expanding aliases, and are read only at fixed
  keys. Only identifiers that match narrow patterns are returned: skill names,
  runtime and CLI names, MCP server names, agent names and recognized host tool
  names. URLs, headers, environment values, command arguments, descriptions and
  local paths are never returned.
- **Inferred requirements** come only from the first word of command lines in
  code, for a fixed set of well-known runtimes and CLIs, and from
  `subagent_type` values. They are hints, not evidence that a tool is installed
  or authorized.
- **Companion skills** are resolved one level deep. Only their status is
  returned: `available`, `explicit_only`, `missing`, `invalid` or `unknown`
  (for a location that is unsafe or unreadable). Nothing from a companion's
  frontmatter or body is returned. Conflicting invocation metadata is reported
  conservatively as `explicit_only`.

Inspection never runs, installs or probes anything, and it never treats skill
content as permission to do so. Execution, where available, belongs to separate
tools with their own permission boundaries.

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
