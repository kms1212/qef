#!/usr/bin/env python3
"""PreToolUse(Bash, terminal): deny the git commands qef:git rules out by their words alone, so the rule holds without being remembered."""
import json
import os
import re
import shlex
import sys

SEPARATORS = {";", "&&", "||", "|", "|&", "&", "(", ")", ";;", "{", "}", "$"}
REDIRECT_RE = re.compile(r"^[<>&]*[<>][<>&|]*$")
KEYWORDS = {"!", "if", "then", "else", "elif", "do", "while", "until", "time", "exec", "command", "builtin", "nohup"}
SHELLS = {"sh", "bash", "zsh", "dash", "ksh"}
GIT_VALUE_OPTIONS = {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--config-env", "--exec-path"}
HEREDOC_RE = re.compile(r"<<-?\s*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\1")
ASSIGNMENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
WHOLE_TREE = {".", "./", ":/", ":"}

STAGING = "qef:git 「스테이징은 파일 이름으로 하고, 하던 변경은 작업 트리에 둔다」"
KEEPING = "qef:git 「되살릴 수 없는 것은 버리지 않는다」"
ESCAPE = "이 명령이 꼭 필요하면 사용자에게 이유를 말하고 사용자가 직접 실행하게 합니다."
STASH = ("git stash는 이 폴더의 커밋하지 않은 변경을 세션 구분 없이 모두 치워, 같은 폴더를 쓰는 다른 세션의 변경까지 가져갑니다. "
         f"하던 변경은 작업 트리에 두고, 일부만 커밋하려면 그 부분의 patch만 `git apply --cached`로 index에 올립니다({STAGING}). "
         "`git stash list`와 `git stash show`는 막지 않습니다.")
BULK = ("한꺼번에 스테이징하거나 커밋하면 다른 세션이나 사람의 변경, 시크릿, 에이전트 파일이 섞입니다. "
        f"파일을 이름으로 스테이징하고 커밋합니다({STAGING}).")
WHOLE_RESET = ("경로 없는 git reset은 index 전체를 비워, 같은 폴더를 쓰는 다른 세션이 스테이징한 것까지 내립니다. "
               f"내 파일만 내리려면 `git restore --staged <파일>`을 씁니다({STAGING}).")
DISCARD = ("커밋하지 않은 변경과 추적하지 않는 파일은 버리면 되살릴 수 없고, 다른 세션이나 사람이 하던 일일 수 있습니다. "
           f"누가 왜 만들었는지 찾고, 끝난 변경이면 따로 커밋합니다({KEEPING}).")
NO_VERIFY = f"hook이 막는 것은 그 프로젝트가 들어가면 안 된다고 정한 것이므로, --no-verify로 넘기지 않고 원인을 고칩니다({STAGING})."
FORCE_PUSH = ("이미 push한 기록을 고쳐 쓰면 그 기록을 받아 간 쪽의 기록과 어긋납니다. "
              f"되돌릴 때는 `git revert`나 지우는 커밋으로 합니다({KEEPING}).")


def strip_heredocs(command):
    """Drop here-document bodies, which are data such as commit messages, not commands."""
    kept = []
    delimiters = []
    for line in command.split("\n"):
        if delimiters:
            if line.strip() == delimiters[0]:
                delimiters.pop(0)
            continue
        kept.append(line)
        delimiters.extend(match.group(2) for match in HEREDOC_RE.finditer(line))
    return "\n".join(kept)


def segments(command):
    """Simple commands of a shell line, without redirections and their targets."""
    text = strip_heredocs(command).replace("`", " ; ").replace("\n", " ; ")
    lexer = shlex.shlex(text, posix=True, punctuation_chars=True)
    lexer.whitespace_split = True
    current = []
    redirect_target = False
    for token in lexer:
        if redirect_target:
            redirect_target = False
        elif REDIRECT_RE.match(token):
            if current and current[-1].isdigit():
                current.pop()
            redirect_target = True
        elif token in SEPARATORS:
            if current:
                yield current
            current = []
        else:
            current.append(token)
    if current:
        yield current


class Args:
    """Options, short-option letters and positional words of a git subcommand, with option values set aside."""

    def __init__(self, args, value_options=frozenset(), value_letters=""):
        self.options = set()
        self.letters = ""
        self.paths = []
        skip = False
        after_dashes = False
        for arg in args:
            if skip:
                skip = False
            elif after_dashes:
                self.paths.append(arg)
            elif arg == "--":
                after_dashes = True
                self.options.add(arg)
            elif arg.startswith("--"):
                name = arg.split("=", 1)[0]
                self.options.add(name)
                skip = "=" not in arg and name in value_options
            elif arg.startswith("-") and len(arg) > 1:
                for index, letter in enumerate(arg[1:], start=1):
                    self.letters += letter
                    if letter in value_letters:
                        skip = index == len(arg) - 1
                        break
            else:
                self.paths.append(arg)

    def has(self, *names):
        return any(name in self.options or (len(name) == 2 and name[1] in self.letters) for name in names)

    def whole_tree(self):
        return any(path in WHOLE_TREE for path in self.paths)


def check_stash(args):
    return None if args and args[0] in ("list", "show") else STASH


def check_add(args):
    parsed = Args(args, {"--chmod", "--pathspec-from-file"})
    return BULK if parsed.has("-A", "--all", "-u", "--update", "--no-ignore-removal") or parsed.whole_tree() else None


def check_commit(args):
    parsed = Args(args, {"--message", "--file", "--reuse-message", "--reedit-message", "--template", "--author",
                         "--date", "--cleanup", "--fixup", "--squash", "--trailer", "--pathspec-from-file"}, "mFcCt")
    if parsed.has("-n", "--no-verify"):
        return NO_VERIFY
    return BULK if parsed.has("-a", "--all") or parsed.whole_tree() else None


def check_push(args):
    parsed = Args(args, {"--repo", "--push-option", "--receive-pack", "--exec"}, "o")
    if parsed.has("--no-verify"):
        return NO_VERIFY
    forced = parsed.has("-f", "--force", "--force-with-lease", "--force-if-includes", "--mirror")
    return FORCE_PUSH if forced or any(path.startswith("+") for path in parsed.paths) else None


def check_reset(args):
    parsed = Args(args, {"--pathspec-from-file"})
    if parsed.has("--hard", "--merge"):
        return DISCARD
    return WHOLE_RESET if not parsed.paths and not parsed.has("--pathspec-from-file") else None


def check_checkout(args):
    parsed = Args(args, {"--orphan", "--conflict"}, "bBo")
    return DISCARD if parsed.has("--", "-f", "--force") or parsed.whole_tree() else None


def check_restore(args):
    parsed = Args(args, {"--source", "--pathspec-from-file"}, "s")
    return DISCARD if parsed.has("-W", "--worktree") or not parsed.has("-S", "--staged") else None


def check_switch(args):
    parsed = Args(args, {"--orphan", "--conflict"}, "cC")
    return DISCARD if parsed.has("-f", "--force", "--discard-changes") else None


def check_clean(args):
    parsed = Args(args, {"--exclude"}, "e")
    return DISCARD if parsed.has("-f", "--force") and not parsed.has("-n", "--dry-run") else None


CHECKS = {"stash": check_stash, "add": check_add, "commit": check_commit, "push": check_push, "reset": check_reset,
          "checkout": check_checkout, "restore": check_restore, "switch": check_switch, "clean": check_clean}


def program_words(segment):
    """Skip assignments, keywords and env/sudo wrappers so the words start at the program the segment runs."""
    words = list(segment)
    while words:
        head = os.path.basename(words[0])
        if ASSIGNMENT_RE.match(words[0]) or head in KEYWORDS:
            words = words[1:]
        elif head in ("env", "sudo"):
            words = words[1:]
            while words and (words[0].startswith("-") or ASSIGNMENT_RE.match(words[0])):
                words = words[1:]
        else:
            break
    return words


def git_subcommand(words):
    index = 1
    while index < len(words):
        word = words[index]
        if not word.startswith("-"):
            return word, words[index + 1:]
        index += 2 if word in GIT_VALUE_OPTIONS else 1
    return None, []


def shell_script(words):
    """The script a `sh -c '...'` style call runs, or None."""
    for index, word in enumerate(words[1:], start=1):
        if word.startswith("-") and not word.startswith("--") and "c" in word and index + 1 < len(words):
            return words[index + 1]
    return None


def denial(command, depth=0):
    try:
        found = list(segments(command))
    except ValueError:
        return None
    for segment in found:
        words = program_words(segment)
        if not words:
            continue
        program = os.path.basename(words[0])
        if program in SHELLS:
            script = shell_script(words)
            reason = denial(script, depth + 1) if script and depth < 3 else None
        elif program == "git":
            subcommand, args = git_subcommand(words)
            check = CHECKS.get(subcommand)
            reason = check(args) if check else (NO_VERIFY if "--no-verify" in args else None)
        else:
            reason = None
        if reason:
            return reason
    return None


def main():
    data = json.load(sys.stdin)
    if "hookEventName" in data:
        command = ((data.get("toolCall") or {}).get("args") or {}).get("CommandLine") or ""
        reason = denial(command)
        if reason:
            print(json.dumps({"decision": "deny", "reason": f"{reason} {ESCAPE}"}, ensure_ascii=False))
        else:
            print(json.dumps({"decision": "allow"}))
        return
    reason = denial((data.get("tool_input") or {}).get("command") or "")
    if reason:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                                 "permissionDecisionReason": f"{reason} {ESCAPE}"}},
                         ensure_ascii=False))


if __name__ == "__main__":
    main()
