"""Describe one skill's supporting files, companion skills and requirements, read-only.

Nothing here executes, installs or probes anything. Metadata is read from fixed YAML paths
without constructing values, and only identifiers matching narrow patterns are returned:
never descriptions, instructions, URLs, environment values, arguments or machine paths.
"""

from dataclasses import asdict, dataclass
import json
from pathlib import Path
import re
from typing import Literal

import yaml
from yaml.nodes import MappingNode, Node, ScalarNode, SequenceNode

from .catalog import compose_frontmatter, document_metadata, frontmatter_metadata, split_frontmatter
from .library import (
    MAX_FILE_BYTES, MAX_INVENTORY_DEPTH, MAX_INVENTORY_ENTRIES, MAX_INVENTORY_FILES, SkillError,
    find_skill, list_skill_files, read_text, skill_file,
)


MAX_COMPANIONS = 16
MAX_REQUIREMENTS = 32
MAX_RESULT_BYTES = 64 * 1024


@dataclass
class SkillFile:
    path: str
    kind: Literal["script", "reference", "asset", "metadata", "other"]
    size_bytes: int
    within_read_limit: bool


@dataclass
class CompanionSkill:
    name: str
    status: Literal["available", "explicit_only", "missing", "invalid", "unknown"]
    evidence: Literal["declared", "inferred"]
    source: str


@dataclass
class SkillRequirement:
    kind: Literal["runtime", "cli", "mcp", "agent", "host_tool"]
    name: str
    evidence: Literal["declared", "inferred"]
    source: str


@dataclass
class SkillInspection:
    name: str
    invocation: Literal["automatic", "explicit_only", "unknown"]
    files: list[SkillFile]
    companions: list[CompanionSkill]
    requirements: list[SkillRequirement]
    truncated: bool
    warnings: list[str]


FILE_KINDS = {"scripts": "script", "references": "reference", "assets": "asset", "agents": "metadata"}
LIMIT_WARNINGS = {
    "depth": f"Some directories exceed the depth limit of {MAX_INVENTORY_DEPTH}",
    "files": f"Inventory stopped at the {MAX_INVENTORY_FILES}-file limit",
    "entries": f"Inventory stopped after examining {MAX_INVENTORY_ENTRIES} entries",
    "unreadable": "Some supporting files could not be inspected",
}
CONFLICT_WARNING = "Invocation metadata conflicts; reporting explicit_only"
OPENAI_WARNING = "agents/openai.yaml metadata could not be read"
COMPANION_WARNING = f"Companion candidates exceed the limit of {MAX_COMPANIONS}"
REQUIREMENT_WARNING = f"Requirements exceed the limit of {MAX_REQUIREMENTS}"
OVERSIZED_WARNING = "Result exceeds 64 KiB; files were omitted"

SKILL_SOURCE, OPENAI_SOURCE = "SKILL.md", "agents/openai.yaml"
MAX_SEQUENCE = 64  # Items read from any one metadata list.

IDENTIFIER = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+-]{0,63}\Z")
AGENT = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}(?::[A-Za-z0-9][A-Za-z0-9._-]{0,63})?\Z")
COMPANION = r"([a-z0-9][a-z0-9-]{0,63})"
RUNTIMES = frozenset({
    "python", "python3", "node", "deno", "bun", "ruby", "perl", "php", "java", "dotnet",
    "pwsh", "powershell", "bash", "sh", "zsh",
})
CLIS = frozenset({
    "npx", "npm", "pnpm", "yarn", "uv", "uvx", "pip", "pip3", "pipx", "git", "gh", "docker",
    "cargo", "go", "curl", "jq", "rg", "make", "kubectl", "terraform", "aws", "az", "gcloud",
})
HOST_TOOLS = frozenset({
    "AskUserQuestion", "Bash", "BashOutput", "Edit", "ExitPlanMode", "Glob", "Grep",
    "KillShell", "LS", "MultiEdit", "NotebookEdit", "NotebookRead", "Read", "Skill",
    "SlashCommand", "Task", "TaskCreate", "TaskGet", "TaskList", "TaskUpdate", "TodoWrite",
    "WebFetch", "WebSearch", "Write",
})

# Companion inference recognizes explicit invocations only, never bare mentions.
SKILL_TOOL_SENTENCE = re.compile(r"\bSkill tool\b[^\n.]{0,200}")
QUOTED_NAME = re.compile(rf'"{COMPANION}"')
SKILL_CALL = re.compile(rf"""\bSkill\(\s*["']{COMPANION}["']\s*\)""")
SKILL_PHRASE = re.compile(
    rf"""\b(?i:invoke|use|load|run|call)\s+the\s+([`"']){COMPANION}\1\s+skill\b""")
