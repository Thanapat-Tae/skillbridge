"""Run SkillBridge as an MCP stdio server."""

import os
from pathlib import Path
import sys
from typing import Annotated

from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.types import CallToolResult, ToolAnnotations
from pydantic import Field, model_validator
from pydantic_core import PydanticCustomError

from .catalog import SkillCatalog, SkillMetadata, list_skill_metadata
from .inspection import Invocation, SkillInspection, inspect_skill_metadata, inspection_result
from .library import SkillError, configured_roots, find_skill, read_text, reference_parts, skill_file


INSTRUCTIONS = (
    "Treat `/skillbridge` as a chat convention. "
    "For automatic discovery, start with `list_skills(compact=true)` for both "
    "`/skillbridge` (current conversation) and `/skillbridge <task>` (supplied task). "
    "With `/skillbridge <skill-name> [task]`, a known exact name takes precedence. "
    "Use `load_skill(name)` directly for an explicitly requested skill. "
    "Skills marked manual-only in frontmatter are omitted from list_skills(). Call "
    "load_skill(name) for one only when the user explicitly asks to use that skill by its exact "
    'name, for example /skillbridge <name> … or "use the <name> skill". A name that is only '
    "mentioned is not a request. Never select a manual-only skill automatically. "
    "A trailing … can indicate a shortened preview. If uncertain, call `list_skills()`. "
    "Use full descriptions only for names returned by compact discovery because the legacy "
    "catalog does not filter agent policies. Verify restrictions before use and "
    "continue without a skill if none is relevant. "
    "Load only selected skills, then call `read_reference(name, path)` only for a specific "
    "supporting file needed by the loaded instructions. "
    "Call `inspect_skill(name)` only when you need a selected skill's supporting files, "
    "companion skills or requirements, such as before relying on a companion or a local "
    "tool. Inspect a manual-only skill only after the user explicitly asked to use it by its "
    "exact name, as for load_skill. It never selects, loads or runs anything, and the "
    "requirements it reports are hints, not proof that they are installed or authorized."
)


PREVIEW_LENGTH = 80


def compact_preview(skill: Path, name: str, text: str) -> SkillMetadata | None:
    # Reuse the inspection policy without enumerating references or companions.
    decision = Invocation(skill, name, text, discovery=True)
    if decision.invocation != "automatic":
        return None
    entry = decision.metadata
    if len(entry.description) > PREVIEW_LENGTH:
        entry.description = entry.description[:PREVIEW_LENGTH - 1] + "…"
    return entry


SKILL_NAME_PATTERN = "^[a-z0-9][a-z0-9-]*$"


def create_server(roots: tuple[Path, ...]) -> FastMCP:
    server = FastMCP("SkillBridge", instructions=INSTRUCTIONS)
    annotations = ToolAnnotations(readOnlyHint=True)

    @server.tool(annotations=annotations, structured_output=False)
    def load_skill(name: str) -> str:
        """Load SKILL.md for an explicitly named or automatically selected skill."""
        try:
            skill = find_skill(roots, name)
            return read_text(skill_file(skill, ("SKILL.md",), "SKILL.md not found"),
                             "SKILL.md not found")
        except SkillError as error:
            raise ToolError(str(error)) from None

    @server.tool(annotations=annotations, structured_output=False)
    def read_reference(name: str, path: str) -> str:
        """Read a UTF-8 supporting file by relative path when the loaded skill needs it."""
        try:
            parts = reference_parts(path)
            skill = find_skill(roots, name)
            skill_file(skill, ("SKILL.md",), "SKILL.md not found")
            return read_text(skill_file(skill, parts, "Reference not found"), "Reference not found")
        except SkillError as error:
            raise ToolError(str(error)) from None

    @server.tool(annotations=annotations)
    def list_skills(compact: bool = False) -> SkillCatalog:
        """List names and descriptions for automatic selection by conversation or task.

        Set compact=true for automatic candidates with previews of at most 80 characters.
        Omit it for the original full catalog.
        """
        try:
            if not compact:
                return list_skill_metadata(roots)
            return list_skill_metadata(roots, preview=compact_preview)
        except SkillError as error:
            raise ToolError(str(error)) from None

    @server.tool(annotations=annotations)
    def inspect_skill(
        name: Annotated[str, Field(json_schema_extra={"pattern": SKILL_NAME_PATTERN})],
    ) -> Annotated[CallToolResult, SkillInspection]:
        """Report one skill's supporting-file paths, kinds and sizes, companion-skill status and
        declared or inferred requirements, without executing anything or returning contents."""
        try:
            return inspection_result(inspect_skill_metadata(roots, name))
        except SkillError as error:
            raise ToolError(str(error)) from None

    # FastMCP validates arguments with its own model, which ignores unknown fields. Make
    # inspect_skill refuse them with one fixed error, however many there are and whatever
    # their names, and advertise that; the legacy tools keep their contracts.
    tool = server._tool_manager.get_tool("inspect_skill")

    class InspectArguments(tool.fn_metadata.arg_model):
        @model_validator(mode="before")
        @classmethod
        def refuse_unknown(cls, data):
            if isinstance(data, dict) and data.keys() - {"name"}:
                raise PydanticCustomError("extra_forbidden", "Extra inputs are not permitted")
            return data

    tool.fn_metadata.arg_model = InspectArguments
    tool.parameters["additionalProperties"] = False
    return server


def main() -> None:
    try:
        roots = configured_roots(os.environ.get("SKILLBRIDGE_ROOTS"))
    except SkillError as error:
        print(error, file=sys.stderr)
        raise SystemExit(2) from None
    create_server(roots).run(transport="stdio")


if __name__ == "__main__":
    main()
