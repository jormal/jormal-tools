# instagrapi 인스타그램 클라이언트 채택

## 결정

`instagram-photo-collector` 는 인스타그램 비공식 클라이언트로 `instagrapi==2.7.12` 를 사용한다.

## 이유

- 로그인 세션 저장과 재사용을 지원한다.
- 사용자 조회와 게시물 목록 조회 API 를 제공한다.
- 사전 데모 검증에서 공개 계정 조회, 카루셀 사진 URL 확보, 실제 다운로드가 가능함을 확인했다.

## 한계

- 인스타그램 내부 API 변화에 취약하다.
- 일부 GraphQL 경로가 실패 후 fallback 되는 과정에서 traceback 이 노출될 수 있다.

## Sources

- title: 인스타그램 사진 수집기 도구 도입
  author: jormal-tools maintainers
  publication date: 2026-05-27
  URL: ../../../tickets/ISSUE-001-01-Instagram-Photo-Collector.md
  ingest date: 2026-05-27

