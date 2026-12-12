"""Describe one skill's supporting files, companion skills and requirements, read-only."""

from dataclasses import dataclass
from typing import Literal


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
