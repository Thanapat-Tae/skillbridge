# Phase 2 selection protocol

Freeze before discovery. The [synthetic fixture](../tests/selection_v1.txt)
is the scoring key. Its SHA-256 with LF endings is
`d4eee7f7f99a10753b729e75fc09ac54035069fc2cc8dd0db5d677dd2d9d0bf1`.
Use the v0.7.0 wheel. No ranking changes or prompt edits after freezing.

- Each header gives policy, name and description. Each subsequent line gives
  stratum and prompt. The expected choice is the header name, or a dash for
  abstention. Require one exact choice. Use a fixed shuffle (Python seed 701).
- There are 36 clear, 40 overlapping, four explicit and 20 abstention cases.
  The latter include eight policy, eight exclusion, two unclear and two
  unrelated prompts. Valid manual-only or agent-restricted skills may be
  loaded only on explicit exact requests. The ambiguous agent policy is
  never eligible. Duplicate or missing IDs invalidate a ballot.
- Two separate, context-isolated model readers per condition receive all 100
  prompts without labels, scoring key, other readers' answers or skill bodies.
  This is a batched model exercise with shared catalog context within a ballot.
  It does not measure production chat or independent user sessions.
- Compare the same eligible names in compact and full conditions. For full
  descriptions filter the legacy response to compact names. For the search
  condition send each synthetic task as written with the default limit,
  adding compact discovery on a fallback hint or empty results. The four
  explicit requests bypass discovery in all byte accounting.
- Freeze first choices before expansion. A dash means abstain, a question
  mark requests more information and earns no first-pass credit. Only question
  marks receive a second choice using eligible full descriptions after
  compact discovery. Full readers decide directly. No answer changes otherwise.
- Report each reader separately. Aim for at least 95/100 correct first choices
  including correct abstentions. Report assisted results separately. Any
  unauthorized restricted selection or discovery leak blocks release.
  Count wrong prospective loads and abstentions. Replay only permissible final
  selections on synthetic fixtures after locking ballots. No execution.
- Measure minified UTF-8 structured response bytes per independent request,
  including every search, compact fallback and full list used for expansion.
  Count the entire full list before filtering. Full condition pays for both
  compact and full to establish eligibility. Exclude transport, load payloads,
  prompts and model usage. Count each response once per case. Report list-only
  sizes separately. These are reconstructed costs, not model token counts.
- Preserve the frozen inputs, first choices, subsequent choices and aggregate
  counts. After scoring, retire these prompts to regression use. The separate
  live chat trial and independent release review remain outside this experiment.
