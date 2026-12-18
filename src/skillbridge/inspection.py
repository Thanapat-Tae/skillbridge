"""Describe one skill's supporting files, companion skills and requirements, read-only.

Nothing here executes, installs or probes anything. Metadata is read from fixed YAML paths
without constructing values; values reached through YAML aliases are ignored, and only
identifiers matching narrow patterns are returned: never descriptions, instructions, URLs,
environment values, arguments or machine paths.
"""

from dataclasses import asdict, dataclass
import json
from pathlib import Path
import re
from typing import Literal

from mcp.types import CallToolResult, TextContent
import yaml
from yaml.events import AliasEvent
from yaml.nodes import MappingNode, Node, ScalarNode, SequenceNode

from .catalog import compose_frontmatter, document_metadata, split_frontmatter
from .library import (
    MAX_FILE_BYTES, MAX_INVENTORY_DEPTH, MAX_INVENTORY_ENTRIES, MAX_INVENTORY_FILES, SkillError,
    InvalidEncoding, find_skill, list_skill_files, policy_file, read_text, skill_file,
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
AMBIGUOUS_WARNING = "Invocation metadata is ambiguous; reporting explicit_only"
OPENAI_WARNING = "agents/openai.yaml metadata could not be read"
MAX_SEQUENCE = 64  # Items or tokens read from any one metadata list.
LIST_WARNING = f"Some metadata lists exceed the limit of {MAX_SEQUENCE} items"
INFERENCE_WARNING = f"Inference stopped after {MAX_SEQUENCE} matches"
COMPANION_WARNING = f"Companion candidates exceed the limit of {MAX_COMPANIONS}"
REQUIREMENT_WARNING = f"Requirements exceed the limit of {MAX_REQUIREMENTS}"
OVERSIZED_WARNING = "Result exceeds 64 KiB; files were omitted"

SKILL_SOURCE, OPENAI_SOURCE = "SKILL.md", "agents/openai.yaml"

IDENTIFIER = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+-]{0,63}\Z")
MCP_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}\Z")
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

# A companion is inferred only from a line that is, in its entirety, one instruction to invoke
# one skill, optionally as a list item. Anything else on the line (a negation, a condition, a
# second clause) means no inference: missing a companion is preferred to inventing one. The
# one two-name form is "Call the Skill tool twice, for "a" and "b"", where the count says how
# many names follow.
NAME = COMPANION[1:-1]
INVOCATION_LINE = re.compile(
    r"(?:(?:[-*+]|\d{1,3}[.)])\s+)?(?:"
    rf"(?i:use|invoke|load|run|call) the `(?P<phrase>{NAME})` skill"
    rf'|(?i:use|invoke|call) the Skill tool (?:for|with) "(?P<tool>{NAME})"'
    rf'|(?i:use|invoke|call) the Skill tool twice,? (?:for|with) "(?P<first>{NAME})" and "(?P<second>{NAME})"'
    rf"""|`?Skill\((?P<quote>["'])(?P<call>{NAME})(?P=quote)\)`?"""
    r")\.?")
MAX_INVOCATION_LINE = 160
FENCED_CODE = re.compile(r"^```[^\n]*\n(.*?)^```", re.MULTILINE | re.DOTALL)
INLINE_CODE = re.compile(r"`([^`\n]{1,200})`")
SUBAGENT = re.compile(r"""\bsubagent_type\s*[:=]\s*(["'])([^"'\n]{1,130})\1""")
ALLOWED_TOOL = re.compile(r"[^\s,(]+(?:\([^)]*\))?")
MCP_TOOL = re.compile(r"mcp__([A-Za-z0-9][A-Za-z0-9_.-]{0,63}?)(?:__[A-Za-z0-9_.-]+)?\Z")


class AliasTrackingLoader(yaml.SafeLoader):
    """Composes like SafeLoader and marks every node that an alias refers to."""

    def get_event(self):
        # Track aliases when consumed, without adding a Python stack frame
        # for every nested node in an otherwise ordinary manifest.
        event = super().get_event()
        if isinstance(event, AliasEvent) and event.anchor in self.anchors:
            self.anchors[event.anchor].aliased = True
        return event


