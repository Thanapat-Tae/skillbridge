"""Exercise discovery scheduling through MCP with a deliberately paused scan."""
import asyncio
import threading

from mcp.shared.memory import create_connected_server_and_client_session
import pytest

from skillbridge import catalog
from skillbridge.__main__ import create_server
from test_recovery import create, manifest


@pytest.mark.parametrize("tool,args", [
    ("list_skills", {}), ("list_skills", {"compact": True}),
    ("search_skills", {"query": "alpha"}),
])
def test_load_can_finish_during_scan(tmp_path, monkeypatch, tool, args):
    root = tmp_path.resolve()
    folder = create(root, "alpha")
    (folder / "guide.md").write_bytes(b"Guide")
    server = create_server((root,))
    original = catalog.find_skill
    release = threading.Event()
    calls = []

    async def run():
        loop = asyncio.get_running_loop()
        entered = asyncio.Event()
        owner = threading.get_ident()

        def pause(*pos, **kw):
            calls.append(threading.get_ident())
            loop.call_soon_threadsafe(entered.set)
            if calls[-1] != owner and not release.wait(10):
                raise AssertionError("Timed out waiting for direct reads")
            return original(*pos, **kw)

        monkeypatch.setattr(catalog, "find_skill", pause)
        async with create_connected_server_and_client_session(server._mcp_server) as client:
            first = asyncio.create_task(client.call_tool(tool, args))
            try:
                await asyncio.wait_for(entered.wait(), 5)
                assert calls[0] != owner, "Discovery blocks the event loop"
                # A second discovery request must share the same scan budget.
                other = ("list_skills", {"compact": True}) if tool == "search_skills" else (
                    "search_skills", {"query": "alpha"})
                second = asyncio.create_task(client.call_tool(*other))
                async with asyncio.timeout(5):
                    load = await client.call_tool("load_skill", {"name": "alpha"})
                    ref = await client.call_tool("read_reference", {"name": "alpha", "path": "guide.md"})
                    bad = await client.call_tool("read_reference", {"name": "alpha", "path": "../guide.md"})
                assert not load.isError and load.content[0].text == manifest("alpha")
                assert not ref.isError and ref.content[0].text == "Guide"
                assert bad.isError
                assert not first.done() and not second.done() and len(calls) == 1
                # Both automatic discovery paths must see a new restriction.
                (folder / "agents").mkdir()
                (folder / "agents" / "openai.yaml").write_bytes(
                    b"policy:\n  allow_implicit_invocation: false\n")
            finally:
                release.set()
            initial, queued = await asyncio.wait_for(asyncio.gather(first, second), 5)
            assert not initial.isError and not queued.isError
            legacy = tool == "list_skills" and not args
            assert [x["name"] for x in initial.structuredContent["skills"]] == (
                ["alpha"] if legacy else [])
            assert queued.structuredContent["skills"] == []
            assert len(calls) == 2 and owner not in calls

    asyncio.run(run())


def test_cancelled_scan_does_not_break_the_next_search(tmp_path, monkeypatch):
    from mcp import McpError, types

    root = tmp_path.resolve()
    create(root, "alpha")
    server = create_server((root,))
    original = catalog.find_skill
    release = threading.Event()

    async def run():
        loop = asyncio.get_running_loop()
        entered = loop.create_future()

        def pause(*pos, **kw):
            if not release.is_set():
                rid = server.get_context().request_context.request_id
                loop.call_soon_threadsafe(entered.set_result, rid)
                assert release.wait(10)
            return original(*pos, **kw)

        monkeypatch.setattr(catalog, "find_skill", pause)
        async with create_connected_server_and_client_session(server._mcp_server) as client:
            async with asyncio.timeout(6):
                scan = asyncio.create_task(client.call_tool("list_skills", {"compact": True}))
                try:
                    rid = await entered
                    await client.send_notification(types.ClientNotification(
                        types.CancelledNotification(params=types.CancelledNotificationParams(
                            requestId=rid))))
                    with pytest.raises(McpError, match="(?i)cancel"):
                        await scan
                finally:
                    release.set()
                reply = await client.call_tool("search_skills", {"query": "alpha"})
                assert not reply.isError
                assert reply.structuredContent["skills"][0]["name"] == "alpha"

    asyncio.run(run())
