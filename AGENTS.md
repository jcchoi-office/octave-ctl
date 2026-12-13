# AGENTS.md

이 저장소에서 작업하는 AI 코딩 에이전트를 위한 안내.

| 문서 | 내용 |
|---|---|
| `docs/PRD.md` | 요구사항 (기준 문서). 이 파일과 어긋나면 PRD가 맞다 |
| `docs/ARCH.md` | 구성 요소, 처리 흐름, 데이터 관리 설계. API 목록과 DB 구조도 여기 있다 |
| `docs/TASKS.md` | 작업 목록, 순서, 완료 표시. 작업을 끝내면 여기에 표시한다 |
| `docs/DECISIONS.md` | 확정된 결정, 작성자가 정한 기본값, 사용자가 정해야 할 것, 사람이 확인할 것, 실측 기록 |
| `docs/VERIFY.md` | 요구사항별 확인 결과와 남은 일 |
| `README.md` | 실행 방법, 설정, 사양 (사용자용) |

## 프로젝트

노래 파일을 올리면 보컬을 제거한 반주(MR)를 추출해 주는 개인용 웹서비스.
MR을 브라우저에서 미리 듣고, 키를 반음·한음 단위로 ±36반음(위아래 3옥타브)까지 바꿔 MP3 / WAV / FLAC으로 내려받는다.
사용자는 한 명이고 로그인은 없다. GPU 없이 컨테이너 하나로 뜬다.

현재 상태 (2026-12-13): 구현과 확인이 끝났다. `docs/TASKS.md` 50개 중 49개 완료.
게시 (2026-12-13, 사용자 요청): 소개 페이지 <https://jcchoi-office.github.io/octave-ctl/> (`site/`), 공개 이미지 `ghcr.io/jcchoi-office/octave-ctl:latest`.
남은 것은 사람이 직접 해야 하는 확인이다(`docs/DECISIONS.md` 3-1절): Firefox 재생(M-01, T-709), 분리 음질(M-02), 키 변환 음질(M-03).

## 기술 스택

- 백엔드: Python 3.12 (컨테이너), FastAPI. 로컬 개발은 3.12 이상이면 된다
- 보컬 분리: Demucs 4.0.1 — `htdemucs`(기본) / `htdemucs_ft`(최고), PyTorch 2.5.1 **CPU 빌드**
- 키 변경: Rubber Band 3.3 명령줄 도구 (R3 엔진, `-3`)
- 형식 변환: FFmpeg 7
- 저장: SQLite 파일 하나 + 파일 시스템 (`DATA_DIR`)
- 프런트엔드: React 19, TypeScript, Vite, Tailwind CSS 4
- 배포: 컨테이너 하나(서버가 빌드된 화면 파일도 제공), `docker compose up`

## 폴더 구조

```
backend/app/
  main.py        create_app(): 앱 조립, 작업자 시작·종료, 화면 파일 제공. uvicorn 은 --factory 로 띄운다
  config.py      환경 변수 읽기와 검증 (Settings), 키 범위 상수
  context.py     요청 처리와 작업자가 함께 쓰는 것들 (설정, 경로, DB, 도구, 작업자)
  errors.py      오류 응답 한 가지 형식 {"code", "message"}, 한국어 문구
  api/           라우터 (/api/v1)
    system.py      /healthz, /config
    tracks.py      올리기, 목록, 취소, 다시 시도, 삭제(한 곡·여러 곡)
    renders.py     키 변환 요청과 상태 (같은 곡은 마지막 요청만 살림)
    files.py       미리듣기(Range), 내려받기, 내려받는 파일 이름
    serialize.py   응답 모양
  jobs/
    separation.py  분리 작업자 (한 번에 한 곡, 올린 순서)
    rendering.py   키 변환 작업자 (한 번에 한 건, 항상 키 0에서 출발)
    cleanup.py     삭제 함수 하나(delete_track)와 보관 기간 청소기
  audio/
    runner.py      외부 도구 실행 (인자 목록, 진행 줄 읽기, 취소 시 종료)
    probe.py       ffprobe 로 음원 판별과 길이
    convert.py     FFmpeg 로 FLAC / MP3 / WAV 만들기
    pitch.py       Rubber Band 키 변환
    separate.py    Demucs 실행과 진행률 읽기
    tools.py       위 기능을 묶은 AudioTools (테스트에서는 가짜로 바꾼다)
  store/
    db.py          SQLite 연결 하나, 번호 붙인 SQL 적용
    migrations/    001_init.sql ...
    paths.py       모든 파일 경로 규칙. 경로를 만드는 코드는 여기에만 둔다
    repo.py        곡·변환 기록 읽기·쓰기, 대기열
    recovery.py    시작할 때 데이터 폴더를 DB와 맞춤
backend/tests/   fakes.py(가짜 도구), conftest.py(공통 준비물), 기능별 test_*.py
frontend/src/
  api.ts         서버 호출 전부
  format.ts      시간·키·날짜 표기
  App.tsx        화면 조립, 목록 주기적 조회, 삭제 확인
  components/    Uploader, TrackList, Player(재생·키 조절·내려받기), ConfirmDialog
e2e/run.mjs      실제 화면을 브라우저로 끝까지 확인 (Playwright)
spike/measure.py 0단계 실측 스크립트
Dockerfile       tools → dev / web → runtime(기본)
docker-compose.yml, .env.example
```

