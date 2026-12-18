# Phase 2.1 · Put the distinguishing sentence first

**Question.** Can authors reduce deferrals on identical 80-character previews
without changing SkillBridge? Keep every server input, output and policy rule
as in [the frozen contract](contract-v1.md). No installation or skill edits.

## Before scoring

1. Use the released v0.7.0 wheel. Replay the earlier 100 tasks only for
   regression checks. Freeze a second independent synthetic catalog, tasks
   and key before generating new packets. Shuffle the 100 rows using seed
   702. Keep the same category counts and exact-choice scoring as in
   [Phase 2](selection-v1-protocol.md). Check for duplicate tasks.
2. Compare two synthetic copies. In the original, keep every description.
   In the variant, consider only automatic entries sharing identical
   shortened previews, with a shared opening sentence followed by a single
   distinct self-contained sentence of up to 79 characters. Move that
   second sentence to the front for the whole group. Keep all words, names,
   policy files and task inputs. Skip incomplete or ambiguous rewrites.
   This is an authoring experiment limited to reviewed synthetic fixtures.
3. Use a separate blinded reader for compact discovery and two for search
   in each condition. Give no reader both versions, labels, target counts,
   skill bodies or scores. Use identical directions within each mode.
   Search each non-explicit request as written. For a fallback hint or
   empty list, show the eligible compact catalog. Otherwise restrict choices
   to the shortlist. Explicit requests bypass discovery.
4. Lock first choices before providing full eligible descriptions for
   deferred rows only. Score an exact name or correct abstention as one.
   A request for more context scores zero on that pass. Recheck synthetic
   loads, permissions and expanded answers. Count all discovery response
   bytes as in Phase 2, including requests made on fallback.

## Decision

Aim for 95/100 first decisions per variant reader, fewer full expansions and
no extra wrong loads. Report compact fallback separately from full expansion.
Flag eligibility changes or unauthorized selection as blockers. Check top-five
losses and fallback changes because reordering sentences can change phrase
matching. Report each reader, even on a miss. Never tune on the new results.
A positive result supports guidance for authors where this pattern occurs.
It cannot establish a general accuracy gain, real token savings, a live chat
result or a reason to silently rewrite other people's descriptions.

Frozen LF SHA-256 of [the second fixture](../tests/preview_v1.txt)

`543a5a91479dab464d11e1ea06930004772b4e35ace3360d9123a739c0bddca6`
