# SkillBridge Proposal v1.0

**Status:** Proposal only  
**Purpose:** Let Tae request an existing skill in an ordinary ChatGPT conversation and have the connected service provide its instructions for that reply.

## Proposal

Use a connected MCP plugin plus a short global custom instruction to support this user convention:

```text
/SkillBridge caveman
/SkillBridge pessimist Review this approach.
```

This is not a native ChatGPT slash command. The instruction asks ChatGPT to call the connected SkillBridge tool when the convention appears, then apply the returned skill to the current request. Whether normal ChatGPT reliably invokes a connected MCP plugin from this convention, and whether the account supports the required connection, are unverified and must be checked in the proof of concept.

## MVP behavior

1. Parse the exact requested skill name from `/SkillBridge <name>`; treat any remaining text as the user's task.
2. Resolve that exact name against the configured, authorized skill roots and read its existing `SKILL.md`.
3. Return the file contents to ChatGPT, which applies the instructions in its response.
4. If that skill explicitly needs a supporting file, allow one explicit read by relative path through `read_reference(name, path)`.

Expose only these read-only operations:

- `load_skill(name)`: exact-name lookup and read of the skill's `SKILL.md`.
- `read_reference(name, path)`: read a supporting file within that same skill directory when needed.

Do not add skill search, discovery, editing, installation, execution, synchronization, or a compatibility framework. The service must not follow paths outside configured roots. Validate names and relative paths, enforce path containment after resolution, and reject symlink or reparse-point escapes. Use an appropriate authorized backend or shared library reachable by the connected service; local files are not automatically accessible just because ChatGPT is connected. Do not place secrets in skill files or tool results.

Ordinary use is in normal ChatGPT Chat. It requires no Project, manual file upload, or Work mode. The MVP does not modify existing skills or configure the user's machine.

## Setup shape

- A connected MCP plugin exposes the two read-only tools.
- A short global custom instruction tells ChatGPT to use SkillBridge for the user's `/SkillBridge` convention and apply the retrieved instructions to the request.
- The user connects the plugin and authorizes only the skill roots intended for use.

The plugin connection and custom instruction are proposed setup steps, not part of this proposal-writing task.

## Acceptance

Run one clean test in a fresh, ordinary ChatGPT conversation:

1. Connect the plugin and make the authorized skill library available to its service.
2. Enter `/SkillBridge caveman Explain this code.` with an existing, identifiable `caveman/SKILL.md`.
3. Observe that the connected tool retrieved that exact file and that the answer objectively follows its applicable instructions.

Pass only if retrieval of the named file and application of its instructions are both observed. If ChatGPT does not invoke the plugin or the required connection is unavailable, record that compatibility result; do not treat a manually pasted skill as a pass. No baseline study or extended experiment is required.

## Out of scope

- Native slash-command registration or guaranteed automatic invocation.
- Searching or listing skills.
- Projects, manual uploads, and Work mode for ordinary use.
- Skill execution, editing, installation, synchronization, or cross-client compatibility.
- Any implementation, installation, or configuration change.
