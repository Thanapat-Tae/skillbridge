# SkillBridge 0.7.0rc1 verification

Build commit `15d8d5188d1a78ec052892a2891486aa844b6f37` on 18 December 2026.
The comparison release was v0.6.0. Only the package version changed under
`src/skillbridge`. Windows launcher management stays outside the server.

## Package identity

SHA-256 digests for the local candidate follow.

```text
119d8a160bf3eed45e97d5b9680f49ffc4ce0598e62ea39873715b6d3f2ac3e9  skillbridge-0.7.0rc1-py3-none-any.whl
ed3e6b96bafb0de069123b9b9ebcf998d3e010808a2534daccb5433f5bfb8dfd  skillbridge-0.7.0rc1.tar.gz
```

The direct build and the wheel rebuilt from the source archive matched byte
for byte. The archive contained all 60 tracked files plus generated package
metadata. The wheel RECORD, installed Python modules and corresponding Git
sources were checked. Both artifacts transferred to Linux with the same
digests. The Windows commands ship in the source archive.

## Local checks

| Environment | Passed | Skipped | Scope |
| --- | ---: | ---: | --- |
| Windows, Python 3.11 | 255 | 4 | Full source suite including CMD integration |
| Windows, Python 3.13 | 247 | 4 | Installed wheel, excluding the eight Windows installer cases |
| Linux, Python 3.12 | 214 | 11 | Installed wheel and tests from the source archive |

Linux emitted two dependency warnings. The skips cover platform-specific
checks. Windows installation and upgrade rehearsals used cached dependencies
and isolated environments on an existing host. A fresh extraction passed
`install.cmd && check-install.cmd` with Python 3.13.

On each OS the two installed releases returned identical tool definitions,
instructions and 637 synthetic responses over stdio. The comparison covered
five listings, 205 loads, 205 inspections, 209 reference reads and 13 searches.

## Isolated live connector

A separate test tunnel and a disposable library of 200 synthetic skills
exercised the Windows launcher from the unpacked archive. The test harness
checked the selected environment against its wheel and observed the launched
interpreter. A synthetic reference contained the selected version. The
harness initially timed out during a local handshake. Explicitly passing
the standard streams to the child fixed it before live testing.

| Step | Observed server | Work Mode |
| --- | --- | --- |
| Baseline | 0.6.0 | All five tools passed |
| Run `upgrade.cmd` and recycle the idle worker | 0.7.0rc1 | All five tools passed |
| Stop the isolated server and reconnect | 0.7.0rc1 | All five tools passed |
| Run `rollback.cmd` and recycle the idle worker | 0.6.0 | All five tools passed |

Each compact listing returned 198 entries and zero errors. On RC1 the
full listing returned 199. The manual-only fixture stayed out of both lists.
The explicit-only agent policy fixture appeared in the full list. Neither
restricted fixture appeared in automatic search for its name.

In a separate normal chat, the tester reported the exact RC1 reference
marker from a directed read on the test connector. The test client stayed
running during worker changes, then closed after rollback. Its temporary
skill root was removed. Production remained on v0.6.0.

## Limits

This covers directed calls following an idle worker restart. In-flight
request recovery, automatic skill selection and changes to external tunnel
profiles were outside this test. Both releases already have the same five
tools, so this run did not exercise a ChatGPT schema refresh. The v0.4.0
four-tool transition was tested locally. Hosted CI and final stable
artifacts require separate verification.
