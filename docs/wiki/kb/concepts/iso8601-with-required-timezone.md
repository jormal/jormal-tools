# ISO 8601 타임존 필수 입력

사용자가 입력하는 시각은 ISO 8601 형식이어야 하며 타임존을 반드시 포함한다. 타임존이 없는 입력은 로컬 시각으로 추정하지 않고 오류로 처리한다.

## 이유

인스타그램 게시 시각 비교는 UTC 로 통일된다. 로컬 타임존 추정은 사용자 의도와 다를 수 있으므로 명시적 타임존만 허용한다.

## Sources

- title: 인스타그램 사진 수집기 도구 도입
  author: jormal-tools maintainers
  publication date: 2026-05-27
  URL: ../../../tickets/ISSUE-001-01-Instagram-Photo-Collector.md
  ingest date: 2026-05-27

