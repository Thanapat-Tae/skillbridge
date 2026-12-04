# SkillBridge v0.2.2

## Performance

- Catalog scans check each root's ancestors once per request and keep
  authorization checks for each candidate skill.
- In a synthetic Windows benchmark with warm caches, median catalog latency fell
  by 30% for 10 skills and 45–48% for 100–1,000 skills. Median reference reads
  were 15–18% faster, and exact-name loads were roughly unchanged.

## Reliability and security

- A root or ancestor replaced during enumeration cannot contribute outside-only
  names to the catalog or its errors.
- On Windows, discovery and exact-name loading agree on root precedence when an
  earlier root contains a symlink or junction spelled with different case.
- Added deterministic cases for both conditions, concurrent path swap tests, and
  an interleaved benchmark harness that checks source and process identity.

Independent Windows verification passed 48 tests with no skips. Comparing 596
MCP responses against the previous implementation found no differences or leaks.

The three MCP tools, schemas, and read-only annotations are unchanged. Existing
tunnel and plugin configurations need no updates.

Optimization by Tae. Claude is credited as co-author on the catalog authorization
correction.
