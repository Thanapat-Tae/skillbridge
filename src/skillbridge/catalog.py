"""Return metadata for skills retrievable from the authorized library."""

from collections.abc import Callable
from dataclasses import dataclass
from io import StringIO
import os
from pathlib import Path
import re

import yaml
from yaml.nodes import MappingNode, ScalarNode

from .library import SKILL_NAME, SkillError, find_skill, read_text, resolve_plain_path, skill_file


# YAML escapes can produce lone surrogates, which no JSON response can carry.
SURROGATE = re.compile("[\ud800-\udfff]")


@dataclass
class SkillMetadata:
    name: str
    description: str


@dataclass
class SkillMetadataError:
    name: str
    error: str


@dataclass
class SkillCatalog:
    skills: list[SkillMetadata]
    errors: list[SkillMetadataError]


def frontmatter_metadata(name: str, text: str) -> tuple[SkillMetadata, bool]:
    header, _ = split_frontmatter(text)
    return document_metadata(name, compose_frontmatter(header))


def split_frontmatter(text: str) -> tuple[str, str]:
    """Return the frontmatter header and the body that follows it, newlines normalized."""
    lines = StringIO(text, newline=None)
    if lines.readline().removeprefix("\ufeff").rstrip("\n") != "---":
        raise SkillError("Missing frontmatter")

    header = []
    for line in lines:
        if line.rstrip("\n") == "---":
            break
        header.append(line)
    else:
        raise SkillError("Unterminated frontmatter")
    return "".join(header), lines.read()


def compose_frontmatter(header: str, loader: type[yaml.SafeLoader] = yaml.SafeLoader) -> MappingNode:
    """Compose the header as YAML nodes; no value is constructed and aliases are not expanded."""
    try:
        document = yaml.compose(header, Loader=loader)
    except (yaml.YAMLError, RecursionError, ValueError):  # ValueError: escapes past U+10FFFF.
        raise SkillError("Malformed frontmatter") from None
    if document is None:
        raise SkillError("Missing frontmatter metadata")
    if not isinstance(document, MappingNode) or document.tag != "tag:yaml.org,2002:map":
        raise SkillError("Frontmatter must be a YAML mapping")
    return document


def document_metadata(name: str, document: MappingNode) -> tuple[SkillMetadata, bool]:
    fields: dict[str, str] = {}
    for key, value in document.value:
        # A merge key could carry disable-model-invocation where this reader cannot see it.
        if key.tag == "tag:yaml.org,2002:merge":
            raise SkillError("Frontmatter merge keys are not supported")
        if not isinstance(key, ScalarNode) or key.value not in (
            "name", "description", "disable-model-invocation",
        ):
            continue
        field = key.value
        if field in fields:
            raise SkillError(f"Duplicate frontmatter {field}")
        if field == "disable-model-invocation":
            # SafeLoader also treats YAML 1.1 spellings such as yes and on as booleans.
            if (
                not isinstance(value, ScalarNode)
                or value.tag != "tag:yaml.org,2002:bool"
                or value.style is not None
                or value.value not in ("true", "True", "TRUE", "false", "False", "FALSE")
            ):
                raise SkillError("Frontmatter disable-model-invocation must be true or false")
        elif (
            not isinstance(value, ScalarNode)
            or value.tag != "tag:yaml.org,2002:str"
            or not value.value.strip()
        ):
            raise SkillError(f"Frontmatter {field} must be a non-empty string")
        elif SURROGATE.search(value.value):
            raise SkillError("Malformed frontmatter")
        fields[field] = value.value

    for field in ("name", "description"):
        if field not in fields:
            raise SkillError(f"Missing frontmatter {field}")
    if fields["name"] != name:
        raise SkillError("Frontmatter name must match the skill directory")
    manual_only = fields.get("disable-model-invocation", "false").lower() == "true"
    return SkillMetadata(name, fields["description"].strip()), manual_only


def list_skill_metadata(
    roots: tuple[Path, ...],
    *,
    preview: Callable[[Path, str, str], SkillMetadata | None] | None = None,
) -> SkillCatalog:
    names_by_root = {}
    for root in roots:
        try:
            # Inspect each root and its ancestors once per scan, not once per skill. The
            # listing only proposes names; find_skill decides each one against the root.
            if resolve_plain_path(root) != root:
                raise SkillError("Unauthorized path")
            names_by_root[root] = {name for name in os.listdir(root) if SKILL_NAME.fullmatch(name)}
        except (OSError, ValueError, SkillError):
            raise SkillError("Could not list an authorized skill root") from None

    catalog = SkillCatalog(skills=[], errors=[])
    for name in sorted(set().union(*names_by_root.values())):
        try:
            skill = find_skill(roots, name, names_by_root=names_by_root, roots_inspected=True)
        except SkillError:
            # Use the same precedence as an explicit load, including unsafe entries.
            continue

        try:
            manifest = skill_file(skill, ("SKILL.md",), "SKILL.md not found")
            text = read_text(manifest, "SKILL.md not found")
            if preview is None:
                metadata, manual_only = frontmatter_metadata(name, text)
                if not manual_only:
                    catalog.skills.append(metadata)
            else:
                entry = preview(skill, name, text)
                if entry is not None:
                    catalog.skills.append(entry)
        except SkillError as error:
            catalog.errors.append(SkillMetadataError(name, str(error)))
    return catalog
