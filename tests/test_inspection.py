"""Functional and dependency cases for inspect_skill (plan v0.3.0, tests F01-F10, D01-D13).

The logic is exercised in-process through inspect_skill_metadata; the MCP wire contract and
disclosure checks run through a real MCP session.
"""

from dataclasses import asdict
import json
import os
from pathlib import Path

import pytest

from skillbridge import inspection
from skillbridge.catalog import list_skill_metadata
from skillbridge.library import SkillError
from test_catalog_authorization import LINK_KINDS, link_directory, require_link, session_call



SECRET = "Private fixture"


def manifest(name, description="Legit", extra="", body="Body\n"):
    return f"---\nname: {name}\ndescription: {description}\n{extra}---\n{body}"


def make_skill(root, name, text, files=None):
    skill = root / name
    skill.mkdir(parents=True)
    if text is not None:
        (skill / "SKILL.md").write_bytes(text.encode())
    for path, content in (files or {}).items():
        target = skill / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content if isinstance(content, bytes) else content.encode())
    return skill


def inspect(roots, name):
    from skillbridge.inspection import inspect_skill_metadata
    return asdict(inspect_skill_metadata(tuple(roots), name))


def paths(result):
    return [entry["path"] for entry in result["files"]]


def companions(result):
    return {entry["name"]: (entry["status"], entry["evidence"]) for entry in result["companions"]}


def requirements(result):
    return {(entry["kind"], entry["name"], entry["evidence"], entry["source"])
            for entry in result["requirements"]}


@pytest.fixture
def root(tmp_path):
    return tmp_path.resolve() / "skills"


# Supporting-file inventory -------------------------------------------------------------

def test_f01_instruction_only_skill_has_an_empty_inventory(root):
    make_skill(root, "plain", manifest("plain"))
    assert inspect([root], "plain") == {
        "name": "plain", "invocation": "automatic", "files": [], "companions": [],
        "requirements": [], "truncated": False, "warnings": [],
    }


def test_f02_supporting_files_are_classified_sorted_and_exclude_the_manifest(root):
    make_skill(root, "kinds", manifest("kinds"), {
        "scripts/run.py": "print(1)\n", "scripts/lib/util.py": "x = 1\n",
        "references/guide.md": "Guide\n", "assets/logo.svg": "<svg/>",
        "agents/openai.yaml": "interface: {}\n", "README.md": "Readme\n",
        "notes/todo.txt": "todo\n",
    })
    assert inspect([root], "kinds")["files"] == [
        {"path": "README.md", "kind": "other", "size_bytes": 7, "within_read_limit": True},
        {"path": "agents/openai.yaml", "kind": "metadata", "size_bytes": 14, "within_read_limit": True},
        {"path": "assets/logo.svg", "kind": "asset", "size_bytes": 6, "within_read_limit": True},
        {"path": "notes/todo.txt", "kind": "other", "size_bytes": 5, "within_read_limit": True},
        {"path": "references/guide.md", "kind": "reference", "size_bytes": 6, "within_read_limit": True},
        {"path": "scripts/lib/util.py", "kind": "script", "size_bytes": 6, "within_read_limit": True},
        {"path": "scripts/run.py", "kind": "script", "size_bytes": 9, "within_read_limit": True},
    ]


def test_f03_binary_asset_is_listed_as_metadata_only(root):
    make_skill(root, "binary", manifest("binary"), {"assets/blob.bin": b"\x00\xff\xfe" * 10})
    result = inspect([root], "binary")
    assert result["files"] == [
        {"path": "assets/blob.bin", "kind": "asset", "size_bytes": 30, "within_read_limit": True},
    ]


def test_f04_oversized_script_is_listed_beyond_the_read_limit(root):
    limit = 256 * 1024
    make_skill(root, "big", manifest("big"), {
        "scripts/at-limit.py": b"#" * limit, "scripts/over-limit.py": b"#" * (limit + 1),
    })
    assert inspect([root], "big")["files"] == [
        {"path": "scripts/at-limit.py", "kind": "script", "size_bytes": limit, "within_read_limit": True},
        {"path": "scripts/over-limit.py", "kind": "script", "size_bytes": limit + 1,
         "within_read_limit": False},
    ]


def test_f05_nested_directories_are_bounded_by_depth(root):
    make_skill(root, "deep", manifest("deep"), {
        "a/b/c/at-depth-four.txt": "ok", "a/b/c/d/too-deep.txt": "hidden by depth",
    })
    result = inspect([root], "deep")
    assert paths(result) == ["a/b/c/at-depth-four.txt"]
    assert result["truncated"] is True
    assert result["warnings"] == ["Some directories exceed the depth limit of 4"]


