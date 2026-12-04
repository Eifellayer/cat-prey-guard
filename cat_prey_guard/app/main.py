"""Cat Prey Guard 0.1 – Bilderkennung im Schattenmodus.

Ablauf: Standbild der Kamera holen -> nur bei Bewegung analysieren -> Ergebnis als Sensoren
an Home Assistant melden, Ereignisbilder speichern. Es wird nichts gesteuert.
"""

import datetime as dt
import io
import json
import os
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import numpy as np
from PIL import Image

import durchgang
import ha
from detector import ANZEIGE, Detector
from kamera import RtspQuelle, maskiert
from seite import SEITE

VERSION = os.environ.get("BUILD_VERSION", "dev")
OPTIONEN = Path("/data/options.json")
# Jede Kamera läuft als eigener Prozess mit eigenem Zustand. Kamera 1 ist der Hauptprozess mit der
# Testseite, Kamera 2 wird von ihm gestartet und ist über den Pfad /k2/ erreichbar.
KAMERA = os.environ.get("CPG_KAMERA", "1")
ZUSATZ = "" if KAMERA == "1" else "_" + KAMERA
EIGENE = Path(f"/data/einstellungen{ZUSATZ}.json")
MEDIEN = Path("/media/cat_prey_guard") if KAMERA == "1" else Path("/media/cat_prey_guard") / ("kamera" + KAMERA)
PORT = 8099 if KAMERA == "1" else 8098
# Lieblingsbilder liegen außerhalb des Archivs, damit das Aufräumen sie nie löscht.
BESTOF = Path("/media/cat_prey_guard_bestof")
PORT_KAMERA_2 = 8098
# Diese Einstellungen gibt es je Kamera; für Kamera 2 heißen sie in der Konfiguration mit Endung _2.
JE_KAMERA = ("rtsp_url", "rtsp_benutzer", "rtsp_passwort", "klappe_seite")

STANDARD = {
    "rtsp_url": "",
    "rtsp_benutzer": "admin",
    "rtsp_passwort": "",
    "bilder_pro_sekunde": 3.0,
    "kamera_entitaet": "",
    "ausschnitt": "",
    "hintergrund_schwelle": 0.93,
    "intervall_sekunden": 2.0,
    "bewegungsschwelle": 1.5,
    "katzen_schwelle": 0.65,
    "beute_schwelle": 0.6,
    "rechenkerne": 1,
    "bilder_speichern": True,
    "bewegung_sammeln": True,
    "max_bilder": 3000,
    "klappe_seite": "rechts",
    "waschbaer_schwelle": 0.6,
    "benachrichtigung": "",
}

# Spätestens so oft wird auch ohne Bewegung analysiert, damit der Status zurückfällt.
HERZSCHLAG_S = 60
HINTERGRUND = Path(f"/data/hintergrund{ZUSATZ}.npy")
HINTERGRUND_MAX = 30
# Im Sammelmodus Bilder weglassen, die praktisch dem leeren Bild entsprechen.
SAMMELN_MAX_AEHNLICHKEIT = 0.98
# Automatisch lernen: Bild so lange ruhig, und höchstens so oft.
RUHE_FUER_LERNEN_S = 60
LERNEN_ABSTAND_S = 300
# Sensoren nur bei Änderung oder spätestens so oft aktualisieren.
SENSOR_MAX_ALTER_S = 60
# Durchgänge: Vergleichsbild nach so viel Ruhe erneuern, Durchgang nach so viel Ruhe abschließen.
RUHE_FUER_VERGLEICH_S = 5
DURCHGANG_ENDE_S = 8
DURCHGAENGE = Path(f"/data/durchgaenge{ZUSATZ}.json")
DURCHGAENGE_MAX = 100
# Waschbär-Meldung: höchstens einmal in diesem Abstand aufs Handy, Bilder werden trotzdem alle gespeichert.
WASCHBAER_PAUSE_S = 600
KATZEN_STATUS = ("Katze ohne Beute", "Katze mit Beute")


def optionen_roh():
    try:
        return json.loads(OPTIONEN.read_text())
    except (OSError, ValueError):
        return {}


def einstellungen():
    werte = dict(STANDARD)
    roh = optionen_roh()
    if KAMERA != "1":
        # Für die weitere Kamera gelten ihre eigenen Zugangswerte; ohne eigene Adresse bleibt sie aus.
        eigene = {k: roh.get(k + ZUSATZ) for k in JE_KAMERA}
        roh = {k: v for k, v in roh.items() if not k.startswith(JE_KAMERA) and k not in ("kamera_entitaet", "ausschnitt")}
        roh.update(eigene)
    werte.update({k: v for k, v in roh.items() if v not in ("", None)})
    try:
        werte.update({k: v for k, v in json.loads(EIGENE.read_text()).items() if v not in ("", None)})
    except (OSError, ValueError):
        pass
    return werte


def eigene_speichern(**werte):
    try:
        alt = json.loads(EIGENE.read_text())
    except (OSError, ValueError):
        alt = {}
    alt.update(werte)
    EIGENE.write_text(json.dumps(alt))


# Ab so viel veränderter Bildfläche (Prozent) gilt das Bild nicht mehr als leer, auch wenn es dem
# gemerkten leeren Bild noch ähnelt (Tier erst teilweise im Bild).
FLAECHE_NICHT_LEER = 15.0


