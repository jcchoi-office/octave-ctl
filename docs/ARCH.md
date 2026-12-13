# octave-ctl 설계

- 상태: v1.0 (구현과 맞춤, 2026-12-13)
- 작성일: 2026-12-13
- 기준 문서: `docs/PRD.md` v1.1. 이 문서와 PRD가 어긋나면 PRD가 맞다.
- 구현 전에 "확인 필요"로 두었던 항목은 모두 실제로 돌려 확인했다. 결과는 12절과 `docs/DECISIONS.md` 5절에 있다.

## 1. 한눈에 보기

컨테이너 하나 안에 서버 프로세스 하나가 돈다. 서버는 화면 파일 제공, API, 작업 실행을 모두 맡는다.
무거운 음원 처리는 서버가 외부 도구(Demucs, Rubber Band, FFmpeg)를 하위 프로세스로 실행해서 한다.
상태는 `/data` 볼륨의 SQLite 파일 하나와 곡별 폴더에 둔다.

```mermaid
flowchart LR
  B[브라우저<br/>React 화면]

  subgraph C["컨테이너 octave-ctl"]
    direction TB
    subgraph S["서버 프로세스 - FastAPI, uvicorn 워커 1개"]
      API[API 라우터<br/>/api/v1]
      ST[정적 화면 제공]
      W1[분리 작업자<br/>한 번에 1곡]
      W2[변환 작업자<br/>한 번에 1건]
      CL[청소기<br/>1시간마다]
    end
    D[Demucs<br/>하위 프로세스]
    R[Rubber Band<br/>하위 프로세스]
    F[FFmpeg / ffprobe<br/>하위 프로세스]
  end

  subgraph V["/data 볼륨"]
    DB[(app.db<br/>SQLite)]
    FS[tracks/곡ID/...<br/>음원 파일]
  end

  B -- HTTP --> API
  B -- HTTP --> ST
  API --> DB
  API --> FS
  W1 --> D
  W1 --> F
  W2 --> R
  W2 --> F
  W1 --> DB
  W2 --> DB
  D --> FS
  R --> FS
  F --> FS
  CL --> DB
  CL --> FS
```

## 2. 구성 요소

| 구성 요소 | 하는 일 | 비고 |
|---|---|---|
| 화면 (React) | 올리기, 곡 목록, 플레이어, 키 조절, 내려받기, 삭제 | 빌드 결과물을 서버가 제공한다 |
| API 라우터 | 요청 검증, DB 읽기·쓰기, 파일 전송(Range 지원) | 음원 처리를 직접 하지 않고 작업으로 넘긴다 |
| 분리 작업자 | 대기 중인 곡을 올린 순서대로 하나씩 Demucs로 분리 | 서버 시작 때 함께 뜨는 백그라운드 작업 |
| 변환 작업자 | 키 변환 요청을 하나씩 Rubber Band로 처리 | 분리와 따로 돈다 (아래 설명) |
| 청소기 | 보관 기간이 지난 곡 삭제 | 시작할 때 한 번, 이후 1시간마다 |
| 시작 복구 | 임시 파일, 주인 없는 폴더, 중단된 작업 정리 (4절의 표) | 서버가 뜰 때 한 번. 실행 중에는 `tmp/` 를 건드리지 않는다(진행 중인 작업이 쓰고 있다) |
| 저장소 계층 | SQLite 접근과 파일 경로 규칙을 한곳에 모음 | 경로를 직접 조립하는 코드는 여기에만 둔다 |
| 음원 도구 계층 | Demucs / Rubber Band / FFmpeg 실행, 진행률 읽기, 취소 | 인자 목록으로 실행, 셸을 거치지 않는다 |

### 작업자를 둘로 나눈 이유

분리는 3~20분, 키 변환은 30초 이내다. 대기열이 하나면 다른 곡을 분리하는 동안 이미 끝난 곡의 키를 바꿀 수 없다.
그래서 작업자를 둘 둔다. 각 작업자는 한 번에 한 건만 처리한다(PRD F2 "한 번에 한 곡만 분리"는 그대로 지킨다).
둘이 겹치면 분리가 조금 느려지지만, 변환이 짧아서 받아들일 만하다.

### 하위 프로세스로 실행하는 이유

