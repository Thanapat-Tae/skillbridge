# SkillBridge v0.2.1

- **Windows installation:** Run `install.cmd` from a fresh checkout with Git
  and uv installed. It creates a local Python 3.13 environment, installs and
  verifies SkillBridge, and optionally lists candidate skill directories.
- **Local launcher:** `start-skillbridge.cmd` starts the installed MCP stdio
  server using explicitly configured roots.
- **Installer safeguards:** Existing environments are preserved, uv configuration
  discovery and destination overrides are disabled for installation, and
  optional directory discovery cannot fail an otherwise successful install.
- **Documentation:** Clarifies live local skill retrieval, plugin activation,
  and the reported failure of standalone plain-text `/skillbridge` on the
  owner's account.

Tunnel creation, credential setup, root authorization, and ChatGPT plugin
registration remain manual. The installer is not a general filesystem sandbox.

The three MCP tools, their schemas, read-only annotations, and server behavior
are unchanged from v0.2.0. No plugin configuration update is required.