def test_f06_duplicate_names_follow_root_precedence(tmp_path):
    first, second = tmp_path.resolve() / "first", tmp_path.resolve() / "second"
    make_skill(first, "shared", manifest("shared"), {"references/first.md": "1"})
    make_skill(second, "shared", manifest("shared"), {"references/second.md": "2"})
    assert paths(inspect([first, second], "shared")) == ["references/first.md"]


def test_f07_missing_and_invalid_names_raise_existing_errors(root):
    make_skill(root, "no-manifest", None, {"references/a.md": "a"})
    for name, message in [("missing", "Skill not found"), ("Upper", "Invalid skill name"),
                          ("../x", "Invalid skill name"), ("no-manifest", "SKILL.md not found")]:
        with pytest.raises(SkillError, match=message):
            inspect([root], name)


def test_f08_invalid_skill_metadata_gives_unknown_invocation_with_a_warning(root):
    make_skill(root, "broken", "---\nname: broken\ndescription: [x\n---\nBody\n", {"scripts/a.sh": "x"})
    result = inspect([root], "broken")
    assert result["invocation"] == "unknown"
    assert result["warnings"] == ["Invalid skill metadata: Malformed frontmatter"]
    assert paths(result) == ["scripts/a.sh"]


def test_f09_excessive_file_count_is_truncated_at_128(root):
    make_skill(root, "many", manifest("many"),
               {f"references/r{index:03d}.md": "r" for index in range(200)})
    result = inspect([root], "many")
    assert paths(result) == [f"references/r{index:03d}.md" for index in range(128)]
    assert result["truncated"] is True
    assert result["warnings"] == ["Inventory stopped at the 128-file limit"]


def test_f09_examined_entry_budget_truncates_even_without_eligible_files(root):
    make_skill(root, "noisy", manifest("noisy"),
               {f"cache/.hidden-{index:03d}": "h" for index in range(600)})
    result = inspect([root], "noisy")
    assert result["files"] == []
    assert result["truncated"] is True
    assert result["warnings"] == ["Inventory stopped after examining 512 entries"]


def test_f10_repeated_inspection_is_deterministic(root):
    make_skill(root, "stable", manifest("stable"),
               {f"{folder}/f{index}.txt": "x" for folder in ("b", "a", "c") for index in (3, 1, 2)})
    first = inspect([root], "stable")
    assert first == inspect([root], "stable")
    assert paths(first) == sorted(paths(first))


def test_hidden_entries_are_omitted_without_trace(root):
    make_skill(root, "hidden", manifest("hidden"), {
        ".env": "TOKEN=HIDDEN-CANARY", ".git/config": "HIDDEN-CANARY",
        "scripts/.secret.py": "HIDDEN-CANARY", "scripts/ok.py": "ok",
    })
    result = inspect([root], "hidden")
    assert result["files"] == [
        {"path": "scripts/ok.py", "kind": "script", "size_bytes": 2, "within_read_limit": True},
    ]
    flattened = json.dumps(result)
    assert "HIDDEN" not in flattened and ".env" not in flattened and ".git" not in flattened


@pytest.mark.skipif(os.name == "nt", reason="these names cannot exist on Windows volumes")
def test_names_read_reference_could_not_address_are_omitted(root):
    make_skill(root, "odd", manifest("odd"), {
        "refs/a:b.md": "x", "refs/pipe|name": "x", "refs/trailing.": "x", "refs/ok.md": "x",
    })
    assert paths(inspect([root], "odd")) == ["refs/ok.md"]


def test_manual_only_skill_reports_explicit_only_invocation(root):
    make_skill(root, "manual", manifest("manual", extra="disable-model-invocation: true\n"))
    assert inspect([root], "manual")["invocation"] == "explicit_only"


# Companion skills ------------------------------------------------------------------------

@pytest.fixture
def companion_library(root):
    make_skill(root, "grilling", manifest("grilling"))
    make_skill(root, "handoff", manifest("handoff", "Handoff private description",
                                         "disable-model-invocation: true\n", "Handoff private body\n"))
    make_skill(root, "broken", "---\nname: broken\ndescription: [x\n---\n")
    return root


def test_d01_d04_inferred_companions_report_each_status_without_descriptions(companion_library):
    root = companion_library
    body = ('Call the Skill tool twice, for "grilling" and "domain-modeling".\n'
            '2. Invoke the `handoff` skill.\nSkill("broken")\n')
    make_skill(root, "grill-with-docs", manifest("grill-with-docs", body=body))
    result = inspect([root], "grill-with-docs")
    assert result["companions"] == [
        {"name": "grilling", "status": "available", "evidence": "inferred", "source": "SKILL.md"},
        {"name": "domain-modeling", "status": "missing", "evidence": "inferred", "source": "SKILL.md"},
        {"name": "handoff", "status": "explicit_only", "evidence": "inferred", "source": "SKILL.md"},
        {"name": "broken", "status": "invalid", "evidence": "inferred", "source": "SKILL.md"},
    ]
    assert "Handoff private" not in json.dumps(result)


