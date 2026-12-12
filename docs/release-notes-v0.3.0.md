# SkillBridge v0.3.0

## New: `inspect_skill(name)`

A fourth read-only tool reports metadata about one skill, on demand:

- **Supporting files:** paths, kinds (`script`, `reference`, `asset`,
  `metadata`, `other`), sizes, and whether each file fits the 256 KiB read limit.
  No contents.
- **Companion skills** it references, resolved one level deep, by status only:
  `available`, `explicit_only`, `missing`, `invalid` or `unknown`.
- **Requirements** such as runtimes, CLIs, MCP servers, agents and host tools,
  labeled `declared` (from metadata) or `inferred` (from narrow patterns in the
  instructions). These are hints, not evidence of installation or authorization.

The tool never runs, installs or probes anything.

## Security

- Before a file name or size is reported, the server verifies the object itself
  rather than trusting a directory listing. Symlinks, junctions, hard links,
  reparse points, hidden names and entries replaced during the walk are omitted.
- Budgets cap every inspection: 512 entries examined, depth 4, 128 files, 16
  companions, 32 requirements and a 64 KiB result.
- YAML metadata is read as nodes at fixed keys, and only narrow identifiers are
  returned. URLs, headers, environment values, arguments and descriptions never
  are.

## Compatibility

`list_skills`, `load_skill` and `read_reference` are unchanged: comparing 596
responses with v0.2.2 found no differences. An interleaved benchmark found no
regression beyond noise. Use **Refresh** in the ChatGPT plugin settings to see
the new tool. No configuration changes are needed.

## Known limitations

- Inference is deliberately narrow. Unusual phrasing will not be detected, and
  some quoted words in a Skill tool sentence may be reported as missing
  companions.
- Local verification ran on Windows only. POSIX-specific tests run in CI.
- `inspect_skill` has not yet been checked live in ChatGPT.

See the [verification record](verification.md#v030-local-verification).
