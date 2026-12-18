# SkillBridge v0.5.0 - Search by task

Use `search_skills` to find likely skills from short, non-sensitive task
keywords. A request such as `{"query":"Python test fixtures"}` returns up
to five candidates. Set `limit` from 1 to 20 to change the shortlist size.

## Discovery and compatibility

- Search ranks names and full descriptions locally. Each result contains
  a name and a preview of at most 80 Unicode code points. The server does
  not index or execute instructions.
- Search uses the same eligibility checks as compact discovery. Manual-only
  skills stay out of search results, even for an exact match.
- Use `list_skills(compact=true)` when `needs_fallback` is true, the list
  is empty or the match is uncertain. The client can decline every result.
  For a skill the user explicitly names, use `load_skill(name)` directly.
- All five tools are read-only. The four existing tools keep their input
  and output schemas. No new runtime dependency or skill migration is needed.

See [search behavior](search.md) for ranking, error reporting and limits.

## Upgrade and rollback

Keep the previous environment available. Install the release wheel with
Python 3.11 or later in a separate virtual environment. For example, on
Windows, run these commands beside the downloaded wheel.

```powershell
py -3.13 -m venv .venv-050
.\.venv-050\Scripts\python.exe -m pip install .\skillbridge-0.5.0-py3-none-any.whl
.\.venv-050\Scripts\python.exe -c "import skillbridge; print(skillbridge.__version__)"
```

Point your existing MCP launcher at the new interpreter and keep your
skill roots unchanged. Stop the previous process before starting the
replacement. Refresh the SkillBridge tools in ChatGPT and confirm that
`search_skills` appears. For a first installation, see the
[installation guide](installation.md).

For OpenAI tunnel-client 0.0.21 with stdio, the optional
`--mcp.stdio-send-initialized-notification` flag helped when overlapping
calls arrived during initialization. This is a tunnel-client setting.
It still requires a successful initialize request.

To roll back, restore the previous interpreter and launcher settings,
restart the connection, refresh the tools and remove any search-specific
instructions you added.

## Verification

In a 40-query replay, 32 queries had an expected skill. It appeared in the
first five for all 32 and ranked first for 30. All eight unrelated queries
raised the fallback hint, although six still returned suggestions.
[Verification results](verification-v0.5.0.md) explain the sample, response
sizes, startup timing and limitations. Billed token savings were not measured.