- 취소가 단순하다. 프로세스를 끝내면 된다.
- 분리가 끝나면 모델이 쓰던 메모리(수 GB)가 통째로 돌아온다.
- 도구가 죽어도 서버는 살아 있다.

서버 프로세스(uvicorn 워커)는 반드시 **1개**로 띄운다. 작업자가 서버 안에 있어서, 워커가 여럿이면 같은 곡을 두 번 처리한다.

## 3. 처리 흐름

### 3.1 올리기와 분리

```mermaid
sequenceDiagram
  participant B as 브라우저
  participant A as API
  participant DB as SQLite
  participant W as 분리 작업자
  participant T as Demucs / FFmpeg

  B->>A: POST /tracks (파일 본문, 이름, 품질)
  A->>A: tmp/에 받으면서 크기 확인
  A->>T: ffprobe (형식, 길이)
  alt 형식·길이·크기 문제
    A-->>B: 4xx + 이유 (파일은 버림)
  else 통과
    A->>A: tracks/곡ID/source 로 이동
    A->>DB: 곡 기록 (상태: 대기)
    A-->>B: 201 곡 정보
  end
  loop 약 1초마다
    B->>A: GET /tracks
    A-->>B: 목록 + 상태 + 진행률
  end
  W->>DB: 가장 오래된 '대기' 곡을 '분리 중'으로
  W->>T: Demucs 2갈래 분리 (작업 폴더)
  T-->>W: 진행률 (표준 오류 출력)
  W->>DB: 진행률 갱신
  W->>T: FFmpeg: 반주 → mr.flac, 미리듣기용 mp3 2개
  W->>DB: 상태: 완료
```

분리 단계의 산출물 (한 곡당):
- `mr.flac` — 키 0의 MR 원본. 이후 모든 키 변환의 출발점
- `mr.mp3` — 키 0 MR의 미리듣기 겸 MP3 내려받기용
- `source.mp3` — 원곡/MR 비교 듣기용

보컬 트랙은 저장하지 않고 작업 폴더와 함께 지운다.

### 3.2 키 변경과 미리듣기

```mermaid
sequenceDiagram
  participant B as 브라우저
  participant A as API
  participant DB as SQLite
  participant W as 변환 작업자
  participant T as Rubber Band / FFmpeg

  Note over B: 키 버튼 입력. 마지막 입력 후 0.7초 대기
  B->>A: PUT /tracks/{id}/renders/{n}
  alt 이미 만들어 둔 키
    A-->>B: 200 상태: 완료
  else 처음 요청한 키
    A->>DB: 같은 곡의 다른 대기·진행 중 변환은 취소
    A->>DB: 변환 기록 (상태: 대기)
    A-->>B: 202 상태: 대기
    W->>T: Rubber Band: mr.flac → n반음 이동
    W->>T: FFmpeg: → renders/n.flac, renders/n.mp3
    W->>DB: 상태: 완료
    loop 약 1초마다
      B->>A: GET /tracks/{id}/renders/{n}
      A-->>B: 상태
    end
  end
  B->>A: GET /tracks/{id}/audio/{n}/preview (Range)
  A-->>B: renders/n.mp3
  Note over B: 듣던 위치에서 이어서 재생
```

- `n = 0` 은 변환이 없다. `mr.flac` / `mr.mp3` 를 그대로 쓴다.
- 변환은 언제나 `mr.flac`(키 0)에서 출발한다. +3에서 +4로 가도 +3 결과를 다시 변환하지 않는다.
- **같은 곡에서는 마지막 요청만 살린다.** 새 키를 요청하면 그 곡의 대기·진행 중인 다른 변환은 취소한다. 버튼을 연달아 눌러도 쓸모없는 변환이 쌓이지 않는다.
- 변환 결과에 미리듣기용 MP3를 함께 만들어 두므로, 완료 즉시 재생할 수 있다.

### 3.3 내려받기

| 형식 | 보내는 파일 | 만드는 시점 |
|---|---|---|
| FLAC | `mr.flac` 또는 `renders/n.flac` | 분리·변환 때 이미 있음 |
| MP3 | `mr.mp3` 또는 `renders/n.mp3` | 분리·변환 때 이미 있음 (미리듣기와 같은 파일) |
| WAV | `exports/n.wav` | 처음 요청할 때 FLAC에서 만들어 저장 |

