# SkillBridge 1.x public contract

**Phase 1 baseline · 18 December 2026**

Frozen for compatibility testing against [v0.7.0](https://github.com/Thanapat-Tae/skillbridge/releases/tag/v0.7.0).
The 1.0 release decision remains open. The [readiness audit](audit-v1.0.0-readiness.md)
records the earlier evidence and release gates.

## Client interface

SkillBridge serves exactly five read-only MCP tools over stdio. Each advertises
`readOnlyHint: true`. No tool writes, installs, runs or synchronizes skills.
The [schema snapshot](../tests/contract_v1.json) records all inputs, defaults,
required fields, output structures and enum values advertised by the baseline.

| Tool | Accepted arguments | Successful result |
| --- | --- | --- |
| `list_skills` | Optional boolean `compact`, default `false` | Structured `skills` and `errors`, both arrays sorted by name |
| `search_skills` | Required nonblank string `query` of 1–512 Unicode code points, optional integer `limit` from 1 to 20, default 5 | Structured ranked `skills`, booleans `has_more` and `needs_fallback`, array `errors` and integer `error_count` |
| `load_skill` | Required string `name` | One text item containing the selected `SKILL.md` |
| `read_reference` | Required strings `name` and `path` | One text item containing the requested supporting file |
| `inspect_skill` | Required string `name` | Structured `name`, `invocation`, `files`, `companions`, `requirements`, `truncated` and `warnings` |

Read structured results from `structuredContent`. The two text tools preserve
UTF-8 text and line endings. Their output schemas are null in the snapshot.
Clients should send only documented arguments. The original three tools
(list, load, read) tolerate extra keys for compatibility. Inspect and search
reject them. Search rejects boolean and string limits. Send the indicated
JSON types to every tool, regardless of SDK coercion.

## Choosing a skill

1. When a user explicitly asks to use a skill by exact name, load it directly.
   A mention alone does not imply a request.
2. For a task, search with short, non-sensitive keywords. For browsing, start
   with compact listing. Each candidate has a `name` and a `description`.
   Search matches names and full descriptions, excluding bodies and references.
   Both discovery paths cap previews at 80 Unicode code points, replacing the
   tail with a single ellipsis after the first 79 when shortened.
3. Treat `needs_fallback` as advice. If true, empty, uncertain or missing a
   likely match, use `list_skills(compact=true)`. When a preview is unclear,
   expand only those eligible names using the full list. Check restrictions
   before use. Continue without a skill if none applies.
4. Inspect a selected skill when dependencies or files matter. Read only
   specific references needed for the task. A skill's contents never grant
   permission to run a command.

**Eligibility.** The default list and `compact=false` preserve full descriptions
and the original frontmatter filter. Valid `disable-model-invocation: true`
entries are omitted. An agent policy alone can still leave an entry in the
full list. Compact listing and search recheck the winning manifest and optional
`agents/openai.yaml` on each call. They return only automatic candidates.
A restrictive, conflicting or uncertain policy cannot enable automatic use.
A catalog entry never authorizes a subsequent read. Explicit-only names remain
accessible by exact name. The client must enforce user intent.

**Ranking.** For unchanged inputs and library state, the same version ranks
deterministically. An eligible exact name after trimming and case folding
comes first with `needs_fallback=false`. This normalization applies only
to search. Zero matches return an empty array, `has_more=false` and
`needs_fallback=true`. A nonempty result can still need fallback.
`has_more` means other matches exist beyond the limit, independent of confidence.
There is no pagination token. Weights, synonyms, non-exact order and uncertainty
thresholds may evolve within 1.x subject to regression tests and evaluation.
Clients must not treat a rank or a false fallback flag as approval.

## File and inspection boundaries

Use one or more absolute local directories in `SKILLBRIDGE_ROOTS` separated by
the platform path separator. Names match `^[a-z0-9][a-z0-9-]*$` exactly.
The first matching skill directory wins. An absent name in an available
root permits lookup in the next root. If an earlier root is unavailable,
an exact lookup fails instead of silently selecting a lower-priority copy.
Restore the root and retry. A later copy cannot repair missing
or malformed metadata or bypass restrictions. A catalog requires a matching
frontmatter name and nonblank description. Loading requires a readable manifest
and can still succeed when metadata is invalid.

References require a manifest and a relative path inside the selected directory.
Both slash styles separate segments. Reject absolute, drive, UNC, empty,
dot-prefixed, traversal, device and alternate-stream paths. File checks reject
links, reparse points and multiply linked files. Reads are limited to 256 KiB
per UTF-8 file. See [security and trust assumptions](security.md), including
the requirement to control writes to the roots and their parents.

Inspection reports `automatic`, `explicit_only` or `unknown`. Inventory entries
give relative paths, kinds, byte sizes and a size-limit flag. They provide no
file contents or guarantee of future readability. Companion status and
declared or inferred requirements are hints. Check warnings and `truncated`
before assuming coverage. Limits are 512 examined entries, four levels,
128 files, 16 companions, 32 requirements, 64 items or tokens per metadata
list and 64 KiB for the serialized MCP tool result. Unsafe entries are withheld.

## Failure handling

- Invalid root configuration prevents startup and exits with code 2. Failure
  to list an authorized root fails discovery for the call.
- Invalid requests, missing files and denied reads return MCP tool errors
  (`isError=true`). Do not infer a replacement name or try another root.
  File-check errors omit local paths and contents. Avoid sending secrets in
  any argument. Validation errors can reflect the supplied input.
- A malformed manifest in a resolved directory can coexist with successful
  results. Listings include per-entry `{name, error}` records. Search returns
  the first five such records at most and counts all of them in `error_count`.
  An invalid entry's name can appear in errors. Inspection can instead report
  `unknown` with warnings when readable metadata is invalid.
- An interrupted transport may leave a request unanswered. Reconnect and
  initialize a new session before retrying. Results can change between calls.

## Maintaining 1.x

Preserve the five tool names, required arguments, defaults, accepted valid
calls, response types, existing fields, enum meanings, access boundaries and
failure categories. Breaking changes require a new major version and migration
guidance. Review compatible optional additions in a minor release. Clients
should ignore unknown response fields. Human-readable wording, schema titles,
JSON key order, internal Python APIs, installer internals and a host's automatic
selection decisions are outside the stability promise.

Run `python -m pytest -q tests/test_contract_v1.py` for the focused check and
`python -m pytest -ra` for the full suite. The regular Windows and Ubuntu CI
jobs discover these tests. The snapshot comes from MCP `tools/list` on the
released v0.7.0 wheel, keyed by name with input schema, output schema and
read-only hint. A literal comparison also flags cosmetic SDK changes for
review. Investigate every difference against the released baseline before
changing the fixture. Record the reason, compatibility impact and test coverage
in the same review. Never regenerate it from a failing build just to pass CI.
