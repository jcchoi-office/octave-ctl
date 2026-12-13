# syntax=docker/dockerfile:1

# ---- tools: Python + audio tools + separation models (slow layers, rarely change)
FROM python:3.12-slim AS tools

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    TORCH_HOME=/opt/models

RUN apt-get update \
 && apt-get install -y --no-install-recommends ffmpeg rubberband-cli \
 && rm -rf /var/lib/apt/lists/*

# CPU-only PyTorch. Installing from the default index would pull several GB of CUDA libraries.
RUN pip install --index-url https://download.pytorch.org/whl/cpu torch==2.5.1 torchaudio==2.5.1

# torch is already satisfied, so this does not replace the CPU build.
RUN pip install demucs==4.0.1 soundfile

# Bake both models into the image so the container never needs the network at run time.
RUN python -c "from demucs.pretrained import get_model; get_model('htdemucs'); get_model('htdemucs_ft')" \
 && chmod -R a+rX /opt/models

# ---- dev: tools + test dependencies. Mount backend/ at /src and run pytest.
#   docker build --target dev -t octave-ctl:dev .
#   docker run --rm -v "$PWD/backend:/src" octave-ctl:dev
FROM tools AS dev
RUN pip install "fastapi>=0.115" "uvicorn[standard]>=0.30" "python-multipart>=0.0.9" "pytest>=8" "httpx>=0.27" "ruff>=0.6"
WORKDIR /src
ENV PYTHONPATH=/src
CMD ["python", "-m", "pytest", "-q", "-p", "no:cacheprovider"]
