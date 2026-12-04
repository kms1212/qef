# QEF

QEF(Quod erat faciendum)는 Claude Code와 Antigravity에서 함께 쓰는 플러그인입니다. 에이전트가 코드, 문서, 화면을 다룰 때 따를 판단 기준을 상황별 skill로 묶었습니다.

## 하는 일

skill 하나는 한 상황에서 쓰는 기준을 담습니다. 코드를 쓰기 전, 테스트가 실패했을 때, 문서를 쓸 때마다 부르는 skill이 따로 있습니다. skill은 세 종류입니다.

- **판단 skill**은 원칙마다 의도, 규칙, 확인할 것, 근거 출처를 둡니다. 규칙에 없는 상황은 그 원칙의 의도로 판단하게 합니다. 실제 프로젝트에서 틀렸던 장면과 바르게 고친 모습은 skill 폴더의 `references/cases.md`에 있습니다.
- **언어·형식 skill**은 그 언어나 형식에서 코드를 찾고, 바꾸고, 검사하고, 테스트할 때 쓰는 도구를 담습니다. 저장소에 그 언어를 처음 들일 때 갖출 것도 담습니다.
- **저장소 skill**은 새 저장소를 만들 때 갖출 것을 담습니다.

## skill이 불리는 방식

Claude Code는 skill 목록에서 각 skill의 이름과 description을 봅니다. 작업이 description에 적힌 상황에 이르면 그 skill을 불러 읽습니다. QEF의 description은 부를 상황을 한 문장으로만 적습니다.

같은 skill을 다시 부르면, 마지막으로 실린 본문 뒤로 context가 10만 토큰 넘게 늘었거나 그 사이 compaction이 있었을 때만 본문 전체가 그 자리에 다시 실립니다. 그렇지 않으면 이미 불러왔다는 한 줄만 붙습니다. Claude Code는 본문이 같으면 다시 싣지 않으므로, QEF의 hook이 호출 인자에 불러온 시각을 넣어 본문을 다르게 만듭니다.

