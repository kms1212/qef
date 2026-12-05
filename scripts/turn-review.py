#!/usr/bin/env python3
"""Stop: when the turn changed files, keep it going once so a subagent with no part in the work
reviews the change against the qef skills that cover those files, and let it end once that review was asked for."""
import datetime
import json
import os
import subprocess
import sys
import tempfile

EDIT_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}
CODE = ("dev", "model", "layout")
SKILLS_BY_SUFFIX = {
    ".py": CODE + ("python",), ".pyi": CODE + ("python",),
    ".ts": CODE + ("js-ts",), ".tsx": CODE + ("js-ts", "ui", "ux"), ".js": CODE + ("js-ts",),
    ".jsx": CODE + ("js-ts", "ui", "ux"), ".mjs": CODE + ("js-ts",), ".cjs": CODE + ("js-ts",),
    ".vue": CODE + ("js-ts", "ui", "ux"), ".svelte": CODE + ("js-ts", "ui", "ux"),
    ".html": ("dev", "ui", "ux"), ".css": ("ui",), ".scss": ("ui",),
    ".sail": ("dev", "sail"),
    ".tex": ("latex", "doc"), ".sty": ("latex",), ".cls": ("latex",),
    ".yaml": ("dev", "model"), ".yml": ("dev", "model"), ".toml": ("dev",), ".json": ("dev",),
    ".sql": ("dev", "model", "db"), ".prisma": ("dev", "model", "db"),
    ".sh": ("dev",), ".md": ("doc",),
}
RULE_NAMES = {"SKILL.md", "CLAUDE.md", "CLAUDE.local.md", "AGENTS.md", "GEMINI.md"}
MAX_DIFF_CHARS = 150_000


def entries(path):
    with open(path, encoding="utf-8", errors="ignore") as lines:
        for line in lines:
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            if not entry.get("isSidechain"):
                yield entry