## 처리 흐름

```
올리기(본문에 파일 그대로) → 크기 확인하며 tmp/ 에 저장 → ffprobe 판별·길이 → tracks/<곡ID>/source → 대기
분리 작업자 → Demucs 2갈래 → mr.flac, mr.mp3, source.mp3 를 tmp/ 에서 만들어 이름 바꾸기로 게시 → 완료
키 n 요청 → 있으면 그대로, 없으면 같은 곡의 다른 진행 중 변환을 취소하고 대기 → Rubber Band(mr.flac → n) → renders/n.flac, n.mp3
미리듣기 = MP3. 내려받기 MP3 = 같은 파일, FLAC = 변환 결과, WAV = 처음 요청 때 FLAC 에서 만들어 보관
삭제(직접·자동) = 작업 취소 → DB 기록 삭제 → 폴더 삭제
```

## 지켜야 할 규칙

1. **미리듣기와 내려받기는 같은 변환 결과에서 나온다.** 브라우저에서 음높이를 바꾸는 방식(Web Audio 등)은 쓰지 않는다. 사용자가 정한 사항이다 (PRD F3).
2. **키 변환은 항상 키 0의 MR 원본(`mr.flac`)에서 출발한다.** 이미 변환한 결과를 다시 변환하지 않는다. 음질 손상이 누적된다.
3. **키 범위는 -36 ~ +36의 정수 반음이다.** 서버에서도 검증한다. 화면 버튼은 ±1, ±2만 있다.
4. **키를 바꿔도 곡 길이와 빠르기는 바뀌지 않는다.**
5. **분리는 한 번에 한 곡만 실행한다.** 키 변환은 별도 작업자가 한 번에 한 건씩 처리한다. 서버 프로세스(uvicorn 워커)는 반드시 1개로 띄운다. 작업자가 서버 안에 있어서, 워커가 여럿이면 같은 곡을 두 번 처리한다.
6. **GPU용 패키지를 넣지 않는다.** PyTorch는 CPU용 색인(`https://download.pytorch.org/whl/cpu`)에서 먼저 설치하고, 그 뒤에 Demucs를 설치한다. 순서가 바뀌면 기본 색인의 CUDA 빌드가 들어와 이미지가 몇 GB 커진다.
7. **모델 파일은 이미지 빌드 때 받아 넣는다.** 실행 중에 인터넷에서 내려받지 않는다. `--network none` 에서도 돌아야 한다.
8. **올린 파일 이름을 저장 경로나 명령 인자로 쓰지 않는다.** 경로는 `store/paths.py` 로만 만든다. 원래 이름은 DB에만 두었다가 내려받을 때 붙인다.
9. **외부 도구는 `audio/runner.py` 를 통해 인자 목록으로 실행한다.** 셸 문자열을 조립하지 않는다.
10. **파일을 먼저 게시하고 그다음에 DB를 '완료'로 바꾼다.** 산출물은 `tmp/` 에서 만들어 `Paths.publish` (이름 바꾸기)로 옮긴다. DB가 '완료'라고 하면 파일은 반드시 있어야 한다.
11. **컨테이너 재시작에 견딘다.** 시작할 때 `store/recovery.py` 가 '분리 중'을 '실패(다시 시도 가능)'로 바꾸고, `tmp/` 와 주인 없는 폴더를 지운다. 실행 중에는 `tmp/` 를 청소하지 않는다.
12. **삭제는 `jobs/cleanup.py` 의 `delete_track` 하나로만 한다.** 직접 삭제와 7일 자동 삭제가 같은 함수를 쓴다 (PRD F6). 작업 취소 → 기록 삭제 → 폴더 삭제 순서를 지킨다.
13. **오류 응답은 `ApiError` 로 낸다.** 사용자에게 보여 줄 한국어 문장을 담는다. 도구의 출력이나 내부 경로를 응답에 넣지 않는다(로그에만).
14. **범위를 넓히지 않는다.** 로그인, 링크로 가져오기, 템포 변경, 악기별 분리, GPU 지원은 비목표다 (PRD 2절). 필요해 보이면 먼저 사용자에게 묻는다.
15. 화면 문구는 한국어로 쓴다.

## 설정 (환경 변수)

| 이름 | 기본값 | 뜻 |
|---|---|---|
| `PORT` | `8000` | 서비스 포트 (compose 에서는 호스트 쪽 포트) |
| `DATA_DIR` | `/data` | 작업 파일·곡 목록 저장 위치 |
| `RETENTION_DAYS` | `7` | 자동 삭제까지의 보관 일수 |
| `MAX_UPLOAD_MB` | `200` | 최대 파일 크기 |
| `MAX_DURATION_MIN` | `20` | 최대 곡 길이 |
| `TORCH_THREADS` | `0` (자동) | 분리에 쓸 CPU 스레드 수 |
| `STATIC_DIR` | (없음) | 빌드된 화면 폴더. 이미지에서는 `/app/static`. 없으면 API만 제공 |