def status_aus(ergebnis, cfg, flaeche=None):
    a = ergebnis.get("hintergrund_aehnlichkeit")
    belegt = flaeche is not None and flaeche >= FLAECHE_NICHT_LEER
    if a is not None and a >= cfg["hintergrund_schwelle"] and not belegt:
        return "keine Katze"
    if ergebnis.get("waschbaer", 0) >= cfg["waschbaer_schwelle"]:
        return "Waschbär"
    if ergebnis["katze"] < cfg["katzen_schwelle"]:
        return "keine Katze"
    if ergebnis["beute"] >= cfg["beute_schwelle"]:
        return "Katze mit Beute"
    return "Katze ohne Beute"


class Zustand:
    def __init__(self):
        self.lock = threading.Lock()
        self.letztes_bild = None
        self.letztes_ergebnis = None
        self.status = "startet"
        self.fehler = None
        self.analysen = 0
        self.uebersprungen = 0
        self.dauer_letzte_ms = None
        self.dauer_summe_ms = 0
        self.letzte_analyse = 0.0
        self.letzter_sensor = 0.0
        self.letzter_status_gesendet = None
        self.letztes_speichern = 0.0
        self.letzte_bewegung = time.monotonic()
        self.grau = None
        self.umschalt_bis = 0.0
        self.ruhebild = None
        self.dg_punkte = []
        self.dg_ref = None
        self.dg_start = None
        self.dg_katzenbilder = 0
        self.dg_beutebilder = 0
        self.letzte_waschbaer_meldung = 0.0
        try:
            self.durchgaenge = json.loads(DURCHGAENGE.read_text())
        except (OSError, ValueError):
            self.durchgaenge = []

    def als_dict(self):
        with self.lock:
            last = os.getloadavg()[0] if hasattr(os, "getloadavg") else None
            return {
                "version": VERSION,
                "status": self.status,
                "fehler": self.fehler,
                "ergebnis": self.letztes_ergebnis,
                "analysen": self.analysen,
                "uebersprungen": self.uebersprungen,
                "dauer_letzte_ms": self.dauer_letzte_ms,
                "dauer_mittel_ms": int(self.dauer_summe_ms / self.analysen) if self.analysen else None,
                "systemlast_1min": round(last, 2) if last is not None else None,
                "einstellungen": oeffentlich(einstellungen()),
                "quelle": quelle_info(),
                "hintergrund_bilder": len(H.liste),
                "kamera": KAMERA,
                "kamera2_eingerichtet": bool(optionen_roh().get("rtsp_url_2")),
            }


ARCHIV = {"dateien": []}


def archiv_dateien(ordner, offset, anzahl):
    wurzel = MEDIEN.resolve()
    basis = (MEDIEN / (ordner or "")).resolve()
    if basis != wurzel and wurzel not in basis.parents:
        return []
    alle = sorted(basis.rglob("*.jpg"), key=lambda p: p.stat().st_mtime, reverse=True)
    return alle[offset:offset + anzahl]


def bestof_liste():
    """Lieblingsbilder, neueste zuerst."""
    liste = []
    for p in sorted(BESTOF.glob("*.jpg"), key=lambda x: x.name, reverse=True):
        try:
            d = json.loads(p.with_suffix(".json").read_text())
        except (OSError, ValueError):
            d = {}
        liste.append({"name": p.name, "titel": d.get("titel", ""), "zeit": d.get("zeit", ""), "quelle": d.get("quelle", "")})
    return liste


def bestof_hinzufuegen(bild, titel):
    """Kopiert ein Archivbild in die Lieblingsbilder. Gibt den neuen Dateinamen zurück oder None."""
    quelle = (MEDIEN / bild).resolve()
    if MEDIEN.resolve() not in quelle.parents or quelle.suffix != ".jpg" or not quelle.exists():
        return None
    try:
        zeit = json.loads(quelle.with_suffix(".json").read_text()).get("zeit", "")
    except (OSError, ValueError):
        zeit = ""
    BESTOF.mkdir(parents=True, exist_ok=True)
    name = (quelle.parent.name + "_" + quelle.stem).replace("-", "")[:60] + (f"_k{KAMERA}" if KAMERA != "1" else "") + ".jpg"
    ziel = BESTOF / name
    ziel.write_bytes(quelle.read_bytes())
    ziel.with_suffix(".json").write_text(json.dumps({"titel": str(titel)[:80], "zeit": zeit, "quelle": bild, "kamera": KAMERA}))
    return name


def bestof_entfernen(name):
    ziel = (BESTOF / str(name)).resolve()
    if ziel.parent != BESTOF.resolve() or ziel.suffix != ".jpg":
        return False
    ziel.unlink(missing_ok=True)
    ziel.with_suffix(".json").unlink(missing_ok=True)
    return True


