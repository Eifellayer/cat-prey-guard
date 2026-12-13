# Fertiges Abbild des Projekts sureflap-esp32-hub (MIT): Bridge, Firmware und esptool sind enthalten.
FROM ghcr.io/simondo/unsure-hub:latest
ARG BUILD_VERSION
ENV BUILD_VERSION=${BUILD_VERSION} \
    PYTHONUNBUFFERED=1
# Die Pet Door Connect meldet einen frisch angelernten Chip unter Register 525 (Platz 0).
# Die Bridge wertet erst ab Register 528 (Platz 1) aus; die Grenze wird hier um einen Platz gesenkt.
RUN sed -i 's/if len(b) == 14 and reg >= 528 and/if len(b) == 14 and reg >= 525 and/' /app/sureflap_bridge.py \
 && grep -q "reg >= 525" /app/sureflap_bridge.py
# Richtung aus dem Statusbyte der Platz-Meldung bestimmen (Auswertung in protokoll.py).
RUN sed -i 's/^\(\s*\)self._emit_pet(t, direction, slot, self.last24_time or "??:??")/\1direction = getattr(self, "_richtung_aus_status", lambda b, k, d: d)(b, k, direction)\n&/' /app/sureflap_bridge.py \
 && grep -q "_richtung_aus_status" /app/sureflap_bridge.py
COPY start.py /start.py
COPY protokoll.py /protokoll.py
ENTRYPOINT []
CMD ["python3", "-u", "/start.py"]