MP3는 미리 들은 파일을 그대로 보낸다. FLAC과 WAV는 같은 변환 결과의 무손실 판이다.
이렇게 해서 "들어본 소리와 내려받은 파일이 같다"(PRD 2절)를 지킨다.

응답 머리말: `Content-Disposition: attachment; filename*=UTF-8''<원본이름>_MR[_+n].<확장자>`.

### 3.4 삭제

직접 삭제와 자동 삭제는 같은 함수 하나를 부른다. 순서:

1. 그 곡의 진행 중인 분리·변환을 취소하고 하위 프로세스가 끝날 때까지 기다린다.
2. DB에서 곡 기록을 지운다(변환 기록도 함께). 이 시점부터 목록·재생·내려받기에서 사라진다.
3. `tracks/곡ID/` 를 `tmp/trash-곡ID/` 로 이름을 바꾼 뒤 지운다.

2와 3 사이에 서버가 죽어도, 다음 시작 때 복구 단계가 `tmp/` 와 DB에 없는 곡 폴더를 지운다.
여러 곡 삭제는 곡마다 위 순서를 반복하고, 곡별 성공·실패를 돌려준다.

## 4. 상태

### 곡

```mermaid
stateDiagram-v2
  state "대기 (queued)" as queued
  state "분리 중 (separating)" as separating
  state "완료 (ready)" as ready
  state "실패 (failed)" as failed
  state "취소됨 (canceled)" as canceled
  [*] --> queued : 올리기 통과
  queued --> separating : 작업자가 집음
  separating --> ready : 성공
  separating --> failed : 오류 또는 서버 재시작
  queued --> canceled : 사용자 취소
  separating --> canceled : 사용자 취소
  failed --> queued : 다시 시도
  canceled --> queued : 다시 시도
  ready --> [*] : 삭제
```

어느 상태에서든 삭제할 수 있다(그림에서는 생략).

### 키 변환

`대기 → 변환 중 → 완료 / 실패`. 취소된 변환은 기록을 지운다(다시 요청하면 새로 만든다).

### 서버가 다시 시작됐을 때

| 남아 있던 것 | 처리 |
|---|---|
| '분리 중' 곡 | '실패'로 바꾸고 "서버가 다시 시작되어 중단됨" 이유를 남긴다. 다시 시도 가능 (PRD 5절) |
| '대기' 곡 | 그대로 둔다. 작업자가 순서대로 처리한다 |
| '대기'·'변환 중' 키 변환 | 기록을 지운다. 사용자가 다시 요청하면 만든다 |
| `tmp/` 안의 모든 것 | 지운다 |
| DB에 없는 `tracks/곡ID/` 폴더 | 지운다 |
| 기록은 '완료'인데 파일이 없는 곡·변환 | 곡은 '실패'로, 변환은 기록 삭제 |

## 5. 데이터 관리

### 5.1 원칙

1. **DB가 기준이다.** 파일이 있어도 DB에 '완료'로 기록되지 않았으면 없는 것으로 본다.
2. **완성본만 제자리에 둔다.** 모든 산출물은 `tmp/` 에서 만들고, 끝나면 이름 바꾸기로 옮긴 뒤 DB를 갱신한다. `tmp/` 와 `tracks/` 는 같은 볼륨에 있어야 이름 바꾸기가 한 번에 끝난다.
3. **사용자가 준 이름은 경로에 쓰지 않는다.** 폴더와 파일 이름은 서버가 만든 ID와 정해진 이름뿐이다. 원래 파일 이름은 DB에만 둔다.
4. **한 곡의 모든 것은 한 폴더에 있다.** 삭제는 폴더 하나와 DB 기록 하나를 지우는 일이다.
5. **키 0의 MR이 유일한 원본이다.** 나머지(키별 결과, MP3, WAV)는 모두 여기서 다시 만들 수 있다.

### 5.2 폴더 구조

```
/data
├── app.db                  곡 목록과 작업 상태 (SQLite, WAL 모드)
├── tracks/
│   └── <곡ID>/
│       ├── source          올린 원본 그대로 (확장자 없이 저장)
│       ├── source.mp3      비교 듣기용
│       ├── mr.flac         키 0 MR 원본
│       ├── mr.mp3          키 0 미리듣기 / MP3 내려받기
│       ├── renders/
│       │   ├── +3.flac     키별 변환 결과 (이름은 부호 붙인 반음 수)
│       │   ├── +3.mp3
│       │   └── -12.flac ...
│       └── exports/
│           └── +3.wav      요청이 있을 때만 만든 WAV
└── tmp/                    올리는 중인 파일, 작업 폴더, 지우는 중인 폴더
```

