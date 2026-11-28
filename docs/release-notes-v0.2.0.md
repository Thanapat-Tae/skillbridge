# SkillBridge v0.2.0

- **Catalog behavior change:** `list_skills()` omits skills marked
  `disable-model-invocation: true`. Configured root precedence still applies
  and a manual-only winner never falls back to a later copy. Malformed or duplicate
  flags are reported as metadata errors. Ask to use a manual-only skill by
  its exact name. The catalog filter does not restrict exact-name access.
- **Reference path restriction:** `read_reference()` rejects every
  dot-prefixed path segment. Update any affected references, such as
  `assets/.well-known/notes.md`, before upgrading. Names with interior dots
  such as `docs/v1.2/notes.md` still work.

Tool names, schemas, and read-only annotations are unchanged.
