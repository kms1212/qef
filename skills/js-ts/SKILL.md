---
name: js-ts
description: package.json이나 tsconfig.json이 있는 저장소에서 일하기 전에, 그리고 저장소에 JS/TS를 들이기 전에 호출한다.
---

# js-ts

아래는 후보다. 프로젝트에 이미 있는 것을 먼저 쓰고, 없는 것은 `qef:dev`의 「쓰기 전에 이미 있는 것을 찾는다」의 새 의존성 문단대로 하며, 설치 방법과 지금 상태는 그때 공식 문서로 확인한다. 스택이 구조를 정한 위치는 그 스택의 관례를 따른다.

이미 설치된 패키지는 lockfile에 적힌 그 버전의 문서를 먼저 읽는다. 패키지 안의 README, docs, AGENTS.md, 타입 정의가 그것이고, 없으면 그 버전의 공식 문서나 GitHits로 본다. 모델이 기억하는 사용법은 다른 버전의 것일 수 있다. 아래 표는 일마다 어느 도구를 쓰는지만 정하고, 도구를 어떻게 쓰는지는 그 문서를 따른다.

## 들일 때

저장소에 JS/TS를 처음 들이면 아래를 처음부터 갖춘다. 나중에 들이면 그동안 쓴 코드를 다시 맞춰야 한다.

| 갖출 것 | 후보 |
|---|---|
| Node와 패키지 매니저 버전 고정 | `package.json`의 `engines`와 `packageManager`, lockfile |
| 타입 검사 | `tsconfig.json`의 `strict` |
| 포매터와 lint | Oxlint와 Oxfmt, Biome(포맷과 lint를 함께 맡는다), 또는 ESLint(typescript-eslint)와 Prettier |
| 슬롭을 막는 lint 규칙(`qef:dev`의 「강하게 잡을지는 틀렸을 때 어떻게 되는지로 정한다」) | Oxlint는 `@cloudflare/oxlint-config`(type-aware `no-unsafe-*`, `no-unsafe-type-assertion`, `no-floating-promises`와 dmmulroy/anti-slop 규칙 12개가 들어 있다). ESLint는 typescript-eslint의 같은 이름 규칙. 모듈 mock 금지와 읽기 쉬운 빈 줄은 이 preset에 없고 포매터도 빈 줄을 새로 만들지 않으므로, Oxlint에서는 anti-slop의 `no-module-mocking`, `require-readable-spacing`을 vendor하고 원본 커밋을 기록한다 |
| 테스트 실행기 | 단위는 Vitest, 브라우저는 Playwright(「테스트할 때」) |
| 의존 규칙 검사 | dependency-cruiser(`qef:layout`의 「의존 규칙은 검사로 둔다」) |
| 코드 찾기 | Claude Code `typescript-lsp` 플러그인과 `typescript-language-server`, `typescript` |
| 커밋 훅 | lint와 format만 건다(`qef:testing`) |
| 무시할 파일 | GitHub Node 템플릿(`qef:repo`의 「무시할 파일」), 빌드 폴더 |

## 코드를 찾을 때

| 일 | 도구 |
|---|---|
| 정의, 참조, 구현, 호출 계층 구조, 타입 | Claude Code LSP 도구. code intelligence 플러그인과 언어 서버 바이너리가 있어야 켜진다 |

LSP 도구는 읽기 전용이다. 이름 바꾸기는 아래 도구로 한다.

## 코드를 바꿀 때

| 일 | 도구 |
|---|---|
| 심볼 이름 바꾸기, 모든 참조 갱신 | ts-morph `rename`, mcp-ts-morph |
| 파일·폴더 옮기기, import 경로 갱신 | ts-morph `SourceFile.move`, mcp-ts-morph |
| 심볼을 다른 파일로 옮기기, 함수 시그니처 바꾸기 | mcp-ts-morph |

도구가 다루지 못하는 경우는 그 도구의 README에 있다. 그 경우는 언어 서버로 참조를 찾아 고친 뒤 진단으로 확인한다.

## 정적 분석할 때

| 잡는 것 | 도구 |
|---|---|
| 고아 파일 | dependency-cruiser |
| 쓰지 않는 의존성, export, 파일 | Knip |
| 중복 코드 | jscpd |

의존 방향, 금지 의존, 순환은 측정이 아니라 규칙이다. `qef:layout`의 「의존 규칙은 검사로 둔다」를 따른다.

측정한 결과는 판단의 입력이다. 도구가 잡지 못하는 개념과 타입 관계는 `qef:model`, `qef:layout`으로 본다.

## 테스트할 때

| 일 | 후보 |
|---|---|
| stub HTTP 요청·응답을 서버 스키마로 검사 | MSW handler에서 서버와 공유하는 스키마(zod 등)로 parse. OpenAPI가 있으면 openapi-msw |
| 서버 응답이 스키마를 지키는지 단언 | 공유 스키마로 parse. OpenAPI가 있으면 vitest-openapi, jest-openapi |
| Playwright에서 worker마다 데이터 나누기 | worker 범위 fixture를 `parallelIndex`로 나눔. 로그인은 `storageState` 재사용 |
| Playwright 테스트 독립성 확인 | 그 spec만 `--repeat-each`로 반복 |

Playwright의 `test.describe.serial`은 쓰지 않는다. 하나가 실패하면 뒤가 모두 건너뛰어진다.

## 포맷과 lint

프로젝트의 포매터와 lint를 쓴다.
