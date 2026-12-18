"""Measure one process start plus a Tool call. Print only the response size."""
import asyncio
import json
import os
import sys

from skillbridge.__main__ import create_server
from skillbridge.library import configured_roots

server = create_server(configured_roots(os.environ["SKILLBRIDGE_ROOTS"]))
if sys.argv[1] == "compact":
    name, args = "list_skills", {"compact": True}
elif sys.argv[1] == "search":
    name, args = "search_skills", {"query": "debug a Python unit test"}
else:
    raise ValueError("expected compact or search")
result = asyncio.run(server.call_tool(name, args))
# MCP returns a pair of text blocks and structured content.
assert result[1]["skills"]
print(len(json.dumps(result[1], ensure_ascii=False, separators=(",", ":"))))
