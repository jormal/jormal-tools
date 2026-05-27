# 기간 범위 양끝 포함 정책

기간 인자 `from`, `to` 는 `[from, to]` 양끝 포함으로 해석한다. 게시 시각이 시작 시각 또는 종료 시각과 정확히 같으면 수집 대상에 포함된다.

## 적용 예

`2026-01-01T00:00:00Z` 부터 `2026-05-01T00:00:00Z` 까지 지정하면 두 경계 시각의 게시물도 포함한다.

## Sources

- title: 인스타그램 사진 수집기 도구 도입
  author: jormal-tools maintainers
  publication date: 2026-05-27
  URL: ../../../tickets/ISSUE-001-01-Instagram-Photo-Collector.md
  ingest date: 2026-05-27

