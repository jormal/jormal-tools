# 셸 환경 변수 우선 인증 정보 로딩

## 결정

인증 정보는 `tools/instagram-photo-collector/.env` 에서 읽되, 같은 이름의 셸 환경 변수 `IG_USERNAME`, `IG_PASSWORD` 가 있으면 셸 환경 변수를 우선한다. CLI 인자로 인증 정보를 받지 않는다.

## 이유

- CLI 인자는 shell history 에 남기 쉽다.
- `.env.example` 로 필요한 키를 문서화하면서 실제 `.env` 는 gitignore 한다.
- 셸 환경 변수 override 는 1Password CLI, CI secret, 임시 테스트 주입과 잘 맞는다.

## Sources

- title: 인스타그램 사진 수집기 도구 도입
  author: jormal-tools maintainers
  publication date: 2026-05-27
  URL: ../../../tickets/ISSUE-001-01-Instagram-Photo-Collector.md
  ingest date: 2026-05-27

