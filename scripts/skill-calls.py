#!/usr/bin/env python3
"""Keep the skill for the work at hand near the end of the context.
UserPromptSubmit: ask for the skill that fits the turn before any work.
PostToolBatch: after a batch without a Skill call, show the skills called and named this turn and ask again; after a batch that mixed a Skill call with other tools, ask for skills on their own.
PreToolUse(Skill): Claude Code re-adds a skill body only when it differs from the copy in context. Give the call the arguments of the skill's last copy while that copy is near, so only a short note is added; once the context has grown past REFRESH_TOKENS since it, or a compaction came between, give it the load time instead, so the full body is added again where the work is."""
import datetime
import glob
import json
import os
import re
import sys

REFRESH_TOKENS = 100_000
BASE = "Base directory for this skill: "
STAMP_PREFIX = "불러온 때 "
STAMP_RE = re.compile(r"\nARGUMENTS: (" + STAMP_PREFIX + r"[^\n]+)\s*$")
TAKES_ARGUMENTS_RE = re.compile(r"\$ARGUMENTS|\$\d|^arguments:", re.M)
USAGE_KEYS = ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")

TURN_START = (
    "이 턴의 일을 시작하기 전에, 그 일을 가리키는 description의 skill을 골라 부른다. 앞 턴에 부른 skill도 다시 부른다. "
    "앞에 실린 본문이 멀리 있으면 다시 부를 때 지금 위치에 다시 실리고, 멀리 있는 본문은 덜 지켜지기 때문이다. "
    "맞는 skill이 없으면 그렇다고 알린다. "
    "skill은 다른 도구와 같은 묶음에 넣지 않고 먼저 따로 부른다. 같은 묶음의 다른 도구는 skill 본문을 읽기 전에 실행되고, "
    "이 hook이 skill 호출 인자를 바꾸면 auto mode가 같은 묶음의 다른 호출을 판정하지 못하기 때문이다."
)
MIXED_BATCH = "방금 묶음에서 skill을 다른 도구와 함께 불렀다. skill은 따로 먼저 부른다."


def entries(path):
    with open(path, encoding="utf-8", errors="ignore") as lines:
        for line in lines:
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            if not entry.get("isSidechain"):
                yield entry


def text_of(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text")
    return ""


def context_tokens(message):
    return sum((message.get("usage") or {}).get(key, 0) for key in USAGE_KEYS)


def is_prompt(entry):
    content = (entry.get("message") or {}).get("content")
    if entry.get("type") != "user" or entry.get("isMeta"):
        return False
    return isinstance(content, str) or not any(isinstance(b, dict) and b.get("type") == "tool_result" for b in content or [])


def emit(event, **fields):
    print(json.dumps({"hookSpecificOutput": {"hookEventName": event, **fields}}, ensure_ascii=False))


def last_copies(path):
    """Per skill directory name: (directory, stamp argument or "", context tokens when it was added, None before the next reply, -inf after a compaction), and the context tokens now."""
    copies, now = {}, 0
    for entry in entries(path):
        if entry.get("isCompactSummary"):
            copies = {name: (folder, stamp, float("-inf")) for name, (folder, stamp, _) in copies.items()}
            continue
        message = entry.get("message") or {}
        if entry.get("type") == "assistant":
            tokens = context_tokens(message)
            if tokens:
                now = tokens
                copies = {name: (folder, stamp, at or tokens) for name, (folder, stamp, at) in copies.items()}
        elif entry.get("type") == "user" and entry.get("isMeta"):
            text = text_of(message.get("content"))
            if text.startswith(BASE):
                folder = text[len(BASE):].split("\n", 1)[0].strip()
                found = STAMP_RE.search(text)
                copies[os.path.basename(folder)] = (folder, found.group(1) if found else "", None)
    return copies, now


def takes_arguments(folder):
    try:
        with open(os.path.join(folder, "SKILL.md"), encoding="utf-8") as skill:
            return bool(TAKES_ARGUMENTS_RE.search(skill.read()))
    except OSError:
        return True


def stamp_skill_call(data):
    tool_input = data.get("tool_input") or {}
    if tool_input.get("args"):
        return
    copies, now = last_copies(data["transcript_path"])
    copy = copies.get(tool_input.get("skill", "").split(":")[-1])
    if not copy or takes_arguments(copy[0]):
        return
    folder, stamp, at = copy
    if at is not None and now - at >= REFRESH_TOKENS:
        stamp = STAMP_PREFIX + datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    if stamp:
        emit("PreToolUse", updatedInput={**tool_input, "args": stamp})


def known_skills(data, called_ever):
    names = set(called_ever)
    root = os.environ.get("CLAUDE_PLUGIN_ROOT")
    if root:
        names |= {"qef:" + os.path.basename(os.path.dirname(p)) for p in glob.glob(os.path.join(root, "skills", "*", "SKILL.md"))}
    for base in (os.path.expanduser("~/.claude/skills"), os.path.join(data.get("cwd") or os.getcwd(), ".claude", "skills")):
        names |= {os.path.basename(os.path.dirname(p)) for p in glob.glob(os.path.join(base, "*", "SKILL.md"))}
    return names


def remind_after_batch(data):
    tools = [call.get("tool_name") for call in data.get("tool_calls") or []]
    if "Skill" in tools:
        if any(tool != "Skill" for tool in tools):
            emit("PostToolBatch", additionalContext=MIXED_BATCH)
        return
    called_ever, called, texts = set(), [], []
    for entry in entries(data["transcript_path"]):
        if is_prompt(entry):
            called, texts = [], []
        elif entry.get("type") == "assistant":
            for block in (entry.get("message") or {}).get("content") or []:
                if block.get("type") == "tool_use" and block.get("name") == "Skill":
                    name = (block.get("input") or {}).get("skill", "")
                    called_ever.add(name)
                    if name not in called:
                        called.append(name)
                elif block.get("type") == "text":
                    texts.append(block.get("text", ""))
    said = "\n".join(texts)
    named = sorted(name for name in known_skills(data, called_ever) - set(called)
                   if re.search(r"(?<![A-Za-z0-9_:-])" + re.escape(name) + r"(?![A-Za-z0-9_-])", said))
    context = f"이 턴에 부른 skill: {', '.join(called) or '없음'}."
    if named:
        context += f" 이 턴에 부르지 않고 이름을 댄 skill: {', '.join(named)}."
    context += (" 다음 도구를 쓰기 전에, 지금부터 할 일을 부른 skill들의 description이 가리키지 않으면 그 일을 가리키는 skill을 먼저 부른다.")
    if named:
        context += " 이름을 댄 skill은 기억한 내용으로 판단하지 않고 불러서 본문에 대 본다."
    context += " 맞는 skill이 없으면 일의 종류가 바뀔 때 한 번 그렇다고 알린다."
    emit("PostToolBatch", additionalContext=context)


def main():
    data = json.load(sys.stdin)
    if data.get("agent_id"):
        return
    event = data.get("hook_event_name")
    if event == "UserPromptSubmit":
        emit("UserPromptSubmit", additionalContext=TURN_START)
    elif event == "PostToolBatch":
        remind_after_batch(data)
    elif event == "PreToolUse":
        stamp_skill_call(data)


if __name__ == "__main__":
    main()
