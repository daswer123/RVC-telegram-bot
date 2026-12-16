# ==============================================================================
# Mr. Parodist v2.0 — Multi-target Dockerfile (CPU & NVIDIA GPU)
# Build GPU image (default): docker build --target gpu -t mr-parodist:2.0-gpu .
# Build CPU image:           docker build --target cpu -t mr-parodist:2.0-cpu .
# ==============================================================================

# ---------- Target 1: CPU (Python 3.10 on Debian Bookworm) ----------
FROM python:3.10.16-slim-bookworm AS cpu

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PYTHONPATH=/app/src:/app

RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg \
    libsndfile1 \
    git \
    curl \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Pin CPU PyTorch 2.4.1 (compatible with both rvc-python and audio-separator)
COPY requirements.txt ./
RUN printf "torch==2.4.1+cpu\ntorchaudio==2.4.1+cpu\n" > /tmp/torch-constraints.txt && \
    pip install --upgrade pip==25.0.1 && \
    pip install --index-url https://download.pytorch.org/whl/cpu \
        torch==2.4.1+cpu \
        torchaudio==2.4.1+cpu && \
    pip install onnxruntime==1.20.1 && \
    pip install --extra-index-url https://download.pytorch.org/whl/cpu \
        -c /tmp/torch-constraints.txt \
        -r requirements.txt && \
    pip install --no-deps seed-vc==0.4.3 && \
    rm -f /tmp/torch-constraints.txt

COPY pyproject.toml ./
COPY src ./src
COPY scripts ./scripts
COPY MODELS ./MODELS

RUN mkdir -p /app/assets /app/data /tmp/parodist

CMD ["python", "-m", "parodist.main"]

# ---------- Target 2: NVIDIA CUDA 12.4 GPU (Ubuntu 22.04 native Python 3.10) ----------
FROM nvidia/cuda:12.4.1-cudnn-runtime-ubuntu22.04 AS gpu

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PYTHONPATH=/app/src:/app

RUN apt-get update && apt-get install -y --no-install-recommends \
    python3.10 \
    python3.10-dev \
    python3.10-venv \
    python3-pip \
    ffmpeg \
    libsndfile1 \
    git \
    curl \
    build-essential \
    && ln -sf /usr/bin/python3.10 /usr/local/bin/python \
    && ln -sf /usr/bin/python3.10 /usr/local/bin/python3 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Pin CUDA 12.4 PyTorch 2.4.1 + ONNX Runtime GPU
COPY requirements.txt ./
RUN printf "torch==2.4.1+cu124\ntorchaudio==2.4.1+cu124\n" > /tmp/torch-constraints.txt && \
    python -m pip install --upgrade pip==25.0.1 && \
    python -m pip install --index-url https://download.pytorch.org/whl/cu124 \
        torch==2.4.1+cu124 \
        torchaudio==2.4.1+cu124 && \
    python -m pip install onnxruntime-gpu==1.20.1 && \
    python -m pip install --extra-index-url https://download.pytorch.org/whl/cu124 \
        -c /tmp/torch-constraints.txt \
        -r requirements.txt && \
    python -m pip install --no-deps seed-vc==0.4.3 && \
    rm -f /tmp/torch-constraints.txt

COPY pyproject.toml ./
COPY src ./src
COPY scripts ./scripts
COPY MODELS ./MODELS

RUN mkdir -p /app/assets /app/data /tmp/parodist

CMD ["python", "-m", "parodist.main"]
