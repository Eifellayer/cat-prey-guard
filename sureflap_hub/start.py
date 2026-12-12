#!/usr/bin/env python3
"""Startet die SureFlap-Bridge mit den Einstellungen aus Home Assistant.

Liest die App-Optionen, holt die MQTT-Zugangsdaten vom Supervisor, spielt auf Wunsch die
Firmware auf einen angeschlossenen ESP32-C5 und übergibt dann an die Bridge.
"""
import glob
import json
import os
import socket
import subprocess
import sys
import urllib.request

OPTIONEN = "/data/options.json"
KONFIG = "/data/config.json"
FIRMWARE = "/app/firmware/sureflap_hub_merged.bin"
BRIDGE = "/app/sureflap_bridge.py"
# Ersatz, falls im Abbild keine Zeitzonendaten liegen. Die Bridge braucht die Ortszeit der Klappe.
POSIX_ZONEN = {"Europe/Berlin": "CET-1CEST,M3.5.0,M10.5.0/3"}


def melden(text):
    print(text, flush=True)


def optionen():
    try:
        with open(OPTIONEN) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def supervisor(pfad, daten=None):
    token = os.environ.get("SUPERVISOR_TOKEN")
    if not token:
        return None
    body = json.dumps(daten).encode() if daten is not None else None
    anfrage = urllib.request.Request(f"http://supervisor{pfad}", data=body, method="POST" if body else "GET",
                                     headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(anfrage, timeout=10) as antwort:
            return json.load(antwort).get("data")
    except Exception as exc:  # noqa: BLE001
        melden(f"Supervisor-Anfrage {pfad} fehlgeschlagen: {exc}")
        return None


def zeitzone():
    tz = os.environ.get("TZ") or "Europe/Berlin"
    if os.path.isfile(os.path.join("/usr/share/zoneinfo", tz)):
        os.environ["TZ"] = tz
    else:
        os.environ["TZ"] = POSIX_ZONEN.get(tz, tz)
    melden(f"Zeitzone: {tz}")


def mqtt_einrichten():
    d = supervisor("/services/mqtt") or {}
    host = d.get("host") or "127.0.0.1"
    try:
        socket.gethostbyname(host)
    except OSError:
        # Im Host-Netz ist der interne Name des Brokers nicht immer auflösbar.
        host = "127.0.0.1"
    os.environ["MQTT_PASSWORD"] = d.get("password") or ""
    melden(f"MQTT: {host}:{d.get('port', 1883)}")
    return {"enabled": True, "host": host, "port": int(d.get("port") or 1883), "username": d.get("username") or "",
            "topic_prefix": "sureflap", "discovery_prefix": "homeassistant"}


def haustiere(liste):
    tiere = {}
    for eintrag in liste or []:
        if ":" in eintrag:
            nr, name = eintrag.split(":", 1)
            if nr.strip().isdigit() and name.strip():
                tiere[nr.strip()] = name.strip()
        else:
            melden(f"Haustier-Eintrag ohne Nummer übersprungen: {eintrag!r} (Format: 1:Name)")
    return tiere


def flash_port_finden(vorgabe):
    geraete = sorted(glob.glob("/dev/serial/by-id/*"))
    melden("Serielle Geräte: " + (", ".join(geraete) if geraete else "keine"))
    if vorgabe:
        return vorgabe
    # Nur eindeutig erkannte Espressif-Chips automatisch nehmen, damit nie ein anderer Funkstick erwischt wird.
    treffer = [g for g in geraete if "espressif" in g.lower()]
    if len(treffer) == 1:
        return treffer[0]
    melden("Kein eindeutiger ESP32 gefunden. Bitte Flash-Port in den Optionen eintragen.")
    return None


def firmware_flashen(o):
    port = flash_port_finden((o.get("flash_port") or "").strip())
    if not port:
        return
    if not os.path.isfile(FIRMWARE):
        melden(f"Firmware fehlt im Abbild: {FIRMWARE}")
        return
    melden(f"Spiele Firmware auf {port} …")
    ergebnis = subprocess.run(["esptool.py", "--chip", "esp32c5", "--port", port, "write_flash", "0x0", FIRMWARE])
    if ergebnis.returncode == 0:
        melden("Firmware erfolgreich aufgespielt. Option „Firmware aufspielen“ wird zurückgesetzt.")
        neu = dict(o)
        neu["firmware_flashen"] = False
        supervisor("/addons/self/options", {"options": neu})
    else:
        melden(f"Aufspielen fehlgeschlagen (Code {ergebnis.returncode}). Board neu einstecken und mit gedrückter BOOT-Taste erneut versuchen.")


def main():
    o = optionen()
    zeitzone()
    if o.get("firmware_flashen"):
        firmware_flashen(o)
    os.makedirs("/data/ota", exist_ok=True)
    konfig = {
        "esp32_ip": (o.get("esp32_ip") or "").strip(),
        "state_file": "/data/state.json",
        "mqtt": mqtt_einrichten(),
        "pets": haustiere(o.get("haustiere")),
        "toggle_on_in": bool(o.get("richtung_raten", False)),
        # Keine eigenmächtigen Sperrzeiten: gesperrt wird nur, was Home Assistant ausdrücklich verlangt.
        "enforce_curfew": False,
        "keep_clock_synced": True,
        "ota_enabled": True,
        "ota_port": int(o.get("web_port") or 8000),
        "ota_dir": "/data/ota",
    }
    with open(KONFIG, "w") as f:
        json.dump(konfig, f, indent=2)
    melden(f"Weboberfläche und Firmware-Updates auf Port {konfig['ota_port']}")
    # Die Bridge läuft unverändert, aber über das Protokoll, das jede Funkmeldung mitschreibt.
    os.execvp(sys.executable, [sys.executable, "-u", "/protokoll.py", "-c", KONFIG])


if __name__ == "__main__":
    main()
