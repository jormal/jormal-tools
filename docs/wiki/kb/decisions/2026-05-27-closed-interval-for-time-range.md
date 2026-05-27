# 기간 범위 양끝 포함

## 결정

기간 인자 `--from`, `--to` 는 `[from, to]` 양끝 포함으로 해석한다.

## 이유

- 테스트 케이스 D-04, D-05 가 시작·종료 경계 게시물 포함을 요구한다.
- 사용자가 ISO 8601 시각을 직접 지정할 때 종료 경계 포함이 수동 검증 기대와 일치했다.

## Sources

- title: 인스타그램 사진 수집기 도구 도입
  author: jormal-tools maintainers
  publication date: 2026-05-27
  URL: ../../../tickets/ISSUE-001-01-Instagram-Photo-Collector.md
  ingest date: 2026-05-27

