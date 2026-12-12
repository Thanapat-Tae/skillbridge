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

- Each directory is listed through a verified open handle or descriptor, and
  every entry must be the object its listing named before its name or size is
  reported. Symlinks, junctions, hard links, reparse points and hidden names are
  omitted. Entries that cannot be verified are withheld with a fixed warning.
- Budgets cap every inspection: 512 entries examined, depth 4, 128 files, 16
  companions, 32 requirements, 64 items per metadata list, and 64 KiB for the
  complete serialized MCP result. Reaching any budget is reported.
- YAML metadata is read as nodes at fixed keys. Values reached through YAML
  aliases are ignored, only complete narrow identifiers are returned, and
  malformed YAML yields a fixed warning.
- Companion status uses the same invocation decision as direct inspection.
- `inspect_skill` refuses arguments other than `name`. A manual-only skill can
  be inspected by exact name, like `load_skill`; ChatGPT is told to do so only
  on an explicit request.

## Compatibility

`list_skills`, `load_skill` and `read_reference` are unchanged for valid input:
comparing 596 responses with v0.2.2 found no differences. An interleaved
benchmark found no regression beyond noise.

One intentional exception: in v0.2.2, a single SKILL.md whose frontmatter has a
Unicode escape beyond U+10FFFF (such as `"\U00110000"`) failed the whole
`list_skills` call with a raw parser message. That skill is now reported in
`errors` as `Malformed frontmatter`, and the other skills are still listed. Use **Refresh** in the ChatGPT plugin settings to see
the new tool. No configuration changes are needed.

## Known limitations

- Inference is deliberately narrow: three instruction forms for companions,
  and well-known command names in code for requirements. Unusual phrasing is not
  detected.
- Local verification ran on Windows only. POSIX-specific tests run in CI.
- `inspect_skill` has not yet been checked live in ChatGPT.

See the [verification record](verification.md#v030-local-verification).
