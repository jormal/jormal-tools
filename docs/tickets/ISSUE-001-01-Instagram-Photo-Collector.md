# 인스타그램 사진 수집기 도구 도입

## 개요

### 목표

특정 인스타그램 계정의 특정 기간 동안 게시된 사진을, 사용자가 지정한 디렉터리에 게시 시각 순으로 정렬 가능한 파일명으로 저장하는 CLI 도구를 추가한다. 도구 이름은 `instagram-photo-collector` 로 한다(`tools/instagram-photo-collector/`).

### 배경

레포의 첫 번째 도구로서, 다음 두 가지 검증을 겸한다.

1. `tools.py` 디스패처와 `uv run --project` 기반 도구 실행 흐름이 실제 도구에 대해 의도대로 동작하는지.
2. 도구별 독립 버전 관리(`pyproject.toml`)와 외부 의존성(인스타그램 비공개 API 래퍼 등) 격리가 다른 도구에 영향을 주지 않는지.

### 영향 범위

- 신규 디렉터리: `tools/instagram-photo-collector/`
- 신규 파일: `tools/instagram-photo-collector/.env.example` (커밋), `tools/instagram-photo-collector/.env` (gitignore, 사용자 로컬 생성)
- `tools.py` 디스패처: 신규 도구가 자동 검출되어야 하며, 디스패처 본체는 수정하지 않는다.
- 공유 라이브러리는 도입하지 않는다(이 도구만 단독 사용). 후속 도구가 같은 패턴을 요구하면 그때 `libs/` 로 승격.

### 비목표

- 동영상(Reels, IGTV) 수집. 사용자가 "사진"만 명시.
- 스토리(Stories) 수집.
- 댓글·좋아요 수 등 메타데이터 수집(파일 보존만).
- 증분 동기화 모드(매번 전체 기간 재조회. 단, 이미 존재하는 파일은 건너뜀).
- 멀티 계정 동시 수집.
- 인스타그램 약관 위반 회피 로직(rate limit 회피 등 우회 기법은 다루지 않음. 표준 백오프만).
- GUI / 웹 인터페이스.

### 참고

- 인스타그램은 공식 사진 다운로드 API를 제공하지 않으며, 비공식 클라이언트(`instagrapi`, `instaloader` 등)는 세션 로그인을 요구한다.
- 레포 컨벤션: `CLAUDE.md` 의 `Repository Layout` 섹션, `docs/commit-convention.md`.

## 문제 정의

### 증상

현재 인스타그램에서 특정 계정의 사진을 특정 기간만 골라 일괄 다운로드할 수 있는 도구가 없다. 수동으로 받으려면 게시물 하나하나 우클릭으로 저장해야 하고, 파일명도 일관성이 없어 시간 순 정렬이 불가능하다.

### 근본 원인

신규 기능 요구로, "근본 원인"보다는 "현재 제공되지 않는 능력"에 해당한다. 인스타그램의 공식 미디어 다운로드 API 부재가 외부 제약 요인이다.

### 제약 사항

- **인증**: 비공식 클라이언트 사용 시 인스타그램 계정 로그인 세션이 필요. 자격 증명을 어떻게 안전하게 다룰지 결정 필요.
- **속도 제한**: 인스타그램은 요청 빈도를 제한한다. 짧은 시간 안에 대량 호출 시 차단 위험.
- **API 안정성**: 비공식 라이브러리는 인스타그램 변경에 따라 깨질 수 있다. 의존성을 최소화하고 라이브러리 버전을 고정한다.
- **카루셀**: 한 게시물에 여러 장의 사진이 있을 수 있다(carousel/sidecar). 모두 저장해야 하고 파일명 충돌이 없어야 한다.
- **시간대**: 인스타그램 게시 시각은 UTC로 저장되지만 사용자가 입력하는 from/to 는 의도가 모호할 수 있다(로컬 vs UTC).

## 결정 사항

아래 항목은 본 티켓 시점의 결정 스냅샷이다. 본 티켓은 시점의 결정을 보존하므로, 이후 결정이 바뀌어도 본 문서를 갱신하지 않는다.

1. **라이브러리**: `instagrapi` 채택. 활발하게 유지보수되며 게시물·미디어 다운로드 API가 명확하다.
2. **인증**: 자격 증명은 `.env` 파일에서 로드한다. `python-dotenv` 로 `tools/instagram-photo-collector/.env` 를 읽어 `IG_USERNAME`, `IG_PASSWORD` 를 얻는다(셸 환경 변수가 이미 같은 이름으로 설정돼 있으면 그것이 우선; `.env` 는 비어 있는 변수를 채우는 용도). CLI 인자로는 받지 않는다(shell history 보존 문제). `.env` 는 gitignore 되어 있고, 같은 디렉터리의 `.env.example` 이 키 목록을 보여주는 템플릿 역할을 한다. 세션은 `~/.cache/instagram-photo-collector/session.json` 에 저장하여 재로그인을 최소화한다.
3. **인자**: 모두 필수.
   - `--account <id>` 대상 계정 사용자명
   - `--from <iso8601>` 수집 시작 시각(예: `2026-01-01T00:00:00Z`)
   - `--to <iso8601>` 수집 종료 시각(`from < to`)
   - `--out <dir>` 저장 디렉터리(존재해야 함; 없으면 오류)
