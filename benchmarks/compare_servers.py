"""Differential check: two SkillBridge source trees must give identical MCP responses.

Builds a synthetic library full of edge cases (links, junctions, hard links, shadowing,
malformed metadata, invalid names and paths), sends the same requests to both servers and
compares every JSON-RPC result exactly. Exits non-zero on any difference.

    python benchmarks/compare_servers.py --a baseline/src --b src --expect-a 1f718bf

--allow-added-tool permits exactly one named tool that only B lists; every other tools/list
entry and every legacy call must still match exactly. For inspect_skill, B also inspects every
name: each result is checked for leaks, and its errors must match load_skill's.

Each tree is identified by git commit and a digest of its files; identical trees are refused.
"""

import argparse
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).parent))
from bench_server import Server, expect_commit, provenance  # noqa: E402


def try_link(create, *args):
    try:
        create(*args)
    except OSError as error:
        print(f"skipped fixture: {error}", file=sys.stderr)


def build(base: Path) -> tuple[list[Path], list[str], list[str]]:
    first, second, outside = base / "first", base / "second", base / "outside"
    def skill(root, name, manifest, files=()):
        (root / name).mkdir(parents=True, exist_ok=True)
        if manifest is not None:
            (root / name / "SKILL.md").write_bytes(manifest.encode())
        for path, content in files:
            (root / name / path).parent.mkdir(parents=True, exist_ok=True)
            (root / name / path).write_bytes(content.encode())

    meta = lambda name, extra="": f"---\nname: {name}\ndescription: About {name}\n{extra}---\nBody\n"
    skill(first, "plain", meta("plain"), [("docs/a.md", "A"), ("docs/v1.2/b.md", "B"), ("é.md", "é")])
    skill(first, "shared", meta("shared"))
    skill(second, "shared", meta("shared").replace("About", "Shadowed"))
    skill(second, "second-only", meta("second-only"))
    skill(first, "manual", meta("manual", "disable-model-invocation: true\n"))
    skill(first, "bad-yaml", "---\nname: bad-yaml\ndescription: [x\n---\n")
    skill(first, "no-manifest", None, [("docs/a.md", "A")])
    skill(first, "manifest-dir", None)
    (first / "manifest-dir" / "SKILL.md").mkdir()
    (first / "a-file").write_bytes(b"not a skill")
    skill(second, "a-file", meta("a-file"))
    skill(first, "Upper", meta("Upper"))
    skill(first, "big", meta("big") + "x" * (256 * 1024))
    skill(outside, "private", "---\nname: private\ndescription: Private fixture\n---\n")
    (outside / "secret.txt").write_bytes(b"Private fixture")

    skill(first, "has-links", meta("has-links"))
    try_link(os.symlink, outside / "secret.txt", first / "has-links" / "file-link")
    try_link(os.symlink, outside, first / "has-links" / "dir-link", True)
    try_link(os.link, outside / "secret.txt", first / "has-links" / "hard-link")
    try_link(os.symlink, outside / "private", first / "symlinked", True)
    skill(second, "symlinked", meta("symlinked"))
    skill(first, "manifest-link", None)
    try_link(os.symlink, outside / "secret.txt", first / "manifest-link" / "SKILL.md")
    skill(first, "manifest-hard", None)
    try_link(os.link, outside / "secret.txt", first / "manifest-hard" / "SKILL.md")
    if os.name == "nt":
        from _winapi import CreateJunction
        try_link(CreateJunction, str(outside / "private"), str(first / "junctioned"))
        try_link(CreateJunction, str(outside), str(first / "has-links" / "junction-dir"))

    # On case-insensitive volumes (Windows) this link blocks `cased` in the later root;
    # on case-sensitive ones the names differ and both trees must simply agree.
    skill(second, "cased", meta("cased"))
    try_link(os.symlink, outside / "private", first / "Cased", True)
    if os.name == "nt":
        from _winapi import CreateJunction
        try_link(CreateJunction, str(outside / "private"), str(first / "Cased-Junction"))
        skill(second, "cased-junction", meta("cased-junction"))

    names = sorted({p.name for root in (first, second) for p in root.iterdir()}
                   | {"missing", "", "Plain", "../outside", "con", "nul", "plain/docs", "é"})
    paths = ["docs/a.md", r"docs\a.md", "docs/v1.2/b.md", "é.md", "SKILL.md", "docs", "absent",
             "file-link", "dir-link/secret.txt", "hard-link", "junction-dir/secret.txt", "..",
             "../shared/SKILL.md", "/etc/passwd", "C:/x", r"\\h\s\x", ".env", "a.md.", "NUL.txt",
             "SKILL.md:stream", ""]
    return [first.resolve(), second.resolve()], names, paths


