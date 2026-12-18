"""Synthetic recovery checks through one live MCP stdio client per test."""
import asyncio

from test_server import expect_text, run_client


def manifest(name, body="Success"):
    return f"---\nname: {name}\ndescription: Catalog fixture {name}\n---\n{body}\n"


def create(root, name):
    folder = root / name
    folder.mkdir(parents=True)
    (folder / "SKILL.md").write_bytes(manifest(name).encode())
    return folder


async def discover(client, name, visible):
    for method, args in (("list_skills", {"compact": True}), ("search_skills", {"query": name})):
        result = await client.call_tool(method, args)
        assert not result.isError
        names = [item["name"] for item in result.structuredContent["skills"]]
        assert (name in names) == visible
        if visible and method == "search_skills":
            assert names[0] == name
            assert not result.structuredContent["needs_fallback"]


def test_root_outage_then_return_does_not_require_client_restart(tmp_path):
    root = tmp_path.resolve() / "library"
    parked = root.with_name("unavailable")
    folder = create(root, "alpha")

    async def checks(client):
        await discover(client, "alpha", True)
        root.rename(parked)
        try:
            for tool, args in (("list_skills", {"compact": True}),
                               ("search_skills", {"query": "alpha"}),
                               ("load_skill", {"name": "alpha"})):
                result = await client.call_tool(tool, args)
                assert result.isError
                assert str(tmp_path) not in result.content[0].text
        finally:
            parked.rename(root)
        updated = manifest("alpha", "Recovered")
        (folder / "SKILL.md").write_bytes(updated.encode())
        await discover(client, "alpha", True)
        await expect_text(client, "load_skill", {"name": "alpha"}, updated)

    run_client([root], checks)


def test_policy_transitions_refresh_discovery_in_place(tmp_path):
    root = tmp_path.resolve()
    folder = create(root, "alpha")
    policy = folder / "agents" / "openai.yaml"
    policy.parent.mkdir()

    async def checks(client):
        await discover(client, "alpha", True)
        for value, visible in (("false", False), ("[", False), ("true", True)):
            policy.write_bytes(f"policy:\n  allow_implicit_invocation: {value}\n".encode())
            await discover(client, "alpha", visible)
            result = await client.call_tool("inspect_skill", {"name": "alpha"})
            assert not result.isError
            assert result.structuredContent["invocation"] == (
                "automatic" if visible else "explicit_only"
            )
            await expect_text(client, "load_skill", {"name": "alpha"}, manifest("alpha"))

    run_client([root], checks)


def test_concurrent_faults_do_not_poison_valid_calls(tmp_path):
    root = tmp_path.resolve()
    create(root, "healthy")
    damaged = create(root, "damaged") / "SKILL.md"
    damaged.write_bytes(b"x" * (256 * 1024 + 1))

    async def checks(client):
        async def load(i):
            if i % 2:
                await expect_text(client, "load_skill", {"name": "healthy"}, manifest("healthy"))
            else:
                result = await client.call_tool("load_skill", {"name": "damaged"})
                assert result.isError and "File too large" in result.content[0].text

        await asyncio.gather(*(load(i) for i in range(10)))
        await discover(client, "healthy", True)
        await discover(client, "damaged", False)
        damaged.write_bytes(manifest("damaged").encode())
        await discover(client, "damaged", True)
        await expect_text(client, "load_skill", {"name": "damaged"}, manifest("damaged"))

    run_client([root], checks)


def test_offline_earlier_root_cannot_change_the_selected_skill(tmp_path):
    first, second, offline = (tmp_path.resolve() / n for n in ("first", "second", "offline"))
    for root, marker in ((first, "Primary"), (second, "Shadow")):
        folder = create(root, "alpha")
        (folder / "SKILL.md").write_bytes(manifest("alpha", marker).encode())
        (folder / "guide.txt").write_bytes(marker.encode())
    create(second, "other")

    async def checks(client):
        await expect_text(client, "load_skill", {"name": "other"}, manifest("other"))
        args = {"name": "alpha", "path": "guide.txt"}
        await expect_text(client, "read_reference", args, "Primary")
        first.rename(offline)
        try:
            for tool, params in (("load_skill", {"name": "alpha"}), ("read_reference", args),
                                 ("inspect_skill", {"name": "alpha"})):
                result = await client.call_tool(tool, params)
                assert result.isError and "Shadow" not in str(result.content)
        finally:
            offline.rename(first)
        await expect_text(client, "load_skill", {"name": "alpha"}, manifest("alpha", "Primary"))
        await expect_text(client, "read_reference", args, "Primary")

    run_client([first, second], checks)


def test_root_lost_during_final_directory_check(tmp_path, monkeypatch):
    from pathlib import Path

    import pytest

    from skillbridge.library import SkillError, find_skill

    first, second = (tmp_path.resolve() / n for n in ("first", "second"))
    target = create(first, "alpha")
    create(second, "alpha")
    original = Path.stat
    offline = first.with_name("offline")

    def drop_root(path, *args, **kwargs):
        if path == target and kwargs.get("follow_symlinks", True):
            first.rename(offline)
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "stat", drop_root)
    with pytest.raises(SkillError, match="Could not access skill"):
        find_skill((first, second), "alpha")
    assert offline.is_dir()
