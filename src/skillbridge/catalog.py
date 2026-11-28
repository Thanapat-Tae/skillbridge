"""Return metadata for skills retrievable from the authorized library."""

from dataclasses import dataclass
from io import StringIO
import os
from pathlib import Path

import yaml
from yaml.nodes import MappingNode, ScalarNode

from .library import SKILL_NAME, SkillError, find_skill, read_text, resolve_plain_path, skill_file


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


def frontmatter_metadata(name: str, text: str) -> SkillMetadata:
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

    try:
        document = yaml.compose("".join(header), Loader=yaml.SafeLoader)
    except (yaml.YAMLError, RecursionError):
        raise SkillError("Malformed frontmatter") from None
    if document is None:
        raise SkillError("Missing frontmatter metadata")
    if not isinstance(document, MappingNode) or document.tag != "tag:yaml.org,2002:map":
        raise SkillError("Frontmatter must be a YAML mapping")

    fields: dict[str, str] = {}
    for key, value in document.value:
        if not isinstance(key, ScalarNode) or key.value not in ("name", "description"):
            continue
        field = key.value
        if field in fields:
            raise SkillError(f"Duplicate frontmatter {field}")
        if (
            not isinstance(value, ScalarNode)
            or value.tag != "tag:yaml.org,2002:str"
            or not value.value.strip()
        ):
            raise SkillError(f"Frontmatter {field} must be a non-empty string")
        fields[field] = value.value

    for field in ("name", "description"):
        if field not in fields:
            raise SkillError(f"Missing frontmatter {field}")
    if fields["name"] != name:
        raise SkillError("Frontmatter name must match the skill directory")
    return SkillMetadata(name, fields["description"].strip())


def list_skill_metadata(roots: tuple[Path, ...]) -> SkillCatalog:
    names_by_root = {}
    for root in roots:
        try:
            if resolve_plain_path(root) != root:
                raise SkillError("Unauthorized path")
            names_by_root[root] = {name for name in os.listdir(root) if SKILL_NAME.fullmatch(name)}
        except (OSError, ValueError, SkillError):
            raise SkillError("Could not list an authorized skill root") from None

    catalog = SkillCatalog(skills=[], errors=[])
    for name in sorted(set().union(*names_by_root.values())):
        try:
            skill = find_skill(roots, name, names_by_root=names_by_root)
        except SkillError:
            # Use the same precedence as an explicit load, including unsafe entries.
            continue

        try:
            manifest = skill_file(skill, ("SKILL.md",), "SKILL.md not found")
            metadata = frontmatter_metadata(name, read_text(manifest, "SKILL.md not found"))
            catalog.skills.append(metadata)
        except SkillError as error:
            catalog.errors.append(SkillMetadataError(name, str(error)))
    return catalog