def is_prompt(entry):
    if entry.get("type") != "user" or entry.get("isMeta"):
        return False
    content = (entry.get("message") or {}).get("content")
    if isinstance(content, list):
        if any(isinstance(b, dict) and b.get("type") == "tool_result" for b in content):
            return False
        content = "\n".join(b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text")
    return isinstance(content, str) and bool(content.strip()) and not content.startswith("Stop hook feedback")


def read_turn(path):
    """The current turn: its first prompt's uuid and time, the files its edit tools wrote, and the Agent prompts it sent."""
    start, files, agent_prompts = None, [], []
    for entry in entries(path):
        if is_prompt(entry):
            start, files, agent_prompts = entry, [], []
            continue
        if entry.get("type") != "assistant":
            continue
        for block in (entry.get("message") or {}).get("content") or []:
            if not isinstance(block, dict) or block.get("type") != "tool_use":
                continue
            tool_input = block.get("input") or {}
            if block.get("name") in EDIT_TOOLS:
                target = tool_input.get("file_path") or tool_input.get("notebook_path")
                if target and target not in files:
                    files.append(target)
            elif block.get("name") == "Agent":
                agent_prompts.append(tool_input.get("prompt") or "")
    return start, files, agent_prompts


def skills_for(path):
    name = os.path.basename(path)
    if name in RULE_NAMES or "/output-styles/" in path:
        return ("rules",)
    found = SKILLS_BY_SUFFIX.get(os.path.splitext(name)[1].lower(), ())
    if found and ("/tests/" in path or name.startswith("test_") or ".test." in name or ".spec." in name):
        found += ("testing",)
    return found


def git(folder, *args):
    result = subprocess.run(["git", "-C", folder, *args], capture_output=True, text=True)
    return result.stdout if result.returncode == 0 else None


def diff_of(path, since):
    folder = os.path.dirname(path)
    root = git(folder, "rev-parse", "--show-toplevel")
    if root is None:
        with open(path, encoding="utf-8", errors="replace") as file:
            return f"(git 밖의 파일이라 지금 내용 전체)\n{file.read()}"
    root = root.strip()
    if git(root, "ls-files", "--error-unmatch", path) is None:
        # `git diff --no-index` exits 1 when the files differ, which is always here.
        return subprocess.run(["git", "-C", root, "diff", "--no-index", "--", "/dev/null", path],
                              capture_output=True, text=True).stdout
    base = (git(root, "rev-list", "-1", f"--before={since}", "HEAD") or "").strip()
    return git(root, "diff", base or "HEAD", "--", path) or "(이 턴 전과 같음)"


def skills_root():
    return os.path.join(os.environ.get("CLAUDE_PLUGIN_ROOT") or os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "skills")


def write_bundle(bundle, files, since):
    skills, diffs = [], []
    for path in files:
        for skill in skills_for(path):
            if skill not in skills:
                skills.append(skill)
        diffs.append(f"### {path}\n\n```diff\n{diff_of(path, since)}\n```\n")
    body = "\n".join(diffs)
    if len(body) > MAX_DIFF_CHARS:
        body = body[:MAX_DIFF_CHARS] + "\n\n(diff가 길어 여기서 잘랐다. 남은 부분은 위 파일들을 직접 읽어 판정한다.)\n"
    skill_files = [os.path.join(skills_root(), s, "SKILL.md") for s in skills]
    skill_files = [p for p in skill_files if os.path.exists(p)]
    os.makedirs(os.path.dirname(bundle), exist_ok=True)
    with open(bundle, "w", encoding="utf-8") as out:
        out.write(
            "# 이 턴의 변경 판정\n\n"
            "이 묶음과 아래 skill 파일만 보고 판정한다. 작업한 쪽의 대화와 설명은 보지 않는다.\n\n"
            "1. 아래 skill 파일을 끝까지 읽는다. 각 파일이 가리키는 references/cases.md도 읽는다.\n"
            "2. 아래 diff의 바뀐 줄과, 그 줄이 속한 파일을 끝까지 읽고 그 규칙에 대 본다. 바뀌지 않고 남은 줄도 이 턴의 결과에 들어가면 대 본다.\n"
            "3. 어긋난 곳마다 한 줄에 하나씩 `파일:줄 — skill 「절」 — 무엇이 어긋났는지`로 돌려준다. 어긋난 곳이 없으면 `어긋난 곳 없음`만 돌려준다.\n"
            "4. 파일을 고치지 않는다.\n\n"
            "## 대 볼 skill\n\n" + "".join(f"- `{p}`\n" for p in skill_files) +
            "\n## 바뀐 파일과 diff\n\n" + body)


def main():
    data = json.load(sys.stdin)
    if data.get("hook_event_name") != "Stop" or data.get("agent_id"):
        return
    transcript = data.get("transcript_path")
    if not transcript or not os.path.exists(transcript):
        return
    start, files, agent_prompts = read_turn(transcript)
    scratch = tuple(os.path.realpath(d) + os.sep for d in (tempfile.gettempdir(), "/tmp", "/private/tmp", "/var/folders"))
    files = [p for p in files if os.path.isfile(p) and "/.qef/" not in p
             and not os.path.realpath(p).startswith(scratch) and skills_for(p)]
    if start is None or not files:
        return
    cwd = data.get("cwd") or os.getcwd()
    root = (git(cwd, "rev-parse", "--show-toplevel") or cwd).strip()
    bundle = os.path.join(root, ".qef", "review", f"{data.get('session_id', 'session')}-{start.get('uuid', 'turn')[:8]}.md")
    if any(bundle in prompt for prompt in agent_prompts):
        return
    if not os.path.exists(bundle):
        since = start.get("timestamp") or datetime.datetime.now(datetime.timezone.utc).isoformat()
        write_bundle(bundle, files, since)
    print(json.dumps({"decision": "block", "reason": (
        f"이 턴에 바꾼 파일을 qef 기준으로 판정해야 턴을 끝낼 수 있다. 판정 묶음: {bundle}. "
        "`qef:general` subagent 하나를 불러, 지시에는 '이 판정 묶음을 읽고 거기 적힌 대로 판정해 돌려준다'와 묶음 경로만 적는다. "
        "이 대화의 맥락이나 바꾼 이유는 적지 않는다. 돌아온 어긋난 곳은 고치고, 고치지 못한 것은 사용자에게 하는 답에 그대로 적는다.")},
        ensure_ascii=False))


if __name__ == "__main__":
    main()