값을 추가하거나 바꾸면 이 표, `docs/PRD.md` 6절, `README.md`, `.env.example`, `docker-compose.yml` 을 함께 고친다.

## 명령 (Windows 기준)

처음 한 번:

```
cd backend;  py -3.13 -m venv .venv;  .\.venv\Scripts\python.exe -m pip install -e ".[dev]"
cd frontend; npm install
```

| 할 일 | 위치 | 명령 |
|---|---|---|
| 백엔드 테스트 (빠름) | `backend/` | `.\.venv\Scripts\python.exe -m pytest` |
| 백엔드 검사 | `backend/` | `.\.venv\Scripts\python.exe -m ruff check .` |
| 화면 개발 서버 | `frontend/` | `npm run dev` (`/api` 는 8000 포트로 넘김) |
| 화면 검사·빌드 | `frontend/` | `npm run lint`, `npm run build` |
| 전체 테스트 (실제 도구) | 루트 | `docker build --target dev -t octave-ctl:dev .` 뒤 `docker run --rm -v "${PWD}/backend:/src" octave-ctl:dev` |
| 실제 모델 테스트 | 루트 | 위 명령 끝에 `python -m pytest -q -m slow` |
| 서비스 실행 | 루트 | `docker compose up -d --build` → http://localhost:8000 |
| 브라우저 전체 확인 | `e2e/` | `npm install` 뒤 `SONG=<짧은 음원> BROWSER=chrome node run.mjs` (서버의 곡을 모두 지운다) |

- 개발 PC에 FFmpeg·Rubber Band가 없으면 로컬 `pytest` 는 실제 도구가 필요한 테스트(`tools` 표시) 14개를 건너뛴다. 음원 처리를 건드렸으면 반드시 컨테이너에서 전체 테스트를 돌린다.
- Git Bash 에서 `docker run`·`docker exec` 에 컨테이너 안 경로(`/src`, `/tmp/...`)를 넘길 때는 `MSYS_NO_PATHCONV=1` 을 붙인다. 안 붙이면 경로가 윈도우 경로로 바뀐다.
- 백엔드를 컨테이너 밖에서 띄울 때: `uvicorn app.main:create_app --factory --workers 1`

## 테스트

- 평소 테스트는 `tests/fakes.py` 의 `FakeTools` 로 분리·변환을 대신한다. 실제 모델을 쓰는 테스트는 `@pytest.mark.slow`.
- 테스트는 다른 스레드에서 서버를 돌린다. 가짜 도구를 멈춰 세울 때는 `threading.Event` 를 쓰고, 상태는 `wait_status` / `wait_render` 로 기다린다.
- 시간에 따른 동작(보관 기간)은 `clock` 준비물로 시계를 옮겨 확인한다.
- 키 변환과 형식 변환은 몇 초짜리 합성음으로 실제 도구를 돌려 확인한다: 길이가 같은지, 음높이가 기대한 반음만큼 옮겨졌는지.
- 화면을 바꿨으면 이미지를 다시 빌드해 `e2e/run.mjs` 를 돌린다. 완료라고 말하기 전에 실제로 띄워서 해 본다.

## 작업 방식

- 작업은 `docs/TASKS.md` 순서대로 하고, 완료 기준을 확인한 뒤 완료로 표시한다.
- 정해야 할 것이 생기면 `docs/DECISIONS.md` 3절에 적는다. 비용이 들거나 사람이 직접 해 봐야 하는 일이 아니면 추천안으로 진행하고 그렇게 기록한다(사용자가 정한 방식, 2026-12-13).
- 요구사항이 바뀌면 `docs/PRD.md`를 먼저 고치고 9절 결정 기록에 남긴다. 구조가 바뀌면 `docs/ARCH.md`도 함께 고친다.
- PRD의 **[결정]** 항목은 사용자가 정한 것이다. 바꾸려면 사용자에게 묻는다. **[제안]** 항목은 근거가 있으면 바꾸고 기록한다.
- 파일을 바꾸면 묻지 않고 바로 커밋해서 `origin/main`에 푸시한다. 사용자가 정한 방식이다(2026-12-13). 한 가지 변경을 한 커밋으로 묶는다.
- `.env`, `data/`, 모델 파일, 음원 파일은 커밋하지 않는다. 저장소는 공개다.
- 푸시하면 바로 공개된다: `Dockerfile`·`backend/app/`·`frontend/` 변경은 공개 이미지(`.github/workflows/image.yml`)로, `site/` 변경은 소개 페이지(`pages.yml`)로 나간다. 푸시 전에 테스트를 돌린다(Actions는 이미지가 뜨는지만 확인한다).
- 실행 방법이나 수치(README의 실측값)를 바꾸면 `site/index.html` 도 같이 고친다.
