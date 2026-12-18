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