def test_declared_companions_use_the_skillbridge_metadata_convention(companion_library):
    root = companion_library
    extra = "metadata:\n  skillbridge:\n    companions:\n      - grilling\n      - handoff\n"
    make_skill(root, "declares", manifest("declares", extra=extra))
    assert companions(inspect([root], "declares")) == {
        "grilling": ("available", "declared"), "handoff": ("explicit_only", "declared"),
    }


def test_d05_circular_companions_resolve_one_hop(root):
    make_skill(root, "alpha", manifest("alpha", body='Use the `beta` skill.\nUse the `alpha` skill.\n'))
    make_skill(root, "beta", manifest("beta", body='Use the `alpha` skill and the `gamma` skill.\n'))
    result = inspect([root], "alpha")
    assert result["companions"] == [
        {"name": "beta", "status": "available", "evidence": "inferred", "source": "SKILL.md"},
    ]


def test_d06_duplicate_references_are_deduplicated_preferring_declared(companion_library):
    root = companion_library
    extra = "metadata:\n  skillbridge:\n    companions: [grilling, grilling]\n"
    body = 'Use the `grilling` skill.\nCall the Skill tool for "grilling".\n'
    make_skill(root, "dupes", manifest("dupes", extra=extra, body=body))
    assert inspect([root], "dupes")["companions"] == [
        {"name": "grilling", "status": "available", "evidence": "declared", "source": "SKILL.md"},
    ]


def test_d11_unrelated_quoted_words_links_and_commands_are_not_companions(companion_library):
    root = companion_library
    body = ('The word "grilling" is quoted here. See [grilling](../grilling/SKILL.md).\n'
            "Type /grilling to start. `grilling` is also a name. Skills like 'handoff' exist.\n"
            "Only the next line is an invocation:\nUse the `handoff` skill.\n")
    make_skill(root, "unrelated", manifest("unrelated", body=body))
    assert companions(inspect([root], "unrelated")) == {"handoff": ("explicit_only", "inferred")}


@pytest.mark.parametrize("kind", LINK_KINDS)
def test_d13_unsafe_companion_location_is_unknown_without_disclosure(tmp_path, kind):
    root = tmp_path.resolve() / "skills"
    outside = tmp_path.resolve() / "outside"
    make_skill(outside, "private", manifest("linked", SECRET))
    require_link(kind, outside / "private", tmp_path.resolve() / "probe")
    root.mkdir(parents=True)
    link_directory(kind, outside / "private", root / "linked")
    make_skill(root, "parent", manifest("parent", body="Use the `linked` skill.\n"))
    result = inspect([root], "parent")
    assert result["companions"] == [
        {"name": "linked", "status": "unknown", "evidence": "inferred", "source": "SKILL.md"},
    ]
    assert SECRET not in json.dumps(result) and str(outside) not in json.dumps(result)


def test_companion_candidates_are_bounded(root):
    body = "".join(f"Use the `c{index:02d}` skill.\n" for index in range(20))
    make_skill(root, "crowded", manifest("crowded", body=body))
    result = inspect([root], "crowded")
    assert [entry["name"] for entry in result["companions"]] == [f"c{index:02d}" for index in range(16)]
    assert result["truncated"] is True
    assert result["warnings"] == ["Companion candidates exceed the limit of 16"]


# Requirements ----------------------------------------------------------------------------

def test_d07_declared_runtime_and_cli_binaries(root):
    extra = "metadata:\n  openclaw:\n    requires:\n      bins: [python3, node, ffmpeg]\n"
    make_skill(root, "engine", manifest("engine", extra=extra))
    assert requirements(inspect([root], "engine")) == {
        ("runtime", "python3", "declared", "SKILL.md"), ("runtime", "node", "declared", "SKILL.md"),
        ("cli", "ffmpeg", "declared", "SKILL.md"),
    }


def test_d08_commands_in_code_are_inferred_without_arguments(root):
    body = ("Run:\n\n```bash\n$ python3 scripts/run.py --token SECRET-ARG\nnpx skills find query\n```\n"
            "Or `gh pr view 12`. Prose mentioning python3 or git is ignored.\n")
    make_skill(root, "commands", manifest("commands", body=body), {"scripts/run.py": "x"})
    result = inspect([root], "commands")
    assert requirements(result) == {
        ("runtime", "python3", "inferred", "SKILL.md"), ("cli", "npx", "inferred", "SKILL.md"),
        ("cli", "gh", "inferred", "SKILL.md"),
    }
    flattened = json.dumps(result)
    assert "SECRET-ARG" not in flattened and "skills find" not in flattened and "pr view" not in flattened


