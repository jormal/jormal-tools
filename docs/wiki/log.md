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

## [2026-05-27] ingest | 인스타그램 클라이언트와 초기 결정

- `entities/instagrapi.md` 를 추가해 도구가 의존하는 `instagrapi` 사용 범위와 사전 데모 관찰 사항을 기록했다.
- 클라이언트, 인증 정보 로딩, 기간 경계, 비디오 처리 결정 페이지를 추가했다.

## [2026-05-27] ingest | 사진 수집기 재사용 개념

- 도구별 인증 정보, ISO 8601 타임존 필수, 양끝 포함 기간, 시간순 파일명, 멱등 파일 쓰기 개념 페이지를 추가했다.