def compose_yaml(text: str) -> Node | None:
    """YAML nodes for optional metadata; any parser failure is a SkillError."""
    try:
        return yaml.compose(text, Loader=AliasTrackingLoader)
    except (yaml.YAMLError, RecursionError, ValueError):
        raise SkillError("Malformed metadata") from None


def inspect_skill_metadata(roots: tuple[Path, ...], name: str) -> SkillInspection:
    """Describe one skill without returning contents or executing anything.

    Resolves `name` exactly as load_skill does, so its errors are load_skill's errors.
    """
    skill = find_skill(roots, name)
    text = read_text(skill_file(skill, ("SKILL.md",), "SKILL.md not found"), "SKILL.md not found")
    decision = Invocation(skill, name, text)
    warnings, notes = list(decision.warnings), set()

    inventory = list_skill_files(skill)
    files = [
        SkillFile(path, file_kind(path), size, size <= MAX_FILE_BYTES)
        for path, size in sorted(inventory.files)
    ]
    warnings += [message for limit, message in LIMIT_WARNINGS.items() if limit in inventory.limits]
    truncated = bool(inventory.limits)

    candidates = [(entry, "declared") for entry in declared_companions(decision.document, notes)]
    candidates += [(entry, "inferred") for entry in inferred_companions(decision.body, notes)]
    names = list(dict.fromkeys(entry for entry, _ in candidates if entry != name))
    requirements = {}
    found = [*declared_requirements(decision.document, decision.openai, notes),
             *inferred_requirements(decision.body, notes)]
    for requirement in found:
        requirements.setdefault((requirement.kind, requirement.name), requirement)
    found = list(requirements.values())

    if "lists" in notes:
        truncated = True
        warnings.append(LIST_WARNING)
    if "inference" in notes:
        truncated = True
        warnings.append(INFERENCE_WARNING)
    if len(names) > MAX_COMPANIONS:
        names, truncated = names[:MAX_COMPANIONS], True
        warnings.append(COMPANION_WARNING)
    if len(found) > MAX_REQUIREMENTS:
        found, truncated = found[:MAX_REQUIREMENTS], True
        warnings.append(REQUIREMENT_WARNING)
    evidence = {}
    for entry, kind in candidates:
        evidence.setdefault(entry, kind)
    companions = [
        CompanionSkill(entry, companion_status(roots, entry), evidence[entry], SKILL_SOURCE)
        for entry in names
    ]
    return SkillInspection(
        name=name, invocation=decision.invocation, files=files, companions=companions,
        requirements=found, truncated=truncated, warnings=warnings,
    )


class Invocation:
    """The one conservative invocation decision, for direct inspection and companions alike.

    SKILL.md frontmatter decides; agents/openai.yaml can only make it stricter. A conflict,
    or a policy that cannot be read with certainty (an alias, a merge key, a duplicate key,
    a value that is not plainly true or false, or an unreadable agents/openai.yaml), reports
    explicit_only: an explicit-only restriction is never weakened.
    """

    def __init__(self, skill: Path, name: str, text: str, *, discovery: bool = False):
        self.warnings, self.document, self.body = [], None, ""
        try:
            header, self.body = split_frontmatter(text)
            self.document = compose_frontmatter(header, AliasTrackingLoader)
            self.metadata, manual_only = document_metadata(name, self.document)
            self.invocation = "explicit_only" if manual_only else "automatic"
            if policy(self.document, ("disable-model-invocation",)) is AMBIGUOUS:
                self.restrict(AMBIGUOUS_WARNING)
        except SkillError as error:
            if discovery:
                raise  # Keep the same per-skill errors as the original catalog.
            self.invocation = "unknown"
            self.warnings.append(f"Invalid skill metadata: {error}")

        self.openai = openai_metadata(skill)
        if isinstance(self.openai, str):
            self.warnings.append(self.openai)
            self.openai = None
            self.restrict(AMBIGUOUS_WARNING)
            return
        implicit = policy(self.openai, ("policy", "allow_implicit_invocation"))
        if implicit is AMBIGUOUS:
            self.restrict(AMBIGUOUS_WARNING)
        elif implicit is not None and implicit != (self.invocation == "automatic"):
            self.restrict(CONFLICT_WARNING)

    def restrict(self, warning: str) -> None:
        if self.invocation != "unknown":
            self.invocation = "explicit_only"
            if warning not in self.warnings:
                self.warnings.append(warning)


