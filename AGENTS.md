# AGENTS.md — shared rules for Codex and Claude Code

These rules apply to every agent working in this repository. `CLAUDE.md` imports this file, so both agents follow the same contract.

## Source of truth

- Scope: [docs/proposal.md](docs/proposal.md) (v1.2 plus the v0.5.0 search amendment). Do not expand it.
- The server exposes only `search_skills(query, limit=5)`, `list_skills()`, `load_skill(name)`, `read_reference(name, path)` and `inspect_skill(name)`.
- List only frontmatter names and descriptions. Use configured root precedence, deduplicate, sort by name, and report unusable metadata explicitly.
- `inspect_skill(name)` reports metadata about one skill on demand: a bounded inventory of supporting-file paths, kinds and sizes; the status of companion skills it references, one level deep; and declared or inferred requirements as bounded identifiers. It returns no file contents, descriptions or instructions, and catalog scans never inspect skills.
- ChatGPT selects skills. The only ranking allowed is deterministic lexical search over automatic names and descriptions, using the compact discovery policy. Do not add server-side AI, embeddings, other ranking or search, editing, installation, execution, runtime probing, MCP proxying, caching, recursive dependency graphs, synchronization or compatibility features.

## Stack

- Python 3.11+, source in `src/skillbridge/`, tests in `tests/`.
- MCP over stdio. The tunnel client runs outside this repo.
- Keep runtime dependencies minimal; justify every new one in the PR description.

## Security rules (non-negotiable)

- Every tool is read-only and annotated `readOnlyHint: true`.
- Accept skill names matching `^[a-z0-9][a-z0-9-]*$` only; resolve against configured roots.
- Resolve every requested path, then confirm it is inside the skill directory. Reject `..`, absolute paths, drive letters, UNC paths, symlinks, junctions and other reparse points.
- A directory listing never authorizes anything. Before a name, size or other metadata reaches a response, verify the actual object: no link or reparse point, a regular file with one link (or a directory), inside the skill. Omit hidden and invalid names entirely. Enforce traversal, output and parsing budgets.
- Extract only explicitly permitted identifiers from metadata. Never return arbitrary YAML values, URLs, environment values, credentials, command arguments or machine paths.
- Return explicit errors for missing skills or files; never fall back to a guess.
- Never log or return file contents outside the authorized roots.
- Never commit API keys, credentials, tunnel identifiers, real skill roots, personal skills or machine-specific config. Use placeholders and test fixtures.

## Working independently

- Work on a feature branch; one agent per branch. Never push directly to `main`.
- Write or update tests in `tests/` for every behaviour change, including the path-escape cases above.
- Test fixtures must be synthetic skills under `tests/`, never copies of real skills.
- Before committing, inspect `git status` and `git diff --cached` for secrets and unrelated files.
- Do not rewrite other agents' commits or force-push shared branches.
- Do not publish releases or change repository visibility without the owner's approval.