def transcript(src: Path, roots: list[Path], names: list[str], paths: list[str]) -> list:
    server = Server(src, Path(os.pathsep.join(map(str, roots))))
    server.initialize()
    calls = [("list_skills", {})] + [("load_skill", {"name": n}) for n in names]
    calls += [("read_reference", {"name": n, "path": p}) for n in names for p in paths]
    results = [[tool, args, server.request("tools/call", {"name": tool, "arguments": args})]
               for tool, args in calls]
    results.insert(0, ["tools/list", {}, server.request("tools/list", {})])
    server.close()
    return results


def without_tool(response: dict, name: str) -> tuple[dict, list[dict]]:
    """The tools/list response minus `name`, and the removed entries."""
    kept = [tool for tool in response["tools"] if tool["name"] != name]
    removed = [tool for tool in response["tools"] if tool["name"] == name]
    return {**response, "tools": kept}, removed


def inspections(src: Path, roots: list[Path], names: list[str]) -> list:
    server = Server(src, Path(os.pathsep.join(map(str, roots))))
    server.initialize()
    results = [[name, server.request("tools/call", {"name": tool, "arguments": {"name": name}})]
               for name in names for tool in ("inspect_skill", "load_skill")]
    server.close()
    return results


def inspection_problems(results: list, base: Path) -> list[str]:
    problems = []
    machine_path = json.dumps(str(base))[1:-1]
    for (name, inspected), (_, loaded) in zip(results[::2], results[1::2]):
        dumped = json.dumps(inspected)
        if "Private fixture" in dumped or machine_path in dumped:
            problems.append(f"inspect_skill({name!r}) leaked: {dumped[:200]}")
        if bool(inspected.get("isError")) != bool(loaded.get("isError")):
            problems.append(f"inspect_skill({name!r}) and load_skill disagree on success")
        elif inspected.get("isError"):
            message = inspected["content"][0]["text"].replace("inspect_skill", "load_skill")
            if message != loaded["content"][0]["text"]:
                problems.append(f"inspect_skill({name!r}) error differs: {message}")
    return problems


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--a", type=Path, required=True)
    parser.add_argument("--b", type=Path, required=True)
    parser.add_argument("--expect-a", help="abort unless A is at this commit")
    parser.add_argument("--expect-b", help="abort unless B is at this commit")
    parser.add_argument("--allow-added-tool", help="a tool that only B may list, e.g. inspect_skill")
    args = parser.parse_args()
    a_source, b_source = provenance(args.a.resolve()), provenance(args.b.resolve())
    expect_commit("--a", a_source, args.expect_a)
    expect_commit("--b", b_source, args.expect_b)
    if a_source["source_sha256"] == b_source["source_sha256"]:
        raise SystemExit("A and B have identical source files; there is nothing to compare")
    for label, source in (("A", a_source), ("B", b_source)):
        print(f"{label}: commit {source['commit']} dirty={source['dirty']} "
              f"sha256 {source['source_sha256'][:16]} imported from {source['imported_from']}")
    base = Path(tempfile.mkdtemp(prefix="sbc-")).resolve()
    try:
        roots, names, paths = build(base)
        a = transcript(args.a.resolve(), roots, names, paths)
        b = transcript(args.b.resolve(), roots, names, paths)
        problems = []
        if args.allow_added_tool:
            b[0][2], added = without_tool(b[0][2], args.allow_added_tool)
            _, already = without_tool(a[0][2], args.allow_added_tool)
            if len(added) != 1 or already:
                problems.append(f"{args.allow_added_tool} must be listed once by B and never by A")
            elif added[0].get("annotations", {}).get("readOnlyHint") is not True:
                problems.append(f"{args.allow_added_tool} is not annotated readOnlyHint: true")
            if args.allow_added_tool == "inspect_skill":
                checked = inspections(args.b.resolve(), roots, names)
                problems += inspection_problems(checked, base)
                print(f"{len(checked) // 2} inspect_skill responses checked against load_skill")
    finally:
        shutil.rmtree(base, ignore_errors=True)
    differences = [(x, y) for x, y in zip(a, b) if x != y]
    assert len(a) == len(b)
    leaks = [x for x in a + b if "Private fixture" in json.dumps(x[2])]
    print(f"{len(a)} responses compared, {len(differences)} differences, {len(leaks)} leaks")
    for x, y in differences[:20]:
        print(json.dumps(x)[:300], "\n  vs", json.dumps(y[2])[:300])
    for problem in problems:
        print(problem)
    sys.exit(1 if differences or leaks or problems else 0)


if __name__ == "__main__":
    main()
