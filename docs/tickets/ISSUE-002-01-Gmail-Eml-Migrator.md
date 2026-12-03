# Gmail EML 이전 도구 도입

## 개요

### 목표

로컬에 저장된 EML 파일을 Gmail 계정으로 이전하는 CLI 도구를 추가한다. 원본의 날짜·본문·첨부·발신자·수신자를 보존하고, 계정에 이미 있는 메일과 중복되지 않게 합친다. 도구 이름은 `gmail-eml-migrator`로 한다(`tools/gmail-eml-migrator/`).

### 배경

- 메일 클라이언트에서 내보낸 EML 약 11,700개(4.9GB, 고유 메일 약 4,500건)를 Gmail Workspace 계정으로 옮기는 작업을 단일 스크립트로 수행했고, 최종 검증까지 통과했다.
- 그 계정에는 같은 메일 일부가 이미 IMAP(Thunderbird)으로 올라가 있었다. 이 메일들의 날짜가 Gmail 화면에서 업로드한 날로 보이는 문제가 있었다.
- 같은 작업을 다른 계정이나 다른 메일 묶음에 다시 쓸 수 있도록, 검증된 스크립트를 레포의 도구 구조에 맞춘 템플릿으로 정리한다.

### 영향 범위

- 신규 디렉터리: `tools/gmail-eml-migrator/` (`pyproject.toml`, `uv.lock`, 소스, 테스트, README)
- `tools.py` 디스패처: 신규 도구가 자동으로 검출되어야 하며, 디스패처 본체는 수정하지 않는다.
- 공유 라이브러리는 도입하지 않는다.
- 개인 데이터(메일, OAuth 파일, 상태 DB, 보고서)는 레포 밖의 작업 디렉터리에만 둔다.

### 비목표

- 사용자 지정 라벨 생성이나 원본 폴더 구조를 라벨로 옮기는 기능
- mbox 등 EML 이외 형식
- 메일 영구 삭제(`messages.delete`, `insert deleted=true`)
- Gmail 이외 메일 서비스
- 사람이 판단해야 하는 `REVIEW_*` 메일의 자동 처리

### 참고

- Gmail API `users.messages.insert`의 `internalDateSource` 기본값은 `receivedTime`이므로 `dateHeader`를 명시해야 한다.
- Gmail API 사용량 한도는 사용자당 분당 6,000 units다. 메서드별 비용은 insert 25, get 5(원문 판정용 조회는 60으로 보수적으로 계산), list 5, modify 5, trash 20이다.
- 레포 컨벤션: `CLAUDE.md`의 `Repository Layout` 섹션, `docs/commit-convention.md`

## 문제 정의

### 증상

- 메일 클라이언트의 가져오기 기능(IMAP 업로드)으로 옮긴 메일은 API의 `internalDate`가 원래 날짜여도 Gmail 화면과 검색에서는 업로드한 날로 보인다.
- 같은 메일을 다시 올리면 중복이 생긴다. Message-ID만으로 비교하면 바이트만 다른 같은 메일과 내용이 다른 메일을 구별할 수 없다.
- 5MB가 넘는 메일은 JSON `raw` 방식 업로드가 실패한다.
- 대량 작업 도중 중단되거나 쓰기 응답을 잃으면, 다시 실행할 때 중복이 생기거나 어디까지 했는지 알 수 없다.

### 근본 원인

- IMAP `APPEND`로 들어온 메일의 Gmail 표시·검색 날짜는 업로드 시각을 따른다. `internalDate`는 나중에 바꿀 수 없다.
- 기존 메일의 날짜와 `SENT` 라벨은 수정할 수 없다. 바로잡으려면 다시 삽입하고 옛 사본을 정리해야 한다.
- 쓰기 요청의 결과가 불확실한 경우(5xx, 네트워크 오류)는 무작정 재시도하면 중복이 생긴다.

### 제약 사항

- 원본 EML은 절대 수정하거나 삭제하지 않는다.
- 이번 이전과 무관한 Gmail 메일은 건드리지 않는다.
- `credentials.json`과 `token.json`의 내용은 출력하지 않는다. 레포가 공개되어 있으므로 개인 데이터가 레포에 들어가면 안 된다.
- 기본 실행은 Dry Run이어야 한다.

## 결정 사항

아래 항목은 이 티켓 시점의 결정 스냅샷이다.

