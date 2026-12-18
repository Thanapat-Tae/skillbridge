# Troubleshooting

Use these symptoms to identify which stage needs attention.
[Return to installation](installation.md)

## Backslashes disappear from the MCP command

If the message says `mcp-command preflight failed` and shows an executable
such as `C:pathtoskillbridge.venvScriptspython.exe`, the client parsed the command
using Unix shell rules, where backslashes escape the following character.

Use forward slashes in the executable path, as in the
[profile command](installation.md#create-a-tunnel-client-profile). Doubled
backslashes (`C:\\path\\to\\...`) also work. To fix an existing profile, run
`init` again with `--force` or edit the `command:` line in the profile YAML.

## SkillBridge starts with the wrong Python

`ModuleNotFoundError: No module named 'mcp'` or a Python version error can indicate
the wrong interpreter. Use the virtual environment from
[Install SkillBridge](installation.md#install-skillbridge) in `--mcp-command`.

## Local installation check fails

- **Local Python environment not found.** Run `install.cmd` in a fresh checkout.
  The checker never creates an environment or repairs an existing one.
- **Package or version check failed.** Check that the installed package and
  the checkout come from the same release. Keep the previous environment
  while you prepare a matching checkout.
- **Local check failed.** Note the last printed step. Run the
  [direct interpreter check](installation.md#verify-the-installation).
  If that passes, check that `start-skillbridge.cmd` is present and unchanged.
  If both fail, run `uv pip check --python .\.venv\Scripts\python.exe`
  and confirm that your temporary directory is writable. The MCP check has
  a 45-second timeout. It suppresses server stderr and does not need a key.

## Local upgrade or rollback fails

- **The checkout must be newer.** Check the target release and the version
  printed by `check-install.cmd`. Repeating an upgrade or installing an older
  release over a newer one is refused.
- **A check failed.** Read the last step printed. The command exits with a
  failure status even when it restores the prior selection successfully.
  Look for the restore message followed by a passing check. On a first
  failed upgrade the original environment can be older than the checkout,
  so a separate version check can still flag that mismatch.
- **A switch was interrupted.** After a forced stop or power loss, run
  `check-install.cmd` before launching. Automatic recovery requires the
  switching process to remain alive. If the new selection is unusable,
  try `rollback.cmd` once the other process has exited. A damaged selection
  file, broken original Python or failed restoration calls for a fresh
  checkout. Leave the old environments intact until recovery is verified.
- **The tunnel still uses the earlier version.** This is expected for a
  direct interpreter profile. Follow the [separate environment steps](installation.md#upgrade-and-roll-back-with-separate-environments).

## Skill roots are missing or invalid

If you see `Set SKILLBRIDGE_ROOTS to one or more absolute skill roots.`, set
`SKILLBRIDGE_ROOTS` in the same PowerShell window before running the client.
If the roots were supplied, check that each path exists, is absolute, and has
no link or junction in the path.
[Local startup](installation.md#check-skillbridge-locally) · [Tunnel startup](installation.md#start-the-tunnel)

## uv reports an unknown certificate issuer

If uv reports `invalid peer certificate: UnknownIssuer`, a corporate proxy or
security software may be inspecting HTTPS. Have uv use the Windows certificate
store.

```powershell
uv pip install --system-certs --python .\.venv\Scripts\python.exe .
```

## tunnel-client reports a startup error

| Message | What to check |
|---|---|
| `control plane API key is required` | Set `CONTROL_PLANE_API_KEY` in the window running the client. [Runtime API key](installation.md#create-a-runtime-api-key) |
| `invalid tunnel ID` | Check the ID format and value. [Create a tunnel](installation.md#create-a-tunnel) |
| `/readyz` does not return `200` | Run `.\tunnel-client.exe doctor --profile skillbridge --explain` and `.\tunnel-client.exe help troubleshooting`. |

## The tunnel does not appear in ChatGPT

Check that the tunnel is associated with your ChatGPT workspace, that your
account has Tunnels **Read** and **Use**, and that the running client uses the
same tunnel ID. [Register the plugin](installation.md#register-the-plugin-in-chatgpt)

## ChatGPT does not call SkillBridge

Select SkillBridge from the `@` menu, then resend the request. Confirm the client
is running and that `/readyz` returns `200`.
[Verified invocation](../README.md#use-skillbridge-in-chatgpt)

## A skill is missing or fails to load

| Result | Meaning or fix |
|---|---|
| A skill appears under `errors` in `list_skills` | Read the entry's error and fix the missing or invalid metadata. |
| A non-skill folder appears under `errors` with `SKILL.md not found` | A sync or metadata folder can have a valid skill-style name. Move it out of the authorized root to remove the entry. Other skills are unaffected. |
| A skill does not appear at all | Check for an invalid name, a link, a junction, or another reparse point. |
| `Skill not found` | Check for an exact matching subfolder in the authorized roots. |
| `SKILL.md not found` | Add the file to the first matching directory. Later copies are not used as a fallback. |
| `Unauthorized path` | Check the skill, file, and parent folders for links, junctions, reparse points, or hard links. |
| `Invalid reference path` | Use a path relative to the skill directory, such as `references/examples.md`. See the [path rules](security.md#authorized-files). |
| `File too large` | Reduce the file to the [per-file limit](security.md#authorized-files). |
| `Could not read skill file as UTF-8` | Save the file as UTF-8. |
