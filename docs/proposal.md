# SkillBridge Proposal v1.1

**Status:** Approved MVP scope

**Purpose:** Let Tae use existing skills in ordinary ChatGPT conversations, with explicit selection or selection by ChatGPT.

## Invocation

A connected MCP plugin and a short custom instruction can support these
conventions in ordinary ChatGPT chat:

| Convention | ChatGPT behavior |
|---|---|
| `/skillbridge` | Use `list_skills()` to select relevant skills for the current conversation. |
| `/skillbridge <task>` | Use `list_skills()` to select relevant skills for the specified task. |
| `/skillbridge <skill-name> [task]` | Use `load_skill(name)` to apply the named skill to the supplied task or current conversation. |

Give a known, exact skill name at the start of the command precedence over a task.
When the first token is ambiguous, ChatGPT can compare it with the catalog before
interpreting the remaining text. For automatic selection, ChatGPT uses the
returned descriptions, loads each selected skill, and applies its instructions.
These conventions use ordinary chat text. Reliable invocation and account
compatibility still need to be checked in a connected proof of concept.

## MVP behavior

The MCP server exposes exactly three read-only tools:

- `list_skills()` returns skill names and descriptions from YAML frontmatter in
  `SKILL.md`. The `name` must exactly match the skill directory and the
  `description` must be a non-empty string. The response contains a `skills`
  array and a per-skill `errors` array, each ordered by name. It contains only
  metadata and error messages.
- `load_skill(name)` reads the exact skill's `SKILL.md`.
- `read_reference(name, path)` reads a supporting file at a relative path inside
  that skill directory.

Configured roots are checked in order. The first matching skill directory
wins, and listings contain at most one entry per name. Missing or malformed
metadata produces a per-skill error in the catalog. Later copies do not replace
a first match with unusable metadata. Explicit loading remains available for
authorized skills whose `SKILL.md` is readable.

The service uses authorized local roots. It validates names and relative
paths, enforces containment after resolution, and rejects links, junctions and
other reparse points. Unsafe directories are excluded from listings. File
contents outside the authorized roots must never be returned or logged.

## Setup

Authorize the intended directories and configure them as the server's roots.
A connected plugin can expose all three tools. A custom instruction can teach
ChatGPT the invocation conventions and how to use each tool.

## Acceptance

First verify locally that MCP stdio exposes exactly three read-only tools and
that the catalog preserves metadata, root precedence and the authorized-path
boundaries.

For a connected proof of concept, run both forms in a fresh, ordinary ChatGPT
conversation with a synthetic skill library:

1. Send `/skillbridge caveman Explain this code.` and observe the exact skill
   load and the application of its instructions.
2. Send `/skillbridge` using a relevant conversation, or send
   `/skillbridge Explain this code.` for a specified task. Observe the catalog
   call, ChatGPT's selection, the selected skill load, and application of its
   instructions.

Record any connection or invocation limitation. The proof requires observed
tool calls and does not count manually supplied instructions.

## Out of scope

- Native slash-command registration or guaranteed automatic invocation.
- Server-side skill selection, AI models, embeddings, rankings or search.
- Skill execution, editing, installation, synchronization or compatibility
  layers.
- Tunnel configuration, plugin registration and account setup in this change.
