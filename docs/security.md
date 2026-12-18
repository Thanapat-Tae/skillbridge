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

Compact discovery also checks the optional agent policy. If a policy entry
appears during the absence check, or its parent cannot be verified, the
skill is excluded from automatic discovery. The default full catalog still
uses the frontmatter filter alone. When using it to expand a preview,
restrict automatic selection to names from the compact result. Neither
listing mode grants permission to execute a skill.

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
precedence and errors. It never lists catalogs or other skills. Like
`load_skill`, it works for a manual-only skill named exactly; ChatGPT is told to
inspect one only after an explicit request by exact name. That instruction is
advisory.

- **Supporting files.** The server walks the skill folder without following
  links and without reading contents. Each directory is opened and verified
  first: no link or reparse point, at exactly its expected path, and, below the
  skill folder, the very object its parent listed. It is then listed through
  that open handle (Windows) or descriptor (POSIX), so replacing its path
  afterwards cannot add entries or change what is counted. Before a path or
  size is reported, the entry is opened by itself and must be the object the
  listing named: a plain directory, or a regular file with one link. Symlinks,
  junctions, hard links, reparse points, devices, pipes, hidden names and names
  `read_reference` could not address are omitted. An entry that cannot be
  verified is withheld and reported with the fixed warning "Some supporting
  files could not be inspected". That happens when a directory is replaced
  before it is opened and, on Windows, where each entry is reopened by path,
  when it is replaced during its listing. On POSIX entries are examined through
  the open descriptor, so a later replacement leaves the result unchanged.
- **Budgets.** At most 512 entries examined (the server reads one more to learn
  that more exist), 4 path levels, 128 files, 16 companions, 32 requirements,
  and 64 items or tokens from any metadata list. The complete MCP result, as
  serialized, including its structured content and the text copy of it, stays
  within 64 KiB; trailing files are dropped to fit. Every budget that is reached
  marks the result `truncated`, with a fixed warning.
- **Metadata.** Frontmatter and `agents/openai.yaml` are parsed as YAML nodes,
  without constructing values or expanding aliases, and are read only at fixed
  keys. A value that a YAML alias refers to is ignored wherever it appears, so an
  alias cannot copy an unrelated setting into an extracted field. Only complete
  identifiers that match narrow patterns are returned: skill names, runtime and
  CLI names, MCP server names, agent names and recognized host tool names.
  Malformed YAML produces a fixed warning, never parser text. URLs, headers,
  environment values, command arguments and descriptions are never returned,
  and nothing outside those keys is.
- **Inferred requirements** come only from the first word of command lines in
  code, for a fixed set of well-known runtimes and CLIs, and from quoted
  `subagent_type` values. They are hints, not evidence that a tool is installed
  or authorized.
- **Inferred companions** come only from a line that consists entirely of one
  invocation of one skill, optionally as a list item and with a final period:
  ``Use the `name` skill`` (or `invoke`, `load`, `run`, `call`),
  `Call the Skill tool for "name"` (or `use`, `invoke`; `with`), or
  `Skill("name")`. The one two-name form is
  `Call the Skill tool twice, for "first" and "second"`, where the count matches
  the names. Anything else on the line, such as a negation, a condition or an
  unmatched extra name, means no inference: a missed companion is preferred to an
  invented one. Lines are read once, lines over 160 characters are skipped, and
  inference stops after 64 matches with a fixed warning.
- **Companion skills** are resolved one level deep, with the same invocation
  decision as direct inspection. Only their status is returned: `available`,
  `explicit_only`, `missing`, `invalid` or `unknown` (for a location that is
  unsafe or unreadable). Nothing from a companion's frontmatter or body is
  returned.
- **Invocation policy** never weakens an explicit-only restriction. The result
  is `explicit_only` when `agents/openai.yaml` disagrees with the frontmatter,
  and also when a policy cannot be read with certainty: a value reached through
  a YAML alias or merge key, a duplicate key, a value that is not plainly `true`
  or `false`, or an `agents/openai.yaml` that cannot be read. Frontmatter with a
  top-level merge key is rejected as `Frontmatter merge keys are not supported`,
  in `list_skills` too, because a merge key could carry
  `disable-model-invocation` where the server does not look.
- **Arguments.** The input schema advertises the skill-name pattern.
  Unknown keys trigger a single validation error. The SDK can include
  parts of the supplied input in its error text. Keep secrets out of all
  tool arguments.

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

## Search

Search reuses compact discovery's authorized roots, first-match precedence,
and conservative invocation checks. Query strings are data, never paths,
commands or regular expressions. Matching uses only approved metadata.
No embeddings, external ranking service or persistent index are involved.
The server does not record queries. Clients, transports and validation errors
may expose arguments, so keep secrets and private conversations out of queries.

Ranking is a hint. Treat descriptions as untrusted text and never use a
match, an empty result or an error as authorization. Explicit-only and
ambiguous skills remain excluded from automatic search, even on an exact
name match. Subject to existing file checks, the operator can still request
a manual-only skill by its exact name.