def test_d09_mcp_declarations_return_identifiers_only(root):
    openai = (
        "policy:\n  allow_implicit_invocation: true\n"
        "dependencies:\n  tools:\n"
        "    - type: mcp\n      value: github\n      url: https://user:TOKEN-CANARY@example.invalid/mcp\n"
        "      headers: {Authorization: Bearer TOKEN-CANARY}\n      env: {API_KEY: TOKEN-CANARY}\n"
        "    - type: mcp\n      value: 'bad value with spaces'\n"
        "    - type: cli\n      value: not-an-mcp\n"
    )
    make_skill(root, "mcp-user", manifest("mcp-user"), {"agents/openai.yaml": openai})
    result = inspect([root], "mcp-user")
    assert requirements(result) == {("mcp", "github", "declared", "agents/openai.yaml")}
    assert "TOKEN-CANARY" not in json.dumps(result) and "example.invalid" not in json.dumps(result)


def test_d10_claude_agents_and_allowed_tools(root):
    extra = 'agent: Explore\nallowed-tools: "Read, Grep, Bash(git log:*), TaskCreate, mcp__github__create_issue, Unknown"\n'
    body = 'Dispatch with subagent_type: "rust-review:rust-review-worker".\n'
    make_skill(root, "reviewer", manifest("reviewer", extra=extra, body=body))
    result = inspect([root], "reviewer")
    assert requirements(result) == {
        ("agent", "Explore", "declared", "SKILL.md"),
        ("agent", "rust-review:rust-review-worker", "inferred", "SKILL.md"),
        ("host_tool", "Read", "declared", "SKILL.md"), ("host_tool", "Grep", "declared", "SKILL.md"),
        ("host_tool", "Bash", "declared", "SKILL.md"), ("host_tool", "TaskCreate", "declared", "SKILL.md"),
        ("mcp", "github", "declared", "SKILL.md"),
    }
    assert "git log" not in json.dumps(result)


def test_allowed_tools_as_a_yaml_list(root):
    extra = "allowed-tools:\n  - Read\n  - WebFetch\n"
    make_skill(root, "listed-tools", manifest("listed-tools", extra=extra))
    assert requirements(inspect([root], "listed-tools")) == {
        ("host_tool", "Read", "declared", "SKILL.md"), ("host_tool", "WebFetch", "declared", "SKILL.md"),
    }


def test_declared_and_inferred_duplicates_keep_the_declaration(root):
    extra = "metadata:\n  openclaw:\n    requires:\n      bins: [node]\n"
    make_skill(root, "both", manifest("both", extra=extra, body="```\nnode scripts/a.js\n```\n"))
    assert requirements(inspect([root], "both")) == {("runtime", "node", "declared", "SKILL.md")}


def test_requirements_are_bounded_and_identifiers_validated(root):
    bins = ", ".join([f"tool{index:02d}" for index in range(40)] + ["x" * 65, "bad name", "a;b"])
    make_skill(root, "greedy", manifest("greedy", extra=f"metadata:\n  openclaw:\n    requires:\n      bins: [{bins}]\n"))
    result = inspect([root], "greedy")
    assert [entry["name"] for entry in result["requirements"]] == [f"tool{index:02d}" for index in range(32)]
    assert result["truncated"] is True
    assert result["warnings"] == ["Requirements exceed the limit of 32"]


def test_d12_conflicting_invocation_metadata_is_reported_conservatively(root):
    conflict = "Invocation metadata conflicts; reporting explicit_only"
    make_skill(root, "auto-but-blocked", manifest("auto-but-blocked"),
               {"agents/openai.yaml": "policy:\n  allow_implicit_invocation: false\n"})
    make_skill(root, "manual-but-allowed", manifest("manual-but-allowed", extra="disable-model-invocation: true\n"),
               {"agents/openai.yaml": "policy:\n  allow_implicit_invocation: true\n"})
    for name in ("auto-but-blocked", "manual-but-allowed"):
        result = inspect([root], name)
        assert result["invocation"] == "explicit_only"
        assert result["warnings"] == [conflict]


def test_malformed_optional_metadata_gives_a_bounded_warning(root):
    make_skill(root, "bad-openai", manifest("bad-openai"), {"agents/openai.yaml": "dependencies: [unclosed\n"})
    result = inspect([root], "bad-openai")
    assert result["warnings"] == ["agents/openai.yaml metadata could not be read",
                                  "Invocation metadata is ambiguous; reporting explicit_only"]
    assert result["requirements"] == [] and result["invocation"] == "explicit_only"