4. **선택 인자**:
   - `--quality {original,low}` 기본값 `original`. **`original` 은 "어댑터가 관찰한 미디어 버전 후보 중 가장 큰 것" 을 의미하며, 인스타그램 원본 소스가 보장된다는 뜻은 아니다.** 비교 키는 `width * height` (픽셀 면적). `instagrapi==2.7.12` 기준으로 단일 사진 게시물의 `Media` 는 `image_versions2` 에 다중 후보가 들어오지만, 카루셀의 `Resource` 는 `image_versions2` 가 없고 `thumbnail_url` 만 노출하므로 후보가 항상 1개다. **후보가 1개면 `original` 과 `low` 는 같은 URL 을 선택한다(normalization 규칙).** 사전 데모 검증에서는 다운로드 가능한 URL 존재만 확인됐고 5단계 해상도가 항상 제공된다는 보장이 없으므로, 첫 구현에서는 어댑터가 관찰 가능한 두 극단만 노출한다. 중간 단계(thumbnail/medium/high 등)는 어댑터 관찰 결과가 누적된 뒤 검토한다.
5. **시간대**: `from`/`to` 는 ISO 8601 문자열로 받으며, 타임존이 명시되지 않으면 오류(로컬 추측 금지). 게시 시각 비교는 UTC 로 통일.
6. **카루셀**: 한 게시물의 모든 사진을 저장. 게시물 내 인덱스를 파일명에 포함.
7. **파일명**: `{YYYYMMDDTHHMMSSZ}_{shortcode}_{index:02d}.{ext}`.
   예: `20260315T142301Z_C1aBcDeFgHi_00.jpg`. 게시 시각(UTC) 기반이라 사전식 정렬이 곧 시간순 정렬이 된다. shortcode 와 index 로 충돌 방지.