[OpenSpec 포크](https://github.com/kms1212/OpenSpec)와 함께 쓰면, spec-driven schema가 QEF skill을 이름으로 부르도록 지시합니다. 설계 단계에서는 결정의 종류마다 skill을 부르고, 구현 단계에서는 작업 상황마다 skill을 부릅니다.

## hook과 agent

QEF는 skill과 함께 hook 일곱과 agent 하나를 설치합니다. 다음 표에서 장치마다 언제 걸리고 무엇을 하는지 찾을 수 있습니다.

| 장치 | 걸리는 때 | 하는 일 |
|---|---|---|
| compaction 이어받기 | `PreCompact`, `SessionStart`(`compact`) | compaction 요약을 비우게 하고, 압축 뒤에 사용자 메시지와 다른 세션이 보낸 메시지를 transcript에서 원문 그대로 다시 넣습니다. |
| 기본 agent 막기 | `PreToolUse`(`Agent`) | Claude Code의 기본 agent(`general-purpose`, `Explore`, `Plan`, `claude`)를 막습니다. 일을 직접 가리키는 agent를 고르고, 맞는 것이 없으면 `qef:general`을 쓰게 합니다. |
| git 명령 막기 | `PreToolUse`(`Bash`, terminal 패널에 명령을 넣는 도구) | `qef:git`이 금지한 git 명령 가운데 글자만으로 가릴 수 있는 것을 막습니다. `git stash`(`list`, `show`는 허용), `git add -A`·`.`·`-u`, `git commit -a`, `--no-verify`, 경로 없는 `git reset`과 `--hard`, 작업 트리를 되돌리는 `checkout`·`restore`·`switch -f`, `git clean -f`, force push가 그것이고, 막은 이유와 대신 할 일을 돌려줍니다. `sh -c`, `&&`, subshell 안의 명령도 봅니다. |
| 세션을 시작한 뒤 | `PostToolUse`(`mcp__ccd_session__start_session`) | 새로 시작한 세션의 결과를 이 세션이 이어받지 않으면, 곧바로 떼어 최상위 세션으로 두게 합니다. |
| 돌려받은 결함 원장 | `PostToolUse`(`SubagentHandback`), `SubagentStop`, `Stop` | subagent가 맡은 범위 밖이라 고치지 않고 `DEFECT:` 줄로 돌려준 결함을 세션별 원장 `.qef/defects/<session_id>.md`에 옮깁니다. 원장에 닫히지 않은 항목이 있으면, 돌고 있는 background 작업이 없을 때 턴을 끝내지 못하게 합니다. 항목은 바로 아래 `- 근거:` 줄(고친 커밋, 결함이 아닌 근거, 사용자 결정을 남긴 위치)이 있어야 닫힙니다. |
| skill 호출 | `UserPromptSubmit`, `PostToolBatch`, `PreToolUse`(`Skill`) | 턴을 열 때와 Skill 호출이 없는 도구 묶음 뒤마다, 이 턴에 부른 skill과 부르지 않고 이름을 댄 skill을 보여 주며 지금 할 일을 가리키는 skill을 부르라는 지시를 다시 넣습니다. 막지는 않습니다. skill을 다시 부를 때 마지막 본문 뒤로 context가 10만 토큰 넘게 늘었거나 compaction이 있었으면, 호출 인자에 불러온 시각을 넣어 본문 전체를 다시 싣게 합니다. 본문에서 인자를 쓰는 skill과 인자를 준 호출은 건드리지 않습니다. skill을 다른 도구와 같은 묶음에서 부르면 따로 부르라고 알립니다. |
| 빠진 skill·도구 알리기 | `SessionStart`(`compact` 제외) | QEF가 요구하는 것(`required.json`)과 프로젝트가 요구하는 것(`.qef/required.json`) 가운데 이 머신에 없는 skill을 사용자에게 알리고, 에이전트가 첫 답에서 알리고 설치를 요청하게 합니다. 설정 파일에서 찾지 못한 MCP 서버는 앱이 세션을 시작할 때 넘겼을 수 있어, 에이전트가 도구 목록에서 확인한 뒤 없는 것만 알리게 합니다. 서버 이름은 대소문자를 가리지 않습니다. 설치는 하지 않습니다. 목록 파일은 `skills`(이름, plugin skill은 `plugin:skill`)와 `mcpServers`(서버 이름) 두 배열입니다. |
| `qef:general` | subagent로 부를 때 | 범용 subagent입니다. 일을 시작하기 전에 이 일을 직접 가리키는 다른 agent 정의가 있는지 보고, 있으면 그쪽으로 돌려보냅니다. |

compaction 요약은 원문을 잃고, 요약에 남은 내용을 기록으로 착각하게 합니다. 그래서 요약 대신 원문을 다시 넣습니다.

## skill 목록

다음 표에서 skill마다 부르는 때와 담긴 내용을 찾을 수 있습니다.

| skill | 부르는 때 | 담는 것 |
|---|---|---|
| `qef:dev` | 코드를 읽거나 쓰기 전 | 구조 판단의 기준, 요청하지 않은 것을 만들기 전의 허가, 재사용과 의존, 중복과 노출, 보안(OWASP Top 10), OpenSpec change 안에서 하는 일, 코드를 바꾼 뒤의 보고 |
| `qef:model` | 타입, 클래스, enum, DB 필드를 만들거나 바꾸기 전, 값을 클래스·값·데이터 중 어디에 둘지 정하기 전 | 개념과 타입 관계, 값을 데이터와 코드 중 어디에 둘지, 업무에서 가져오는 관계 |
| `qef:db` | 테이블, 컬럼, 관계, 인덱스를 정하거나 바꾸기 전, DB를 읽고 쓰는 코드를 쓰기 전 | 업무 관계와 기록용 참조 가르기, 역할로 짓는 관계 이름, schema를 개념별로 묶고 같은 순서로 쓰기, 조회 방식, ORM relation 선언 |
| `qef:layout` | 파일, 모듈, 디렉터리를 만들거나 옮기기 전, 의존 방향이나 데이터 흐름이나 내비게이션 경로를 바꾸기 전 | 저장소에 넣을지부터 정하기, 경계와 배치를 나누는 기준, 의존 규칙을 검사로 두는 방법 |
| `qef:testing` | 코드를 실행해 정해 둔 결과와 대 보는 것을, 무엇이라 부르든 만들거나 고치거나 돌리기 전, 그것이 실패했을 때 | 테스트를 돌리는 때, 실패를 다루는 순서, 테스트 계층, 격리, test double |
| `qef:command` | 빌드, 테스트, CI 대기, 서버처럼 오래 걸리는 명령을 돌리기 전 | 실패를 알아볼 수 있게 돌리기(로그, 종료 코드, 시간 제한), 끝난 뒤 결과를 읽고 실패면 원인 찾기 |
| `qef:investigate` | 오류, 실패, 자원 이상 같은 예상 밖 동작을 보거나 지적받았을 때, 원인이나 대책을 말하기 전 | 원인을 찾는 기법, 가설 세우기, 고치는 위치 |
| `qef:refactor` | 이미 있는 코드의 이름, 위치, 구조를 바꾸거나 옛것을 새것으로 바꾸기 전, 이미 있는 코드에 lint·타입 검사 같은 검사를 들이기 전 | 옛것을 먼저 지우는 순서, 재작성 판단, 동작이 같다는 근거, 검사를 기준 커밋과 규칙마다의 커밋으로 들이기, LSP와 리팩터링 도구로 하는 기계적 변경 |
| `qef:ux` | 사람이 쓰는 화면의 업무 흐름, 표시할 것, 순서, 입력, 문구를 정하거나 리뷰하기 전 | 화면 설계 순서, 화면에 둘 것을 고르는 기준, 이름과 문구, 권한과 화면의 대응 |
| `qef:ui` | 사람이 쓰는 화면의 모양을 정하거나 리뷰하기 전(`qef:ux`와 함께) | 같은 종류의 모양, 강조, 정렬과 공간, 상태 설계 |
| `qef:delegate` | 여러 파일이나 페이지를 읽는 조사·리뷰·대조를 시작하기 전, subagent나 다른 세션에 일을 맡기기 전, 다른 세션이 시작했거나 넘겨받은 세션으로 시작할 때, 맡긴 일의 질문과 결과를 다루기 전 | 세션의 종류와 그 역할, 맡길지 정하는 기준, 맡긴 쪽과 맡은 쪽의 역할, subagent 질문에 답하기, 조사의 범위와 결과물을 만드는 쪽, 할 일만 쓰는 지시, 일을 나누는 방식 |
| `qef:rules` | 규칙, skill, 에이전트 지시문, 메모리를 쓰거나 고치기 전, 지적을 받아 규칙을 바꾸려 하기 전 | 규칙을 더하기 전에 따질 것, 규칙을 둘 자리, 사용자의 말과 옮기는 글을 바꿔 쓰지 않기, 평이하게 쓰기, 기록 정리 |
| `qef:web` | 웹 백엔드 API나 브라우저 프론트엔드의 구조를 정하거나 바꾸기 전 | API의 경로와 도메인 나누기, 입력과 오류, 프론트엔드의 코드와 상태 배치 |
| `qef:doc` | 독자가 읽는 문서를 쓰거나 고치거나 리뷰하기 전 | 문서 종류에 맞는 문장, 산문·표·다이어그램·리스트를 고르는 기준, 표와 다이어그램을 만드는 방법, 용어, 참조, 문장 다듬기 skill 고르기 |
| `qef:js-ts` | `package.json`이나 `tsconfig.json`이 있는 저장소에서 일하기 전, JS/TS를 들이기 전 | 코드 찾기와 바꾸기, 정적 분석, 테스트 도구 |
| `qef:python` | `pyproject.toml`, `setup.py`, `requirements.txt`가 있는 저장소에서 일하기 전, Python을 들이기 전 | 실행 환경, 코드 찾기와 바꾸기, 타입, 정적 분석, 테스트 도구 |
| `qef:latex` | `.tex`, `.sty`, `.cls` 파일을 다루거나 LaTeX 문서를 빌드하기 전 | 빌드, 찾기와 바꾸기, 검사, PDF 결과 비교, 표와 다이어그램 그리기 |
| `qef:sail` | `.sail`, `.sail_project` 파일을 다루거나 Sail 모델을 검사·생성하기 전 | 실행, grep으로 찾기, 타입 검사와 property 검사, 포맷, 문서 백엔드 |
| `qef:git` | 커밋, 스테이징, branch·worktree 만들기와 정리, merge·rebase, push, CI 실행을 하기 전 | 논리적 변경마다 나누는 커밋, 고치는 커밋을 먼저 내기, 파일 이름으로 하는 스테이징과 저장소에 넣을 파일 표, 커밋 메시지, 되살릴 수 없는 것을 버리지 않기, harness가 아는 worktree, push 전 로컬 검사와 합친 결과 확인 |
| `qef:repo` | 새 저장소를 만들 때 | git, 무시할 파일, OpenSpec 초기화, 언어별 준비 |

## 설치

marketplace를 추가합니다.

```bash
claude plugin marketplace add kms1212/qef
```

플러그인을 설치합니다.

```bash
claude plugin install qef@qef
```

새 버전을 받을 때는 marketplace를 먼저 갱신하고 플러그인을 갱신합니다. 갱신한 플러그인은 Claude Code를 다시 시작한 뒤에 적용됩니다.

```bash
claude plugin marketplace update qef
```

```bash
claude plugin update qef@qef
```

### Antigravity

`antigravity/` 디렉터리가 Antigravity 네이티브 플러그인 진입점입니다(`skills/`, `scripts/`, `required.json`은 상대 심볼릭 링크로 공유합니다). 전역 플러그인 디렉터리에 링크하면 바로 로드됩니다.

```bash
mkdir -p ~/.gemini/config/plugins
ln -s /path/to/qef/antigravity ~/.gemini/config/plugins/qef
```

Antigravity에서는 `git-gate`, `agent-gate`, `require-check`, `skill-calls`, `defect-ledger` 다섯 hook과 `general` subagent가 동작합니다. `carryover`(compaction 이벤트 없음)와 `after-start-session`(Claude Desktop 전용 도구)은 Claude Code에서만 동작합니다.

### OpenSpec 포크

qef를 부르는 작업 절차는 OpenSpec 포크의 spec-driven schema에 있습니다. 포크는 npm에 따로 올라가 있지 않고 패키지 이름도 upstream과 같은 `@fission-ai/openspec`입니다. 그래서 npm에서 설치하면 qef를 부르지 않는 upstream schema가 깔립니다. 포크를 내려받아 빌드한 뒤 전역으로 설치합니다.

```bash
git clone https://github.com/kms1212/OpenSpec.git && cd OpenSpec
```

```bash
pnpm install && pnpm build && npm install -g .
```

설치된 schema가 포크인지는 아래 명령의 결과가 0보다 큰지로 확인합니다. 0이면 upstream이 깔린 것입니다.

```bash
grep -c 'qef:' "$(npm root -g)/@fission-ai/openspec/schemas/spec-driven/schema.yaml"
```

upstream의 변경을 받을 때는 포크 폴더에서 upstream을 머지하고 다시 빌드합니다. upstream 원격이 없으면 먼저 `git remote add upstream https://github.com/Fission-AI/OpenSpec.git`으로 더합니다.

```bash
git fetch upstream && git merge upstream/main && pnpm build
```

## 함께 쓰는 도구

QEF skill은 다른 skill과 플러그인을 가리킵니다. 없어도 QEF는 설치되지만, 그 도구를 가리키는 규칙은 지킬 수 없습니다.

| 도구 | 가리키는 skill | 쓰는 곳 |
|---|---|---|
| [OpenSpec 포크](https://github.com/kms1212/OpenSpec) | 전체 | 작업 절차. 설계와 구현 단계에서 QEF skill을 부릅니다 |
| `ste80-humanizer` | `qef:doc` | 영어 산문 다듬기 |
| `korean-humanizer` | `qef:doc`, `qef:ux` | 한국어 산문과 화면 문구 다듬기 |
| `design:ux-copy` | `qef:ux` | 화면 문구 쓰기와 리뷰 |
| `design:accessibility-review` | `qef:ui` | 접근성 감사 |
| `modern-web-guidance` | `qef:ui` | 브라우저 기능 구현 가이드 |
| `design-postgres-tables`, `postgres-database-migration` | `qef:db` | PostgreSQL의 타입·제약 조건·인덱스, 마이그레이션 |
| `githits-mcp`, `githits-package` | `qef:dev` | 오픈소스 구현과 패키지 찾기 |
| `typescript-lsp`, `pyright-lsp` | `qef:js-ts`, `qef:python` | Claude Code의 정의·참조 찾기 |

## 저장소 구조

```
.claude-plugin/
├── marketplace.json
└── plugin.json
skills/
└── <skill>/
    ├── SKILL.md            원칙이나 도구 목록
    ├── criteria/           웹 API와 프론트엔드의 세부 기준(web)
    └── references/         web을 뺀 판단 skill에만 있음
        ├── cases.md        사용자가 실제 프로젝트에서 짚은 장면
        ├── NOTICE.md       다른 저장소에서 옮긴 파일의 출처와 라이선스(dev, ui, ux)
        └── licenses/       그 라이선스 원문
```

## 라이선스

QEF는 [Apache License 2.0](LICENSE)을 따릅니다. `references/` 아래 다른 저장소에서 옮긴 파일은 각자의 원래 라이선스를 따릅니다. 파일마다의 라이선스는 그 폴더의 `NOTICE.md`에 적었습니다.

## 출처

판단 skill의 규칙마다 근거로 삼은 출처를 '근거' 줄에 적었습니다. `references/` 아래 일부 파일은 다른 저장소에서 옮긴 것입니다. 그 출처와 라이선스는 같은 폴더의 `NOTICE.md`와 `licenses/`에 있습니다.