FENCED_CODE = re.compile(r"^```[^\n]*\n(.*?)^```", re.MULTILINE | re.DOTALL)
INLINE_CODE = re.compile(r"`([^`\n]{1,200})`")
SUBAGENT = re.compile(r"""\bsubagent_type\s*[:=]\s*["']?([A-Za-z0-9][A-Za-z0-9._:-]{0,128})""")
ALLOWED_TOOL = re.compile(r"([A-Za-z0-9_]+)(?:\([^)]*\))?")


def inspect_skill_metadata(roots: tuple[Path, ...], name: str) -> SkillInspection:
    """Describe one skill without returning contents or executing anything.

    Resolves `name` exactly as load_skill does, so its errors are load_skill's errors.
    """
    skill = find_skill(roots, name)
    text = read_text(skill_file(skill, ("SKILL.md",), "SKILL.md not found"), "SKILL.md not found")
    warnings, truncated = [], False

    document, body = None, ""
    try:
        header, body = split_frontmatter(text)
        document = compose_frontmatter(header)
        _, manual_only = document_metadata(name, document)
        invocation = "explicit_only" if manual_only else "automatic"
    except SkillError as error:
        invocation = "unknown"
        warnings.append(f"Invalid skill metadata: {error}")

    openai = openai_metadata(skill)
    if isinstance(openai, str):
        warnings.append(openai)
        openai = None
    implicit = flag(lookup(openai, "policy", "allow_implicit_invocation"))
    if implicit is not None and invocation != "unknown" and implicit != (invocation == "automatic"):
        invocation = "explicit_only"
        warnings.append(CONFLICT_WARNING)

    inventory = list_skill_files(skill)
    files = [
        SkillFile(path, file_kind(path), size, size <= MAX_FILE_BYTES)
        for path, size in sorted(inventory.files)
    ]
    warnings += [message for limit, message in LIMIT_WARNINGS.items() if limit in inventory.limits]
    truncated |= bool(inventory.limits)

    candidates = [(entry, "declared") for entry in declared_companions(document)]
    candidates += [(entry, "inferred") for entry in inferred_companions(body)]
    names = list(dict.fromkeys(entry for entry, _ in candidates if entry != name))
    if len(names) > MAX_COMPANIONS:
        names, truncated = names[:MAX_COMPANIONS], True
        warnings.append(COMPANION_WARNING)
    evidence = {}
    for entry, kind in candidates:
        evidence.setdefault(entry, kind)
    companions = [
        CompanionSkill(entry, companion_status(roots, entry), evidence[entry], SKILL_SOURCE)
        for entry in names
    ]

    requirements = {}
    for requirement in [*declared_requirements(document, openai), *inferred_requirements(body)]:
        requirements.setdefault((requirement.kind, requirement.name), requirement)
    found = list(requirements.values())
    if len(found) > MAX_REQUIREMENTS:
        found, truncated = found[:MAX_REQUIREMENTS], True
        warnings.append(REQUIREMENT_WARNING)

    inspection = SkillInspection(
        name=name, invocation=invocation, files=files, companions=companions,
        requirements=found, truncated=truncated, warnings=warnings,
    )
    return fit_result(inspection)


def file_kind(path: str) -> str:
    folder, separator, _ = path.partition("/")
    return FILE_KINDS.get(folder, "other") if separator else "other"


# YAML navigation: fixed paths only, so aliases, cycles and depth never multiply work. -------

def lookup(node: Node | None, *keys: str) -> Node | None:
    for key in keys:
        if not isinstance(node, MappingNode):
            return None
        node = next((value for name, value in node.value
                     if isinstance(name, ScalarNode) and name.value == key), None)
    return node


def string(node: Node | None) -> str | None:
    if isinstance(node, ScalarNode) and node.tag == "tag:yaml.org,2002:str":
        return node.value
    return None


def strings(node: Node | None) -> list[str]:
    if isinstance(node, SequenceNode):
        return [value for value in map(string, node.value[:MAX_SEQUENCE]) if value is not None]
    value = string(node)
    return [] if value is None else [value]


def flag(node: Node | None) -> bool | None:
    if isinstance(node, ScalarNode) and node.tag == "tag:yaml.org,2002:bool" \
            and node.value.lower() in ("true", "false"):
        return node.value.lower() == "true"
    return None


def openai_metadata(skill: Path) -> MappingNode | str | None:
    """agents/openai.yaml as YAML nodes, None when absent, or the warning when unusable."""
    try:
        path = skill_file(skill, ("agents", "openai.yaml"), "Reference not found")
    except SkillError as error:
        return None if str(error) == "Reference not found" else OPENAI_WARNING
    try:
        document = yaml.compose(read_text(path, "Reference not found"), Loader=yaml.SafeLoader)
    except (SkillError, yaml.YAMLError, RecursionError):
        return OPENAI_WARNING
    return document if isinstance(document, MappingNode) else OPENAI_WARNING


