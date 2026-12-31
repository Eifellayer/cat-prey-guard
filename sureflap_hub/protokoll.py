"""Protokoll aller Funkmeldungen der Katzenklappe.

Startet die Bridge aus sureflap-esp32-hub unverändert, hängt sich aber in die Verarbeitung der
Funkzeilen ein: Jede Datenmeldung der Klappe wird mit dem gelernten Schlüssel entschlüsselt und mit
Zeit, Länge, Register, Platz und dem daraus entstandenen Ereignis in eine Datei geschrieben. Auch
Meldungen, die die Bridge nicht kennt und still verwirft, landen so im Protokoll.

Das Protokoll ist über HTTP abrufbar (Standard-Port 8001):
  /protokoll?stunden=6   JSON-Liste der Einträge der letzten Stunden (höchstens 2000)

Zusätzlich wertet dieses Modul das Statusbyte der Platz-Meldungen (Register 525 ff.) aus. Die Werte
stammen aus pethublocal (MIT): 0x61 rein, 0x62 raus, 0x40 nur hineingeschaut, 0x81/0x82 rein/raus,
0xd3 unbekanntes Tier raus. Der gelernte Schlüssel für dieses Byte kann im untersten Bit falsch sein,
weil er aus einer Uhrzeit mit Minutenversatz gelernt wird. Der Fehler zeigt sich an der Minute der
vorangehenden Bewegungsmeldung, die mit demselben Schlüsselbyte verschlüsselt ist; er wird daraus
bestimmt und herausgerechnet. Die Bridge selbst wird dafür an einer Stelle ergänzt (siehe Dockerfile).
"""

import http.server
import json
import os
import sys
import threading
import time
import urllib.parse
from collections import Counter

sys.path.insert(0, os.environ.get("BRIDGE_DIR", "/app"))
import sureflap_bridge as sb  # noqa: E402

DATEI = os.environ.get("PROTOKOLL_DATEI", "/data/protokoll.jsonl")
PORT = int(os.environ.get("PROTOKOLL_PORT", "8001"))
MAX_BYTES = 8 * 1024 * 1024

_sperre = threading.Lock()
_zuletzt = {}

# Statusbyte der Platz-Meldung -> Richtung im Sinne der Bridge
STATUS = {
    0x61: "in",          # durchgegangen, rein
    0x81: "in",          # durchgegangen, rein (zweite Variante)
    0x62: "out",         # durchgegangen, raus
    0x82: "out",         # durchgegangen, raus (zweite Variante)
    0x40: "looked in",   # von außen hineingeschaut, nicht durchgegangen
    0xD3: "out",         # unbekannter Chip raus
}
_korrektur = {}  # Sitzung -> Counter der gemessenen Schlüsselfehler im Byte 12


def _schluesselfehler(bridge, hdr):
    zaehler = _korrektur.get(hdr)
    if not zaehler:
        return None
    wert, anzahl = zaehler.most_common(1)[0]
    return wert if anzahl >= 2 else None


def status_auswerten(bridge, b, k):
    """Liefert (Statusbyte korrigiert, Richtung) einer 14-Byte-Platzmeldung oder (None, None)."""
    if 12 not in k:
        return None, None
    hdr = b[2:4].hex()
    roh = b[12] ^ k[12]
    # Schlüsselfehler messen: Minute der Bewegungsmeldung (Byte 12) gegen Minute hier (Byte 11)
    t24 = getattr(bridge, "last24_time", None) or ""
    if 10 in k and 11 in k and len(t24) == 5 and "?" not in t24:
        h14, m14 = b[10] ^ k[10], b[11] ^ k[11]
        if h14 == int(t24[:2]) and m14 < 60:
            fehler = int(t24[3:]) ^ m14
            if fehler <= 3:
                _korrektur.setdefault(hdr, Counter())[fehler] += 1
    kandidaten = []
    fehler = _schluesselfehler(bridge, hdr)
    if fehler is not None:
        kandidaten.append(roh ^ fehler)
    kandidaten += [roh, roh ^ 1]
    for wert in kandidaten:
        if wert in STATUS:
            return wert, STATUS[wert]
    return roh, None


def _richtung_aus_status(self, b, k, bisher):
    wert, richtung = status_auswerten(self, b, k)
    self._letzter_status = wert
    if richtung is None:
        return bisher
    if richtung != bisher:
        self.log(f"STATUS {wert:02x}: Richtung {richtung} statt {bisher}")
    return richtung


sb.SureFlapBridge._richtung_aus_status = _richtung_aus_status

# Die Bridge merkt sich die erste Adresse des ESP32 für immer. Vergibt der Router eine neue, kommen
# Statusmeldungen weiter an, Sperrbefehle gehen aber ins Leere. Deshalb folgt sie hier dem Absender,
# sobald die bisherige Adresse still ist und die neue sich mehrfach gemeldet hat.
ADRESSE_STILL_SEK = 30
ADRESSE_MELDUNGEN = 3
_note_esp_ip_original = sb.SureFlapBridge.note_esp_ip


def note_esp_ip(self, src_ip):
    jetzt = time.monotonic()
    if not src_ip or not self.esp_ip or src_ip == self.esp_ip:
        self._esp_zuletzt = jetzt
        self._esp_neu = None
        _note_esp_ip_original(self, src_ip)
        return
    if getattr(self, "_esp_zuletzt", None) is None:
        self._esp_zuletzt = jetzt  # nach dem Start der bekannten Adresse erst Zeit geben
    ip, anzahl = getattr(self, "_esp_neu", None) or (src_ip, 0)
    self._esp_neu = (src_ip, anzahl + 1 if ip == src_ip else 1)
    if self._esp_neu[1] < ADRESSE_MELDUNGEN or jetzt - self._esp_zuletzt < ADRESSE_STILL_SEK:
        return
    self.log(f"ESP32 hat eine neue Adresse: {self.esp_ip} -> {src_ip}")
    self.esp_ip = ""
    self._esp_zuletzt = jetzt
    self._esp_neu = None
    _note_esp_ip_original(self, src_ip)  # speichert die Adresse und schickt den Schlüssel erneut


