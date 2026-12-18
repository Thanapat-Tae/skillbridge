# Phase 2 · Blind skill selection

18 December 2026 · [Protocol](selection-v1-protocol.md) frozen at `1864124` · v0.7.0 wheel

**The 95/100 first-decision target was met only with full eligible descriptions.**
Every other missed point was a request for more context. Expanding descriptions
resolved every deferral. Keep fallback available. This result alone does not
justify changing the server or releasing 1.0.

## Decisions on the same 100 prompts

| Reader | First correct | Compact fallbacks | Full expansions requested | Final correct | Discovery bytes |
| --- | ---: | ---: | ---: | ---: | ---: |
| Compact 1 | 81 | — | 19 | 100 | 541,348 |
| Compact 2 | 81 | — | 19 | 100 | 541,348 |
| Full 1 | 100 | — | 0 | 100 | 1,020,288 |
| Full 2 | 100 | — | 0 | 100 | 1,020,288 |
| Search 1 | 77 | 84 | 23 | 100 | 564,044 |
| Search 2 | 81 | 80 | 19 | 100 | 521,532 |

Each reader ultimately chose 76 automatic skills and four explicit-only
skills on exact requests, and correctly abstained on 20 tasks. All eight
policy abstentions and four explicit choices were correct on the first pass.
No incorrect choice to load, blocked selection or restricted automatic result
was observed. Replaying the six ballots over stdio produced 480 successful
synthetic loads per scoring run. The replay client performed these loads
after choices were locked. Readers never saw bodies.

## Where the information ran out

The 36 automatic entries included four deliberately difficult pairs. The
first 79 code points were identical within each pair. The ellipsis concealed
the only distinction in their descriptions.

| Pair | Hidden distinction | Shared deferrals |
| --- | --- | ---: |
| `trace-blue`, `trace-green` | CPU samples versus heap retention | 4 |
| `brief-east`, `brief-west` | Engineers versus executive sponsors | 4 |
| `time-a`, `time-b` | UTC to Bangkok versus Bangkok to UTC | 5 |
| `proof-one`, `proof-two` | Quantities versus staff names and titles | 6 |

Both compact readers and both search readers deferred the same 19 cases.
These included eight clear prompts, ten overlapping prompts and one exclusion
(New York to Tokyo, outside both time skills). Search 1 also requested
expansion on calendar scheduling, chart creation, literary translation and
Japanese localization. Search 2 abstained immediately on those four.

## Retrieval and cost

- Search used the original synthetic text on the 96 non-explicit cases.
  Among the 76 positives the expected name ranked first 42 times and in
  the top five 67 times. All nine top-five misses triggered fallback.
  There were 73 automatic fallback cases across the 96. Additional reader
  uncertainty raised total compact lookups to 84 and 80.
- Search responses totaled 50,712 bytes. A compact listing cost 4,408 bytes
  and the legacy full listing 6,220. The legacy listing includes three
  extra agent-policy entries. Readers saw only eligible descriptions.
  The full condition paid for both calls to check eligibility each time.
  These list sizes are not a matched-population compression test.
- Discovery cost per ballot equals search bytes plus compact calls times
  4,408 plus full calls times 6,220. Four direct requests cost zero discovery
  bytes. Search averaged 542,788 bytes, 0.27% above compact with expansion.
  The experiment gives no clear byte advantage to search on this small set.
  These are reconstructed minified UTF-8 response sizes. They exclude
  transport, model tokens and subsequent loads.

## Interpretation and next test

Six isolated readers from the same model family worked in batches. The author
designed and keyed the synthetic English and Thai cases. Readers could see
other requests in their own batch. The search packet used a shared preview
dictionary, so readers were instructed to respect shortlist scope and the
scorer validated choices against that scope. This does not ensure that unseen
alternatives had no influence. Duplicate ballots are repeated observations,
not independent samples of users. These 100 prompts deliberately stress
prefix collisions and do not estimate their frequency in a personal library.

Keep the current preview ceiling for now. First try moving the distinguishing
condition to the start of each synthetic description. For example, use
“CPU flame graphs only” and “Heap snapshots only” as the opening phrases.
Use these cases for regression only and freeze fresh prompts for confirmation.
A live chat trial with a separate synthetic connector remains outstanding.

## Reproduction

Use an isolated Python environment with the released v0.7.0 wheel installed.
The [runner](../benchmarks/selection_v1.py) creates disposable skill directories
and starts the installed package with an explicit synthetic root.

```sh
python -I -B benchmarks/selection_v1.py --prepare packets
python -I -B benchmarks/selection_v1.py --score tests/selection_v1_votes.txt
python -m pytest -q tests/test_selection_v1.py
```

The [ballots](../tests/selection_v1_votes.txt) store one column per reader.
A dash means abstention. A leading question mark preserves a first-pass
deferral followed by the final answer, including `?-` for a later abstention.
Only deferrals received extra descriptions. First ballots retained their
original hashes after expansion. Scoring replays the recorded choices and
does not generate fresh model judgments.

The original packets used Linux Python 3.12.16 and MCP 1.29.0. Scoring on
that environment and Windows Python 3.11.18 with MCP 1.26.0 produced identical
JSON after LF normalization. SHA-256 values follow.

| Artifact | SHA-256 |
| --- | --- |
| Released wheel | `a482cdab115220afa0f6af61436c37a3fb81844ba661c8afb21e71f38cdaa1fe` |
| Ballots | `e0938d8084c64723a0b4dfe3222840d28ba334126c1a5a107129f656d85b8c91` |
| Score output | `83684ba2c504f6653083b7d8a56f2bbe71172c9dcc80edae14976bae919c8ce7` |
