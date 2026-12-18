# Phase 2.2 · Installed catalog and live ChatGPT selection

18 December 2026 · v0.7.0 · [Batch protocol](live-selection-v1-protocol.md) frozen at `2292f61`

**Keep search and fallback. Proceed to independent review.** All four readers
met the 95/100 target on the installed catalog. The first search result alone
would have missed 14 of 80 positive requests. A client still needs to judge
which result fits, even when the server does not suggest fallback.

## Live checks

The tasks named the production connector and left the skill choice open.
The instruction was to stop after selecting and loading a relevant skill.
No selected workflow was run. These were six individual checks, separate
from the batch.

| Surface | Task type | Observed calls | Result |
| --- | --- | --- | --- |
| Work Mode | Generated test inputs and shrinking | Search → load | Expected selection and nonempty text |
| Work Mode | Shared terminology and a design decision | Search → load | Expected selection and nonempty text |
| Work Mode | Roadmap dependencies | Search → load | Expected selection and nonempty text |
| Work Mode | Natural writing voice | Search → compact list → load | Expected selection and nonempty text |
| Work Mode | Simple arithmetic | Search → compact list | Correct abstention |
| Normal chat | Surviving test mutations | Search → list → load | Expected selection reported by the user |

Five isolated Work Mode readers used live connector calls. The normal-chat
row comes from a separate user-run chat. The list mode and returned body
were not independently verified there. These checks establish directed
selection with SkillBridge available. They do not establish spontaneous
connector activation in an unprompted chat.

## Installed catalog

The live compact listing had 205 eligible entries. A direct local scan of
the configured roots matched their names and previews in order by digest.
One directory had no top-level manifest. Its diagnostic also appeared in
discovery. The directory was left intact. No assertion is made about any
nested skills. No production settings or personal skills were changed.

The batch used 80 positive requests covering 76 distinct eligible targets
and 20 negatives. Of the positives, 42 concerned one project-management
workflow family. Six requests were in Thai. The tasks were written for this
catalog, often with clear tooling cues. No exact request was reused from
either of the two earlier synthetic fixtures. The cases are now regression
material.

### Server retrieval

| Measure | Result |
| --- | ---: |
| Expected name first | 66/80 |
| Expected name in top five | 76/80 |
| Top-five misses with fallback hint | 4/4 |
| Positive requests with hint | 26/80 |
| Negative requests with hint | 20/20 |
| Negative requests with at least one suggestion | 16/20 |
| Wrong choices if taking the first unflagged suggestion | 2/54 |

The [local evaluator](../benchmarks/evaluate_search.py) on Windows with the
installed 0.7.0 wheel reproduced these retrieval totals. It ranked whole
synthetic requests against eligible names and full descriptions. The
individual Work Mode checks instead allowed readers to choose keywords.
The live connector reproduced the order, previews and fallback flags for
all four top-five misses and both incorrect unflagged leaders.

The four misses concerned performance diagnosis, a disposable design
prototype, editing artificial prose and questioning product assumptions.
In each case the compact catalog supplied the missing option. The two
unflagged leaders confused preparing a verified change for review with
other verification work, and starting a project with starting a milestone.
Two additional isolated readers saw only those live shortlists and chose
the intended entries at ranks three and two. These diagnostic checks do
not enlarge the test set.

### Reader decisions and discovery traffic

| Readers | First correct per reader | Correct abstentions | Wrong proposed loads | Full expansions | Structured bytes per reader |
| --- | ---: | ---: | ---: | ---: | ---: |
| Compact A and B | 100/100 | 20/20 | 0 | 0 | 2,510,200 |
| Search A and B | 100/100 | 20/20 | 0 | 0 | 1,223,852 |

Each search reader used 100 ranked results plus 46 compact fallbacks in the
cost model. Search responses totaled 69,160 bytes. Each compact listing cost
25,102 bytes. That yields **51.2% fewer modeled discovery bytes** than starting
every task with a compact listing. It measures a different comparison from
the synthetic full-versus-compact size target. It is not a measurement of
tokens, billing or live session traffic.

All four first ballots were identical. Every chosen ID was eligible and in
scope. No body was loaded in the batch. Each reader saw the same 100 shuffled
requests and a shared dictionary of numbered live previews. Search readers
were instructed to use only the row's shortlist unless fallback applied.
The scorer checked that constraint, but exposure to other previews could
influence decisions. The readers belonged to the same model family. Treat
the result as 100 constructed tasks with repeated judgments, not 400
independent observations or a guarantee for future requests.

## Release implications

No access violation or wrong load was observed in these checks. Preserve
the client guidance to review candidates, use compact discovery if unsure,
and abstain if nothing fits. A first result alone is insufficient evidence
to trigger a load. This study provides no reason to change the public
contract or rewrite descriptions. Independent review, a frozen candidate,
ordinary use over time and release approval remain separate gates.

The repository contains aggregate evidence only. The private catalog and
answer mapping are excluded, so a public checkout cannot regenerate these
exact judgments. For another run, create a fresh local answer key, verify
the compact catalog still matches the local scan, and follow the protocol
before comparing the new results.
