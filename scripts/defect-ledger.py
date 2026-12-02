#!/usr/bin/env python3
"""PostToolUse(SubagentHandback), SubagentStop: write the DEFECT: lines a subagent hands back to this session's ledger. Stop: keep the turn going while the ledger has open lines, so a defect left outside a subagent's scope is fixed instead of reported."""
import json
import os
import re
import subprocess
import sys

RULE = "qef:delegate 「일은 관리할 수 있게 나눈다」"
DEFECT_RE = re.compile(r"^\s*DEFECT:\s*(\S.*?)\s*$", re.M)
ITEM_RE = re.compile(r"^- \[([ xX])\] ")
REASON_RE = re.compile(r"^\s+- 근거:\s*\S")
HEADER = (
    "# subagent가 돌려준 결함\n\n"
    "subagent가 맡은 범위 밖이라 고치지 않고 `DEFECT:` 줄로 돌려준 결함이다. 맡긴 쪽이 고칠 목록이다"
    f"({RULE}). 이 세션은 닫히지 않은 항목이 남아 있으면 턴을 끝내지 못한다.\n\n"
    "항목마다 `- [x]`로 바꾸고 바로 아래에 들여 쓴 `- 근거: <근거>` 줄을 붙여 닫는다. 근거는 고친 커밋, "
    "`결함 아님: <대 본 원천>`, 사용자만 정할 일이면 그 질문을 남긴 상태 기록의 위치를 적은 `사용자 결정: <위치>`다.\n\n"
)


def ledger_path(data):
    cwd = data.get("cwd") or os.getcwd()
    try:
        root = subprocess.run(["git", "-C", cwd, "rev-parse", "--show-toplevel"],
                              capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        root = cwd
    return os.path.join(root, ".qef", "defects", f"{data['session_id']}.md")


def record(data, message):
    found = DEFECT_RE.findall(message or "")
    if not found:
        return
    path = ledger_path(data)
    existing = open(path, encoding="utf-8").read() if os.path.exists(path) else HEADER
    source = f"{data.get('agent_type') or 'subagent'} {data.get('agent_id') or ''}".strip()
    added = [f"- [ ] ({source}) {text}\n" for text in found if f"({source}) {text}" not in existing]
    if not added:
        return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as ledger:
        ledger.write(existing + "".join(added))


def unclosed(path):
    if not os.path.exists(path):
        return 0
    lines = open(path, encoding="utf-8").read().split("\n")
    count = 0
    for index, line in enumerate(lines):
        item = ITEM_RE.match(line)
        if not item:
            continue
        following = lines[index + 1] if index + 1 < len(lines) else ""
        if item.group(1) == " " or not REASON_RE.match(following):
            count += 1
    return count


def check_stop(data):
    if any(task.get("status") == "running" for task in data.get("background_tasks") or []):
        return
    path = ledger_path(data)
    count = unclosed(path)
    if not count:
        return
    reason = (f"이 세션의 subagent가 범위 밖이라 고치지 않고 돌려준 결함 가운데 {count}개가 닫히지 않았다: {path}. "
              f"이것은 맡긴 쪽이 고칠 목록이다({RULE}). 줄마다 고친 뒤 커밋을 적어 닫고, 대 보니 결함이 아니면 그 근거를, "
              "사용자만 정할 일이면 그 질문을 일의 상태 기록에 남긴 뒤 그 위치를 적어 닫는다. 닫는 형식은 그 파일 머리에 있다.")
    print(json.dumps({"decision": "block", "reason": reason}, ensure_ascii=False))


def main():
    data = json.load(sys.stdin)
    event = data.get("hook_event_name")
    if event == "PostToolUse":
        record(data, (data.get("tool_input") or {}).get("message"))
    elif event == "SubagentStop":
        record(data, data.get("last_assistant_message"))
    elif event == "Stop":
        check_stop(data)


if __name__ == "__main__":
    main()
