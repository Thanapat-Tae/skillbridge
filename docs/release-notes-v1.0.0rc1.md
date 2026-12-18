# SkillBridge v1.0.0-rc.1

**Prerelease for isolated evaluation.** Python package version `1.0.0rc1`.
Keep your working v0.7.0 installation available during the trial.

## Changes since v0.7.0

- Exact loading, inspection and reference reads stop with an error if an
  earlier configured root becomes unavailable. Restore that root and retry.
  A missing skill in a healthy root still permits lookup in the next root.
- A hard-linked skill manifest can no longer authorize a reference read.
  Keep a regular, single-link copy of each manifest.
- Inspection distinguishes unreadable companion files from invalid text
  and stops traversing nested entries at the inventory limit.
- Managed Windows checks verify which interpreter the launcher selected.
  A stale launcher can no longer pass solely by answering tool calls.
- Installed-package tests also exercise installed child servers. The search
  evaluation command gives concise diagnostics for missing inputs.

The [five-tool contract](contract-v1.md), ranking and runtime dependencies
are unchanged. Listing help now explains the default policy filter.
See the [independent review](independent-review-v1.md) for regression tests.

## Try it and roll back

1. Use a fresh, trusted extraction of this candidate's **source archive**
   in a short Windows path without spaces. From CMD run `install.cmd` and
   `check-install.cmd`. Expect version `1.0.0rc1` and five read-only tools.
   The wheel alone does not include the Windows management scripts.
2. To rehearse an upgrade, start instead from a disposable v0.7.0 checkout
   with a verified installation. While idle, update its source to this
   candidate, preserving `.venv`. Run `upgrade.cmd` and `check-install.cmd`.
   Start a fresh launcher session. Use only synthetic roots for the check.
3. Run `rollback.cmd` once, then `check-install.cmd` and start another
   session. Expect v0.7.0. This restores the previous runtime selection
   and consumes the rollback point. Keep the candidate scripts in place.
   For a separate fresh installation, return to your original interpreter.

Existing sessions, direct interpreter commands and tunnel profiles are
unchanged by the local switch. See the [installation guide](installation.md#upgrade-the-local-windows-launcher)
and [recovery guide](troubleshooting.md#local-upgrade-or-rollback-fails).

## Limits and reporting

Search is lexical. Short previews can omit relevant conditions. Follow the
[selection guidance](contract-v1.md#choosing-a-skill) before loading a skill.
After a worker stops, reconnect and retry interrupted reads explicitly.
Local installation checks alone cannot verify a hosted client.

For a 7–14 day candidate trial, record the date, build, client, operation,
outcome, recovery and severity. Keep personal content, queries, paths,
identifiers and credentials out of reports. Confirm the active version
before counting use toward the trial.