1. **구조:** `tools/gmail-eml-migrator/src/gmail_eml_migrator/migrator.py` 하나에 로직을 둔다. 판단 로직(`make_plan`)은 순수 함수로, Gmail 접근은 `Gmail` 클래스로만 한다.
2. **의존성:** `google-api-python-client`, `google-auth`, `google-auth-httplib2`, `google-auth-oauthlib`, 그리고 표준 라이브러리만 쓴다. OAuth 범위는 `gmail.modify`다.
3. **작업 디렉터리:** `--workdir`는 필수 인자다. 그 아래에 `source/received`, `source/sent`, `credentials.json`, `token.json`, `state/migration.db`, `reports/`를 둔다. 디스패처를 레포 루트에서 실행해도 개인 데이터가 레포에 생기지 않게 기본값을 두지 않는다.
4. **메일함:** `received/**/*.eml`은 INBOX로, `sent/**/*.eml`은 SENT로 삽입한다. 하위 폴더 구조는 라벨로 옮기지 않는다. 양쪽에 같은 메일이 있으면 기본은 `REVIEW_BOTH_MAILBOXES`이고, `--both-to-sent`를 주면 SENT로 처리한다.
5. **동일성:** Message-ID와 내용 서명을 함께 쓴다. 내용 서명은 주요 헤더, Date 시각, MIME 각 부분의 타입·파일명·디코딩된 내용의 sha256으로 만든다. 전송 인코딩, CRLF, 헤더 줄바꿈 차이는 무시한다. Message-ID가 같은데 내용이 다르면 REVIEW로 남긴다.
6. **날짜:** `messages.insert` + `internalDateSource=dateHeader`로 삽입한다. Date가 없거나 해석할 수 없거나 시간대가 없거나 미래이면 `REVIEW_BAD_DATE`로 남기고, 임의의 날짜를 넣지 않는다.
7. **Date 보정:** Date의 시각 숫자는 읽히는데 시간대가 없거나 틀린 경우에만 보정한다. 15분 단위 시간대 후보 중 가장 최근 Received 시각과 5분 이내로 맞는 것이 정확히 하나일 때만 업로드 사본의 Date를 고치고, 원래 값은 `X-Original-Date`에 남긴다. 본문 바이트는 그대로 둔다.
8. **기존 사본 판정:**
   - 기존 사본이 정상으로 인정되려면 세 조건을 모두 만족해야 한다.
     - `internalDate`가 1초 이내로 맞는다.
     - 원래 날짜 ±2일로 제한한 검색에 잡힌다. 이 도구가 직접 삽입한 사본(`inserted` 테이블)은 검색 인덱스가 늦어도 인정한다.
     - sent 메일이면 SENT 라벨이 있다.
   - 정상 사본이 있으면 `EXISTING`이다. 라벨만 다르면 `FIX_LABELS`로 그 자리에서 고친다.
   - 정상 사본이 없으면 `REPAIR`로 다시 삽입한다. 이때 기존 사본의 UNREAD, STARRED, IMPORTANT, `CATEGORY_*`, 사용자 라벨을 이어받는다.
9. **라벨 규칙(`box_rules`):** 받은 메일은 INBOX가 필수이고, Gmail이 자동으로 붙인 SENT를 허용한다(From이 계정 주소인 경우). 보낸 메일은 SENT가 필수이고 INBOX는 허용하지 않는다.
10. **읽음 상태:** 새로 삽입하는 메일은 읽음 상태로 넣는다.
11. **휴지통·스팸:** 휴지통에만 사본이 있으면 `REVIEW_TRASHED`, SPAM·DRAFT에 있으면 `REVIEW_PROTECTED`로 남긴다.
12. **쓰기 안전:**
    - 기본은 Dry Run이다. `--apply`는 계정 주소를, `--trash-old`는 `TRASH`를 직접 입력해야 진행된다.
    - 옛 사본은 새 사본의 내용·날짜·라벨을 검증한 뒤에만 휴지통으로 옮긴다. `--trash-old`가 없으면 `OLD_RETAINED`로 남긴다.
    - `--apply` 실행 중 오류가 나면 그 자리에서 멈춘다.
13. **불확실한 쓰기:**
    - 429는 거부된 것이므로 다시 보낸다.
    - 5xx와 네트워크 오류는 `UncertainWriteError`로 분류한다. 삽입 전에 저널에 `INSERTING`과 history ID를 기록해 두고, history API로 실제 삽입 여부를 확인한 뒤에만 재시도한다.
    - 그 외 4xx는 쓰기가 적용되지 않은 것으로 보고 그대로 전파한다.
