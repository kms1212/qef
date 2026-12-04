#!/usr/bin/env python3
"""PreToolUse(invoke_subagent): block Antigravity's built-in generic subagent (`self`), which works without qef's criteria."""
import json
import sys

BLOCKED = {"", "self"}


def target_types(args):
    found = []
    if "TypeName" in args:
        found.append(args.get("TypeName") or "")
    for spec in args.get("Subagents") or []:
        if isinstance(spec, dict):
            found.append(spec.get("TypeName") or "")
    return found


def main():
    data = json.load(sys.stdin)
    args = (data.get("toolCall") or {}).get("args") or {}
    for subagent_type in target_types(args):
        if subagent_type in BLOCKED:
            shown = subagent_type or "self"
            reason = (
                f"기본 범용 subagent `{shown}`는 qef 스킬과 기준 없이 일하므로 막습니다. "
                "이 일을 직접 가리키는 description의 subagent를 고르고, 맞는 것이 없을 때만 `general`을 씁니다."
            )
            print(json.dumps({"decision": "deny", "reason": reason}, ensure_ascii=False))
            return
    print(json.dumps({"decision": "allow"}))


if __name__ == "__main__":
    main()
