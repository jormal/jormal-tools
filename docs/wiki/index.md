# 지식 베이스 색인

`docs/wiki/kb/` 아래의 모든 페이지를 한 줄 요약과 함께 카테고리별로 나열합니다.
새 페이지를 만들거나 수정할 때마다 이 파일을 갱신합니다.

## Entities

- [인스타그램 사진 수집기](kb/entities/instagram-photo-collector.md) - 인스타그램 계정의 기간별 사진을 시간순 파일명으로 저장하는 CLI 도구.
- [instagrapi](kb/entities/instagrapi.md) - 인스타그램 로그인·계정 조회·게시물 페이지네이션에 사용하는 비공식 Python 클라이언트.

## Concepts

- [도구별 `.env` 인증 정보](kb/concepts/per-tool-env-credentials.md) - 도구 디렉터리의 `.env` 와 셸 환경 변수 우선순위를 사용하는 인증 정보 패턴.
- [ISO 8601 타임존 필수 입력](kb/concepts/iso8601-with-required-timezone.md) - 사용자 입력 시각에 타임존을 반드시 요구하고 내부 비교를 UTC 로 통일하는 규칙.
- [기간 범위 양끝 포함 정책](kb/concepts/closed-time-range-policy.md) - `from`, `to` 경계 시각의 게시물을 모두 포함하는 기간 해석 정책.
- [시간순 정렬 가능한 파일명](kb/concepts/chronologically-sortable-filenames.md) - UTC 타임스탬프 접두 파일명으로 사전식 정렬과 시간순 정렬을 일치시키는 패턴.
- [멱등 파일 쓰기](kb/concepts/idempotent-file-writes.md) - 동일 경로가 이미 있으면 덮어쓰지 않고 건너뛰는 저장 정책.

## Decisions

- [instagrapi 인스타그램 클라이언트 채택](kb/decisions/2026-05-27-instagrapi-as-instagram-client.md) - 사전 데모 검증 결과를 바탕으로 `instagrapi==2.7.12` 를 채택한 결정.
- [셸 환경 변수 우선 인증 정보 로딩](kb/decisions/2026-05-27-shell-env-overrides-env-file.md) - `.env` 파일을 기본으로 쓰되 셸 환경 변수가 우선하는 인증 정보 로딩 정책.
- [기간 범위 양끝 포함](kb/decisions/2026-05-27-closed-interval-for-time-range.md) - `--from`, `--to` 기간 인자를 `[from, to]` 로 해석하는 결정.
- [비디오 건너뛰기 정책](kb/decisions/2026-05-27-skip-videos-not-error.md) - 비디오와 Reels 를 오류가 아닌 skip 카운트로 처리하는 정책.
