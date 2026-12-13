# AGENTS.md

이 저장소에서 작업하는 AI 코딩 에이전트를 위한 안내.

| 문서 | 내용 |
|---|---|
| `docs/PRD.md` | 요구사항 (기준 문서). 이 파일과 어긋나면 PRD가 맞다 |

## 프로젝트

노래 파일을 올리면 보컬을 제거한 반주(MR)를 추출해 주는 개인용 웹서비스.
MR을 브라우저에서 미리 듣고, 키를 반음·한음 단위로 ±36반음(위아래 3옥타브)까지 바꿔 MP3 / WAV / FLAC으로 내려받는다.
사용자는 한 명이고 로그인은 없다. GPU 없이 컨테이너 하나로 뜬다.

현재 상태: 요구사항만 확정됐다. 코드는 아직 없다. 아래 폴더 구조와 명령은 계획이며, 구현하면서 실제와 다르게 되면 이 파일을 고친다.

## 기술 스택

- 백엔드: Python 3.12, FastAPI (Demucs·PyTorch 호환을 첫 단계에서 확인해 버전 확정)
- 보컬 분리: Demucs `htdemucs`(기본) / `htdemucs_ft`(최고), PyTorch **CPU 빌드**
- 키 변경: Rubber Band 명령줄 도구 (R3 엔진)
- 형식 변환: FFmpeg
- 저장: SQLite 파일 하나 + 파일 시스템 (`DATA_DIR`)
- 프런트엔드: React, TypeScript, Vite, Tailwind CSS
- 배포: 컨테이너 하나(서버가 빌드된 화면 파일도 제공), `docker compose up`

## 폴더 구조 (계획)

```
backend/app/
  main.py       앱 생성, 정적 화면 제공, /healthz
  config.py     환경 변수 읽기
  api/          라우터 (/api/v1): tracks(올리기·목록·삭제·여러 곡 삭제), renders(키 변환), files(재생·내려받기)
  jobs/         작업자 하나와 대기열, 진행률, 취소, 재시작 복구
  audio/        separate.py(Demucs), pitch.py(Rubber Band), convert.py(FFmpeg), probe.py(형식·길이 판별)
  store/        SQLite 접근, 파일 경로 규칙, 보관 기간 청소
backend/tests/
frontend/src/   화면 하나: 올리기, 곡 목록(선택 삭제), 플레이어, 키 조절, 내려받기
docs/
Dockerfile, docker-compose.yml, .env.example
```

## 처리 흐름

```
올리기 → 검증(FFmpeg로 형식·길이) → 대기열 → Demucs 2갈래 분리 → MR을 FLAC으로 저장
키 변경 요청(n반음) → 이미 만든 결과가 있으면 그대로 사용, 없으면 Rubber Band로 MR 원본에서 변환 → FLAC 저장
미리듣기·내려받기 → 해당 키의 FLAC에서 FFmpeg로 원하는 형식을 만들어 전송
```

## 지켜야 할 규칙

1. **미리듣기와 내려받기는 같은 변환 결과에서 나온다.** 브라우저에서 음높이를 바꾸는 방식(Web Audio 등)은 쓰지 않는다. 사용자가 정한 사항이다 (PRD F3).
2. **키 변환은 항상 키 0의 MR 원본에서 출발한다.** 이미 변환한 결과를 다시 변환하지 않는다. 음질 손상이 누적된다.
3. **키 범위는 -36 ~ +36의 정수 반음이다.** 서버에서도 검증한다. 화면 버튼은 ±1, ±2만 있다.
4. **키를 바꿔도 곡 길이와 빠르기는 바뀌지 않는다.**
5. **분리는 한 번에 한 곡만 실행한다.** CPU 전용이라 동시에 돌리면 모두 느려진다.
6. **GPU용 패키지를 넣지 않는다.** PyTorch는 CPU용 색인(`https://download.pytorch.org/whl/cpu`)에서 설치한다. 기본 색인으로 설치하면 이미지가 몇 GB 커진다.
7. **모델 파일은 이미지 빌드 때 받아 넣는다.** 실행 중에 인터넷에서 내려받지 않는다.
8. **올린 파일 이름을 저장 경로나 명령 인자로 쓰지 않는다.** 서버가 만든 ID로 저장하고, 원래 이름은 DB에만 두었다가 내려받을 때 붙인다. 한글 이름은 `Content-Disposition`의 `filename*=UTF-8''` 형식으로 보낸다.
9. **외부 도구(FFmpeg, Rubber Band, Demucs)는 인자 목록으로 실행한다.** 셸 문자열을 조립하지 않는다.
10. **재생용 응답은 Range 요청을 지원한다.** 없으면 브라우저에서 구간 이동이 안 된다.
11. **컨테이너 재시작에 견딘다.** 시작할 때 '진행 중'으로 남은 작업은 '실패(다시 시도 가능)'로 바꾼다. 임시 파일에 쓰고 끝나면 이름을 바꿔서, 반쯤 쓰인 파일이 완성본으로 보이지 않게 한다.
12. **삭제는 두 가지이고 같은 코드로 지운다.** 보관 기간(기본 7일)이 지난 곡의 자동 삭제와, 사용자가 곡을 골라(한 곡 또는 여러 곡) 바로 지우는 직접 삭제 (PRD F6). 어느 쪽이든 원곡·MR·키별 결과·내려받기용 파일·DB 기록을 함께 지운다. 진행 중인 작업이 있으면 먼저 취소하고 지운다.
13. **범위를 넓히지 않는다.** 로그인, 링크로 가져오기, 템포 변경, 악기별 분리, GPU 지원은 비목표다 (PRD 2절). 필요해 보이면 먼저 사용자에게 묻는다.
14. 화면 문구는 한국어로 쓴다.

