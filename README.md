# octave-ctl

노래 파일에서 사람 목소리를 빼고 반주(MR)만 남겨 주는 개인용 웹서비스입니다.
만들어진 MR을 브라우저에서 미리 듣고, 키를 반음·한음 단위로 위아래 3옥타브까지 바꿔서 MP3 / WAV / FLAC으로 내려받을 수 있습니다.

- 컨테이너 하나로 뜹니다. GPU가 필요 없습니다.
- 한 사람이 자기 PC나 홈서버에서 쓰는 용도입니다. **로그인이 없으므로 인터넷에 직접 노출하지 마세요.**
- 실행 중에는 인터넷 연결이 필요 없습니다(분리 모델이 이미지에 들어 있습니다).

소개 페이지: <https://jcchoi-office.github.io/octave-ctl/>

## 빠른 시작

Docker가 설치된 x86-64(인텔·AMD) 장비에서, 게시된 이미지를 받아 바로 실행합니다:

```
docker run -d --name octave-ctl --restart unless-stopped -p 8000:8000 -v octave-data:/data ghcr.io/jcchoi-office/octave-ctl:latest
```

이미지(약 2.9GB)를 받은 뒤 브라우저에서 <http://localhost:8000> 을 엽니다.
멈추고 지우기: `docker rm -f octave-ctl` (올린 곡과 결과는 `octave-data` 볼륨에 남습니다). 새 버전 받기: `docker pull ghcr.io/jcchoi-office/octave-ctl:latest`
설정은 `-e MAX_DURATION_MIN=10` 처럼 `-e` 로 넘깁니다(아래 "설정" 표).

### 직접 빌드해서 실행

```
git clone https://github.com/jcchoi-office/octave-ctl.git
cd octave-ctl
docker compose up -d --build
```

처음 빌드는 PyTorch와 모델을 내려받느라 몇 분 걸립니다. 끝나면 브라우저에서 <http://localhost:8000> 을 엽니다.
같은 공유기에 연결된 다른 기기에서는 `http://<이 장비의 IP>:8000` 으로 접속합니다.

멈추기: `docker compose down` (올린 곡과 결과는 `octave-data` 볼륨에 남습니다. 함께 지우려면 `docker compose down -v`)

## 쓰는 법

1. 노래 파일을 끌어다 놓거나 **파일 선택**으로 올립니다. 분리 품질(기본 / 최고)을 고를 수 있습니다.
2. 목록에서 분리 진행 상황을 봅니다. 한 번에 한 곡씩 처리하고, 나머지는 올린 순서대로 기다립니다.
3. **완료**가 되면 곡을 눌러 MR을 듣습니다. **원곡 / MR** 버튼으로 번갈아 들어 비교할 수 있습니다.
4. **−한음 −반음 +반음 +한음** 버튼으로 키를 바꿉니다. 서버가 그 키의 MR을 만든 뒤, 듣던 위치에서 이어서 재생합니다.
5. 형식을 고르고 **내려받기**를 누릅니다. 파일 이름은 `원본이름_MR_+3.mp3` 처럼 붙습니다.
6. 필요 없는 곡은 **삭제**로 바로 지웁니다. 여러 곡을 체크해 한꺼번에 지울 수도 있습니다.

알아 둘 점:

- 미리 들은 소리와 내려받은 파일은 같은 변환 결과입니다. MP3는 미리 들은 바로 그 파일입니다.
- 키를 1옥타브(12반음) 넘게 바꾸면 소리가 많이 달라집니다. 범위는 −36 ~ +36 반음입니다.
- 한 번 만든 키는 곡이 지워질 때까지 보관되어, 다시 고르면 기다리지 않습니다.
- 올린 곡과 결과물은 올린 날부터 7일 뒤 자동으로 지워집니다.

## 설정

`.env.example` 을 `.env` 로 복사해 필요한 값만 바꾼 뒤 `docker compose up -d` 를 다시 실행합니다. 모두 선택 사항입니다.

| 이름 | 기본값 | 뜻 |
|---|---|---|
| `PORT` | `8000` | 이 장비에서 여는 포트 |
| `RETENTION_DAYS` | `7` | 자동 삭제까지의 보관 일수. 바꾸면 이미 있는 곡에도 적용됩니다 |
| `MAX_UPLOAD_MB` | `200` | 올릴 수 있는 최대 파일 크기 |
| `MAX_DURATION_MIN` | `20` | 올릴 수 있는 최대 곡 길이 |
| `TORCH_THREADS` | `0` | 분리에 쓸 CPU 스레드 수. `0` 은 자동 |

이 장비에서만 접속하게 하려면 `docker-compose.yml` 의 포트 줄을 `"127.0.0.1:${PORT:-8000}:8000"` 으로 바꿉니다.

## 필요한 사양과 처리 시간

- CPU: x86-64. 코어가 많을수록 분리가 빨라집니다.
- 메모리: 곡 길이에 따라 늘어납니다. 4분 안팎의 곡은 4GB면 충분하고, 20분짜리 곡을 최고 품질로 분리하려면 8GB 이상이 필요합니다.
- 디스크: 이미지 약 2.9GB. 곡 하나에 수십 MB, 키를 하나 만들 때마다 약 35MB(4분짜리 곡 기준)가 더 쌓입니다.

실측값 (합성 음원, 논리 CPU 16개짜리 개발 PC의 Docker, 2026-12-13):

