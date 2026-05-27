# 지식 베이스 색인

`docs/wiki/kb/` 아래의 모든 페이지를 한 줄 요약과 함께 카테고리별로 나열합니다.
새 페이지를 만들거나 수정할 때마다 이 파일을 갱신합니다.

## Entities

- [인스타그램 사진 수집기](kb/entities/instagram-photo-collector.md) - 인스타그램 계정의 기간별 사진을 시간순 파일명으로 저장하는 CLI 도구.
- [instagrapi](kb/entities/instagrapi.md) - 인스타그램 로그인·계정 조회·게시물 페이지네이션에 사용하는 비공식 Python 클라이언트.

## Concepts

_아직 항목이 없습니다._

## Decisions

- [instagrapi 인스타그램 클라이언트 채택](kb/decisions/2026-05-27-instagrapi-as-instagram-client.md) - 사전 데모 검증 결과를 바탕으로 `instagrapi==2.7.12` 를 채택한 결정.
- [셸 환경 변수 우선 인증 정보 로딩](kb/decisions/2026-05-27-shell-env-overrides-env-file.md) - `.env` 파일을 기본으로 쓰되 셸 환경 변수가 우선하는 인증 정보 로딩 정책.
- [기간 범위 양끝 포함](kb/decisions/2026-05-27-closed-interval-for-time-range.md) - `--from`, `--to` 기간 인자를 `[from, to]` 로 해석하는 결정.
- [비디오 건너뛰기 정책](kb/decisions/2026-05-27-skip-videos-not-error.md) - 비디오와 Reels 를 오류가 아닌 skip 카운트로 처리하는 정책.
