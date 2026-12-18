# Phase 2.2 · Selection against an installed catalog

18 December 2026 · SkillBridge v0.7.0

## What the checks measure

Separate directed connector checks from a blinded batch evaluation. For
the live checks, choose the skill without giving its name. Ask the client
to load only a relevant skill and stop before execution. Record the calls,
fallback and load success. Count a correct decision to skip as a success.
Use five isolated Work Mode checks (four relevant, one unrelated) and
request one independent normal-chat check. Report user observations
separately. This tests automatic choice after directing the client to
SkillBridge. It cannot measure whether a host enables the connector itself.

The following batch protocol is frozen before ranking or reader decisions.
The live checks use separate requests and are excluded from the batch.

- Use the actual production compact catalog in its returned order. Author
  100 new, non-sensitive, task-like prompts with one preassigned answer per
  row. Include 80 positives and 20 no-match cases, six prompts in Thai and
  94 in English. Use ordinal IDs, zero for abstention and Python shuffle
  seed 722. These are constructed requests, not a random user traffic sample.
- Rank each whole prompt locally against eligible full metadata with the
  released ranker and default limit five. Verify the compact snapshot against
  the connector. Report top one and top five on positives, hint rates,
  misses without a hint and unnecessary loads under a hypothetical client
  that takes the first unflagged hit. Never perform those hypothetical loads.
- Give two isolated readers compact discovery, and two search plus compact
  on a hint or empty shortlist. All use the same 100 shuffled tasks, no
  key or other ballots. Search readers can use the shared compact dictionary
  only for in-scope names. Ask for one name, abstention or deferral per row.
  Lock first choices before offering eligible full descriptions only on
  deferrals. Do not reveal the intended labels or change answers after review.
- Score exact first choices including correct abstention. Count deferrals
  as zero initially. Report each reader against 95/100, wrong proposed
  loads, unsupported names and full expansions. No skill body loads in the
  batch. A policy violation blocks release. Retire the prompts after use.
- Reconstruct discovery costs in minified UTF-8 structured JSON. Charge for
  every search, compact response on fallback, and full listing on deferral
  after compact. Exclude prompts, transport, loaded bodies and model usage.
  Save only aggregate results in Git. Omit personal catalogs, private
  labels, roots, tool outputs and identifiable diagnostics.

Private batch key SHA-256, minified UTF-8 pairs with final LF

`66b185c469f9f12caa78b24118d89cf2c2d9fb0a227a9dd613cb547212412c1a`

Separate live key SHA-256, fixed before the individual checks

`3b11f07fb1493d7660717c30bab4725f2d0ddea5609c60dfe2146ef8fb0722d7`