| 작업 | 4분짜리 곡 | 20분짜리 곡 | 최대 메모리 |
|---|---|---|---|
| 분리, 기본 품질 | 1분 10초 (CPU 4개로 제한하면 1분 30초) | 6분 | 1.7GB / 5.0GB |
| 분리, 최고 품질 | 4분 15초 | 23분 | 2.6GB / 7.3GB |
| 키 변환, 내리는 쪽 (−36 ~ −1) | 11 ~ 18초 | — | — |
| 키 변환, 올리는 쪽 1옥타브 이내 | 27 ~ 41초 | — | — |
| 키 변환, +36 | 68초 | — | — |

최대 메모리는 4분 / 20분 순서입니다. 분리 시간은 곡 길이에 거의 비례합니다.

실제 노래(4분 3초)로도 비슷했습니다: 분리 기본 69초, 최고 약 4분 35초, 키 +3 변환 24초, −12 변환 15초.
목표(4분짜리 곡, CPU 4개 기준: 분리 기본 5분·최고 20분 이내, 키 변환 1옥타브 이내 45초·그 밖 90초 이내)는 잰 범위에서 모두 만족합니다.
항목별 확인 결과는 `docs/VERIFY.md` 에 있습니다.

## 데이터

- 모든 데이터는 컨테이너의 `/data` (compose에서는 `octave-data` 볼륨)에 있습니다: 곡 목록(`app.db`)과 곡별 폴더(`tracks/<곡ID>/`).
- 올린 파일의 이름은 저장 경로에 쓰이지 않습니다. 목록에 보여 주고 내려받는 파일 이름을 만드는 데만 씁니다.
- 곡을 지우면(직접이든 자동이든) 원곡, MR, 키별 결과, 내려받기용 파일, 목록 기록이 모두 지워집니다.
- 디스크 여유 공간이 1GB 아래로 내려가면 새 곡을 받지 않습니다.
- 컨테이너를 다시 시작해도 목록과 결과가 남습니다. 그때 분리 중이던 곡은 "실패"로 표시되고 **다시 시도**할 수 있습니다.

## 개발

구성은 `docs/ARCH.md`, 요구사항은 `docs/PRD.md`, 작업 현황은 `docs/TASKS.md`, 결정 사항은 `docs/DECISIONS.md` 에 있습니다.

```
# 백엔드 (Python 3.12 이상)
cd backend
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m pytest          # FFmpeg·Rubber Band가 필요한 테스트는 건너뜁니다
.\.venv\Scripts\python.exe -m ruff check .

# 화면
cd frontend
npm install
npm run dev        # http://localhost:5173, /api 는 8000 포트로 넘깁니다
npm run build

# 전체 테스트는 컨테이너에서 (실제 FFmpeg·Rubber Band 사용)
docker build --target dev -t octave-ctl:dev .
docker run --rm -v "${PWD}/backend:/src" octave-ctl:dev
docker run --rm -v "${PWD}/backend:/src" octave-ctl:dev python -m pytest -q -m slow   # 실제 분리 모델

# 실제 화면을 브라우저로 끝까지 확인 (서비스가 떠 있어야 하고, 서버의 곡을 모두 지웁니다)
cd e2e
npm install
SONG=/path/to/short-song.mp3 BROWSER=chrome node run.mjs
```

로컬에서 백엔드를 직접 띄우려면 FFmpeg, Rubber Band, Demucs가 설치돼 있어야 합니다. 보통은 컨테이너로 실행하는 편이 간단합니다.

### 게시

- `main` 에 이미지에 들어가는 파일(`Dockerfile`, `backend/app/`, `frontend/`)이 바뀌어 푸시되면 GitHub Actions(`.github/workflows/image.yml`)가 이미지를 빌드하고, 네트워크 없이 띄워 본 뒤 `ghcr.io/jcchoi-office/octave-ctl` 에 `latest` 와 `sha-<커밋>` 태그로 올립니다. `v1.2.3` 같은 태그를 푸시하면 그 버전 태그도 붙습니다.
- `site/` 가 바뀌면 `.github/workflows/pages.yml` 이 소개 페이지를 GitHub Pages에 올립니다. GitHub Pages는 정적 파일만 제공하므로 서비스 자체는 거기서 돌지 않습니다.
- Actions에서는 백엔드 테스트를 돌리지 않습니다. 푸시 전에 위 명령으로 직접 돌립니다.

## 알려진 한계

- 분리 품질은 곡에 따라 다릅니다. 코러스나 잔향이 조금 남을 수 있습니다.
- 키를 올리는 변환은 내리는 변환보다 오래 걸립니다.
- x86-64용으로만 빌드하고 확인했습니다. ARM(애플 실리콘, 라즈베리 파이)은 확인하지 않았습니다.
- 여러 사람이 동시에 쓰는 상황은 고려하지 않았습니다.

## 라이선스

이 저장소의 코드는 MIT 라이선스입니다(`LICENSE`).

컨테이너 이미지에는 각자의 라이선스를 따르는 다른 프로그램이 들어갑니다. 이 프로젝트는 이들을 별도 프로그램으로 실행만 합니다.

| 프로그램 | 용도 | 라이선스 |
|---|---|---|
| [Demucs](https://github.com/facebookresearch/demucs) | 보컬 분리 | MIT |
| [Rubber Band](https://breakfastquay.com/rubberband/) | 키 변경 | GPL |
| [FFmpeg](https://ffmpeg.org/) | 형식 변환 | LGPL / GPL (배포판 빌드 기준) |
| [PyTorch](https://pytorch.org/) | 분리 모델 실행 | BSD |

빌드한 이미지를 다른 사람에게 배포한다면 이 프로그램들의 라이선스 조건을 함께 지켜야 합니다.

본인이 권리를 가진 음원이나 개인적으로 이용하는 범위에서만 사용해 주세요.