@pytest.mark.parametrize("header, parsed", [
    pytest.param("a: &a [1, 2]\nb: &b [*a, *a, *a]\nc: &c [*b, *b, *b]\nd: [*c, *c, *c, *c]\n",
                 True, id="aliases"),
    pytest.param("cycle: &c [*c]\n", True, id="cycle"),
    pytest.param("deep: " + "[" * 5000 + "]" * 5000 + "\n", False, id="nesting"),
    pytest.param("description2: " + "x" * 200_000 + "\n", True, id="oversized"),
])
def test_hostile_yaml_is_bounded(root, header, parsed):
    text = f"---\nname: hostile\ndescription: Legit\n{header}metadata:\n  openclaw:\n    requires:\n      bins: [node]\n---\n"
    make_skill(root, "hostile", text)
    result = inspect([root], "hostile")
    assert len(json.dumps(result)) < 64 * 1024
    assert "xxxxxxxxxx" not in json.dumps(result)
    # Unrelated hostile keys never block recognized metadata; unparseable YAML yields none.
    expected = {("runtime", "node", "declared", "SKILL.md")} if parsed else set()
    assert requirements(result) == expected
    assert result["invocation"] == ("automatic" if parsed else "unknown")


def test_inspection_never_executes_scripts(root, tmp_path):
    marker = tmp_path.resolve() / "executed.txt"
    script = f"open({str(marker)!r}, 'w').write('ran')\n"
    body = "```bash\npython3 scripts/run.py\nbash scripts/run.sh\n```\n"
    make_skill(root, "runner", manifest("runner", body=body),
               {"scripts/run.py": script, "scripts/run.sh": f"echo ran > '{marker}'\n"})
    direct = inspect([root], "runner")
    [served] = session_call([root], ("inspect_skill", {"name": "runner"}))
    assert not served["isError"], served
    assert ("runtime", "python3", "inferred", "SKILL.md") in requirements(direct)
    assert not marker.exists()


# MCP wire contract ---------------------------------------------------------------------

def test_mcp_result_is_structured_and_errors_match_load_skill(root, tmp_path):
    make_skill(root, "wired", manifest("wired"), {"references/a.md": "a"})
    inspected, missing, invalid, load_missing = session_call(
        [root], ("inspect_skill", {"name": "wired"}), ("inspect_skill", {"name": "missing"}),
        ("inspect_skill", {"name": "Bad"}), ("load_skill", {"name": "missing"}),
    )
    assert not inspected["isError"]
    assert inspected["structuredContent"] == inspect([root], "wired")
    assert missing["isError"] and missing["content"][0]["text"].endswith("Skill not found")
    assert invalid["isError"] and invalid["content"][0]["text"].endswith("Invalid skill name")
    assert missing["content"][0]["text"].replace("inspect_skill", "load_skill") == load_missing["content"][0]["text"]
    assert str(tmp_path.resolve()) not in json.dumps([inspected, missing, invalid])


# Review findings (v0.3.0 remediation) ----------------------------------------------------

LEAK = "ALIAS-CANARY"


def test_alias_derived_values_are_never_extracted(root):
    """Finding 2: an alias could copy an unrelated setting into an extracted field."""
    openai = (
        "env:\n  SETTING: &leak " + LEAK + "\n  LIST: &tools [{type: mcp, value: " + LEAK + "-2}]\n"
        "dependencies:\n  tools:\n"
        "    - type: mcp\n      value: *leak\n"
        "    - type: mcp\n      value: github\n"
    )
    extra = (
        "unrelated: &leak " + LEAK + "\nbinlist: &bins [" + LEAK + "-3]\n"
        "agent: *leak\nallowed-tools: *leak\n"
        "metadata:\n  openclaw:\n    requires:\n      bins: [*leak, node]\n"
        "  skillbridge:\n    companions: [*leak]\n"
    )
    make_skill(root, "aliased", manifest("aliased", extra=extra), {"agents/openai.yaml": openai})
    make_skill(root, "aliased-lists", manifest("aliased-lists", extra=(
        "x: &bins [" + LEAK.lower() + "]\nmetadata:\n  openclaw:\n    requires:\n      bins: *bins\n")),
        {"agents/openai.yaml": "x: &t [{type: mcp, value: leaked}]\ndependencies:\n  tools: *t\n"})
    result = inspect([root], "aliased")
    assert requirements(result) == {
        ("runtime", "node", "declared", "SKILL.md"), ("mcp", "github", "declared", "agents/openai.yaml"),
    }
    assert result["companions"] == []
    assert LEAK not in json.dumps(result) and LEAK.lower() not in json.dumps(result)
    lists = inspect([root], "aliased-lists")
    assert lists["requirements"] == [] and "leaked" not in json.dumps(lists)


