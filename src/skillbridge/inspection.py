"""Describe one skill's supporting files, companion skills and requirements, read-only."""

from dataclasses import asdict, dataclass
import json
from pathlib import Path
from typing import Literal

from .catalog import frontmatter_metadata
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
OVERSIZED_WARNING = "Result exceeds 64 KiB; files were omitted"


def inspect_skill_metadata(roots: tuple[Path, ...], name: str) -> SkillInspection:
    """Describe one skill without returning contents or executing anything.

    Resolves `name` exactly as load_skill does, so its errors are load_skill's errors.
    """
    skill = find_skill(roots, name)
    text = read_text(skill_file(skill, ("SKILL.md",), "SKILL.md not found"), "SKILL.md not found")
    warnings = []
    try:
        _, manual_only = frontmatter_metadata(name, text)
        invocation = "explicit_only" if manual_only else "automatic"
    except SkillError as error:
        invocation = "unknown"
        warnings.append(f"Invalid skill metadata: {error}")

    inventory = list_skill_files(skill)
    files = [
        SkillFile(path, file_kind(path), size, size <= MAX_FILE_BYTES)
        for path, size in sorted(inventory.files)
    ]
    warnings += [message for limit, message in LIMIT_WARNINGS.items() if limit in inventory.limits]
    inspection = SkillInspection(
        name=name, invocation=invocation, files=files, companions=[], requirements=[],
        truncated=bool(inventory.limits), warnings=warnings,
    )
    return fit_result(inspection)


def file_kind(path: str) -> str:
    folder, separator, _ = path.partition("/")
    return FILE_KINDS.get(folder, "other") if separator else "other"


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
