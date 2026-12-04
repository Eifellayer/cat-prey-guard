FROM python:3.12-slim-bookworm
ARG BUILD_VERSION
ENV BUILD_VERSION=${BUILD_VERSION} \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    OMP_NUM_THREADS=1 \
    MALLOC_ARENA_MAX=2

RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg && rm -rf /var/lib/apt/lists/*

# Schlanke Laufzeit: ONNX Runtime statt PyTorch (deutlich weniger Arbeitsspeicher).
RUN pip install "onnxruntime>=1.18,<2" "tokenizers>=0.19,<1" "pillow>=10" "numpy>=1.26,<3"

# CLIP ViT-B/32 (OpenAI, MIT) als 8-Bit-ONNX; wird beim Bauen geladen, nicht zur Laufzeit.
ARG MODELL_URL=https://huggingface.co/Xenova/clip-vit-base-patch32/resolve/main
ADD ${MODELL_URL}/onnx/vision_model_quantized.onnx /opt/modelle/vision_model_quantized.onnx
ADD ${MODELL_URL}/onnx/text_model_quantized.onnx /opt/modelle/text_model_quantized.onnx
ADD ${MODELL_URL}/tokenizer.json /opt/modelle/tokenizer.json

COPY app /app
WORKDIR /app
CMD ["python3", "-u", "/app/main.py"]