def archiv_bild():
    """Ein Bild oder ein Kontaktbogen (bis 3 Spalten) der gewählten Archivbilder als JPEG."""
    from PIL import ImageDraw
    dateien = [p for p in ARCHIV["dateien"] if p.exists()]
    if not dateien:
        return None
    if len(dateien) == 1:
        return dateien[0].read_bytes()
    spalten = 2 if len(dateien) <= 4 else 3
    b, h = 426, 240
    zeilen = (len(dateien) + spalten - 1) // spalten
    bogen = Image.new("RGB", (spalten * b, zeilen * h), (0, 0, 0))
    stift = ImageDraw.Draw(bogen)
    for i, p in enumerate(dateien):
        try:
            bild = Image.open(p).convert("RGB")
        except OSError:
            continue
        bild.thumbnail((b, h))
        x, y = (i % spalten) * b, (i // spalten) * h
        bogen.paste(bild, (x, y))
        text = f"{i + 1}: {p.stem[:6]} {p.stem[11:]}"
        stift.rectangle((x, y, x + 8 + 6 * len(text), y + 14), fill=(0, 0, 0))
        stift.text((x + 3, y + 1), text, fill=(255, 255, 0))
    puffer = io.BytesIO()
    bogen.save(puffer, "JPEG", quality=85)
    return puffer.getvalue()


Z = Zustand()
D = None
Q = RtspQuelle()


def oeffentlich(cfg):
    """Einstellungen ohne Passwort, für Testseite und Protokoll."""
    return {k: ("****" if "passwort" in k and v else v) for k, v in cfg.items()}


def quelle_info():
    cfg = einstellungen()
    if cfg["rtsp_url"]:
        return {"art": "RTSP direkt (eine Verbindung)", "adresse": maskiert(cfg["rtsp_url"]),
                "status": Q.status, "fehler": Q.fehler, "verbindungsaufbauten": Q.verbindungen}
    return {"art": "Home-Assistant-Kamera", "adresse": cfg["kamera_entitaet"], "status": None, "fehler": None}


class Hintergrund:
    """Merkmale leerer Bilder (ohne Katze). Bilder, die einem davon sehr ähneln, gelten als leer."""

    def __init__(self):
        self.lock = threading.Lock()
        self.liste = []
        try:
            self.liste = list(np.load(HINTERGRUND))
        except (OSError, ValueError):
            pass
        self.letztes_lernen = 0.0

    def hinzufuegen(self, merkmal):
        with self.lock:
            self.liste.append(merkmal)
            self.liste = self.liste[-HINTERGRUND_MAX:]
            np.save(HINTERGRUND, np.stack(self.liste))
            self.letztes_lernen = time.monotonic()

    def leeren(self):
        with self.lock:
            self.liste = []
            HINTERGRUND.unlink(missing_ok=True)

    def kopie(self):
        with self.lock:
            return list(self.liste)


H = Hintergrund()


def ausschnitt(bild, text):
    """Schneidet den gewählten Bereich aus (Angabe in Prozent: links,oben,rechts,unten)."""
    try:
        x1, y1, x2, y2 = [float(w) for w in str(text).split(",")]
    except ValueError:
        return bild
    if not (0 <= x1 < x2 <= 100 and 0 <= y1 < y2 <= 100) or (x2 - x1) < 5 or (y2 - y1) < 5:
        return bild
    b, h = bild.size
    return bild.crop((int(b * x1 / 100), int(h * y1 / 100), int(b * x2 / 100), int(h * y2 / 100)))


def bild_holen(cfg, letzte_zeit):
    """Liefert (jpeg_bytes, zeitstempel) oder (None, letzte_zeit), wenn es nichts Neues gibt."""
    if cfg["rtsp_url"]:
        Q.sicherstellen(cfg["rtsp_url"], cfg["rtsp_benutzer"], cfg["rtsp_passwort"], cfg["bilder_pro_sekunde"])
        roh, zeit = Q.neuestes()
        if roh is None or zeit == letzte_zeit:
            return None, letzte_zeit
        return roh, zeit
    Q.anhalten()
    if not cfg["kamera_entitaet"]:
        return None, letzte_zeit
    return ha.kamerabild(cfg["kamera_entitaet"]), time.monotonic()


# Ab dieser Helligkeitsänderung (0–255) gilt ein Bildpunkt als verändert.
PUNKT_SCHWELLE = 18
# Nach einem Wechsel zwischen Farb- und Infrarotbild so lange keine Bewegung werten.
UMSCHALT_PAUSE_S = 8


def bewegung(vorher, jetzt):
    """Anteil veränderter Bildpunkte in Prozent.

    Die mittlere Helligkeit wird vorher abgezogen: Wird das ganze Bild heller oder dunkler
    (Belichtung, Infrarotlicht), zählt das nicht als Bewegung. Nur örtliche Änderungen zählen.
    """
    if vorher is None:
        return 100.0
    a = vorher.astype(np.float32)
    b = jetzt.astype(np.float32)
    d = np.abs((b - b.mean()) - (a - a.mean()))
    return float(np.mean(d > PUNKT_SCHWELLE) * 100.0)


def ist_grau(bild):
    """True bei Infrarot-/Schwarzweißbild (kaum Farbunterschied zwischen den Kanälen)."""
    x = np.asarray(bild.convert("RGB").resize((32, 24)), dtype=np.int16)
    return float(np.mean(x.max(axis=2) - x.min(axis=2))) < 6.0


def mini(bild):
    return np.asarray(bild.convert("L").resize((64, 48)))


def speichern(bild_bytes, ergebnis, status, cfg, unterordner=None):
    if not cfg["bilder_speichern"]:
        return None
    jetzt = dt.datetime.now()
    ordner = MEDIEN / (unterordner or jetzt.strftime("%Y-%m-%d"))
    ordner.mkdir(parents=True, exist_ok=True)
    name = jetzt.strftime("%H%M%S_%f")[:-3] + "_" + status.replace(" ", "_").replace("ä", "ae")
    (ordner / f"{name}.jpg").write_bytes(bild_bytes)
    (ordner / f"{name}.json").write_text(json.dumps({"zeit": jetzt.isoformat(), "status": status, **ergebnis}))
    ZAEHLER["gespeichert"] += 1
    if ZAEHLER["gespeichert"] % 200 == 1:  # nicht bei jedem Bild das ganze Archiv durchzählen
        aufraeumen(cfg["max_bilder"])
    return str((ordner / f"{name}.jpg").relative_to(MEDIEN))


ZAEHLER = {"gespeichert": 0}


def aufraeumen(maximal):
    bilder = sorted(MEDIEN.rglob("*.jpg"), key=lambda p: p.stat().st_mtime)
    for alt in bilder[: max(0, len(bilder) - maximal)]:
        alt.unlink(missing_ok=True)
        alt.with_suffix(".json").unlink(missing_ok=True)


NAME_VORN = "Katzenklappe " if KAMERA == "1" else f"Katzenklappe Kamera {KAMERA} "


def durchgang_sensor_senden():
    """Meldet den letzten gespeicherten Durchgang an Home Assistant.

    Der Sensor wird über die REST-Schnittstelle gesetzt und ist nach einem Neustart von
    Home Assistant verschwunden. Deshalb wird er beim Start und danach regelmäßig aus der
    gespeicherten Liste erneut gemeldet.
    """
    with Z.lock:
        liste = list(Z.durchgaenge)
    if not liste:
        return
    erg = liste[-1]
    ha.zustand_setzen(f"sensor.cat_prey_guard{ZUSATZ}_durchgang", erg.get("richtung"),
                      {"friendly_name": NAME_VORN + "letzter Durchgang", "icon": "mdi:swap-horizontal",
                       "modus": "Schattenmodus", "kamera": KAMERA, **erg,
                       "letzte": [{k: d.get(k) for k in ("zeit", "richtung", "dauer_s", "bilder", "beutebilder")}
                                  for d in reversed(liste[-10:])]})


def durchgang_abschliessen(cfg):
    """Wertet die gesammelten Bilder eines Durchgangs aus und meldet Richtung und Eckdaten."""
    punkte, start = Z.dg_punkte, Z.dg_start
    katzenbilder, beutebilder = Z.dg_katzenbilder, Z.dg_beutebilder
    Z.dg_punkte, Z.dg_ref, Z.dg_start, Z.dg_katzenbilder, Z.dg_beutebilder = [], None, None, 0, 0
    erg = durchgang.auswerten(punkte, cfg["klappe_seite"])
    if erg is None or katzenbilder == 0:
        return
    ende = dt.datetime.now()
    erg.update({"zeit": start.isoformat(timespec="seconds"),
                "dauer_s": round(max(0.0, (ende - start).total_seconds() - DURCHGANG_ENDE_S), 1),
                "katzenbilder": katzenbilder, "beutebilder": beutebilder})
    with Z.lock:
        Z.durchgaenge = (Z.durchgaenge + [erg])[-DURCHGAENGE_MAX:]
        liste = list(Z.durchgaenge)
    try:
        DURCHGAENGE.write_text(json.dumps(liste))
    except OSError:
        pass
    durchgang_sensor_senden()
    ha.ereignis("cat_prey_guard_durchgang", {"kamera": KAMERA, **erg})
    print(f"Durchgang: {erg['richtung']} ({erg['bilder']} Bilder, {erg['dauer_s']} s)", flush=True)


def durchgang_test(ordner):
    """Wertet gespeicherte Bilder eines Tages nachträglich aus. Vergleichsbild ist das aktuelle Kamerabild."""
    with Z.lock:
        roh = Z.letztes_bild
    if not roh:
        return {"fehler": "noch kein Bild"}
    cfg = einstellungen()
    ruhe = mini(ausschnitt(Image.open(io.BytesIO(roh)), cfg["ausschnitt"]))
    dateien = []
    for basis in (MEDIEN / ordner, MEDIEN / "bewegung" / ordner):
        if basis.resolve() != MEDIEN.resolve() and MEDIEN.resolve() in basis.resolve().parents and basis.is_dir():
            dateien += list(basis.glob("*.jpg"))
    eintraege = []
    for p in dateien:
        try:
            t = int(p.name[0:2]) * 3600 + int(p.name[2:4]) * 60 + int(p.name[4:6]) + int(p.name[7:10]) / 1000
        except ValueError:
            continue
        eintraege.append((t, p))
    eintraege.sort()
    gruppen, letzte = [], None
    for t, p in eintraege:
        if letzte is None or t - letzte > DURCHGANG_ENDE_S + 1:
            gruppen.append([])
        gruppen[-1].append((t, p))
        letzte = t
    ausgabe = []
    for g in gruppen:
        punkte = []
        for _, p in g:
            try:
                punkte.append(durchgang.lage(mini(ausschnitt(Image.open(p), cfg["ausschnitt"])), ruhe))
            except OSError:
                pass
        erg = durchgang.auswerten(punkte, cfg["klappe_seite"]) or {"richtung": None}
        erg["von"], erg["bis"], erg["dateien"] = g[0][1].name[:6], g[-1][1].name[:6], len(g)
        erg["verlauf"] = [[round(f, 0), None if x is None else round(x, 2), round(h, 1)] for f, x, h in punkte]
        ausgabe.append(erg)
    return ausgabe


def waschbaer_melden(ergebnis, bildpfad):
    """Schattenmodus: meldet einen erkannten Waschbären, steuert aber nichts an der Klappe.

    Immer: Ereignis cat_prey_guard_waschbaer und Sensor mit dem letzten Fund.
    Wenn ein Benachrichtigungsdienst eingetragen ist (z. B. notify.mobile_app_…), zusätzlich eine
    Nachricht mit Foto. Das Foto wird über die Medienbibliothek von Home Assistant ausgeliefert.
    """
    cfg = einstellungen()
    zeit = dt.datetime.now().astimezone().isoformat(timespec="seconds")
    medienpfad = None
    if bildpfad:
        medienpfad = "/media/local/" + str((MEDIEN / bildpfad).relative_to(Path("/media")))
    daten = {"kamera": KAMERA, "zeit": zeit, "waschbaer": ergebnis.get("waschbaer"),
             "katze": ergebnis.get("katze"), "bild": bildpfad, "medienpfad": medienpfad}
    ha.ereignis("cat_prey_guard_waschbaer", daten)
    ha.zustand_setzen(f"sensor.cat_prey_guard{ZUSATZ}_waschbaer", zeit,
                      {"friendly_name": NAME_VORN + "letzter Waschbär", "icon": "mdi:paw",
                       "device_class": "timestamp", "modus": "Schattenmodus", **daten})
    dienst = (cfg.get("benachrichtigung") or "").strip()
    if dienst.startswith("notify.") and len(dienst) > len("notify."):
        nachricht = {"title": "Waschbär an der Katzenklappe",
                     "message": f"Erkannt mit {round((ergebnis.get('waschbaer') or 0) * 100)} %. Es wird nichts gesperrt (Schattenmodus).",
                     "data": {"tag": "cat_prey_guard_waschbaer"}}
        if medienpfad:
            nachricht["data"]["image"] = medienpfad
        ha.dienst("notify", dienst[len("notify."):], nachricht)
    print(f"Waschbär erkannt ({ergebnis.get('waschbaer')}), gemeldet", flush=True)


def sensoren(status, ergebnis, dauer_ms, bildpfad):
    attr = {
        "friendly_name": NAME_VORN + "Erkennung",
        "icon": "mdi:cat",
        "katze": ergebnis["katze"],
        "beute": ergebnis["beute"],
        "waschbaer": ergebnis.get("waschbaer"),
        "wahrscheinlichste_klasse": ANZEIGE.get(ergebnis["top"], ergebnis["top"]),
        "klassen": ergebnis["klassen"],
        "rechenzeit_ms": dauer_ms,
        "letztes_bild": bildpfad,
        "modus": "Schattenmodus",
    }
    ha.zustand_setzen(f"sensor.cat_prey_guard{ZUSATZ}_status", status, attr)
    ha.zustand_setzen(
        f"sensor.cat_prey_guard{ZUSATZ}_beute",
        round(ergebnis["beute"] * 100 if ergebnis["katze"] else 0, 1),
        {"friendly_name": NAME_VORN + "Beute-Wahrscheinlichkeit", "unit_of_measurement": "%",
         "state_class": "measurement", "icon": "mdi:rodent"},
    )
    ha.zustand_setzen(
        f"sensor.cat_prey_guard{ZUSATZ}_katze",
        round(ergebnis["katze"] * 100, 1),
        {"friendly_name": NAME_VORN + "Katzen-Wahrscheinlichkeit", "unit_of_measurement": "%",
         "state_class": "measurement", "icon": "mdi:cat"},
    )
    ha.zustand_setzen(
        f"sensor.cat_prey_guard{ZUSATZ}_rechenzeit",
        dauer_ms,
        {"friendly_name": NAME_VORN + "Rechenzeit", "unit_of_measurement": "ms",
         "state_class": "measurement", "icon": "mdi:timer-outline"},
    )


def schleife():
    vorher = None
    letzte_zeit = 0.0
    letzter_dg_sensor = None
    while True:
        cfg = einstellungen()
        start = time.monotonic()
        if letzter_dg_sensor is None or start - letzter_dg_sensor > SENSOR_MAX_ALTER_S:
            durchgang_sensor_senden()
            letzter_dg_sensor = start
        try:
            if not cfg["rtsp_url"] and not cfg["kamera_entitaet"]:
                with Z.lock:
                    Z.status = "keine Kamera eingerichtet"
                time.sleep(5)
                continue
            roh, letzte_zeit_neu = bild_holen(cfg, letzte_zeit)
            if roh is None:
                if cfg["rtsp_url"] and Q.status != "verbunden":
                    with Z.lock:
                        Z.status = "Kamera: " + Q.status
                time.sleep(0.5)
                continue
            letzte_zeit = letzte_zeit_neu
            bild = Image.open(io.BytesIO(roh))
            bild.load()
            bild = ausschnitt(bild, cfg["ausschnitt"])
            klein = mini(bild)
            diff = bewegung(vorher, klein)
            vorher = klein
            with Z.lock:
                Z.letztes_bild = roh
                Z.fehler = None
            jetzt0 = time.monotonic()
            grau = ist_grau(bild)
            if Z.grau is not None and grau != Z.grau:
                Z.umschalt_bis = jetzt0 + UMSCHALT_PAUSE_S
                print("Kamera hat zwischen Farbe und Infrarot umgeschaltet, Bewegung wird kurz ignoriert", flush=True)
            Z.grau = grau
            if jetzt0 < Z.umschalt_bis:
                diff = 0.0
                Z.ruhebild = None
            if diff >= cfg["bewegungsschwelle"]:
                Z.letzte_bewegung = jetzt0
            ruhig = jetzt0 - Z.letzte_bewegung
            flaeche = None
            if diff >= cfg["bewegungsschwelle"] and Z.ruhebild is not None:
                if not Z.dg_punkte:
                    Z.dg_start, Z.dg_ref = dt.datetime.now(), Z.ruhebild
                punkt = durchgang.lage(klein, Z.dg_ref)
                flaeche = punkt[0]
                Z.dg_punkte.append(punkt)
            elif Z.dg_punkte and ruhig >= DURCHGANG_ENDE_S:
                durchgang_abschliessen(cfg)
            elif (not Z.dg_punkte and ruhig >= RUHE_FUER_VERGLEICH_S and jetzt0 >= Z.umschalt_bis
                  and (Z.ruhebild is None or Z.status == "keine Katze")):
                Z.ruhebild = klein
            faellig = jetzt0 - Z.letzte_analyse > HERZSCHLAG_S
            lernen = ruhig >= RUHE_FUER_LERNEN_S and jetzt0 - H.letztes_lernen > LERNEN_ABSTAND_S
            if diff < cfg["bewegungsschwelle"] and not faellig and not lernen:
                with Z.lock:
                    Z.uebersprungen += 1
            else:
                ergebnis, dauer, merkmal = D.analysieren(bild, H.kopie())
                if lernen:
                    a = ergebnis.get("hintergrund_aehnlichkeit")
                    # Nur lernen, wenn das ruhige Bild wirklich nach „keine Katze“ aussieht oder
                    # dem bekannten Hintergrund schon sehr ähnelt (z. B. Lichtwechsel).
                    if ergebnis["katze"] < 0.5 or (a is not None and a >= 0.85):
                        H.hinzufuegen(merkmal)
                        ergebnis["hintergrund_aehnlichkeit"] = 1.0
                    else:
                        H.letztes_lernen = jetzt0
                ergebnis["bewegung"] = round(diff, 2)
                if flaeche is not None:
                    ergebnis["flaeche"] = round(flaeche, 1)
                status = status_aus(ergebnis, cfg, flaeche)
                if Z.dg_punkte:
                    Z.dg_katzenbilder += status in KATZEN_STATUS
                    Z.dg_beutebilder += status == "Katze mit Beute"
                bildpfad = None
                jetzt = time.monotonic()
                geaendert = status != Z.letzter_status_gesendet
                if status != "keine Katze" and (geaendert or jetzt - Z.letztes_speichern > 0.2):
                    bildpfad = speichern(roh, ergebnis, status, cfg)
                    Z.letztes_speichern = jetzt
                elif (cfg["bewegung_sammeln"] and diff >= cfg["bewegungsschwelle"] and jetzt - Z.letztes_speichern > 0.2
                      and (ergebnis.get("hintergrund_aehnlichkeit") or 0) < SAMMELN_MAX_AEHNLICHKEIT):
                    # Sammelmodus: jede Bewegung festhalten, auch wenn keine Katze erkannt wurde.
                    # Daraus entstehen später die Trainingsbilder.
                    bildpfad = speichern(roh, ergebnis, "Bewegung", cfg,
                                         unterordner="bewegung/" + dt.date.today().isoformat())
                    Z.letztes_speichern = jetzt
                if status == "Waschbär" and jetzt - Z.letzte_waschbaer_meldung > WASCHBAER_PAUSE_S:
                    Z.letzte_waschbaer_meldung = jetzt
                    waschbaer_melden(ergebnis, bildpfad)
                if geaendert or jetzt - Z.letzter_sensor > SENSOR_MAX_ALTER_S:
                    sensoren(status, ergebnis, dauer, bildpfad)
                    Z.letzter_sensor = jetzt
                if geaendert:
                    ha.ereignis("cat_prey_guard_erkennung", {"kamera": KAMERA, "status": status, "vorher": Z.letzter_status_gesendet,
                                                            "katze": ergebnis["katze"], "beute": ergebnis["beute"],
                                                            "bild": bildpfad})
                    Z.letzter_status_gesendet = status
                with Z.lock:
                    Z.status = status
                    Z.letztes_ergebnis = ergebnis
                    Z.analysen += 1
                    Z.dauer_letzte_ms = dauer
                    Z.dauer_summe_ms += dauer
                    Z.letzte_analyse = time.monotonic()
        except Exception as exc:  # noqa: BLE001
            meldung = f"{type(exc).__name__}: {exc}"
            kamera_fehler = "HTTP Error 404" in meldung or "URLError" in meldung or "timed out" in meldung
            with Z.lock:
                neu = meldung != Z.fehler
                Z.fehler = meldung
                if kamera_fehler:
                    Z.status = "Kamera nicht erreichbar"
            if neu:  # gleiche Meldung nicht alle paar Sekunden wiederholen
                print("Fehler in der Erkennung:", meldung)
            time.sleep(10 if kamera_fehler else 5)
        pause = cfg["intervall_sekunden"] if not cfg["rtsp_url"] else 0.3
        rest = pause - (time.monotonic() - start)
        if rest > 0:
            time.sleep(rest)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _senden(self, code, inhalt, typ="application/json"):
        if isinstance(inhalt, (dict, list)):
            inhalt = json.dumps(inhalt).encode()
        elif isinstance(inhalt, str):
            inhalt = inhalt.encode()
        self.send_response(code)
        self.send_header("Content-Type", typ)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(inhalt)))
        self.end_headers()
        self.wfile.write(inhalt)

    def _weiter(self, methode, daten=None):
        """Reicht Anfragen unter /k2/ an den Prozess der zweiten Kamera durch."""
        import urllib.error
        import urllib.request
        ziel = f"http://127.0.0.1:{PORT_KAMERA_2}/" + self.path[len("/k2/"):]
        try:
            anfrage = urllib.request.Request(ziel, data=daten if methode == "POST" else None, method=methode)
            with urllib.request.urlopen(anfrage, timeout=30) as antwort:
                return self._senden(antwort.status, antwort.read(), antwort.headers.get("Content-Type", "application/json"))
        except urllib.error.HTTPError as exc:
            return self._senden(exc.code, exc.read(), exc.headers.get("Content-Type", "application/json"))
        except (urllib.error.URLError, OSError):
            return self._senden(503, {"fehler": "Kamera 2 läuft nicht (keine Adresse eingetragen?)"})

    def do_GET(self):
        pfad = self.path.split("?")[0]
        if KAMERA == "1" and pfad == "/k2":
            self.send_response(302)
            self.send_header("Location", "k2/")
            self.end_headers()
            return None
        if KAMERA == "1" and pfad.startswith("/k2/"):
            return self._weiter("GET")
        if pfad in ("/", ""):
            return self._senden(200, SEITE, "text/html; charset=utf-8")
        if pfad == "/api/zustand":
            return self._senden(200, Z.als_dict())
        if pfad == "/api/durchgaenge":
            with Z.lock:
                return self._senden(200, list(reversed(Z.durchgaenge)))
        if pfad == "/api/durchgang_test":
            from urllib.parse import parse_qs, urlparse
            ordner = parse_qs(urlparse(self.path).query).get("ordner", [dt.date.today().isoformat()])[0]
            return self._senden(200, durchgang_test(ordner))
        if pfad == "/api/kameras":
            return self._senden(200, ha.kameras())
        if pfad == "/bild.jpg":
            with Z.lock:
                roh = Z.letztes_bild
            return self._senden(200, roh, "image/jpeg") if roh else self._senden(404, {"fehler": "noch kein Bild"})
        if pfad == "/api/vorschau":
            import base64
            from PIL import ImageDraw
            with Z.lock:
                roh = Z.letztes_bild
            if not roh:
                return self._senden(404, {"fehler": "noch kein Bild"})
            bild = Image.open(io.BytesIO(roh)).convert("RGB")
            cfg = einstellungen()
            try:
                x1, y1, x2, y2 = [float(w) for w in str(cfg["ausschnitt"]).split(",")]
                b, h = bild.size
                ImageDraw.Draw(bild).rectangle((b * x1 / 100, h * y1 / 100, b * x2 / 100, h * y2 / 100), outline=(255, 0, 0), width=3)
            except ValueError:
                pass
            bild.thumbnail((640, 640))
            puffer = io.BytesIO()
            bild.save(puffer, "JPEG", quality=80)
            return self._senden(200, {"jpeg_b64": base64.b64encode(puffer.getvalue()).decode()})
        if pfad == "/archiv.jpg":
            roh = archiv_bild()
            return self._senden(200, roh, "image/jpeg") if roh else self._senden(404, {"fehler": "nichts gewählt"})
        if pfad == "/api/bestof":
            return self._senden(200, bestof_liste())
        if pfad.startswith("/bestof/"):
            ziel = (BESTOF / pfad[len("/bestof/"):]).resolve()
            if ziel.parent == BESTOF.resolve() and ziel.suffix == ".jpg" and ziel.exists():
                return self._senden(200, ziel.read_bytes(), "image/jpeg")
            return self._senden(404, {"fehler": "nicht gefunden"})
        if pfad == "/api/ereignisse":
            liste = []
            for j in sorted(MEDIEN.rglob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)[:30]:
                try:
                    d = json.loads(j.read_text())
                    d["bild"] = str(j.with_suffix(".jpg").relative_to(MEDIEN))
                    liste.append(d)
                except (OSError, ValueError):
                    pass
            return self._senden(200, liste)
        if pfad.startswith("/medien/"):
            ziel = (MEDIEN / pfad[len("/medien/"):]).resolve()
            if MEDIEN.resolve() in ziel.parents and ziel.suffix == ".jpg" and ziel.exists():
                return self._senden(200, ziel.read_bytes(), "image/jpeg")
            return self._senden(404, {"fehler": "nicht gefunden"})
        return self._senden(404, {"fehler": "unbekannt"})

    def do_POST(self):
        pfad = self.path.split("?")[0]
        laenge = int(self.headers.get("Content-Length", 0))
        if laenge > 20_000_000:
            return self._senden(413, {"fehler": "Bild zu groß"})
        daten = self.rfile.read(laenge)
        if KAMERA == "1" and pfad.startswith("/k2/"):
            return self._weiter("POST", daten)
        if pfad == "/api/pruefen":
            if not D.bereit:
                return self._senden(503, {"fehler": "Modell lädt noch"})
            try:
                bild = Image.open(io.BytesIO(daten))
                bild.load()
                # Handyfotos sind oft riesig: vorher verkleinern spart Rechenzeit.
                bild.thumbnail((1024, 1024))
                ergebnis, dauer, _ = D.analysieren(bild)
                cfg = einstellungen()
                status = status_aus(ergebnis, cfg)
                puffer = io.BytesIO()
                bild.convert("RGB").save(puffer, "JPEG", quality=85)
                speichern(puffer.getvalue(), ergebnis, status, cfg, unterordner="testbilder")
                return self._senden(200, {"status": status, "dauer_ms": dauer, **ergebnis})
            except Exception as exc:  # noqa: BLE001
                return self._senden(400, {"fehler": f"{type(exc).__name__}: {exc}"})
        if pfad == "/api/archiv":
            try:
                w = json.loads(daten or b"{}")
            except ValueError:
                return self._senden(400, {"fehler": "ungültig"})
            dateien = archiv_dateien(str(w.get("ordner", "")), int(w.get("offset", 0)), min(int(w.get("anzahl", 9)), 12))
            ARCHIV["dateien"] = dateien
            liste = []
            for i, p in enumerate(dateien):
                try:
                    d = json.loads(p.with_suffix(".json").read_text())
                except (OSError, ValueError):
                    d = {}
                liste.append({"nr": i + 1, "bild": str(p.relative_to(MEDIEN)), "katze": d.get("katze"), "beute": d.get("beute"),
                              "aehnlichkeit": d.get("hintergrund_aehnlichkeit"), "bewegung": d.get("bewegung")})
            gesamt = len(list((MEDIEN / str(w.get("ordner", ""))).rglob("*.jpg"))) if dateien else 0
            return self._senden(200, {"gesamt": gesamt, "bilder": liste})
        if pfad in ("/api/bestof", "/api/bestof_entfernen"):
            try:
                w = json.loads(daten or b"{}")
            except ValueError:
                return self._senden(400, {"fehler": "ungültig"})
            if pfad == "/api/bestof":
                name = bestof_hinzufuegen(str(w.get("bild", "")), w.get("titel", ""))
                if not name:
                    return self._senden(404, {"fehler": "Bild nicht gefunden"})
            elif not bestof_entfernen(w.get("name", "")):
                return self._senden(400, {"fehler": "ungültiger Name"})
            return self._senden(200, bestof_liste())
        if pfad == "/api/hintergrund":
            with Z.lock:
                roh = Z.letztes_bild
            if not roh or not D.bereit:
                return self._senden(503, {"fehler": "noch kein Bild oder Modell"})
            bild = ausschnitt(Image.open(io.BytesIO(roh)), einstellungen()["ausschnitt"])
            H.hinzufuegen(D.merkmal(bild))
            return self._senden(200, {"hintergrund_bilder": len(H.liste)})
        if pfad == "/api/hintergrund_loeschen":
            H.leeren()
            return self._senden(200, {"hintergrund_bilder": 0})
        if pfad == "/api/einstellungen":
            try:
                werte = json.loads(daten or b"{}")
            except ValueError:
                return self._senden(400, {"fehler": "ungültig"})
            erlaubt = {"kamera_entitaet", "bewegungsschwelle", "katzen_schwelle", "beute_schwelle", "intervall_sekunden",
                       "ausschnitt", "hintergrund_schwelle", "waschbaer_schwelle"}
            eigene_speichern(**{k: v for k, v in werte.items() if k in erlaubt})
            return self._senden(200, oeffentlich(einstellungen()))
        return self._senden(404, {"fehler": "unbekannt"})