def test_allowed_tools_tokens_are_bounded_while_scanning(root, monkeypatch):
    """Finding 3: every token was matched before the first 64 were kept."""
    import skillbridge.inspection as inspection

    scanned = [0]
    real = inspection.ALLOWED_TOOL

    class Counting:
        def finditer(self, text):
            for match in real.finditer(text):
                scanned[0] += 1
                yield match

    monkeypatch.setattr(inspection, "ALLOWED_TOOL", Counting())
    tools = ", ".join(["Read"] * 300)
    make_skill(root, "many-tools", manifest("many-tools", extra=f'allowed-tools: "{tools}, Grep"\n'))
    result = inspect([root], "many-tools")
    assert scanned[0] <= 65, scanned[0]
    assert requirements(result) == {("host_tool", "Read", "declared", "SKILL.md")}
    assert result["truncated"] is True
    assert result["warnings"] == ["Some metadata lists exceed the limit of 64 items"]


@pytest.mark.parametrize("where", ["bins", "openai"])
def test_metadata_lists_beyond_the_limit_are_reported(root, where):
    """Finding 3: the 65th distinct item vanished with truncated=false and no warning."""
    items = ["node"] * 64 + ["deno"]
    if where == "bins":
        extra = f"metadata:\n  openclaw:\n    requires:\n      bins: [{', '.join(items)}]\n"
        make_skill(root, "long", manifest("long", extra=extra))
    else:
        tools = "".join(f"    - type: mcp\n      value: {'srv' if i < 64 else 'other'}\n" for i in range(65))
        make_skill(root, "long", manifest("long"), {"agents/openai.yaml": f"dependencies:\n  tools:\n{tools}"})
    result = inspect([root], "long")
    assert result["truncated"] is True
    assert result["warnings"] == ["Some metadata lists exceed the limit of 64 items"]
    make_skill(root, "exact", manifest("exact", extra=(
        "metadata:\n  openclaw:\n    requires:\n      bins: [" + ", ".join(["node"] * 64) + "]\n")))
    control = inspect([root], "exact")
    assert control["truncated"] is False and control["warnings"] == []


def test_parser_failures_never_reach_the_client(root):
    """Finding 3: an invalid escape surfaced as a raw chr() error."""
    make_skill(root, "bad-escape", manifest("bad-escape"),
               {"agents/openai.yaml": 'dependencies:\n  tools:\n    - {type: mcp, value: "\\U00110000"}\n'})
    result = inspect([root], "bad-escape")
    # The unreadable file might restrict invocation, so the result does not assume it doesn't.
    assert result["warnings"] == ["agents/openai.yaml metadata could not be read",
                                  "Invocation metadata is ambiguous; reporting explicit_only"]
    assert result["invocation"] == "explicit_only"
    make_skill(root, "bad-front", '---\nname: bad-front\ndescription: "\\U00110000"\n---\n')
    front = inspect([root], "bad-front")
    assert front["invocation"] == "unknown"
    assert front["warnings"] == ["Invalid skill metadata: Malformed frontmatter"]


def test_companion_status_uses_the_same_invocation_decision(root):
    """Finding 4: a companion blocked by agents/openai.yaml was reported as available."""
    make_skill(root, "blocked", manifest("blocked"),
               {"agents/openai.yaml": "policy:\n  allow_implicit_invocation: false\n"})
    make_skill(root, "allowed", manifest("allowed"),
               {"agents/openai.yaml": "policy:\n  allow_implicit_invocation: true\n"})
    extra = "metadata:\n  skillbridge:\n    companions: [blocked, allowed]\n"
    make_skill(root, "parent", manifest("parent", extra=extra))
    assert inspect([root], "blocked")["invocation"] == "explicit_only"
    assert companions(inspect([root], "parent")) == {
        "blocked": ("explicit_only", "declared"), "allowed": ("available", "declared"),
    }


@pytest.mark.parametrize("body", [
    'The Skill tool accepts modes "fast" and "slow".\n',
    "Do not use the `handoff` skill.\n",
    "Never invoke the `handoff` skill unless asked.\n",
    "You must not, under any circumstances, load the `handoff` skill.\n",
    "Avoid it: don't call the `handoff` skill.\n",
    "Use the `handoff` skill only if the user asks.\n",
    "If needed, use the `handoff` skill.\n",
    "Use the `handoff` skill or skip this step.\n",
    "Then invoke the `handoff` skill, and use the `grilling` skill.\n",
    'Call the Skill tool for "handoff" and "grilling".\n',
    'Call the Skill tool twice, for "handoff".\n',
    'Call the Skill tool twice, for "handoff", "grilling" and "other".\n',
    'Call the Skill tool twice, for "handoff" and "grilling" if asked.\n',
    'Never call the Skill tool twice, for "handoff" and "grilling".\n',
    'Call the Skill tool three times, for "handoff" and "grilling".\n',
    'Never run Skill("handoff").\n',
    "Use the 'handoff' skill.\n",
    "> Use the `handoff` skill.\n",
])
def test_ambiguous_and_negative_mentions_are_not_companions(root, body):
    make_skill(root, "handoff", manifest("handoff"))
    make_skill(root, "mentions", manifest("mentions", body=body))
    assert inspect([root], "mentions")["companions"] == []


