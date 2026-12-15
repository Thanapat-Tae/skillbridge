# SkillBridge v0.4.0

## Compact discovery

Pass `{"compact": true}` to `list_skills` to see short descriptions for
automatic selection. Each preview is at most 80 Unicode code points,
including a trailing ellipsis when shortened. A preview may cut a word
or omit an exclusion. If in doubt, look up the full description with
`list_skills()` and consider only names from the compact result.

## Compatibility and policy

- The optional boolean `compact` defaults to false. Existing calls without
  arguments keep their full descriptions, frontmatter filter and output shape.
  Clients that validate an exact input schema should refresh it.
- Compact mode also checks the optional `agents/openai.yaml` invocation
  policy. A restrictive, ambiguous or unreadable policy can remove a skill
  from the compact results even when the full catalog lists it.
- Inspection and compact discovery distinguish a missing policy from an
  invalid policy path. If absence cannot be confirmed, automatic use is
  blocked. Windows may require permission to list the parent directory.
- All four tools remain read-only. Exact-name access is unchanged.
  No additional runtime dependency, search index or background service is required.

## Upgrade and rollback

Install the new version in a separate environment and keep the previous
environment available. Point the tunnel client at the new interpreter,
restart it, and refresh the plugin in ChatGPT. Check that the tool schema
shows the optional boolean and try both listing modes. To roll back, restore
the previous interpreter, restart the client, and refresh the plugin again.
No skill migration is needed.

## Verification and limits

In a [live ChatGPT test](verification.md#v040-compact-discovery), compact
mode reduced the serialized structured result by 68.3% on a synthetic catalog.
The extra policy checks can increase local listing time. Automatic routing,
token consumption and subscription savings remain unverified.
