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
    session_id = data.get("session_id") or data.get("conversationId") or "unknown"
    return os.path.join(root, ".qef", "defects", f"{session_id}.md")


def record(data, message, source=None):
    found = [text for text in DEFECT_RE.findall(message or "")
             if text != "<위치> — <무엇이 어긋났는지>"]
    if not found:
        return
    path = ledger_path(data)
    existing = open(path, encoding="utf-8").read() if os.path.exists(path) else HEADER
    if source is None:
        source = f"{data.get('agent_type') or 'subagent'} {data.get('agent_id') or ''}".strip()
    added = [f"- [ ] ({source}) {text}\n" for text in found if f"({source}) {text}" not in existing]
    if not added:
        return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as ledger:
        ledger.write(existing + "".join(added))


def full_transcript_line(path, lineno):
    full_path = os.path.join(os.path.dirname(path), "transcript_full.jsonl")
    if not os.path.exists(full_path):
        return None
    try:
        with open(full_path, encoding="utf-8", errors="ignore") as f:
            for idx, line in enumerate(f):
                if idx == lineno:
                    return json.loads(line)
    except (OSError, ValueError):
        return None
    return None


def collect_agy_defects(data):
    path = data.get("transcriptPath")
    if not path or not os.path.exists(path):
        return
    try:
        with open(path, encoding="utf-8", errors="ignore") as f:
            for lineno, line in enumerate(f):
                if "DEFECT:" not in line and '"truncated_fields"' not in line:
                    continue
                try:
                    entry = json.loads(line)
                except ValueError:
                    continue
                etype = entry.get("type")
                source = entry.get("source")
                is_agent_msg = (etype == "USER_INPUT" and source != "USER_EXPLICIT") or etype in (
                    "AGENT_MESSAGE", "SUBAGENT_MESSAGE"
                )
                if not is_agent_msg:
                    continue
                if "content" in (entry.get("truncated_fields") or []):
                    full = full_transcript_line(path, lineno)
                    if full:
                        entry = full
                content = entry.get("content") or ""
                if "DEFECT:" in content:
                    record(data, content, source=f"subagent step-{entry.get('step_index', lineno)}")
    except OSError:
        return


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


def stop_reason(path, count):
    return (f"이 세션의 subagent가 범위 밖이라 고치지 않고 돌려준 결함 가운데 {count}개가 닫히지 않았다: {path}. "
            f"이것은 맡긴 쪽이 고칠 목록이다({RULE}). 줄마다 고친 뒤 커밋을 적어 닫고, 대 보니 결함이 아니면 그 근거를, "
            "사용자만 정할 일이면 그 질문을 일의 상태 기록에 남긴 뒤 그 위치를 적어 닫는다. 닫는 형식은 그 파일 머리에 있다.")


def check_stop(data):
    if any(task.get("status") == "running" for task in data.get("background_tasks") or []):
        return
    path = ledger_path(data)
    count = unclosed(path)
    if not count:
        return
    print(json.dumps({"decision": "block", "reason": stop_reason(path, count)}, ensure_ascii=False))


def check_stop_agy(data):
    collect_agy_defects(data)
    if (data.get("terminationReason") != "NO_TOOL_CALL"
            or not data.get("fullyIdle", True)
            or data.get("continuationActive")):
        print(json.dumps({"decision": "stop"}))
        return
    path = ledger_path(data)
    count = unclosed(path)
    if count:
        print(json.dumps({"decision": "continue", "reason": stop_reason(path, count)}, ensure_ascii=False))
    else:
        print(json.dumps({"decision": "stop"}))


def main():
    data = json.load(sys.stdin)
    if "hookEventName" in data:
        if data.get("hookEventName") == "Stop":
            check_stop_agy(data)
        else:
            print("{}")
        return
    event = data.get("hook_event_name")
    if event == "PostToolUse":
        record(data, (data.get("tool_input") or {}).get("message"))
    elif event == "SubagentStop":
        record(data, data.get("last_assistant_message"))
    elif event == "Stop":
        check_stop(data)


if __name__ == "__main__":
    main()
