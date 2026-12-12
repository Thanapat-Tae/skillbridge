"""Run SkillBridge as an MCP stdio server."""

import os
from pathlib import Path
import sys

from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.types import ToolAnnotations

from .catalog import SkillCatalog, list_skill_metadata
from .inspection import SkillInspection, inspect_skill_metadata
from .library import SkillError, configured_roots, find_skill, read_text, reference_parts, skill_file


INSTRUCTIONS = (
    "Treat `/skillbridge` as a chat convention. "
    "Skills that their authors marked manual-only are omitted from list_skills(). Call "
    "load_skill(name) for one only when the user explicitly asks to use that skill by its exact "
    'name, for example /skillbridge <name> … or "use the <name> skill". A name that is only '
    "mentioned is not a request. Never select a manual-only skill automatically. "
    "For `/skillbridge`, call `list_skills()` "
    "to select skills for the current conversation. For `/skillbridge <task>`, select "
    "for the supplied task. With `/skillbridge <skill-name> [task]`, a known exact skill "
    "name takes precedence. Use `load_skill(name)` for that skill. For automatic "
    "selection, use catalog descriptions and continue without a skill if none is relevant. "
    "Load only selected skills, then call `read_reference(name, path)` only for a specific "
    "supporting file needed by the loaded instructions. "
    "Call `inspect_skill(name)` only when you need a selected skill's supporting files, "
    "companion skills or requirements, such as before relying on a companion or a local "
    "tool. It never selects, loads or runs anything, and requirements it reports are hints, "
    "not proof that they are installed."
)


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
    def list_skills() -> SkillCatalog:
        """List names and descriptions for automatic selection by conversation or task."""
        try:
            return list_skill_metadata(roots)
        except SkillError as error:
            raise ToolError(str(error)) from None

    @server.tool(annotations=annotations)
    def inspect_skill(name: str) -> SkillInspection:
        """Report one skill's supporting-file paths, kinds and sizes, companion-skill status and
        declared or inferred requirements, without executing anything or returning contents."""
        try:
            return inspect_skill_metadata(roots, name)
        except SkillError as error:
            raise ToolError(str(error)) from None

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