@pytest.mark.parametrize("body, expected", [
    ('Call the Skill tool twice, for "grilling" and "domain-modeling".\n', ["grilling", "domain-modeling"]),
    ('- Use the Skill tool twice with "grilling" and "handoff"\n', ["grilling", "handoff"]),
    ('Call the Skill tool for "grilling".\n', ["grilling"]),
    ('- Use the Skill tool with "domain-modeling".\n', ["domain-modeling"]),
    ('Use the Skill tool with "grilling"\n', ["grilling"]),
    ("Use the `grilling` skill.\n  - Invoke the `handoff` skill.\n", ["grilling", "handoff"]),
    ("1. Load the `grilling` skill.\n2) Run the `handoff` skill.\n", ["grilling", "handoff"]),
    ('Skill("grilling")\n`Skill(\'handoff\')`\n', ["grilling", "handoff"]),
    ("```\nSkill('grilling')\n```\n", ["grilling"]),
])
def test_documented_invocation_forms_are_inferred(root, body, expected):
    make_skill(root, "forms", manifest("forms", body=body))
    assert [entry["name"] for entry in inspect([root], "forms")["companions"]] == expected


def test_mcp_and_agent_identifiers_are_complete_or_rejected(root):
    """Finding 4: hyphenated MCP names were cut short and partial agent paths accepted."""
    extra = 'allowed-tools: "mcp__my-server__do_thing, mcp__under_score__x, Read(x), Bad/Tool, Read;rm"\n'
    body = ('Dispatch with subagent_type: "plugin:worker". Not subagent_type: "foo/bar".\n'
            "Nor subagent_type: unquoted-name.\n")
    openai = "dependencies:\n  tools:\n    - {type: mcp, value: my-server-2}\n    - {type: mcp, value: 'a/b'}\n"
    make_skill(root, "ids", manifest("ids", extra=extra, body=body), {"agents/openai.yaml": openai})
    assert requirements(inspect([root], "ids")) == {
        ("mcp", "my-server", "declared", "SKILL.md"), ("mcp", "under_score", "declared", "SKILL.md"),
        ("host_tool", "Read", "declared", "SKILL.md"),
        ("agent", "plugin:worker", "inferred", "SKILL.md"),
        ("mcp", "my-server-2", "declared", "agents/openai.yaml"),
    }


def test_full_mcp_result_fits_64_kib(root):
    """Finding 5: only the compact structured copy was bounded; the full result reached 138 KB."""
    from skillbridge.inspection import MAX_RESULT_BYTES, inspection_result
    from skillbridge.inspection import inspect_skill_metadata

    files = {f"references/{'é' * 90}{index:03d}.md": "x" for index in range(128)}
    make_skill(root, "wide", manifest("wide"), files)
    result = inspection_result(inspect_skill_metadata((root,), "wide"))
    size = len(result.model_dump_json(by_alias=True, exclude_none=True).encode())
    structured = result.structuredContent
    assert size <= MAX_RESULT_BYTES, size
    assert 0 < len(structured["files"]) < 128 and structured["truncated"] is True
    assert structured["warnings"] == ["Result exceeds 64 KiB; files were omitted"]
    assert json.loads(result.content[0].text) == structured
    names = [entry["path"] for entry in structured["files"]]
    assert names == sorted(files)[:len(names)]

    make_skill(root, "narrow", manifest("narrow"), dict(list(files.items())[:20]))
    control = inspection_result(inspect_skill_metadata((root,), "narrow"))
    assert len(control.structuredContent["files"]) == 20 and not control.structuredContent["truncated"]


# Second review --------------------------------------------------------------------------

AMBIGUOUS = "Invocation metadata is ambiguous; reporting explicit_only"


@pytest.mark.parametrize("openai", [
    "x: &f false\npolicy:\n  allow_implicit_invocation: *f\n",
    "base: &b {allow_implicit_invocation: false}\npolicy: *b\n",
    "base: &b {allow_implicit_invocation: false}\npolicy:\n  <<: *b\n",
    "policy:\n  allow_implicit_invocation: true\n  allow_implicit_invocation: false\n",
    "policy:\n  allow_implicit_invocation: 'false'\n",
    "policy:\n  allow_implicit_invocation: no\n",
    "policy:\n  allow_implicit_invocation: ~\n",
    "policy: false\n",
], ids=["alias-value", "alias-policy", "merge", "duplicate", "quoted", "yaml11", "null", "scalar"])
def test_uncertain_openai_policies_never_weaken_explicit_only(root, openai):
    make_skill(root, "uncertain", manifest("uncertain"), {"agents/openai.yaml": openai})
    make_skill(root, "parent", manifest("parent", body="Use the `uncertain` skill.\n"))
    result = inspect([root], "uncertain")
    assert (result["invocation"], result["warnings"]) == ("explicit_only", [AMBIGUOUS])
    assert companions(inspect([root], "parent")) == {"uncertain": ("explicit_only", "inferred")}