def speicher_info():
    """Freier Arbeitsspeicher in MB (für die Fehlersuche bei Abstürzen)."""
    try:
        werte = dict(z.split(":", 1) for z in Path("/proc/meminfo").read_text().splitlines())
        return {k: int(werte[k].split()[0]) // 1024 for k in ("MemTotal", "MemAvailable")}
    except (OSError, KeyError, ValueError):
        return {}


def kamera2_betreiben():
    """Startet den Prozess für die zweite Kamera, solange eine Adresse eingetragen ist, und hält ihn am Laufen."""
    import subprocess
    import sys
    prozess, pause = None, 5
    while True:
        gewollt = bool(optionen_roh().get("rtsp_url_2"))
        if gewollt and (prozess is None or prozess.poll() is not None):
            if prozess is not None:
                print(f"Prozess für Kamera 2 beendet (Code {prozess.returncode}), Neustart in {pause} s", flush=True)
                time.sleep(pause)
                pause = min(pause * 2, 300)
            prozess = subprocess.Popen([sys.executable, "-u", "/app/main.py"], env={**os.environ, "CPG_KAMERA": "2"})
            print("Prozess für Kamera 2 gestartet", flush=True)
        elif not gewollt and prozess is not None and prozess.poll() is None:
            prozess.terminate()
            prozess = None
        time.sleep(15)


def main():
    global D
    import faulthandler
    faulthandler.enable()
    print("Arbeitsspeicher (MB):", speicher_info())
    try:
        os.nice(10)  # Home Assistant hat Vorrang.
    except OSError:
        pass
    cfg = einstellungen()
    D = Detector(cfg["rechenkerne"])
    server = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    if KAMERA == "1":
        threading.Thread(target=kamera2_betreiben, daemon=True).start()
    print(f"Cat Prey Guard {VERSION} gestartet (Kamera {KAMERA}), Testseite auf Port {PORT}", flush=True)
    with Z.lock:
        Z.status = "lädt Modell (beim ersten Start einige Minuten)"
    try:
        D.laden()
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        with Z.lock:
            Z.status = "Modell konnte nicht geladen werden"
            Z.fehler = D.fehler
        while True:
            time.sleep(3600)
    from PIL import Image as _Bild
    _, dauer, _ = D.analysieren(_Bild.new("RGB", (640, 360), (90, 90, 90)))
    print(f"Modell geladen. Testlauf: {dauer} ms je Bild, Arbeitsspeicher (MB): {speicher_info()}")
    with Z.lock:
        Z.status = "bereit"
    schleife()


if __name__ == "__main__":
    main()