- 곡ID: 서버가 만든 무작위 값(UUID4, 16진수 32자).
- 음원 규격: 44.1kHz, 스테레오, 16bit. MP3는 320kbps.

### 5.3 DB

```sql
CREATE TABLE tracks (
  id            TEXT PRIMARY KEY,
  original_name TEXT NOT NULL,          -- 화면 표시와 내려받는 파일 이름에만 사용
  size_bytes    INTEGER NOT NULL,
  duration_sec  REAL NOT NULL,
  quality       TEXT NOT NULL,          -- 'standard'(htdemucs) | 'best'(htdemucs_ft)
  status        TEXT NOT NULL,          -- queued | separating | ready | failed | canceled
  progress      REAL NOT NULL DEFAULT 0, -- 0.0 ~ 1.0
  error         TEXT,                   -- 실패 이유 (사용자에게 보여줄 문장)
  created_at    TEXT NOT NULL,          -- UTC, ISO 8601
  updated_at    TEXT NOT NULL
);

CREATE TABLE renders (
  track_id   TEXT NOT NULL REFERENCES tracks(id) ON DELETE CASCADE,
  semitones  INTEGER NOT NULL CHECK (semitones BETWEEN -36 AND 36 AND semitones <> 0),
  status     TEXT NOT NULL,             -- queued | rendering | ready | failed
  error      TEXT,
  created_at TEXT NOT NULL,
  PRIMARY KEY (track_id, semitones)
);
```

- 대기열은 따로 두지 않는다. `status = 'queued'` 인 행을 `created_at` 순으로 읽는 것이 대기열이다. 재시작해도 순서가 남는다.
- 삭제 예정 시각은 저장하지 않는다. `created_at + RETENTION_DAYS` 로 그때그때 계산한다. 설정을 바꾸면 기존 곡에도 바로 적용된다.
- WAV 내보내기는 DB에 기록하지 않는다. 파일이 있으면 쓰고 없으면 만든다(`tmp/` 에서 만들어 옮기므로 반쪽 파일은 보이지 않는다).
- 스키마 변경은 번호 붙인 SQL 파일로 관리한다.

### 5.4 보관과 삭제

- 자동 삭제: 청소기가 `created_at + RETENTION_DAYS < 지금` 인 곡을 3.4절의 삭제 함수로 지운다. 대상이 분리 중이어도 지운다.
- 직접 삭제: 사용자가 고른 곡을 같은 함수로 바로 지운다.
- 지워지는 것: 원본, MR, 키별 결과, MP3, WAV, DB 기록. 남는 것 없음.

### 5.5 디스크 사용량 (4분짜리 곡 기준, 어림값)

| 항목 | 크기 |
|---|---|
| 원본 | 올린 그대로 (MP3 약 10MB, WAV 약 40MB) |
| `mr.flac` + `mr.mp3` + `source.mp3` | 약 45MB |
| 키 하나당 (`flac` + `mp3`) | 약 35MB |
| WAV 하나 | 약 40MB |
| 분리 중 작업 폴더 (끝나면 삭제) | 약 100MB |

키를 여러 개 만들어 보면 한 곡이 수백 MB가 될 수 있다(72개 모두 만들면 약 2.5GB). 7일 보관과 직접 삭제로 관리한다.
올리기 전에 볼륨 여유 공간을 확인해, 부족하면 받지 않고 이유를 알려준다.

## 6. API (`/api/v1`)

