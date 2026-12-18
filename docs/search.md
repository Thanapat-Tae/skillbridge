# Task search in SkillBridge 0.5.1

`search_skills` is a read-only MCP tool for finding a small set of candidates.
For explicit requests by name, use `load_skill(name)` directly. For general
browsing, use `list_skills(compact=true)`.

## Request and response

```json
{"query":"check Python test fixtures","limit":5}
```

The query must be a nonblank string of up to 512 characters. Send only
non-sensitive keywords. The optional integer limit is 1–20 and defaults to
5. Extra fields are rejected.

- `skills` contains exact names and description previews. The 80 Unicode
  code point limit applies only to the preview.
- `has_more` means there are more matching candidates than the requested limit.
- `needs_fallback` is a hint for an empty result, weak term matches, or an ambiguous
  cutoff tie. A false value does not guarantee relevance.
- `errors` contains up to five catalog metadata errors. `error_count` includes
  all such errors. The compact list reports the complete diagnostics.

Each search scans the eligible metadata before selecting the requested number
of results. Neither the result count nor the preview limit bounds total scan
memory. The 64 KiB inspection budget applies only to `inspect_skill`.

## Selection and recovery

1. For an explicit request by exact name, skip search. Manual-only skills
   cannot appear in automatic results, including exact search matches.
2. Search with short task keywords. Refine them or request more candidates
   when the most useful results are ambiguous.
3. When the hint is true, there are no matches, or the task still has no
   convincing match, use the compact catalog. If a preview is ambiguous,
   compare full descriptions only for names in the policy-filtered catalog.
4. Check the selected skill's instructions before acting. Continue without a
   skill if nothing fits. No candidate is executed by this tool.

## Ranking and limits

The server makes a fresh compact-policy scan on every request. It checks
manifest and agent policy before scoring. It does not index bodies or
supporting files. There is no persistent index or external search provider.

Terms are Unicode-normalized, case-folded and split on punctuation. A small
English vocabulary groups related words. The tokenizer handles plural
acronyms such as UIDs and ignores common filler words. Each distinct
word or adjacent pair of different remaining words counts once, weighted
by `log(1 + eligible_count / document_frequency)`. Terms present in the
name have twice the weight. An exact eligible name wins. Otherwise, ties
in score favor shorter descriptions, then alphabetical names. A tie across
the cutoff raises a hint unless the leader matches at least four distinct
non-numeric words, scores at least 1.5 times the runner-up and scores at
least three times the last returned match. Even then, the hint stays if
any candidate tied at the cutoff covers a non-numeric query word that
the leader missed. The other checks still apply.
The exception leaves the order and `has_more` unchanged. Previews are generated
after ranking, so a match may occur beyond its visible text.

The verbs `strip` and `remove` share a phrase score only when followed by
the same normalized word. An isolated noun such as `strip` in `comic-strip`
cannot by itself match `remove`. Phrase scores do not count as word evidence.

For nonexact matches, the best candidate must match more than one third
of distinct query words after normalization to avoid a fallback hint.
It must also match at least two words with a non-numeric name
word or three otherwise.
Pairs and decimal numbers can improve rank but do not count toward the
number of matched words for this check. When only the description supplies
non-numeric matches and it covers less than half of the query words, the leader must
also match a non-numeric word absent from the next four candidates.
This comparison uses the same competitors even with a smaller result limit.

This is lexical retrieval. Short, ambiguous, multilingual or indirect
requests can miss relevant skills. Adding the tool does not shrink a native
agent's initial skills catalog, modify any desktop configuration, or replace
an agent's skill discovery.

## Reproduce a local evaluation

With the candidate installed and `SKILLBRIDGE_ROOTS` set to a test library,
create a private JSON file of labeled cases. Each expected name must be an
automatic skill in that library. Use JSON `null` when no skill fits. For example, for a synthetic test skill:

```json
[["fixture-checker","check my test fixtures"],[null,"convert miles to kilometers"]]
```

```powershell
python benchmarks/evaluate_search.py cases.json
hyperfine --warmup 1 --runs 6 'python benchmarks/bench_discovery.py compact' 'python benchmarks/bench_discovery.py search'
```

The evaluation scores a single local snapshot, top-one and top-five hits,
fallback hints, minified JSON character counts and estimated UTF-8 bytes.
Positive ranks exclude no-skill cases. For negative cases, a hint and an
empty result are measured separately. The simulated load counts show what
would happen if a client blindly chose every unflagged first result. The
benchmark reads whole manifests locally and ranks only their names and descriptions.
It never calls `load_skill` or measures real client decisions. The fallback estimate
adds a compact list whenever a hint is true. It excludes protocol overhead,
model decisions, and any additional skill loads. Hyperfine includes process
startup and a single in-process MCP tool call. It excludes tunnel latency.
Use separate, previously unseen prompts for release decisions. Do not
commit personal libraries, paths, or evaluation data.