sb.SureFlapBridge.note_esp_ip = note_esp_ip


def _klartext(b, k):
    """Entschlüsselte Bytes als Hex, unbekannte Schlüsselstellen als '..'."""
    teile = []
    for i, v in enumerate(b):
        if i < 4:
            teile.append(f"{v:02x}")
        elif i in k:
            teile.append(f"{v ^ k[i]:02x}")
        else:
            teile.append("..")
    return " ".join(teile)


def _eintrag(bridge, b, ereignis_vorher):
    hdr = b[2:4].hex()
    k = bridge.sessions.get(hdr, {})
    e = {"zeit": time.strftime("%Y-%m-%dT%H:%M:%S"), "laenge": len(b), "roh": b.hex(),
         "klar": _klartext(b, k)}
    if all(i in k for i in (6, 7, 9)):
        reg = ((b[6] ^ k[6]) << 8) | (b[7] ^ k[7])
        e["register"] = reg
        e["rlen"] = b[9] ^ k[9]
        if len(b) == 14 and reg >= 525 and (reg - 528) % 3 == 0:
            platz = (reg - 528) // 3 + 1
            e["platz"] = platz
            e["katze"] = bridge.pets.get(platz)
            wert = getattr(bridge, "_letzter_status", None)
            if wert is not None:
                e["status"] = f"{wert:02x}"
                e["bedeutung"] = {"in": "rein", "out": "raus", "looked in": "nur hineingeschaut"}.get(
                    STATUS.get(wert), "unbekannt")
            bridge._letzter_status = None
        if len(b) == 24 and reg == 1024:
            if 11 in k and 12 in k:
                fehler = _schluesselfehler(bridge, b[2:4].hex()) or 0
                e["klappenzeit"] = f"{b[11] ^ k[11]:02d}:{(b[12] ^ k[12]) ^ fehler:02d}"
            if 13 in k:
                e["richtungsbyte"] = f"{b[13] ^ k[13]:02x}"
    nachher = bridge.state.get("last_event")
    if nachher and nachher != ereignis_vorher:
        e["ereignis"] = bridge._fmt_event(nachher.get("pet"), nachher.get("direction"), nachher.get("time", ""))
    return e


def _schreiben(e):
    zeile = json.dumps(e, ensure_ascii=False)
    with _sperre:
        try:
            if os.path.exists(DATEI) and os.path.getsize(DATEI) > MAX_BYTES:
                with open(DATEI, encoding="utf-8") as f:
                    rest = f.readlines()[-20000:]
                with open(DATEI, "w", encoding="utf-8") as f:
                    f.writelines(rest)
            with open(DATEI, "a", encoding="utf-8") as f:
                f.write(zeile + "\n")
        except OSError as fehler:
            print(f"PROTOKOLL Fehler beim Schreiben: {fehler}", flush=True)
    print(f"PROTOKOLL {zeile}", flush=True)


_original = sb.SureFlapBridge.handle_stat_line


def handle_stat_line(self, line):
    vorher = self.state.get("last_event")
    vorher = dict(vorher) if isinstance(vorher, dict) else vorher
    _original(self, line)
    if " data " not in line:
        return
    try:
        b = bytes.fromhex(line.rsplit(" data ", 1)[1].strip())
    except ValueError:
        return
    if len(b) < 12 or b[0] != 0x01:
        return
    # Die ESP32-Firmware meldet jeden Rahmen doppelt: gleiche Rohdaten binnen 3 s nur einmal.
    jetzt = time.time()
    if jetzt - _zuletzt.get(b, 0) < 3:
        return
    _zuletzt[b] = jetzt
    if len(_zuletzt) > 200:
        for alt in [r for r, t in _zuletzt.items() if jetzt - t > 60]:
            _zuletzt.pop(alt, None)
    _schreiben(_eintrag(self, b, vorher))


sb.SureFlapBridge.handle_stat_line = handle_stat_line


class Abruf(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        url = urllib.parse.urlparse(self.path)
        if url.path != "/protokoll":
            self.send_response(404)
            self.end_headers()
            return
        try:
            stunden = float(urllib.parse.parse_qs(url.query).get("stunden", ["6"])[0])
        except ValueError:
            stunden = 6.0
        grenze = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(time.time() - stunden * 3600))
        liste = []
        with _sperre:
            try:
                with open(DATEI, encoding="utf-8") as f:
                    for zeile in f:
                        try:
                            e = json.loads(zeile)
                        except ValueError:
                            continue
                        if e.get("zeit", "") >= grenze:
                            liste.append(e)
            except OSError:
                pass
        daten = json.dumps(liste[-2000:], ensure_ascii=False).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(daten)))
        self.end_headers()
        self.wfile.write(daten)

    def log_message(self, *args):
        pass


def abruf_starten():
    try:
        server = http.server.ThreadingHTTPServer(("0.0.0.0", PORT), Abruf)
    except OSError as fehler:
        print(f"PROTOKOLL Abruf auf Port {PORT} nicht möglich: {fehler}", flush=True)
        return
    threading.Thread(target=server.serve_forever, daemon=True).start()
    print(f"PROTOKOLL Abruf auf Port {PORT} unter /protokoll", flush=True)


if __name__ == "__main__":
    abruf_starten()
    sb.main()