| 메서드 · 경로 | 하는 일 | 주요 응답 |
|---|---|---|
| `GET /healthz` | 상태 확인 (DB 열림, 볼륨 쓰기 가능) | 200 / 503 |
| `GET /config` | 화면에 필요한 설정 (크기·길이 제한, 보관 일수, 키 범위) | 200 |
| `POST /tracks?name=&quality=` | 올리기. 파일 내용을 요청 본문에 그대로 싣는다(multipart 아님) | 201 곡 / 400 형식 / 413 크기·길이 / 507 공간 부족 |
| `GET /tracks` | 곡 목록 (상태, 진행률, 삭제 예정 시각, 만들어 둔 키 목록) | 200 |
| `GET /tracks/{id}` | 곡 하나 | 200 / 404 |
| `POST /tracks/{id}/cancel` | 대기·분리 중 취소 | 200 / 409 |
| `POST /tracks/{id}/retry` | 실패·취소된 곡 다시 시도 | 200 / 409 |
| `DELETE /tracks/{id}` | 한 곡 바로 삭제 | 204 / 404 |
| `POST /tracks/delete` | 여러 곡 바로 삭제 (`{"ids": [...]}`) | 200 `{"results": [{"id", "deleted"}], "deleted": 개수}` |
| `PUT /tracks/{id}/renders/{n}` | 키 n 변환 요청 (이미 있으면 그대로) | 200 완료 / 202 대기 / 409 곡이 완료 아님 / 422 범위 밖 |
| `GET /tracks/{id}/renders/{n}` | 변환 상태 | 200 / 404 |
| `GET /tracks/{id}/audio/source/preview` | 원곡 미리듣기 (MP3, Range) | 200 / 206 |
| `GET /tracks/{id}/audio/{n}/preview` | 키 n MR 미리듣기 (MP3, Range) | 200 / 206 / 404 |
| `GET /tracks/{id}/audio/{n}/download?format=mp3\|wav\|flac` | 키 n MR 내려받기 | 200 첨부 / 404 |

- `n` 은 -36 ~ +36의 정수. `0` 은 원래 키.
- 올리기를 multipart 로 하지 않는 이유: 본문을 그대로 받으면 서버가 받는 도중에 크기를 세어 제한을 넘는 순간 끊을 수 있다. multipart 는 틀이 파일 전체를 임시 폴더에 먼저 받아 버린다.
- 오류 응답은 `{"code": "...", "message": "사용자에게 보여줄 한국어 문장"}` 한 가지 형식으로 통일한다.
- 진행 상황은 화면이 주기적으로 조회한다. 진행 중인 작업이 있으면 약 1초, 없으면 느리게(예: 15초) 또는 멈춘다.

## 7. 화면

한 화면, 네 구역: 올리기 / 곡 목록 / 플레이어·키 조절 / 내려받기 (배치는 PRD 3절 그림).

- 플레이어는 `<audio>` 요소 하나를 쓴다. 원곡↔MR 전환과 키 변경은 주소(`src`)를 바꾸고 직전 재생 위치로 되돌린 뒤 이어서 재생한다.
- 키 버튼은 화면의 숫자를 즉시 바꾸고, 마지막 입력 0.7초 뒤에 변환을 요청한다. 변환이 끝날 때까지 "만드는 중"을 보이고, 그동안은 직전 키의 소리를 계속 재생한다.
- 브라우저에서 음높이를 바꾸는 처리는 하지 않는다.
- 삭제는 곡별 버튼과 체크박스 다중 선택. 지우기 전에 확인한다. 지금 듣던 곡을 지우면 플레이어를 닫는다.

## 8. 음원 도구 사용

| 단계 | 도구와 요지 |
|---|---|
| 판별 | `ffprobe` 로 음성 스트림 유무, 길이 확인. 확장자는 믿지 않는다 |
| 분리 | `python -m demucs -n <모델> --two-stems vocals -d cpu -o <작업 폴더> --filename "{stem}.{ext}" <source>` → `<작업 폴더>/<모델>/no_vocals.wav` |
| 키 변환 | `rubberband -q -3 -p <n> mr.flac <출력.wav>` (`-3` 은 R3 고음질 엔진, `-p` 는 반음 단위, 길이 유지). FLAC 을 바로 읽는다. 소리가 깨질 것 같으면 도구가 음량을 조금 낮춘다 |
| 형식 변환 | `ffmpeg` 로 WAV ↔ FLAC, MP3(libmp3lame 320k) |

