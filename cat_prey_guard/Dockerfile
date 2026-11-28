FROM python:3.12-slim-bookworm
ARG BUILD_VERSION
ENV BUILD_VERSION=${BUILD_VERSION} \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    HF_HOME=/data/modelle \
    OMP_NUM_THREADS=1 \
    MKL_NUM_THREADS=1

# Nur die CPU-Variante von PyTorch (deutlich kleiner als die Standardpakete).
RUN pip install --index-url https://download.pytorch.org/whl/cpu torch torchvision \
    && pip install "open_clip_torch>=2.24,<3" "pillow>=10" "numpy>=1.26,<3"

COPY app /app
WORKDIR /app
CMD ["python3", "-u", "/app/main.py"]
