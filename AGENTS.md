# AGENTS.md — shared rules for Codex and Claude Code

These rules apply to every agent working in this repository. `CLAUDE.md` imports this file, so both agents follow the same contract.

## Source of truth

- Scope: [docs/proposal.md](docs/proposal.md) (approved proposal v1.1). Do not expand it.
- The MVP exposes only `list_skills()`, `load_skill(name)` and `read_reference(name, path)`.
- List only frontmatter names and descriptions. Use configured root precedence, deduplicate, sort by name, and report unusable metadata explicitly.
- ChatGPT selects skills. Do not add server-side AI, embeddings, ranking, search, editing, installation, execution, synchronization or compatibility features.

## Stack

- Python 3.11+, source in `src/skillbridge/`, tests in `tests/`.
- MCP over stdio. The tunnel client runs outside this repo.
- Keep runtime dependencies minimal; justify every new one in the PR description.

## Security rules (non-negotiable)

- Every tool is read-only and annotated `readOnlyHint: true`.
- Accept skill names matching `^[a-z0-9][a-z0-9-]*$` only; resolve against configured roots.
- Resolve every requested path, then confirm it is inside the skill directory. Reject `..`, absolute paths, drive letters, UNC paths, symlinks, junctions and other reparse points.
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
