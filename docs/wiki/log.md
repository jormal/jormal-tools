# 지식 베이스 로그

이 파일은 위키 작업 이력을 시간순으로 기록하는 추가 전용 로그입니다.
수집(ingest), 질의(query), 점검(lint) 등 위키에서 일어난 일을 시간 순서로 기록합니다.

- 엔트리 형식: `## [YYYY-MM-DD] {ingest|query|lint} | {title}`
- 정렬: 오래된 엔트리가 위에 오고, 최신 엔트리가 아래에 온다.
- 추가 위치: 새 엔트리는 항상 파일 끝에 추가한다.
- 상세 규칙: `CLAUDE.md`와 `AGENTS.md`의 `Knowledge Wiki - docs/wiki/` 섹션을 따른다.

형식: `## [YYYY-MM-DD] {ingest|query|lint} | {제목}`

## [2026-05-27] ingest | 인스타그램 사진 수집기 골격

- `entities/instagram-photo-collector.md` 를 추가해 도구 목적과 초기 CLI 계약을 기록했다.