## 설정 (환경 변수)

| 이름 | 기본값 | 뜻 |
|---|---|---|
| `PORT` | `8000` | 서비스 포트 |
| `DATA_DIR` | `/data` | 작업 파일·곡 목록 저장 위치 |
| `RETENTION_DAYS` | `7` | 자동 삭제까지의 보관 일수 |
| `MAX_UPLOAD_MB` | `200` | 최대 파일 크기 |
| `MAX_DURATION_MIN` | `20` | 최대 곡 길이 |
| `TORCH_THREADS` | `0` (자동) | 분리에 쓸 CPU 스레드 수 |

값을 추가하거나 바꾸면 이 표, `docs/PRD.md` 6절, `.env.example`을 함께 고친다.

## 명령 (계획, Windows 기준)

처음 한 번:

```
cd backend;  py -3.12 -m venv .venv;  .\.venv\Scripts\python.exe -m pip install -e ".[dev]"
cd frontend; npm install
```

| 할 일 | 위치 | 명령 |
|---|---|---|
| 백엔드 실행 | `backend/` | `.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload` |
| 백엔드 테스트 | `backend/` | `.\.venv\Scripts\python.exe -m pytest` |
| 백엔드 검사 | `backend/` | `.\.venv\Scripts\python.exe -m ruff check .` |
| 화면 개발 서버 | `frontend/` | `npm run dev` |
| 화면 빌드 | `frontend/` | `npm run build` |
| 컨테이너 실행 | 루트 | `docker compose up --build` |

로컬에서 백엔드를 직접 실행하려면 FFmpeg와 Rubber Band(`rubberband`)가 PATH에 있어야 한다. 없으면 컨테이너로 실행한다.

## 테스트

- 분리 테스트는 실제 모델을 돌리면 몇 분씩 걸린다. 평소 테스트에서는 분리 단계를 가짜로 바꾸고, 실제 모델을 쓰는 테스트는 표시(`@pytest.mark.slow`)해서 따로 돌린다.
- 키 변환과 형식 변환은 몇 초짜리 합성음(사인파)으로 실제 도구를 돌려 확인한다: 길이가 같은지, 음높이가 기대한 반음만큼 옮겨졌는지.
- 완료라고 말하기 전에 컨테이너를 실제로 띄워 올리기 → 분리 → 키 변경 → 내려받기를 한 번 끝까지 해 본다.

## 작업 방식

- 요구사항이 바뀌면 `docs/PRD.md`를 먼저 고치고 9절 결정 기록에 남긴다.
- PRD의 **[결정]** 항목은 사용자가 정한 것이다. 바꾸려면 사용자에게 묻는다. **[제안]** 항목은 근거가 있으면 바꾸고 기록한다.
- 파일을 바꾸면 묻지 않고 바로 커밋해서 `origin/main`에 푸시한다. 사용자가 정한 방식이다(2026-12-13). 한 가지 변경을 한 커밋으로 묶는다.
- `.env`, `data/`, 모델 파일, 음원 파일은 커밋하지 않는다.
