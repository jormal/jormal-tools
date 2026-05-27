# 멱등 파일 쓰기

동일한 출력 경로가 이미 존재하면 파일을 덮어쓰지 않고 `skipped` 로 집계한다. 사이즈나 해시 비교는 수행하지 않는다.

## 이유

같은 명령을 반복 실행해도 이미 받은 파일이 보존되어야 한다. 부분 실패가 발생해도 성공한 파일은 남겨 다음 실행에서 건너뛸 수 있다.

## Sources

- title: 인스타그램 사진 수집기 도구 도입
  author: jormal-tools maintainers
  publication date: 2026-05-27
  URL: ../../../tickets/ISSUE-001-01-Instagram-Photo-Collector.md
  ingest date: 2026-05-27

