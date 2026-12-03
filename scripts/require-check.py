#!/usr/bin/env python3
"""SessionStart: tell the user which skills and MCP servers that qef or this project requires are missing on this machine. Installs nothing."""
import glob
import json
import os
import subprocess
import sys

HOME = os.path.expanduser("~")
CONFIG = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(HOME, ".claude")
PLUGIN_ROOT = os.environ.get("CLAUDE_PLUGIN_ROOT") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKILL_LOCK = os.path.join(HOME, ".agents", ".skill-lock.json")


def load_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def project_root(cwd):
    try:
        return subprocess.run(["git", "-C", cwd, "rev-parse", "--show-toplevel"],
                              capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return cwd


def parent_plugin_dirs():
    """--plugin-dir arguments of the Claude Code process, read from /proc where it exists."""
    dirs, pid = [], os.getppid()
    while pid > 1 and os.path.exists(f"/proc/{pid}"):
        try:
            with open(f"/proc/{pid}/cmdline", "rb") as f:
                args = [a.decode(errors="replace") for a in f.read().split(b"\0")]
            with open(f"/proc/{pid}/status") as f:
                ppid = next(int(line.split()[1]) for line in f if line.startswith("PPid:"))
        except (OSError, StopIteration, ValueError):
            break
        dirs += [args[i + 1] for i, a in enumerate(args[:-1]) if a == "--plugin-dir"]
        dirs += [a.split("=", 1)[1] for a in args if a.startswith("--plugin-dir=")]
        pid = ppid
    return dirs


def plugin_roots():
    """Map plugin name to its directories: installed plugins, plugins the desktop app syncs, and --plugin-dir copies."""
    roots = {}
    installed = load_json(os.path.join(CONFIG, "plugins", "installed_plugins.json")).get("plugins", {})
    for key, entries in installed.items():
        for entry in entries:
            if entry.get("installPath"):
                roots.setdefault(key.split("@")[0], []).append(entry["installPath"])
    for path in glob.glob(os.path.join(CONFIG, "plugins", "synced", "*", "*")) + parent_plugin_dirs():
        name = load_json(os.path.join(path, ".claude-plugin", "plugin.json")).get("name")
        if name:
            roots.setdefault(name, []).append(path)
    return roots


def has_skill(name, root, plugins):
    if ":" in name:
        plugin, skill = name.split(":", 1)
        return any(os.path.isfile(os.path.join(p, "skills", skill, "SKILL.md")) for p in plugins.get(plugin, []))
    return any(os.path.isfile(os.path.join(base, ".claude", "skills", name, "SKILL.md")) for base in (HOME, root)) \
        or os.path.isfile(os.path.join(CONFIG, "skills", name, "SKILL.md"))


def mcp_servers(root, plugins):
    user = load_json(os.path.join(HOME, ".claude.json"))
    names = set(user.get("mcpServers", {}))
    names |= set(user.get("projects", {}).get(root, {}).get("mcpServers", {}))
    names |= set(load_json(os.path.join(root, ".mcp.json")).get("mcpServers", {}))
    for paths in plugins.values():
        for p in paths:
            names |= set(load_json(os.path.join(p, ".mcp.json")).get("mcpServers", {}))
    return names


def main():
    data = json.load(sys.stdin)
    if data.get("source") == "compact":
        return
    root = project_root(data.get("cwd") or os.getcwd())
    lists = [(load_json(os.path.join(PLUGIN_ROOT, "required.json")), "qef"),
             (load_json(os.path.join(root, ".qef", "required.json")), f"이 프로젝트({root})")]
    plugins = plugin_roots()
    servers = mcp_servers(root, plugins)
    lock = load_json(SKILL_LOCK).get("skills", {})

    owners = {}
    for required, owner in lists:
        for name in required.get("skills", []):
            if not has_skill(name, root, plugins):
                owners.setdefault(("skill", name), []).append(owner)
        for name in required.get("mcpServers", []):
            if name not in servers:
                owners.setdefault(("MCP 서버", name), []).append(owner)
    if not owners:
        return

    lines = []
    for (kind, name), by in owners.items():
        source = lock.get(name, {}).get("source") if kind == "skill" else None
        hint = f" (설치 출처: {source})" if source else ""
        lines.append(f"- {kind} `{name}`: {', '.join(by)}가 요구함{hint}")
    listing = "\n".join(lines)
    json.dump({
        "systemMessage": "이 머신에 없는 skill·도구가 있습니다. 설치하기 전에는 그것을 쓰는 일을 할 수 없습니다.\n" + listing,
        "hookSpecificOutput": {
            "hookEventName": "SessionStart",
            "additionalContext": (
                "규칙이 쓰라고 하는 skill·도구 가운데 이 머신에 없는 것이 있다. 첫 답의 첫머리에 이 목록을 사용자에게 그대로 알리고 "
                "설치를 요청한다. 직접 설치하지 않고, 그것을 쓰는 일은 다른 방법으로 대신해 진행하지 않는다.\n" + listing
            ),
        },
    }, sys.stdout, ensure_ascii=False)


if __name__ == "__main__":
    main()