8. **저장 디렉터리**: 존재하지 않으면 오류(실수 방지). 쓰기 권한 없으면 오류.
9. **멱등성**: 동일 파일명이 이미 존재하면 건너뛴다. 사이즈/해시 비교는 하지 않는다.
10. **비디오/리얼스**: 건너뛰고 로그에 카운트만 남긴다.
11. **속도 제한 대응**: 게시물당 작은 sleep(0.5–1초). 차단 응답 수신 시 즉시 종료(자동 우회 없음).
12. **출력 로깅**: 표준 출력에 진행 상황(처리 게시물 수, 저장 파일 수, 건너뛴 수, 비디오 카운트). 실패 시 종료 코드를 0 이 아닌 값으로 반환한다(이하 "오류 종료" 로 표기).
13. **기간 경계**: `from <= taken_at <= to` 양끝 포함(closed interval). 테스트 케이스 D-04/D-05 와 일치하며, 사용 예시의 출력도 `[from, to]` 로 표기한다.
14. **Retry 정책**: 일시 네트워크 오류에 대해 초기 호출 포함 최대 **3회 시도**. 실패 간 대기는 **1초, 2초**(고정 지수 백오프). 더 이상 재시도하지 않고 오류 종료한다. 인스타그램 차단/속도 제한 응답(결정 #11)은 재시도 대상이 아니며 즉시 종료한다. 대기를 수행하는 `sleep` 호출은 의존성 주입으로 교체 가능하게 하여 테스트에서 호출 횟수와 인자를 검증한다.

## 사용 예시

위 결정 사항을 반영한 호출 예시.

### 기본 호출 (모든 필수 인자)

```bash
./tools.py instagram-photo-collector \
  --account jormal \
  --from 2026-01-01T00:00:00Z \
  --to   2026-05-01T00:00:00Z \
  --out  ~/Pictures/insta/jormal-2026q1
```

### 품질 지정 + 타임존이 있는 로컬 시각

```bash
./tools.py instagram-photo-collector \
  --account jormal \
  --from 2026-01-01T00:00:00+09:00 \
  --to   2026-05-01T00:00:00+09:00 \
  --out  ./out \
  --quality low
```

### 자격 증명 사전 주입 (`.env` 파일)

```bash
# 1) 최초 1회: 템플릿 복사 후 값 채우기
cp tools/instagram-photo-collector/.env.example \
   tools/instagram-photo-collector/.env
$EDITOR tools/instagram-photo-collector/.env   # IG_USERNAME, IG_PASSWORD 입력

# 2) 실행 (cwd 무관, 도구 디렉터리의 .env 를 자동 로드)
./tools.py instagram-photo-collector \
  --account jormal \
  --from 2026-01-01T00:00:00Z \
  --to   2026-05-01T00:00:00Z \
  --out  ./out
```

`.env.example` 예시 내용:

```dotenv
# Instagram credentials used by tools/instagram-photo-collector.
# Copy this file to `.env` in the same directory and fill in the values.
# `.env` is gitignored; do not commit real credentials.

IG_USERNAME=
IG_PASSWORD=
```

### 도움말 및 디스패처 목록

```bash
./tools.py                                  # 등록된 도구 목록
./tools.py instagram-photo-collector --help # 도구 사용법
```

### 기대 결과 파일 구조

```text
~/Pictures/insta/jormal-2026q1/
├── 20260103T091245Z_C1aBcDeFgHi_00.jpg  # 단일 사진
├── 20260117T223010Z_C2jKlMnOpQr_00.jpg  # 카루셀 1번째
├── 20260117T223010Z_C2jKlMnOpQr_01.jpg  # 같은 카루셀 2번째
└── 20260420T140000Z_C3sTuVwXyZa_00.jpg
```

사전식 정렬이 곧 게시 시각 정렬과 동일하다.

### 기대 표준 출력 (예시)

```text
account=jormal range=[2026-01-01T00:00:00Z, 2026-05-01T00:00:00Z] quality=original
fetched 12 posts in range
saved   18 photos
skipped  3 photos (already on disk)
skipped  2 videos
done in 14.2s
```

## 테스트 계획

테스트는 `tools/instagram-photo-collector/tests/` 에 작성하고 `pytest` 로 실행한다. 인스타그램 API 실호출은 단위 테스트에서 금지하며, `instagrapi.Client` 를 mock 한다. 통합 테스트는 별도 마커(`@pytest.mark.integration`)로 분리해 기본 실행에서 제외.

### 테스트 케이스

#### 1. CLI 인자 파싱 및 검증

| ID    | 케이스                                     | 기대 동작                                            |
| ----- | ------------------------------------------ | ---------------------------------------------------- |
| A-01  | 모든 필수 인자 정상 제공                  | 정상 진행, 종료 코드 0                              |
| A-02  | `--account` 누락                           | argparse 에러, 오류 종료                       |
| A-03  | `--from` 누락                              | argparse 에러                                        |
| A-04  | `--to` 누락                                | argparse 에러                                        |
| A-05  | `--out` 누락                               | argparse 에러                                        |
| A-06  | `--from` 이 `--to` 보다 큼                 | 명시적 오류 메시지, 오류 종료                       |
| A-07  | `--from` 의 ISO 8601 포맷 불량             | 오류 메시지에 허용 형식 안내                        |
| A-08  | `--from`/`--to` 에 타임존 누락             | 오류 (로컬 추측 금지)                               |
| A-09  | `--out` 디렉터리가 존재하지 않음           | 오류, 자동 생성 안 함                               |
| A-10  | `--out` 가 파일 경로(디렉터리 아님)        | 오류                                                 |
| A-11  | `--out` 쓰기 권한 없음                     | 오류                                                 |
| A-12  | `--quality` 비허용 값(예: `high`)         | argparse choices 에러                               |
| A-13  | `--quality` 미지정                         | 기본값 `original` 적용                              |
| A-14  | `--account` 가 빈 문자열                   | 오류                                                 |

#### 2. 인증

| ID    | 케이스                                     | 기대 동작                                            |
| ----- | ------------------------------------------ | ---------------------------------------------------- |
| B-01  | `.env` 파일도, 동명 셸 환경 변수도 없음    | 명시적 오류 메시지 (`.env` 위치와 필요 키 안내)    |
| B-02  | `.env` 파일이 존재하지만 필수 키 누락/공란 | 명시적 오류 메시지 (누락 키 명시)                  |
| B-03  | `.env` 가 비공개 권한이 아님 (예: 0644)    | 경고 로그 출력 후 진행 (강제 종료 안 함)           |
| B-04  | 셸 환경 변수가 `.env` 값보다 우선          | 환경 변수 값으로 로그인                            |
| B-05  | 캐시된 세션 존재 시                        | 재로그인 없이 진행                                  |
| B-06  | 캐시된 세션 만료                           | 재로그인 시도 후 새 세션 저장                       |
| B-07  | 로그인 실패(잘못된 자격 증명)              | 인증 오류 메시지, 오류 종료                         |
| B-08  | 2FA 챌린지 발생                            | 명시적 오류(2FA 미지원 안내), 오류 종료             |

#### 3. 대상 계정 조회

| ID    | 케이스                                     | 기대 동작                                            |
| ----- | ------------------------------------------ | ---------------------------------------------------- |
| C-01  | 존재하지 않는 계정                         | "계정을 찾을 수 없음" 오류                          |
| C-02  | 비공개 계정 + 팔로우 안 됨                 | "접근 권한 없음" 오류                               |
| C-03  | 비공개 계정 + 팔로우 됨                    | 정상 진행                                            |
| C-04  | 공개 계정                                   | 정상 진행                                            |

#### 4. 기간 필터링 및 페이지네이션

| ID    | 케이스                                     | 기대 동작                                            |
| ----- | ------------------------------------------ | ---------------------------------------------------- |
| D-01  | 기간 내 게시물 0개                         | 정상 종료, "0건 저장" 로그                          |
| D-02  | 기간 내 게시물 1개                         | 1건 저장                                            |
| D-03  | 기간 내 게시물 N개(페이지네이션 경계)      | 모두 저장, 중복 없음                                |
| D-04  | 기간 경계값(from == 게시 시각)             | 포함 (`from <= post_time <= to`)                    |
| D-05  | 기간 경계값(to == 게시 시각)               | 포함                                                 |
| D-06  | 현재 페이지에 `from` 보다 오래된 게시물이 등장 | 해당 페이지 처리 후 iterator 가 조기 종료하여 다음 페이지 API 호출이 발생하지 않음 (mock 호출 카운트로 검증) |

#### 5. 게시물 타입별 처리

| ID    | 케이스                                     | 기대 동작                                            |
| ----- | ------------------------------------------ | ---------------------------------------------------- |
| E-01  | 단일 사진 게시물                           | 1개 파일 저장, 파일명 index `00`                    |
| E-02  | 카루셀(사진 N장)                           | N개 파일 저장, 인덱스 `00`..`(N-1)`                 |
| E-03  | 비디오 게시물                              | 건너뜀, 카운터 증가                                  |
| E-04  | 카루셀(사진 + 비디오 혼합)                 | 사진만 저장, 비디오는 건너뜀                        |
| E-05  | 게시물이 보관/삭제됨                       | 경고 로그 후 진행 계속                               |
| E-06  | 카루셀 응답의 `resources` 만으로 사진 URL 확보 | 추가 `media_info` 호출 없이 저장 후보 생성        |

#### 6. 파일명 및 저장

| ID    | 케이스                                     | 기대 동작                                            |
| ----- | ------------------------------------------ | ---------------------------------------------------- |
| F-01  | 파일명이 `YYYYMMDDTHHMMSSZ_<sc>_<ii>.<ext>` 형식 | 정규식 일치                                    |
| F-02  | 파일명 사전식 정렬 == 게시 시각 정렬       | 정렬 결과 동일                                       |
| F-03  | 동일 파일이 이미 존재                      | 건너뜀, "skipped" 카운터 증가, 덮어쓰지 않음        |
| F-04  | 디스크 풀                                   | 명시적 오류 후 오류 종료                            |
| F-05  | 파일명 충돌(동일 shortcode + index)        | 결정론적으로 같은 이름 → F-03 으로 처리             |
| F-06  | 확장자 추론: jpeg/heic 등                   | URL/Content-Type 기반으로 결정                      |
| F-07  | CDN 이미지 URL 다운로드                     | 0바이트가 아닌 파일 저장, 실패 시 요약 로그         |

#### 7. 품질 옵션

| ID    | 케이스                                     | 기대 동작                                            |
| ----- | ------------------------------------------ | ---------------------------------------------------- |
| G-01  | `--quality original`                       | 버전 리스트 중 `width * height` 가 최대인 URL 선택   |
| G-02  | `--quality low`                            | 버전 리스트 중 `width * height` 가 최소인 URL 선택   |
| G-03  | 버전 리스트가 단일 항목                    | `original` 과 `low` 모두 같은 URL 선택                |

#### 8. 에러/회복

| ID    | 케이스                                     | 기대 동작                                            |
| ----- | ------------------------------------------ | ---------------------------------------------------- |
| H-01  | 첫 시도 네트워크 오류, 2번째 시도 성공     | 주입된 `sleep` 이 `1` 로 정확히 1회 호출되고 결과 성공 반환 |
| H-02  | 3회 시도 모두 네트워크 오류                | 주입된 `sleep` 이 `1`, `2` 순서로 정확히 2회 호출된 뒤 오류 종료 |
| H-03  | 인스타그램 차단/속도 제한 응답             | 즉시 중단, 명확한 오류 메시지                       |
| H-04  | 부분 실패(N개 중 일부)                     | 성공분 보존, 실패 요약 로그, 오류 종료              |
| H-05  | `instagrapi` 내부 GraphQL 조회가 실패 후 fallback 성공 | 최종 성공이면 CLI 에 traceback 을 노출하지 않음 |
| H-06  | `media_info` public GraphQL 401 또는 알 수 없는 typename | 필수 경로에서 `media_info` 의존을 피하고 명확히 처리 |

#### 9. 디스패처 통합

| ID    | 케이스                                     | 기대 동작                                            |
| ----- | ------------------------------------------ | ---------------------------------------------------- |
| I-01  | `./tools.py` 호출 시 도구 목록에 표시      | `instagram-photo-collector` 가 목록에 나타남        |
| I-02  | `./tools.py instagram-photo-collector --help` | argparse 도움말이 정상 출력                       |

### 구현 전 예상 실패

TDD 원칙에 따라, 위 케이스를 먼저 작성하면 다음과 같이 실패해야 한다.

- 도구 패키지 자체가 없으므로 `pytest` 실행 시 `ModuleNotFoundError: tools.instagram-photo-collector` 또는 import 단계에서 실패.
- CLI 케이스(A-군): entry point 가 없으므로 모두 실패.
- 인증·조회·필터·저장 케이스(B–G): 비즈니스 로직 미구현으로 NotImplementedError 또는 AttributeError.
- 디스패처 통합 케이스(I-군): `pyproject.toml` 부재로 디스패처가 도구를 검출하지 못해 실패.

### 검증 기준

- 위 케이스 표의 56개 항목이 모두 단위 테스트로 작성되고 통과. 파라미터화(`pytest.mark.parametrize`)로 실제 실행 단위 수가 늘어나는 것은 허용하되, 통과 목표는 케이스 ID 단위로 본다(같은 ID 의 모든 파라미터가 통과해야 그 ID 가 통과).
- 단위 테스트는 외부 네트워크/실제 인스타그램 호출 없이 1초 이내 전체 실행.
- 도구 자체 dev 환경의 ruff 로 다음 두 명령이 모두 통과: `uv run --project tools/instagram-photo-collector --group dev ruff check tools/instagram-photo-collector` 와 `uv run --project tools/instagram-photo-collector --group dev ruff format --check tools/instagram-photo-collector`.
- `./tools.py instagram-photo-collector --help` 가 도구 사용법을 정상 출력.
- 수동 통합 검증(개발자 본인 계정으로 1회): 임의 기간을 지정해 카루셀 1건 이상을 포함하는 결과를 받고, 기대 사진 수만큼 실제 파일이 저장되며, 파일명이 명세대로 생성되고 사전식 정렬이 시간순과 일치함을 확인한다. 같은 명령을 한 번 더 실행하면 기존 파일을 덮어쓰지 않고 모두 `skipped` 로 집계되어야 한다. 성공 종료 시 stdout/stderr 에 라이브러리 내부 traceback 이 노출되지 않아야 한다.

## 구현 계획

본 티켓은 계획과 구현을 모두 담는다. 별도의 후속 티켓을 만들지 않는다. 구현은 아래 단계 순서대로 진행하며, 각 단계는 TDD 절차를 따른다: 해당 카테고리의 테스트를 먼저 작성해 실패시킨 뒤, 통과하도록 최소 구현을 추가한다. 각 단계의 완료는 그 단계가 다루는 테스트 케이스가 모두 통과하는 시점이다.

구현 중 결정 사항이나 테스트 케이스를 바꿔야 할 사유가 생기면 코드를 먼저 바꾸지 말고 사용자와 다시 합의한다. 후속 프로세스(별도 결정 티켓 등)는 본 티켓 범위 밖이다.

### 단계 개요

| Phase | 다루는 테스트 카테고리                | 핵심 산출물                                                  | 의존성        |
| ----- | ------------------------------------ | ------------------------------------------------------------ | ------------- |
| 1     | I (디스패처 통합 일부)               | 스캐폴드, `pyproject.toml`, 콘솔 스크립트 등록              | -             |
| 2     | A (CLI), I-02 (도움말)               | argparse 계층, 모든 입력 검증, 도메인 인터페이스            | Phase 1       |
| 3     | F (저장)                             | 파일명 생성, 멱등 저장, 확장자 결정                          | Phase 1       |
| 4     | G (품질)                             | 미디어 버전 선택기                                            | Phase 1       |
| 5     | B (인증)                             | `.env` 로더, 세션 관리, 권한 검사                            | Phase 1       |
| 6     | C (계정 조회)                        | `instagrapi` 어댑터의 사용자 조회                            | Phase 5       |
| 7     | D + E (기간·페이지네이션·게시물 타입) | 게시물 iterator, 기간 필터(양끝 포함), 카루셀/비디오 분기   | Phase 5, 6    |
| 8     | H (에러 회복)                        | 재시도·백오프, 부분 실패 보존, 차단 감지 시 즉시 종료        | Phase 7       |
| 9     | 통합(수동)                           | 실제 인스타그램 계정으로 데모 시나리오 재현                  | Phase 1–8     |

### Phase 1 — 스캐폴드

- 신규 파일/디렉터리
  - `tools/instagram-photo-collector/pyproject.toml` (PEP 621 + PEP 735 구조)
    - `[project]` 테이블의 키: `name = "instagram-photo-collector"`, `version = "0.1.0"`, `requires-python = ">=3.13"`, `dependencies = ["instagrapi==2.7.12", "python-dotenv>=1.0,<2", "requests>=2.32,<3"]`. `instagrapi==2.7.12` 는 사전 데모 검증 버전 고정. `requests` 는 다운로더에서 직접 사용 — `instagrapi` 의 transitive 에 기대지 않고 explicit 으로 선언.
    - `[project.scripts]` 테이블: `instagram-photo-collector = "instagram_photo_collector.__main__:main"` (디스패처 검출 컨벤션).
    - `[dependency-groups]` (PEP 735): `dev = ["pytest", "pytest-mock", "responses", "ruff"]`. `responses` 는 `requests` 기반 mock HTTP, `ruff` 는 도구별 독립 환경 원칙에 따라 본 도구 환경에 포함.
  - `tools/instagram-photo-collector/src/instagram_photo_collector/__init__.py`
  - `tools/instagram-photo-collector/src/instagram_photo_collector/__main__.py` (`NotImplementedError` 로 시작)
  - `tools/instagram-photo-collector/tests/__init__.py`
  - `tools/instagram-photo-collector/.env.example`
  - `tools/instagram-photo-collector/README.md` (도구 사용법 1쪽)
- 통과해야 하는 테스트: I-01 (`./tools.py` 목록에 표시).
- 완료 기준
  - `./tools.py` 출력에 `instagram-photo-collector` 등장.
  - `uv run --project tools/instagram-photo-collector instagram-photo-collector` 호출이 `NotImplementedError` 로 실패하지만 디스패처 자체는 정상 동작.
  - `uv run --project tools/instagram-photo-collector --group dev ruff check tools/instagram-photo-collector` 통과(도구 자체 dev 환경의 ruff 사용).

### Phase 2 — CLI 계층

- 다루는 테스트: A-01 ~ A-14, I-02.
- 작업
  - `cli.py` 에 `argparse` 기반 파서 구성, 결정 #3·#4 의 인자 정의.
  - ISO 8601 파싱(타임존 필수), `from < to`, `--out` 존재·쓰기 가능 검증, `--quality` choices.
  - 도메인 인터페이스 정의: `Collector` 프로토콜(또는 ABC) — `run(account, from_, to_, out_dir, quality)`. 본 단계에서는 stub 구현만.
- 완료 기준
  - A-군 모든 테스트 통과.
  - `./tools.py instagram-photo-collector --help` 가 사용법을 정상 출력.

### Phase 3 — 저장 계층

- 다루는 테스트: F-01 ~ F-07.
- 작업
  - `filename.py`: `(taken_at_utc, shortcode, index, ext) -> str` 순수 함수. 결정 #7 형식.
  - `storage.py`: 디스크 쓰기, 이미 존재하면 건너뜀(결정 #9), 디스크 풀·권한 오류 처리.
  - 확장자 결정 함수: `Content-Type` 우선, fallback 으로 URL 확장자(데모 검증의 구현 참고 사항 반영).
  - 다운로더(F-07): CDN URL 을 받아 임시 파일에 스트리밍 저장 후 최종 경로로 rename(원자성). 0바이트 또는 HTTP 비-2xx 응답은 실패로 처리.
- 완료 기준: F-군 모든 테스트 통과. 파일명·확장자 결정 함수는 순수 함수 단위 테스트로, 다운로더는 실제 네트워크 없이 mock HTTP(`responses`) + `tmp_path` 파일시스템 픽스처로 검증한다.

### Phase 4 — 품질 선택

- 다루는 테스트: G-01 ~ G-03.
- 작업
  - `quality.py`: 미디어 버전 리스트 → 요청 품질에 맞는 단일 URL 선택. 결정 #4 의 `{original, low}` 2단계. 비교 키는 `width * height` (픽셀 면적). 면적이 같으면 리스트 등장 순서를 유지(결정성 확보).
    - `original`: 면적이 최대인 항목.
    - `low`: 면적이 최소인 항목.
    - 단일 항목만 있으면 양쪽 모두 같은 URL.
- 완료 기준: G-군 모든 테스트 통과. 어댑터에서 분리된 순수 함수. 중간 품질 단계 확장은 본 티켓 범위 밖.

### Phase 5 — 인증

- 다루는 테스트: B-01 ~ B-08.
- 작업
  - `config.py`: `python-dotenv` 로 `.env` 로드(결정 #2). 셸 환경 변수 우선 정책.
  - `auth.py`: `instagrapi.Client` 로그인 + 세션 캐시(`~/.cache/instagram-photo-collector/session.json`, 권한 0600).
  - 2FA 챌린지 감지 시 명시적 오류(미지원).
  - `.env` 파일 권한이 0600 보다 느슨하면 경고만(B-03).
- 완료 기준: B-군 모든 테스트 통과(`instagrapi.Client` mock 기반). 통합 테스트는 `@pytest.mark.integration` 마커로 분리.

### Phase 6 — 계정 조회

- 다루는 테스트: C-01 ~ C-04.
- 작업
  - `client.py`: `instagrapi.Client` 를 감싸는 얇은 어댑터에 `lookup_user(username)` 추가.
  - 존재하지 않음 / 비공개 미팔로우 / 비공개 팔로우 / 공개 분기 처리.
- 완료 기준: C-군 모든 테스트 통과. 어댑터는 인증된 클라이언트를 주입받는다.

### Phase 7 — 기간·페이지네이션·게시물 타입

- 다루는 테스트: D-01 ~ D-06, E-01 ~ E-06.
- 작업
  - `pagination.py`: 페이지 단위 iterator. 집계형 `user_medias()` 대신 페이지 단위 API(`instagrapi==2.7.12` 의 `user_medias_paginated()` 또는 `user_medias_chunk()`)를 사용한다. 한 페이지를 끝까지 처리한 뒤, 그 페이지에서 `from` 보다 오래된 게시물이 하나라도 관찰되면 다음 페이지를 요청하지 않고 종료(경계 페이지는 여전히 페치된다는 점이 D-06 의 검증 포인트).
  - 기간 필터: 결정 #13 의 `from <= taken_at <= to` (양끝 포함).
  - 게시물 분류: 단일 사진 / 카루셀(사진+비디오 혼합 포함) / 단독 비디오. 결정 #6·#10 적용. 인덱스는 카루셀 원본 순서 유지(리스크 항목 정책).
  - 카루셀 사진 URL 추출(E-06): 페이지 단위 API 가 반환한 미디어의 `resources` 만을 사용해 다운로드 후보를 생성한다. `instagrapi==2.7.12` 의 `Resource` 는 `image_versions2` 없이 `thumbnail_url` 단일 URL 만 노출하므로, 카루셀 사진 항목의 품질 후보 리스트는 항상 길이 1 로 어댑터에 전달되고 결정 #4 의 normalization 에 따라 `original` 과 `low` 가 같은 URL 을 선택한다. 필수 경로에서 `media_info` 재호출에 의존하지 않는다(데모 검증 결과 근거).
  - 보관/삭제된 게시물 경고 후 진행.
- 완료 기준: D-군 + E-군 모든 테스트 통과. 어댑터 호출 횟수도 mock 으로 검증(D-06).

### Phase 8 — 에러 회복

- 다루는 테스트: H-01 ~ H-06.
- 작업
  - 다운로드/조회 단계에 retry 데코레이터: 결정 #14 에 따라 초기 호출 포함 최대 3회 시도, 실패 간 대기 `1`초·`2`초. `sleep` 은 모듈 상수가 아니라 주입 가능한 콜러블로 받아 테스트에서 fake 로 교체.
  - 인스타그램 차단/속도 제한 응답 감지 시 즉시 중단(결정 #11, 재시도 대상 아님).
  - 부분 실패 시 성공분은 보존하고 종료 시 요약 + 오류 종료.
  - `instagrapi` traceback 격리(H-05): 라이브러리가 내부적으로 GraphQL 경로 실패 후 fallback 으로 최종 성공한 경우, 중간 traceback 이 사용자 stderr 로 새지 않도록 로깅을 가로챈다.
  - `media_info` 의존 제거(H-06): public GraphQL 401 또는 알 수 없는 typename 으로 인한 실패가 필수 경로를 막지 않도록, Phase 7 에서 결정한 `resources` 기반 추출을 따른다. `media_info` 가 꼭 필요한 부수 경로(있다면)에서는 실패 시 명확한 단일 줄 오류 메시지로 종료.
- 완료 기준: H-군 모든 테스트 통과. 정상 케이스 회귀 없음.

### Phase 9 — 통합 검증

- 다루는 테스트: 검증 기준의 "수동 통합 검증" + `@pytest.mark.integration` 셋.
- 작업
  - 사전 데모 검증과 동일 시나리오를 실제 도구로 재현(카루셀 2건, 총 사진 7장).
  - 재실행 시 모두 `skipped` 로 집계되는지 확인(멱등성).
  - 결과는 본 티켓이 아닌 별도 검증 로그/PR 설명에 기록한다(티켓은 계획을 보존).
- 완료 기준: 사전 데모 검증과 동일한 파일 7개를 결정 #7 의 파일명 형식으로 받고, 재실행 결과가 변하지 않으며 stderr 에 라이브러리 내부 traceback 노출 없음.

### 리스크

- **인스타그램 정책/API 변동**: 비공식 라이브러리 의존이라 깨질 수 있다. 버전 고정 + 깨졌을 때의 fallback 없음(명시적 오류로 종료).
- **세션 도용 위험**: `session.json` 평문 저장. 사용자에게 파일 권한(0600) 설정 안내.
- **속도 제한 차단**: 짧은 기간에 많은 게시물을 가진 계정에서 차단 가능. 회피 시도 없이 즉시 종료가 안전.
- **2FA 미지원**: 2FA 활성 계정은 본 도구로 로그인 불가. 본 티켓 범위 밖.
- **카루셀의 사진/비디오 혼합**: 인덱스 부여 기준(원본 인덱스 유지 vs 사진만 재인덱싱)에 따라 동작이 달라짐. 본 티켓에서는 "원본 인덱스 유지" 로 결정(E-04).

## 위키 갱신 계획

본 도구 작업 과정에서 생산된 지식 중 재사용 가치가 있는 항목을 `docs/wiki/kb/` 에 정리한다. 본문은 한국어, 파일명은 kebab-case `.md`. 페이지를 생성·수정할 때마다 `docs/wiki/index.md` 와 `docs/wiki/log.md` 를 같은 패스에서 갱신한다(레포 위키 규칙). 본 티켓 자체와 사전 데모 검증 결과는 위키에서 링크하지 않는다 — 티켓·검증 로그는 시점성을 보존하는 frozen 문서이고, 위키는 현재 지식이라는 원칙 때문이다.

### 작성 대상

#### 엔티티 (`docs/wiki/kb/entities/`)

- `instagram-photo-collector.md` — 도구 개요, CLI 시그니처, 입출력 계약, 환경 변수, 세션 캐시 위치, 알려진 한계(2FA 미지원, 차단 시 즉시 종료). 코드 변경에 가장 자주 따라 갱신될 페이지.
- `instagrapi.md` — 외부 의존 라이브러리. 본 도구가 의존하는 메서드(`user_medias_paginated()` 또는 `user_medias_chunk()`, 로그인/세션 API), 사용하지 않는 메서드와 그 이유(`user_medias()` 의 집계형 반환은 조기 종료가 어려움, `media_info()` 는 public GraphQL 401 가능성), 관찰된 quirks (GraphQL 경로 실패 후 fallback traceback, `XDTGraphImage` typename 예외 등 사전 데모 검증의 관찰 사항), 버전 고정 정책.

#### 개념 (`docs/wiki/kb/concepts/`)

본 도구가 첫 사용자가 되는 재사용 가능한 패턴.

- `per-tool-env-credentials.md` — `tools/<name>/.env` 와 `.env.example` 패턴, 셸 환경 변수 우선 정책, 파일 권한 0600 권장.
- `iso8601-with-required-timezone.md` — 사용자 입력에 타임존 누락 금지, 내부 비교는 UTC.
- `closed-time-range-policy.md` — 기간 인자는 `[from, to]` 양끝 포함을 본 레포 기본으로 한다.
- `chronologically-sortable-filenames.md` — `{YYYYMMDDTHHMMSSZ}_<id>_<index>.<ext>` 패턴과 사전식 정렬 == 시간순 정렬이 성립하는 조건.
- `idempotent-file-writes.md` — 동일 경로 존재 시 건너뛰기, 부분 성공 보존, 사이즈·해시 비교 없음.

#### 결정 (`docs/wiki/kb/decisions/`)

본 티켓 결정 사항 중 다른 도구·후속 결정에서 참조될 가능성이 큰 항목을 날짜 스탬프와 함께 페이지로 분리. 결정의 *왜* 를 보존한다.

- `2026-05-27-instagrapi-as-instagram-client.md` — `instaloader` 등 대안 대비 `instagrapi` 채택 근거.
- `2026-05-27-shell-env-overrides-env-file.md` — 자격 증명 로딩 우선순위(셸 환경 변수 > `.env` 파일), CLI 인자 거부.
- `2026-05-27-closed-interval-for-time-range.md` — 양끝 포함 결정과 사용 예시 정렬.
- `2026-05-27-skip-videos-not-error.md` — 비디오는 건너뛰고 카운터만 남기는 정책.

### 작성 시점

| 시점         | 작성 페이지                                                                          |
| ------------ | ------------------------------------------------------------------------------------ |
| Phase 1 직후 | `entities/instagram-photo-collector.md` 골격(목적·CLI 시그니처)                     |
| Phase 5 직후 | `entities/instagrapi.md`, 결정 페이지 4종                                            |
| Phase 9 직후 | 개념 페이지 5종(이 시점이면 패턴이 코드로 확정됨), `entities/instagram-photo-collector.md` 의 한계·관찰 사항 보강 |

### 상호 링크

- 도구 엔티티 페이지는 위 모든 개념·결정 페이지를 인용한다.
- 개념 페이지는 첫 사용 예시로 도구 엔티티 페이지를 링크한다.
- 결정 페이지는 관련 개념·엔티티 페이지를 양방향으로 링크한다.

### 검증

- 모든 신규 `kb/` 페이지가 `index.md` 에 한 줄 요약과 함께 등재됐는지 확인.
- 페이지 생성/수정 시점마다 `log.md` 에 `## [YYYY-MM-DD] ingest | {title}` 항목이 추가됐는지 확인.
- 페이지에 `## Sources` 섹션이 있고, 본 도구 코드 위치(`tools/instagram-photo-collector/...`)와 외부 출처(라이브러리 문서 URL 등)가 모두 기재됐는지 확인.

## 사전 데모 검증 결과

2026-05-27 에 구현 전 방향성 검증을 위해 레포 구현 없이 `/private/tmp/ig-photo-collector/` 의 임시 스크립트로 `instagrapi==2.7.12` 를 실행했다. 민감정보는 env 파일로만 주입했고 문서에는 기록하지 않는다.

### 조건

- 로그인 계정: 2FA 없음.
- 대상 계정: 공개 계정.
- 기간: `2026-05-01T00:00:00Z` 이상 `2026-06-01T00:00:00Z` 이하.
- 기대값: 카루셀 2건, 각 4장/3장, 총 사진 7장.

### 결과

- 로그인 성공.
- 대상 계정 조회 성공.
- 최근 게시물 50건 조회 중 기간 내 게시물 2건 매칭.
- 매칭된 게시물 2건은 모두 카루셀이며 사진 수는 4장/3장.
- 사진 URL 7개를 확보했고 기대 사진 수 7장과 일치.
- 지정 출력 디렉터리에 파일 7개를 실제 저장했다.
- 저장 파일명은 `YYYYMMDDTHHMMSSZ_<shortcode>_<index>.jpg` 형식으로 생성됐다.

### 관찰 사항

- `user_medias` 호출은 최종적으로 성공했지만, `instagrapi` 내부에서 GraphQL 경로 처리 중 `video_versions is None` 예외가 발생한 뒤 fallback 으로 진행되는 traceback 이 stderr 에 출력됐다.
- `media_info` 호출도 최종적으로 성공했지만, public GraphQL 401 과 `XDTGraphImage` typename 처리 예외가 중간에 stderr 로 출력됐다.
- 카루셀 사진 URL 과 저장에 필요한 값은 `user_medias` 결과의 `resources` 에서 확보 가능했다. 따라서 구현에서는 필수 경로에서 `media_info` 호출 의존을 피하고, 라이브러리 내부 fallback traceback 이 사용자 CLI 출력에 노출되지 않도록 감싸는 테스트가 필요하다.

### 구현 참고 사항

- `user_medias` 는 기간 범위 조회 API 가 아니라 최근 게시물을 가져오는 API 이다. 구현에서는 고정 50건 조회에 의존하지 말고, 페이지네이션을 진행하면서 `from` 보다 오래된 게시물이 확인되면 중단하는 방식이 필요하다.
- 데모 스크립트는 종료 시각을 포함하는 조건(`from <= taken_at <= to`)으로 검증했다. 데모 시점에는 사용 예시 출력의 `[from, to)` 표기와 테스트 케이스 D-04/D-05 (`to == 게시 시각` 포함)의 불일치가 있었으나, 현재는 결정 #13 으로 `[from, to]` 양끝 포함이 확정됐고 사용 예시 출력도 동일하게 정렬됐다.
- 카루셀 저장 경로에서는 `media_info` 재조회가 필수는 아니다. `user_medias` 결과의 `taken_at`, `code`, `resources` 에서 파일명과 다운로드 URL 을 만들 수 있다.
- 이미지 확장자는 URL 경로보다 HTTP `Content-Type` 을 우선해 결정한다. 이번 데모 결과는 모두 `.jpg` 였지만, URL 구조만으로 확장자를 신뢰하지 않는다.
- 세션 파일은 재사용 가능했다. 구현에서는 `~/.cache/instagram-photo-collector/session.json` 저장 후 파일 권한을 `0600` 으로 설정한다.
- 이미지 CDN URL 은 실제 다운로드에 성공했지만 장기 보존용 식별자로 보기는 어렵다. URL 을 모아 두었다가 나중에 받는 구조보다, 게시물 조회 직후 바로 다운로드하는 흐름이 안전하다.
- 멱등성은 실제 구현 검증에서 같은 명령을 재실행해 확인한다. 첫 실행에서 저장된 7개 파일이 두 번째 실행에서는 모두 `skipped` 로 집계되어야 한다.