def file_kind(path: str) -> str:
    folder, separator, _ = path.partition("/")
    return FILE_KINDS.get(folder, "other") if separator else "other"


# YAML navigation: fixed paths only, and never through a node an alias refers to. ----------

def plain(node: Node | None) -> Node | None:
    return None if node is None or getattr(node, "aliased", False) else node


def lookup(node: Node | None, *keys: str) -> Node | None:
    for key in keys:
        node = plain(node)
        if not isinstance(node, MappingNode):
            return None
        node = next((value for name, value in node.value
                     if isinstance(name, ScalarNode) and name.value == key), None)
    return plain(node)


def string(node: Node | None) -> str | None:
    node = plain(node)
    if isinstance(node, ScalarNode) and node.tag == "tag:yaml.org,2002:str":
        return node.value
    return None


def items(node: Node | None, notes: set[str]) -> list[Node]:
    """At most MAX_SEQUENCE items of a sequence, noting when more were left unread."""
    node = plain(node)
    if not isinstance(node, SequenceNode):
        return []
    if len(node.value) > MAX_SEQUENCE:
        notes.add("lists")
    return node.value[:MAX_SEQUENCE]


def strings(node: Node | None, notes: set[str]) -> list[str]:
    if isinstance(plain(node), SequenceNode):
        return [value for value in map(string, items(node, notes)) if value is not None]
    value = string(node)
    return [] if value is None else [value]


AMBIGUOUS = object()


def policy(node: MappingNode | None, keys: tuple[str, ...]):
    """A boolean invocation setting: True, False, None when absent, or AMBIGUOUS.

    Unlike other extraction, uncertainty here is not "absent": an alias, merge key or
    duplicate key could hide a restriction, so the caller treats it as one.
    """
    for key in keys:
        if node is None:
            return None
        if getattr(node, "aliased", False) or not isinstance(node, MappingNode):
            return AMBIGUOUS
        if any(name.tag == "tag:yaml.org,2002:merge" for name, _ in node.value):
            return AMBIGUOUS
        matches = [value for name, value in node.value
                   if isinstance(name, ScalarNode) and name.value == key]
        if len(matches) > 1:
            return AMBIGUOUS
        node = matches[0] if matches else None
    if node is None:
        return None
    if getattr(node, "aliased", False) or not isinstance(node, ScalarNode) \
            or node.tag != "tag:yaml.org,2002:bool" or node.style is not None \
            or node.value.lower() not in ("true", "false"):
        return AMBIGUOUS
    return node.value.lower() == "true"


def openai_metadata(skill: Path) -> MappingNode | str | None:
    """agents/openai.yaml as YAML nodes, None when absent, or the warning when unusable."""
    try:
        path = policy_file(skill)
        if path is None:
            return None
        document = compose_yaml(read_text(path, "Reference not found"))
    except SkillError:
        return OPENAI_WARNING
    return document if isinstance(document, MappingNode) else OPENAI_WARNING


# Companions ------------------------------------------------------------------------------

def declared_companions(document: MappingNode | None, notes: set[str]) -> list[str]:
    values = strings(lookup(document, "metadata", "skillbridge", "companions"), notes)
    return [value for value in values if re.fullmatch(COMPANION, value)]


def inferred_companions(body: str, notes: set[str]) -> list[str]:
    """One pass over the lines; at most MAX_SEQUENCE matches, noting when more remain."""
    found = []
    for line in body.splitlines():
        line = line.strip()
        if len(line) > MAX_INVOCATION_LINE:
            continue
        match = INVOCATION_LINE.fullmatch(line)
        if not match:
            continue
        for name in (match["first"], match["second"]) if match["first"] else \
                (match["phrase"] or match["tool"] or match["call"],):
            if len(found) == MAX_SEQUENCE:
                notes.add("inference")
                return found
            found.append(name)
    return found


