# SkillBridge Proposal v1.2

**Status:** Approved scope. v1.2 adds the read-only `inspect_skill(name)` tool to the
v1.1 MVP; the three original tools are unchanged.

**v0.5.0 amendment.** Add one read-only metadata search operation. The
original four tools retain their input and output contracts. This amendment
leaves final selection with the client.

**Purpose:** Let Tae use existing skills in ordinary ChatGPT conversations, with explicit selection or selection by ChatGPT.

## Invocation

A connected MCP plugin and a short custom instruction can support these
conventions in ordinary ChatGPT chat:

| Convention | ChatGPT behavior |
|---|---|
| `/skillbridge` | Search by task keywords, or browse the compact catalog. |
| `/skillbridge <task>` | Search by non-sensitive keywords and expand to compact discovery if needed. |
| `/skillbridge <skill-name> [task]` | Use `load_skill(name)` to apply the named skill to the supplied task or current conversation. |

Give a known, exact skill name at the start of the command precedence over a task.
When the first token is ambiguous, ChatGPT can compare it with the catalog before
interpreting the remaining text. For automatic selection, ChatGPT uses the
returned descriptions, loads each selected skill, and applies its instructions.
These conventions use ordinary chat text. Reliable invocation and account
compatibility still need to be checked in a connected proof of concept.

## MVP behavior

The MCP server exposes exactly five read-only tools:

- `search_skills(query, limit=5)` ranks automatic candidates by terms from
  their names and complete descriptions. It shares compact discovery's
  authorization, invocation checks, and 80-character preview format. Return
  up to 20 candidates, flags for more results and fallback, up to five
  catalog errors and the total error count. No persistent index.
- `list_skills()` returns skill names and descriptions from YAML frontmatter in
  `SKILL.md`. The `name` must exactly match the skill directory and the
  `description` must be a non-empty string. The response contains a `skills`
  array and a per-skill `errors` array, each ordered by name. It contains only
  metadata and error messages.
  The optional boolean `compact` defaults to false. When true, return
  automatic candidates only, applying the conservative invocation policy
  to the manifest and optional agent policy file. Limit descriptions to
  80 code points with a trailing ellipsis included when shortened.
  This mode does not traverse the supporting-file inventory.
- `load_skill(name)` reads the exact skill's `SKILL.md`.
- `read_reference(name, path)` reads a supporting file at a relative path inside
  that skill directory.
- `inspect_skill(name)` describes one selected skill without returning file
  contents: its invocation setting; a bounded inventory of supporting files
  (relative path, kind, size and whether the size fits the read limit); the
  status of companion skills it references (`available`, `explicit_only`,
  `missing`, `invalid` or `unknown`), resolved one level deep with the normal
  root precedence; and runtime, CLI, MCP, agent and host-tool requirements,
  each marked `declared` (from recognized metadata) or `inferred` (from
  recognized instruction patterns). A declared requirement is not proof that
  it is available, and a companion's status is not permission to load it.

Configured roots are checked in order. The first matching skill directory
wins, and listings contain at most one entry per name. Missing or malformed
metadata produces a per-skill error in the catalog. Later copies do not replace
a first match with unusable metadata. Explicit loading remains available for
authorized skills whose `SKILL.md` is readable.

The service uses authorized local roots. It validates names and relative
paths, enforces containment after resolution, and rejects links, junctions and
other reparse points. Unsafe directories are excluded from listings. File
contents outside the authorized roots must never be returned or logged.

Inspection runs only on request, never during catalog scans. Every file it
reports is verified as a regular, single-link file inside the skill before its
name or size is returned; hidden, linked and otherwise ineligible entries are
omitted. Traversal (512 entries, depth 4), result (128 files, 16 companions,
32 requirements, 64 KiB) and parsing budgets bound each call, and a partial
result says it was truncated.

## Setup

Authorize the intended directories and configure them as the server's roots.
A connected plugin can expose all five tools. A custom instruction can teach
ChatGPT the invocation conventions and how to use each tool.

## Acceptance

First verify locally that MCP stdio exposes exactly five read-only tools and
that the catalog preserves metadata, root precedence and the authorized-path
boundaries.

For a connected proof of concept, run both forms in a fresh, ordinary ChatGPT
conversation with a synthetic skill library:

1. Send `/skillbridge caveman Explain this code.` and observe the exact skill
   load and the application of its instructions.
2. Send `/skillbridge` using a relevant conversation, or send
   `/skillbridge Explain this code.` for a specified task. Observe the search or catalog
   call, ChatGPT's selection, the selected skill load, and application of its
   instructions.

Record any connection or invocation limitation. The proof requires observed
tool calls and does not count manually supplied instructions.

## Out of scope

- Native slash-command registration or guaranteed automatic invocation.
- Server-side skill selection, AI models, embeddings, or search beyond this metadata operation.
- Skill execution, editing, installation, synchronization or compatibility
  layers.
- Runtime availability probing, MCP proxying, dependency installation,
  recursive dependency graphs, chunked or binary file transfer and persistent
  caching.
- Tunnel configuration, plugin registration and account setup in this change.
