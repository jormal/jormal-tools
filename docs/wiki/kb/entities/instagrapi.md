# instagrapi

`instagrapi` 는 `instagram-photo-collector` 가 인스타그램 로그인, 계정 조회, 게시물 페이지네이션에 사용하는 비공식 Python 클라이언트이다. 본 도구는 사전 데모 검증에서 확인한 `instagrapi==2.7.12` 에 고정한다.

## 사용 범위

- 로그인과 세션 저장/재사용에 `Client.login`, `Client.dump_settings`, `Client.load_settings` 를 사용한다.
- 게시물 목록은 조기 종료가 가능하도록 `user_medias_paginated()` 또는 `user_medias_chunk()` 같은 페이지 단위 API 를 사용한다.
- 필수 다운로드 경로에서는 `media_info()` 에 의존하지 않는다.

## 관찰된 특성

- `user_medias()` 는 집계형 반환이라 기간 경계에서 추가 페이지 요청을 막기 어렵다.
- 사전 데모 검증에서 `media_info()` 의 public GraphQL 경로가 401 또는 알 수 없는 typename 문제를 노출할 수 있음을 확인했다.
- GraphQL 경로 실패 후 fallback 이 성공해도 내부 traceback 이 stderr 로 출력될 수 있으므로 어댑터 계층에서 격리한다.

## Sources

- title: 인스타그램 사진 수집기 도구 도입
  author: jormal-tools maintainers
  publication date: 2026-05-27
  URL: ../../tickets/ISSUE-001-01-Instagram-Photo-Collector.md
  ingest date: 2026-05-27