def companion_status(roots: tuple[Path, ...], name: str) -> str:
    """One hop: the invocation decision for the companion, never anything it contains."""
    try:
        skill = find_skill(roots, name)
    except SkillError as error:
        return "missing" if str(error) == "Skill not found" else "unknown"
    try:
        text = read_text(skill_file(skill, ("SKILL.md",), "SKILL.md not found"),
                         "SKILL.md not found")
    except InvalidEncoding:
        return "invalid"
    except SkillError as error:
        return "invalid" if str(error) == "SKILL.md not found" else "unknown"
    invocation = Invocation(skill, name, text).invocation
    return {"automatic": "available", "explicit_only": "explicit_only"}.get(invocation, "invalid")


# Requirements ----------------------------------------------------------------------------

def binary(name: str, evidence: str) -> SkillRequirement:
    return SkillRequirement("runtime" if name in RUNTIMES else "cli", name, evidence, SKILL_SOURCE)


def allowed_tools(document: MappingNode | None, notes: set[str]):
    """Tool names from allowed-tools, scanning at most MAX_SEQUENCE tokens in all."""
    scanned = 0
    for value in strings(lookup(document, "allowed-tools"), notes):
        for token in ALLOWED_TOOL.finditer(value):
            if scanned == MAX_SEQUENCE:
                notes.add("lists")
                return
            scanned += 1
            yield token[0].split("(", 1)[0]


def declared_requirements(document: MappingNode | None, openai: MappingNode | None,
                          notes: set[str]):
    for value in strings(lookup(document, "metadata", "openclaw", "requires", "bins"), notes):
        if IDENTIFIER.match(value):
            yield binary(value, "declared")

    agent = string(lookup(document, "agent"))
    if agent and AGENT.match(agent):
        yield SkillRequirement("agent", agent, "declared", SKILL_SOURCE)

    for tool in allowed_tools(document, notes):
        server = MCP_TOOL.match(tool)
        if tool in HOST_TOOLS:
            yield SkillRequirement("host_tool", tool, "declared", SKILL_SOURCE)
        elif server and MCP_NAME.match(server[1]):
            yield SkillRequirement("mcp", server[1], "declared", SKILL_SOURCE)

    for tool in items(lookup(openai, "dependencies", "tools"), notes):
        value = string(lookup(tool, "value"))
        if string(lookup(tool, "type")) == "mcp" and value and MCP_NAME.match(value):
            yield SkillRequirement("mcp", value, "declared", OPENAI_SOURCE)


def inferred_requirements(body: str, notes: set[str]):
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
            notes.add("inference")
            break
        if AGENT.match(match[2]):
            yield SkillRequirement("agent", match[2], "inferred", SKILL_SOURCE)


# Output budget: the whole CallToolResult as sent, structured content and its text copy. ---

def wire_result(inspection: SkillInspection) -> CallToolResult:
    structured = asdict(inspection)
    text = json.dumps(structured, ensure_ascii=False, separators=(",", ":"))
    return CallToolResult(content=[TextContent(type="text", text=text)], structuredContent=structured)


def wire_size(result: CallToolResult) -> int:
    return len(result.model_dump_json(by_alias=True, exclude_none=True).encode())


def inspection_result(inspection: SkillInspection) -> CallToolResult:
    """The MCP result, keeping its serialized size within MAX_RESULT_BYTES by dropping
    trailing files and saying so."""
    result = wire_result(inspection)
    if wire_size(result) <= MAX_RESULT_BYTES:
        return result
    files, kept, dropped = inspection.files, 0, len(inspection.files)
    inspection.truncated = True
    inspection.warnings.append(OVERSIZED_WARNING)
    while kept < dropped:  # Largest number of leading files that still fits.
        middle = (kept + dropped + 1) // 2
        inspection.files = files[:middle]
        if wire_size(wire_result(inspection)) <= MAX_RESULT_BYTES:
            kept = middle
        else:
            dropped = middle - 1
    inspection.files = files[:kept]
    return wire_result(inspection)