14. **상태와 재개:**
    - SQLite에 파일 색인(`files`), 쓰기 저널(`journal`), 직접 삽입한 ID(`inserted`), 계정 바인딩(`meta`)을 둔다.
    - 저널 상태는 `INSERTING → INSERTED → VERIFIED → OLD_RETAINED | DONE` 순서로 바뀐다.
    - 상태 DB는 처음 쓴 계정에 묶이고, flock으로 동시 실행을 막는다.
15. **`--recheck`:** 이미 완료된 메일 중 이 도구가 삽입하지 않은 사본을 유지한 경우를 다시 판정한다. 이전 실행에서 IMAP 사본을 정상으로 인정한 경우를 바로잡는 용도다.
16. **속도:** 초당 80 units로 요청 간격을 맞춘다. 업로드는 resumable `message/rfc822` 미디어 업로드로 한다(최대 150MB).
17. **검증 명령:** 읽기 전용 `verify`를 둔다. 완료된 저널 항목마다 사본 존재, 날짜(API와 표시 날짜), 라벨, 살아 있는 사본 수를 대조하고, 문제가 있으면 0이 아닌 종료 코드를 반환한다.

## 사용 예시

### 작업 디렉터리 준비

```text
~/mail-migration/
|-- credentials.json        # OAuth 클라이언트(데스크톱 앱), 권한 600
|-- source/
|   |-- received/**/*.eml
|   `-- sent/**/*.eml
```

### 권장 순서

```bash
W=~/mail-migration
./tools.py gmail-eml-migrator scan  --workdir $W
./tools.py gmail-eml-migrator stats --workdir $W
./tools.py gmail-eml-migrator run --workdir $W --box sent --both-to-sent                 # Dry Run
./tools.py gmail-eml-migrator run --workdir $W --box received --both-to-sent             # Dry Run
./tools.py gmail-eml-migrator run --workdir $W --box sent --both-to-sent --limit 10 --apply
./tools.py gmail-eml-migrator run --workdir $W --box sent --both-to-sent --apply
./tools.py gmail-eml-migrator run --workdir $W --box received --both-to-sent --apply
./tools.py gmail-eml-migrator verify --workdir $W
./tools.py gmail-eml-migrator run --workdir $W --box sent --both-to-sent --apply --trash-old
./tools.py gmail-eml-migrator run --workdir $W --box received --both-to-sent --apply --trash-old
```

### 기대 출력 (예시)

```text
Account: user@example.com
[1/375] NEW <abc@example.com>
[2/375] REPAIR_OLD_RETAINED <def@example.com>
...
Summary: {'NEW': 371, 'REPAIR_OLD_RETAINED': 4}
Report: ~/mail-migration/reports/20261203-103917-sent-apply.csv
```

## 테스트 계획

테스트는 `tests/test_migrator.py` 하나에 두고, Gmail은 메모리 안의 `FakeGmail`로 대체한다. `FakeGmail`은 다음을 흉내 낸다.

- `dateHeader` 삽입, Message-ID 검색, history
- 표시 날짜와 `internalDate`의 불일치
- 검색 인덱스 지연
- SENT 자동 부착
- 응답 유실·미반영 삽입 실패

### 테스트 케이스

#### A. 내용 서명 (`Fingerprint`)

- A-01 전송 인코딩과 줄바꿈 차이는 같은 메일로 판정한다.
- A-02 본문이나 첨부가 다르면 다른 메일로 판정한다.
- A-03 Date·Message-ID 이상과 해석 오류를 각각 `REVIEW_*`로 분류한다.

#### B. Date 보정 (`DateFix`)

- B-01 `-0800`으로 잘못 표기된 한국 시각을 Received로 `+0900`으로 보정하고, 원래 값을 `X-Original-Date`에 남긴다.
- B-02 `-0000`(시간대 미상)을 Received와 맞는 시간대로 보정한다.
- B-03 Received가 없거나 맞는 시간대가 없거나 둘 이상이면 보정하지 않는다.
- B-04 정상 Date는 절대 바꾸지 않는다.
- B-05 원본 바이트 그대로 Gmail에 올라간 사본도 같은 보정을 거쳐 같은 메일로 인식하고 REPAIR한다.

#### C. 색인 (`EndToEnd` 일부)

- C-01 같은 메일을 한 항목으로 묶고, 바뀌지 않은 파일은 다시 파싱하지 않는다.
- C-02 실행 후에도 원본 파일의 내용과 수정 시각이 그대로다.

#### D. Gmail 쓰기 오류 분류 (`WriteErrorClassification`)

- D-01 429는 다시 보낸다.
- D-02 5xx와 네트워크 오류는 `UncertainWriteError`가 된다.
- D-03 400은 그대로 전파한다.

#### E. 판정 (`PlanTests`)

- E-01 없는 메일은 `NEW`이고 읽음으로 넣는다.
- E-02 날짜·메일함이 맞으면 `EXISTING`이다.
- E-03 날짜가 틀리면 `REPAIR`이고 라벨을 이어받는다.
- E-04 INBOX에만 있는 보낸 메일은 SENT로 다시 넣는다.
- E-05 보관된 받은 메일에는 INBOX를 붙인다(`FIX_LABELS`).
- E-06 받은 메일에 Gmail이 붙인 SENT는 허용한다.
- E-07 표시 날짜가 틀린 사본은 정상이 아니다. 단, 이 도구가 넣은 사본은 인정한다.
- E-08 정상 사본이 여럿이면 하나만 남기고 나머지는 옛 사본으로 표시한다.
- E-09 내용 충돌, SPAM·DRAFT, 휴지통에만 있는 경우, 지원하지 않는 라벨은 REVIEW로 남긴다.

#### F. 실행 (`EndToEnd`)

- F-01 Dry Run은 아무것도 쓰지 않는다.
- F-02 `--apply`는 정확한 날짜로 한 번만 삽입하고, 다시 실행해도 같은 결과다.
- F-03 `--limit`을 지킨다.
- F-04 `--both-to-sent`이면 양쪽에 있는 메일을 SENT로 넣는다.
- F-05 `--trash-old`가 없으면 옛 사본을 남기고, 붙여서 다시 실행하면 정리한다.
- F-06 INBOX에 있던 보낸 메일을 SENT로 옮긴다.
- F-07 삽입 응답을 잃어도 중복이 생기지 않는다.
- F-08 반영되지 않은 삽입은 다시 시도한다.
- F-09 `INSERTING` 상태에서 중단되면 다음 실행에서 복구한다.
- F-10 검증이 실패하면 옛 사본을 건드리지 않고 멈춘다.
- F-11 SENT가 자동으로 붙은 받은 메일도 검증을 통과한다.
- F-12 표시 날짜가 틀린 IMAP 사본을 REPAIR한다.
- F-13 `--recheck`는 예전에 인정한 사본을 바로잡고, 이 도구가 넣은 사본은 다시 넣지 않는다.
- F-14 이전과 무관한 메일은 절대 건드리지 않는다.

#### G. 통합 (수동)

- G-01 `./tools.py` 목록에 `gmail-eml-migrator`가 보인다.
- G-02 `--workdir` 없이 실행하면 오류로 끝난다.
- G-03 샘플 EML로 `scan`과 `stats`가 동작한다.
- G-04 실제 계정에서 소량 `--apply` 후 메일 클라이언트로 날짜·메일함을 확인하고, `verify`가 통과한다.

### 구현 전 예상 실패

- 구현 전에는 `gmail_eml_migrator.migrator`가 없어 모든 자동 테스트가 import 단계에서 실패한다.
- 각 단계가 끝날 때마다 그 단계의 카테고리가 통과로 바뀐다. 실행 계층 전의 단계에서는 이후 단계의 함수를 쓰는 테스트가 계속 실패한다.

### 검증 기준

- `uv run --project tools/gmail-eml-migrator --group dev pytest`가 Python 3.13에서 모두 통과한다.
- `ruff check`와 `ruff format --check`가 통과한다.
- G-군 수동 확인을 마친다.

## 구현 계획

구현은 아래 단계 순서로 진행한다. 각 단계는 해당 카테고리의 테스트가 먼저 있는 상태에서 그 테스트가 통과하도록 구현을 추가한다. 테스트 스위트는 첫 커밋에 한꺼번에 추가한다.

### 단계 개요

| Phase | 테스트 카테고리 | 핵심 산출물 | 의존성 |
|---|---|---|---|
| 1 | G-01 | 스캐폴드, `pyproject.toml`, `uv.lock`, 콘솔 스크립트 등록, README | - |
| 2 | A, B | 내용 서명, Date 보정 | 1 |
| 3 | C | SQLite 상태 DB, 저널, 색인 | 2 |
| 4 | D | `Gmail` 래퍼: 속도 조절, 재시도, 쓰기 결과 분류 | 1 |
| 5 | E | `Plan`, `box_rules`, `make_plan` | 2 |
| 6 | F | 한 번만 삽입, 실행·검증·정리, 실행 루프 | 3, 4, 5 |
| 7 | (수동) | 읽기 전용 `verify` | 3, 4 |
| 8 | G-02, G-03 | CLI(`--workdir` 등), OAuth 연결 | 6, 7 |
| 9 | G-04 | 실제 계정 통합 확인 | 1–8 |

### Phase 1 — 스캐폴드

- `pyproject.toml`:
  - `name = "gmail-eml-migrator"`, `version = "0.1.0"`, `requires-python = ">=3.13"`
  - 결정 #2의 의존성
  - `[project.scripts] gmail-eml-migrator = "gmail_eml_migrator.__main__:main"`
  - `dev` 그룹에 `pytest`, `ruff`
- `__init__.py`, `__main__.py`(`NotImplementedError`로 시작), `uv.lock`
- `README.md`(도구 사용법). `pyproject.toml`의 `readme`가 참조하므로 패키지 빌드에 필요하다.
- 완료 기준: `./tools.py` 목록에 표시되고 패키지가 빌드된다.

### Phase 2 — 로컬 파싱

- `fingerprint`, `_fingerprint`, `fix_date`, `upload_bytes`를 만든다. 결정 #5–#7을 따른다.
- 완료 기준: A·B군이 통과한다.

### Phase 3 — 상태 DB와 색인

- `open_db`, `journal`, `set_journal`, `scan`, `load_messages`를 만든다.
- 바뀌지 않은 파일은 건너뛴다. `FP_VERSION`이 바뀌면 전체를 다시 파싱한다.
- 완료 기준: 색인 함수가 C군에서 요구하는 동작을 한다(테스트 통과는 Phase 6 이후).

### Phase 4 — Gmail 래퍼

- `Gmail` 클래스를 만든다(`search`, `get`, `insert`, `modify`, `trash`, `added_since`).
- 사용량 비용표와 초당 80 units 속도 조절, 결정 #13의 쓰기 결과 분류를 넣는다.
- 완료 기준: D군이 통과한다.

### Phase 5 — 판정

- `Plan`, `box_rules`, `make_plan`을 결정 #8–#11에 맞춰 순수 함수로 만든다.
- 완료 기준: E군이 통과한다.

### Phase 6 — 실행

- `find_inserted`, `insert_once`, `execute`, `migrate`를 만든다.
- 결정 #12–#15를 적용한다. 보고서는 CSV로 쓰고 진행 출력은 `[n/N] 결과 Message-ID` 형식으로 한다.
- 완료 기준: C·F군을 포함한 자동 테스트가 모두 통과한다.

### Phase 7 — 검증 명령

- `verify`를 만든다. 전체 메시지 목록과 metadata(5 units)를 읽고, 결정 #17에 따라 대조한다.
- 완료 기준: 실제 계정에서 문제 0건이 보고된다(Phase 9에서 확인).

### Phase 8 — CLI

- `main`을 만든다. 하위 명령은 `scan`, `stats`, `run`, `verify`다.
- `--workdir`(필수)와 경로 재정의 인자를 둔다. 확인 입력, 계정 바인딩, flock을 넣는다.
- `connect`는 OAuth 토큰을 권한 600으로 저장한다.
- `__main__.py`를 실제 진입점으로 바꾼다.
- 완료 기준: G-02·G-03이 통과하고, `ruff`가 통과한다.

### Phase 9 — 통합 확인

- 실제 계정에서 Dry Run, 소량 `--apply`, 전체 `--apply`, `verify`, `--trash-old`, `verify` 순으로 실행한다.

### 리스크

- **Gmail 동작 변경:** 표시 날짜 산정이나 SENT 자동 부착 같은 Gmail 내부 동작이 바뀌면 판정 규칙이 맞지 않을 수 있다. 그래서 `verify`로 실제 상태를 대조한다.
- **검색 인덱스 지연:** 방금 넣은 메일이 기간 검색에 잡히지 않을 수 있다. 이 도구가 넣은 ID는 `inserted` 테이블로 인정한다.
- **장시간 실행:** 원문 조회 비용 때문에 수천 건 Dry Run에 수십 분이 걸린다. 저널로 중단 후 재개할 수 있어야 한다.
- **history 만료:** 오래 중단된 `INSERTING` 항목은 history로 확인할 수 없다. 이 경우 자동으로 처리하지 않고 오류로 멈춘다.