- 진행률: Demucs는 표준 오류 출력의 진행 표시(`처리한 초/전체 초 [`)를 읽는다. `htdemucs_ft` 는 모델 4개를 차례로 돌려 막대가 네 번 나오므로 전체 기준으로 환산한다. 분리가 진행 막대의 92%까지, 나머지는 결과 파일 쓰기다.
- 스레드: `TORCH_THREADS` 가 0이 아니면 `OMP_NUM_THREADS` 등으로 하위 프로세스에 넘긴다.
- 메모리: 곡 길이에 따라 늘어난다(20분 곡 최고 품질 7.3GB). 지금은 구간 나눔 옵션을 쓰지 않는다. 메모리가 작은 장비에서는 `MAX_DURATION_MIN` 을 낮춘다.
- 취소: 하위 프로세스를 종료하고 작업 폴더를 지운다.

## 9. 컨테이너

```
tools    (python:3.12-slim)  apt: ffmpeg, rubberband-cli
                             pip: torch 2.5.1 + torchaudio 2.5.1 (CPU 색인), demucs 4.0.1
                             모델 2종을 빌드 중에 받아 /opt/models 에 넣음
dev      (tools 위에)        테스트 도구 추가. backend/ 를 /src 에 붙여 pytest 실행
web      (node:22-slim)      frontend 빌드 → dist/
runtime  (tools 위에, 기본)  pip: fastapi, uvicorn / backend/app 복사 / web 의 dist/ 를 /app/static 으로 복사
                             루트가 아닌 사용자(app), VOLUME /data, EXPOSE 8000
                             HEALTHCHECK → /healthz
                             CMD uvicorn app.main:create_app --factory --host 0.0.0.0 --port $PORT --workers 1
```

- `docker-compose.yml`: 서비스 하나, 이름 있는 볼륨 `octave-data:/data`, 포트 `${PORT:-8000}:8000`, 설정은 `.env` 에서 읽어 넘김, `restart: unless-stopped`.
- 실행 중에는 인터넷이 필요 없다.
- 이미지 크기 2.86GB (대부분 PyTorch와 모델).

## 10. 오류 처리

| 상황 | 동작 |
|---|---|
| 음원이 아닌 파일, 읽을 수 없는 파일 | 올리기 거절, 이유 표시, 파일 버림 |
| 크기·길이 초과 | 올리기 거절. 크기는 받는 도중에 끊는다 |
| 디스크 공간 부족 | 올리기 거절. 작업 중 부족해지면 그 작업을 실패 처리 |
| 분리·변환 도구가 0이 아닌 코드로 끝남 | 작업 실패. 사용자에게는 짧은 이유, 로그에는 도구 출력 끝부분 |
| 없는 곡·없는 키 요청 | 404 |
| 재생 중이던 곡이 지워짐 | 화면이 404를 받고 플레이어를 닫으며 알린다 |

로그는 표준 출력으로 낸다(컨테이너 로그로 확인). 음원 내용이나 원래 파일 이름은 로그에 남기지 않고 곡ID로 적는다.

## 11. 보안

- 로그인은 없다(PRD 3절). 내부망 사용을 전제로 한다.
- 올린 파일은 신뢰하지 않는다: 서버가 만든 경로에만 저장하고, 외부 도구에는 인자 목록으로 넘기고, 크기·길이를 제한한다.
- 경로 매개변수(`id`, `n`)는 형식을 검증한 뒤에만 경로로 바꾼다.
- 컨테이너는 루트가 아닌 사용자로 돌고, 쓰기는 `/data` 에만 한다.

## 12. 구현 전에 확인이 필요했던 항목

모두 닫았다. 측정값과 대안 검토는 `docs/DECISIONS.md` 4절·5절, 항목별 확인 결과는 `docs/VERIFY.md` 에 있다.

| # | 항목 | 결과 |
|---|---|---|
| A1 | Python 3.12에서 Demucs와 PyTorch CPU 빌드 | 동작. torch 2.5.1+cpu, demucs 4.0.1 |
| A2 | Demucs 진행 표시 읽기 | 읽을 수 있음. 8절 |
| A3 | 처리 시간 | 분리는 목표 안. 키 변환은 올리는 쪽이 느려 목표를 조정(PRD 5절) |
| A4 | 20분짜리 곡의 메모리 | 기본 5.0GB, 최고 7.3GB |
| A5 | Rubber Band 버전 | 3.3.0, R3 지원 |
| A6 | ±36반음 변환 | 오류 없음, 길이 유지, 음높이 오차 1센트 이내 |
| A7 | 원곡↔MR 전환 위치 | 어긋남 없음(10.3초 → 10.4초) |
| A8 | 이미지 크기 | 2.86GB |
