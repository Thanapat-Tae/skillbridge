# SkillBridge v0.1.1

- Clarifies which ChatGPT workflows were verified and which are still unverified.
- Documents what the skill catalog shares with ChatGPT and which environment
  variables can reach the local SkillBridge process through the tunnel client.
- Skips junction and hard-link tests only when the operating system blocks
  creating the fixtures. Security assertion failures still fail the suite.
- Adds GitHub Actions tests on Windows and Linux.

The three read-only MCP tools and their behavior are unchanged. Existing tunnel
and plugin configuration require no changes.
