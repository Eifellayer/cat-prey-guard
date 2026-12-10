# Fertiges Abbild des Projekts sureflap-esp32-hub (MIT): Bridge, Firmware und esptool sind enthalten.
FROM ghcr.io/simondo/unsure-hub:latest
ARG BUILD_VERSION
ENV BUILD_VERSION=${BUILD_VERSION} \
    PYTHONUNBUFFERED=1
COPY start.py /start.py
ENTRYPOINT []
CMD ["python3", "-u", "/start.py"]
