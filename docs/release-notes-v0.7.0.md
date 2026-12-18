## Verified Windows installs and reversible upgrades

SkillBridge v0.7.0 adds local installation checks, an upgrade command and one-step rollback. The server keeps the same five read-only tools and schemas as v0.6.0.

**For a fresh Windows install**, extract the source archive or use a checkout. With Git and uv available, run this from the project directory in CMD.

```cmd
install.cmd && check-install.cmd
```

The check starts a temporary local server and exercises all five tools with a synthetic skill. It needs no API key, tunnel or personal skills.

**For an existing Windows launcher installation**, keep the working `.venv` in place, update the checkout to this trusted release, then run `upgrade.cmd` while the launcher is idle. The command builds a separate environment, verifies it, switches the launcher and checks it again. A failed post-switch check triggers restoration of the previous selection. Use `rollback.cmd` to undo the last successful upgrade, then run `check-install.cmd`.

Only new sessions started with `start-skillbridge.cmd` use the selected environment. Existing sessions and profiles pinned to a Python executable keep their original interpreter. Use the [separate environment instructions](https://github.com/Thanapat-Tae/skillbridge/blob/v0.7.0/docs/installation.md#upgrade-and-roll-back-with-separate-environments) for those clients.

**Choose the source archive for the Windows commands.** The wheel contains the Python server only. Check the downloaded archive against `SHA256SUMS`.

[Installation guide](https://github.com/Thanapat-Tae/skillbridge/blob/v0.7.0/docs/installation.md) · [Recovery steps](https://github.com/Thanapat-Tae/skillbridge/blob/v0.7.0/docs/troubleshooting.md#local-upgrade-or-rollback-fails) · [RC1 verification](https://github.com/Thanapat-Tae/skillbridge/blob/v0.7.0/docs/verification-v0.7.0rc1.md)