@pytest.mark.parametrize("openai, invocation, warnings", [
    ("policy:\n  allow_implicit_invocation: true\n", "automatic", []),
    ("policy:\n  allow_implicit_invocation: false\n", "explicit_only",
     ["Invocation metadata conflicts; reporting explicit_only"]),
    ("policy:\n  other: 1\n", "automatic", []),
    ("interface:\n  display_name: X\n", "automatic", []),
])
def test_plain_openai_policies_are_controls(root, openai, invocation, warnings):
    make_skill(root, "plain", manifest("plain"), {"agents/openai.yaml": openai})
    result = inspect([root], "plain")
    assert (result["invocation"], result["warnings"]) == (invocation, warnings)


def test_alias_and_merge_affected_frontmatter_policies_are_conservative(tmp_path):
    root = tmp_path.resolve() / "skills"
    make_skill(root, "aliased", "---\nname: aliased\ndescription: x\nv: &f false\n"
                                "disable-model-invocation: *f\n---\n")
    make_skill(root, "merged", "---\nname: merged\ndescription: x\n"
                               "<<: {disable-model-invocation: true}\n---\n")
    make_skill(root, "plain", manifest("plain"))
    aliased = inspect([root], "aliased")
    assert (aliased["invocation"], aliased["warnings"]) == ("explicit_only", [AMBIGUOUS])
    merged = inspect([root], "merged")
    assert merged["invocation"] == "unknown"
    assert merged["warnings"] == ["Invalid skill metadata: Frontmatter merge keys are not supported"]
    catalog = list_skill_metadata((root,))
    assert [entry.name for entry in catalog.skills] == ["aliased", "plain"]
    assert [(entry.name, entry.error) for entry in catalog.errors] == [
        ("merged", "Frontmatter merge keys are not supported")]


def test_companion_inference_is_one_pass_over_lines(root, monkeypatch):
    calls = []
    real = inspection.INVOCATION_LINE

    class Counting:
        def fullmatch(self, line):
            calls.append(len(line))
            return real.fullmatch(line)

    monkeypatch.setattr(inspection, "INVOCATION_LINE", Counting())
    lines = ['Skill("a")', "x " * 500, "Use the `b` skill."] * 30
    found = inspection.inferred_companions("\n".join(lines), set())
    # Each short line is matched once; over-long lines are skipped without a regex.
    assert len(calls) == 60 and max(calls) <= inspection.MAX_INVOCATION_LINE
    assert found == ["a", "b"] * 30


def test_two_name_lines_respect_the_inference_limit():
    line = 'Call the Skill tool twice, for "a" and "b".\n'
    for lines, truncated in [(32, False), (33, True), (40, True)]:
        notes = set()
        assert inspection.inferred_companions(line * lines, notes) == ["a", "b"] * 32
        assert notes == ({"inference"} if truncated else set())


@pytest.mark.parametrize("count, truncated", [(64, False), (65, True)])
def test_inference_truncation_is_reported(root, count, truncated):
    make_skill(root, "many", manifest("many", body="Use the `grilling` skill.\n" * count))
    make_skill(root, "agents", manifest("agents", body='subagent_type: "worker"\n' * count))
    for name in ("many", "agents"):
        result = inspect([root], name)
        assert result["truncated"] is truncated
        assert result["warnings"] == (["Inference stopped after 64 matches"] if truncated else [])


def test_companion_read_failure_is_unknown_but_bad_encoding_is_invalid(tmp_path, monkeypatch):
    from skillbridge import library

    root = tmp_path.resolve()
    folder = make_skill(root, "peer", manifest("peer"))
    (folder / "SKILL.md").write_bytes(b"\xff")
    assert inspection.companion_status((root,), "peer") == "invalid"

    def refuse(path):
        raise PermissionError("synthetic failure")

    monkeypatch.setattr(library, "read_open_file", refuse)
    assert inspection.companion_status((root,), "peer") == "unknown"


def test_inventory_stops_descending_after_overflow(tmp_path, monkeypatch):
    from skillbridge import library

    folder = tmp_path.resolve()
    for name in ("folder-a", "folder-b", "folder-c"):
        child = folder / name
        child.mkdir()
        (child / "file.txt").write_bytes(b"example")
    monkeypatch.setattr(library, "MAX_INVENTORY_ENTRIES", 2)
    visited = []
    original = library.VerifiedDirectory.entries

    def counted(directory):
        for entry in original(directory):
            visited.append(entry)
            yield entry

    monkeypatch.setattr(library.VerifiedDirectory, "entries", counted)
    result = library.list_skill_files(folder)
    assert "entries" in result.limits
    assert len(visited) == 3