# Companions ------------------------------------------------------------------------------

def declared_companions(document: MappingNode | None) -> list[str]:
    values = strings(lookup(document, "metadata", "skillbridge", "companions"))
    return [value for value in values if re.fullmatch(COMPANION, value)]


def inferred_companions(body: str) -> list[str]:
    found = []
    for sentence in SKILL_TOOL_SENTENCE.finditer(body):
        found += [(sentence.start() + quoted.start(), quoted[1])
                  for quoted in QUOTED_NAME.finditer(sentence[0])]
    found += [(match.start(), match[1]) for match in SKILL_CALL.finditer(body)]
    found += [(match.start(), match[2]) for match in SKILL_PHRASE.finditer(body)]
    return [name for _, name in sorted(found)]


def companion_status(roots: tuple[Path, ...], name: str) -> str:
    """One hop: whether list_skills would list the companion, never anything it contains."""
    try:
        skill = find_skill(roots, name)
    except SkillError as error:
        return "missing" if str(error) == "Skill not found" else "unknown"
    try:
        text = read_text(skill_file(skill, ("SKILL.md",), "SKILL.md not found"),
                         "SKILL.md not found")
    except SkillError as error:
        invalid = ("SKILL.md not found", "Could not read skill file as UTF-8")
        return "invalid" if str(error) in invalid else "unknown"
    try:
        _, manual_only = frontmatter_metadata(name, text)
    except SkillError:
        return "invalid"
    return "explicit_only" if manual_only else "available"


# Requirements ----------------------------------------------------------------------------

def binary(name: str, evidence: str) -> SkillRequirement:
    return SkillRequirement("runtime" if name in RUNTIMES else "cli", name, evidence, SKILL_SOURCE)


def declared_requirements(document: MappingNode | None, openai: MappingNode | None):
    for value in strings(lookup(document, "metadata", "openclaw", "requires", "bins")):
        if IDENTIFIER.match(value):
            yield binary(value, "declared")

    agent = string(lookup(document, "agent"))
    if agent and AGENT.match(agent):
        yield SkillRequirement("agent", agent, "declared", SKILL_SOURCE)

    allowed = lookup(document, "allowed-tools")
    tokens = [token[1] for value in strings(allowed) for token in ALLOWED_TOOL.finditer(value)]
    for token in tokens[:MAX_SEQUENCE]:
        if token in HOST_TOOLS:
            yield SkillRequirement("host_tool", token, "declared", SKILL_SOURCE)
        elif token.startswith("mcp__"):
            server = token.split("__")[1]
            if IDENTIFIER.match(server):
                yield SkillRequirement("mcp", server, "declared", SKILL_SOURCE)

    tools = lookup(openai, "dependencies", "tools")
    for tool in tools.value[:MAX_SEQUENCE] if isinstance(tools, SequenceNode) else []:
        value = string(lookup(tool, "value"))
        if string(lookup(tool, "type")) == "mcp" and value and IDENTIFIER.match(value):
            yield SkillRequirement("mcp", value, "declared", OPENAI_SOURCE)


def inferred_requirements(body: str):
    """Only the first word of command lines in code, and only well-known commands."""
    commands = []
    for block in FENCED_CODE.finditer(body):
        commands += block[1].splitlines()
    commands += [code[1] for code in INLINE_CODE.finditer(FENCED_CODE.sub("", body))
                 if len(code[1].split()) > 1]
    for command in commands:
        words = command.removeprefix("$ ").split(maxsplit=1)
        if words and (words[0] in RUNTIMES or words[0] in CLIS):
            yield binary(words[0], "inferred")

    for count, match in enumerate(SUBAGENT.finditer(body)):
        if count == MAX_SEQUENCE:
            break
        if AGENT.match(match[1]):
            yield SkillRequirement("agent", match[1], "inferred", SKILL_SOURCE)


# Output budget ---------------------------------------------------------------------------

def encoded_size(value) -> int:
    return len(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode())


def fit_result(inspection: SkillInspection) -> SkillInspection:
    """Drop trailing files until the serialized result fits MAX_RESULT_BYTES."""
    size = encoded_size(asdict(inspection))
    if size <= MAX_RESULT_BYTES:
        return inspection
    excess = size + encoded_size(OVERSIZED_WARNING) + 1 - MAX_RESULT_BYTES
    while excess > 0 and inspection.files:
        excess -= encoded_size(asdict(inspection.files.pop())) + 1
    inspection.truncated = True
    inspection.warnings.append(OVERSIZED_WARNING)
    return inspection
