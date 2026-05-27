# 인스타그램 사진 수집기

`instagram-photo-collector` 는 특정 인스타그램 계정의 특정 기간 사진을 내려받아 시간순 정렬 가능한 파일명으로 저장하는 CLI 도구이다. 레포의 루트 디스패처 `tools.py` 를 통해 `./tools.py instagram-photo-collector ...` 형태로 실행된다.

## 목적

- 대상 계정, 시작 시각, 종료 시각, 출력 디렉터리를 입력받는다.
- 기간 경계는 `[from, to]` 양끝 포함으로 해석한다.
- 저장 파일명은 `{YYYYMMDDTHHMMSSZ}_{shortcode}_{index:02d}.{ext}` 형식을 따른다.
- 카루셀 게시물은 원본 순서의 인덱스를 유지해 사진만 저장한다.

## 현재 상태

Phase 1 에서는 도구 골격과 패키지 메타데이터만 생성한다. CLI 인자 검증, 인증, 저장, 인스타그램 조회 구현은 이후 구현 단계에서 코드로 확정한다.

## Sources

- title: 인스타그램 사진 수집기 도구 도입
  author: jormal-tools maintainers
  publication date: 2026-05-27
  URL: ../../tickets/ISSUE-001-01-Instagram-Photo-Collector.md
  ingest date: 2026-05-27

