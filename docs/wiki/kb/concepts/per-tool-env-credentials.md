# 도구별 `.env` 인증 정보

각 도구는 필요한 인증 정보를 자신의 디렉터리에 있는 `.env` 파일에서 읽을 수 있다. `instagram-photo-collector` 는 `tools/instagram-photo-collector/.env` 를 사용하며, 같은 이름의 셸 환경 변수가 있으면 셸 값을 우선한다.

## 규칙

- 실제 `.env` 는 gitignore 한다.
- `.env.example` 은 필요한 키만 보여주는 템플릿으로 커밋한다.
- CLI 인자로 비밀번호를 받지 않는다.
- 파일 권한이 `0600` 보다 느슨하면 경고한다.

## Sources

- title: 인스타그램 사진 수집기 도구 도입
  author: jormal-tools maintainers
  publication date: 2026-05-27
  URL: ../../../tickets/ISSUE-001-01-Instagram-Photo-Collector.md
  ingest date: 2026-05-27

