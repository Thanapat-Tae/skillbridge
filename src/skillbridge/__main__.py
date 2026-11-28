"""Run SkillBridge as an MCP stdio server."""

import os
from pathlib import Path
import sys

from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.types import ToolAnnotations

from .catalog import SkillCatalog, list_skill_metadata
from .library import SkillError, configured_roots, find_skill, read_text, reference_parts, skill_file


def create_server(roots: tuple[Path, ...]) -> FastMCP:
    server = FastMCP("SkillBridge")
    annotations = ToolAnnotations(readOnlyHint=True)

    @server.tool(annotations=annotations, structured_output=False)
    def load_skill(name: str) -> str:
        """Read the SKILL.md for the exact skill name."""
        try:
            skill = find_skill(roots, name)
            return read_text(skill_file(skill, ("SKILL.md",), "SKILL.md not found"),
                             "SKILL.md not found")
        except SkillError as error:
            raise ToolError(str(error)) from None

    @server.tool(annotations=annotations, structured_output=False)
    def read_reference(name: str, path: str) -> str:
        """Read a UTF-8 file at a relative path inside the exact skill's directory."""
        try:
            parts = reference_parts(path)
            skill = find_skill(roots, name)
            skill_file(skill, ("SKILL.md",), "SKILL.md not found")
            return read_text(skill_file(skill, parts, "Reference not found"), "Reference not found")
        except SkillError as error:
            raise ToolError(str(error)) from None

    @server.tool(annotations=annotations)
    def list_skills() -> SkillCatalog:
        """List available skill names and descriptions for client-side selection."""
        try:
            return list_skill_metadata(roots)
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
