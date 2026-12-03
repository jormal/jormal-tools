# 커밋 컨벤션

이 레포는 [Conventional Commits 1.0](https://www.conventionalcommits.org/) 을 따른다.
도구와 라이브러리가 각각 독립적으로 버전 관리되므로, 스코프(`scope`)에 디렉터리명을 적어 변경 대상을 명확히 한다.

## 메시지 형식

```text
<type>(<scope>): <subject>

<body>

<footer>
```

- 제목 줄(`<type>(<scope>): <subject>`) 한 줄, 그다음 빈 줄, 본문, 빈 줄, 푸터 순서.
- 커밋 메시지(제목·본문·푸터)는 모두 **영어**로 작성한다. 레포의 일반 규칙(`docs/` 바깥 콘텐츠는 영어)에 따른다.
  예외: squash 커밋의 본문은 PR 설명에서 오므로 한국어로 써도 된다(아래 "Pull Request 와 병합").
- 한 커밋은 한 가지 논리적 변경만 담는다. 무관한 변경은 분리한다.

## Type

| Type       | 사용 시점                                                      |
| ---------- | -------------------------------------------------------------- |
| `feat`     | 사용자 관점에서 보이는 새 기능 추가                           |
| `fix`      | 버그 수정                                                      |
| `refactor` | 동작 변화 없는 내부 구조 개선                                  |
| `perf`     | 성능 개선 목적의 변경                                          |
| `docs`     | 문서만 변경 (`README.md`, `docs/`, 코드 주석 등)              |
| `test`     | 테스트 추가·수정                                               |
| `build`    | 빌드 시스템, 패키지 의존성, `pyproject.toml` 변경              |
| `ci`       | CI 설정 변경                                                   |
| `chore`    | 위 어디에도 속하지 않는 잡무 (예: `.gitignore`, 파일 이동)     |
| `revert`   | 이전 커밋 되돌리기                                             |

## Scope

스코프는 변경이 영향을 미치는 영역의 디렉터리명을 그대로 쓴다.

- 도구 변경: 도구 디렉터리명 (예: `feat(my-tool): ...`)
- 라이브러리 변경: 라이브러리 디렉터리명 (예: `fix(http-client): ...`)
- 디스패처 / 루트 스크립트: `tools.py` 또는 `repo`
- 레포 전반 인프라 (gitignore, license, CI 등): `repo`
- 위키: `wiki`
- 티켓: `tickets`
- 지침서 (`CLAUDE.md`, `AGENTS.md`): `agents`

여러 영역에 걸친 변경은 우선 분리를 시도한다. 분리가 어렵다면 가장 영향이 큰 스코프 하나만 적고 본문에서 부수 변경을 설명한다.

## Subject

- 명령형 현재 시제. `add`, `fix`, `remove`. `added`/`adds` 금지.
- 첫 글자 소문자, 끝에 마침표 없음.
- 50자 이내 권장, 72자 초과 금지.
- 무엇을 했는지만 적는다. 이유는 본문에.

## Body (선택)

- 비워도 되지만, **왜** 그 변경이 필요했는지를 적는 것이 좋다. *무엇*은 코드와 제목이 이미 말한다.
- 한 줄 72자에서 줄바꿈.
- 변경 전후 동작 차이나 대안 검토 내용 등을 짧게 남긴다.

## Footer (선택)

- 이슈 참조: `Refs: ISSUE-001-01`
- 호환성 깨짐: `BREAKING CHANGE: <설명>` — 영향 범위와 마이그레이션 방법을 함께 적는다.
- 공저자: `Co-authored-by: Name <email>`

## Breaking Change

호환성을 깨는 변경은 두 가지 표시를 모두 권장한다.

1. 제목의 타입/스코프 뒤에 `!` 추가: `feat(my-tool)!: replace --config flag with --profile`
2. 푸터에 `BREAKING CHANGE:` 블록 추가.

```text
feat(my-tool)!: replace --config flag with --profile

The --config flag was ambiguous when paired with --env.
--profile makes the intent explicit and matches uv's vocabulary.

BREAKING CHANGE: --config is removed. Use --profile instead.
Refs: ISSUE-014
```

## 예시

```text
feat(my-tool): add --dry-run flag

Allows previewing destructive operations before execution.
```

```text
fix(http-client): retry on connection reset

Transient ECONNRESET errors during peak hours were surfacing
as failures. Retry up to 3 times with exponential backoff.
```

```text
docs(wiki): add dispatcher entity page

Refs: ingest log [2026-05-26]
```

```text
chore(repo): tighten gitignore for JetBrains and VS Code
```

```text
build(my-tool): bump version to 0.2.0
```

## Pull Request 와 병합

`main` 에는 **squash merge** 로만 병합한다. 레포 설정에서 merge commit 과 rebase merge 는 꺼져 있고, 병합된 브랜치는 자동으로 삭제된다.

squash 커밋은 PR 에서 만들어진다.

| squash 커밋 | 출처 |
| ----------- | ---- |
| 제목        | PR 제목 |
| 본문        | PR 설명 |

따라서 PR 제목과 설명이 곧 `main` 에 남는 커밋 메시지다.

- **PR 제목**: 커밋 제목 규칙을 그대로 따른다. 영어, `<type>(<scope>): <subject>`, 명령형, 72자 이내. 예: `feat(gmail-eml-migrator): add gmail eml migrator tool`
- **PR 설명**: 한국어로 쓴다. 커밋 본문이 되므로 HTML 주석 같은 안내문을 남기지 않는다.
  `.github/pull_request_template.md` 의 `요약`, `변경 사항`, `테스트` 를 채우고, 끝에 푸터를 둔다. 푸터 키(`Refs:`, `Closes`)는 영어 그대로 둔다.
  - `Refs: ISSUE-NNN-NN`: 티켓이 있을 때
  - `Closes #N`: 병합 시 닫을 이슈
- **브랜치 커밋**: 리뷰를 위해 티켓 순서대로 쌓는다. 순서는 티켓 문서(`docs(tickets)`) → 테스트 스위트(`test`) → 구현 계획의 Phase 순서(`feat` 등)이고, 각 커밋은 이 문서의 커밋 규칙을 따른다. 병합 후에는 squash 커밋 하나로 합쳐진다.

## 버전 관리와의 관계

- 도구와 라이브러리는 각자 `pyproject.toml`의 `version` 으로 관리한다.
- 버전 범프는 별도 커밋으로 분리하며 `build(<scope>): bump version to X.Y.Z` 형식을 사용한다.
- 시멘틱 버저닝(SemVer)을 따른다: `feat` 은 MINOR, `fix`/`perf` 는 PATCH, `BREAKING CHANGE` 는 MAJOR.
