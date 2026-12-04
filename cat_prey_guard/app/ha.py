"""Zugriff auf Home Assistant über die Supervisor-API (nur Standardbibliothek)."""

import json
import os
import urllib.error
import urllib.request

BASIS = "http://supervisor/core/api"


def _token():
    return os.environ.get("SUPERVISOR_TOKEN", "")


def _anfrage(pfad, daten=None, zeitlimit=10):
    kopf = {"Authorization": f"Bearer {_token()}"}
    body = None
    if daten is not None:
        body = json.dumps(daten).encode()
        kopf["Content-Type"] = "application/json"
    req = urllib.request.Request(BASIS + pfad, data=body, headers=kopf, method="POST" if body else "GET")
    with urllib.request.urlopen(req, timeout=zeitlimit) as antwort:
        return antwort.read()


def kamerabild(entitaet):
    """Holt ein Standbild der Kamera-Entität als JPEG-Bytes."""
    return _anfrage(f"/camera_proxy/{entitaet}", zeitlimit=15)


def kameras():
    """Liste aller Kamera-Entitäten für die Auswahl auf der Testseite."""
    try:
        zustaende = json.loads(_anfrage("/states"))
    except (urllib.error.URLError, OSError, ValueError):
        return []
    return sorted(
        (z["entity_id"], z.get("attributes", {}).get("friendly_name", z["entity_id"]))
        for z in zustaende
        if z["entity_id"].startswith("camera.")
    )


def zustand_setzen(entitaet, zustand, attribute):
    try:
        _anfrage(f"/states/{entitaet}", {"state": str(zustand), "attributes": attribute})
    except (urllib.error.URLError, OSError) as exc:
        print(f"Sensor {entitaet} konnte nicht gesetzt werden: {exc}")


def ereignis(name, daten):
    try:
        _anfrage(f"/events/{name}", daten)
    except (urllib.error.URLError, OSError) as exc:
        print(f"Ereignis {name} konnte nicht gesendet werden: {exc}")


def dienst(domain, name, daten):
    """Ruft einen Home-Assistant-Dienst auf, z. B. eine Benachrichtigung."""
    try:
        _anfrage(f"/services/{domain}/{name}", daten)
    except (urllib.error.URLError, OSError) as exc:
        print(f"Dienst {domain}.{name} konnte nicht aufgerufen werden: {exc}")
