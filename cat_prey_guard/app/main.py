"""Cat Prey Guard 0.1 – Bilderkennung im Schattenmodus.

Ablauf: Standbild der Kamera holen -> nur bei Bewegung analysieren -> Ergebnis als Sensoren
an Home Assistant melden, Ereignisbilder speichern. Es wird nichts gesteuert.
"""

import collections
import datetime as dt
import io
import json
import os
import shutil
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import numpy as np
from PIL import Image

import durchgang
import ha
import klappe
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
    "bildbreite": 640,
    "kamera_entitaet": "",
    "ausschnitt": "",
    "hintergrund_schwelle": 0.93,
    "eigene_katzen_schwelle": 0.97,
    "intervall_sekunden": 2.0,
    "bewegungsschwelle": 1.5,
    "katzen_schwelle": 0.65,
    "beute_schwelle": 0.6,
    "rechenkerne": 1,
    "bilder_speichern": True,
    "bewegung_sammeln": True,
    "max_bilder": 3000,
    "klappe_seite": "rechts",
    "klappen_entitaet": klappe.STANDARD_ENTITAET,
    "waschbaer_schwelle": 0.6,
    "benachrichtigung": "",
}

# Spätestens so oft wird auch ohne Bewegung analysiert, damit der Status zurückfällt.
HERZSCHLAG_S = 60
HINTERGRUND = Path(f"/data/hintergrund{ZUSATZ}.npy")
HINTERGRUND_MAX = 30
# Bildmerkmale aus Durchgängen, bei denen die Klappe eine eigene Katze per Chip erkannt hat.
BEKANNTE = Path(f"/data/eigene_katzen{ZUSATZ}.npy")
BEKANNTE_MAX = 400
# Durchgänge, deren Bilder beim ersten Start nachträglich gelernt werden.
BEKANNTE_NACHLERNEN = 60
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
DURCHGAENGE_MAX = 2000
# Markierte Durchgänge (Trainingsbilder). Liegen außerhalb des Archivs, das Aufräumen löscht sie nie.
TRAINING = Path("/media/cat_prey_guard_training")
# Bestätigte Fänge für die Bildergalerie: je Fang ein Titelbild und die ganze Bildserie als eigener
# Ordner. Liegt ebenfalls außerhalb des Archivs und wird nie automatisch gelöscht.
FAENGE = Path("/media/cat_prey_guard_faenge")
# Leerbild ohne gemerkten Hintergrund nur lernen, wenn so lange nichts los war.
RUHE_OHNE_HINTERGRUND_S = 600
# So oft werden die Meldungen der Klappe mit den Durchgängen abgeglichen.
KLAPPE_ABGLEICH_S = 60
# Waschbär-Meldung: höchstens einmal in diesem Abstand aufs Handy, Bilder werden trotzdem alle gespeichert.
WASCHBAER_PAUSE_S = 600
# Das Modell hält eigene Katzen im Infrarotbild oft für Waschbären. Gemeldet wird deshalb erst,
# wenn so lange nach dem letzten Waschbär-Bild keine angelernte Katze per Chip an der Klappe war.
WASCHBAER_WARTEN_S = 60
# Zeitfenster um die Waschbär-Bilder, in dem eine Chipmeldung als dieselbe Begegnung gilt (Sekunden).
WASCHBAER_CHIP_VOR_S = 30
WASCHBAER_CHIP_NACH_S = 45
# Einzelne Ausreißer-Bilder zählen nicht als Waschbär.
WASCHBAER_MIN_BILDER = 3
KATZEN_STATUS = ("Katze ohne Beute", "Katze mit Beute")
# Ein Durchgang wird auch gespeichert, wenn nur „Waschbär“ erkannt wurde: Nachts im Infrarotbild
# hält das Modell eigene Katzen oft für Waschbären, solche Durchgänge fehlten sonst ganz.
TIER_STATUS = KATZEN_STATUS + ("Waschbär",)
# Ringpuffer der letzten Kamerabilder (Sekunden). Muss länger sein als der Abgleich mit der Klappe
# plus die Zeit vor der Meldung, damit zu jeder Klappenmeldung noch Bilder da sind.
PUFFER_S = 150
# Takt, auf den Bewegungsschwelle, Richtung und Lernen abgestimmt sind (Sekunden). Liefert die Kamera
# mehr Bilder, werden alle gespeichert und auf Beute geprüft; diese Auswertungen behalten den Takt.
TAKT_S = 0.28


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


def eingerichtet(cfg=None):
    """Ob für diese Kamera eine Bildquelle eingetragen ist."""
    cfg = cfg or einstellungen()
    return bool(cfg["rtsp_url"] or cfg["kamera_entitaet"])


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
        # Sieht das Bild Aufnahmen der eigenen Katzen (per Chip bestätigt) sehr ähnlich, ist es kein
        # Waschbär: Das allgemeine Modell hält die eigenen Katzen oft dafür, vor allem im Infrarotbild.
        if (ergebnis.get("eigene_katze") or 0) < cfg["eigene_katzen_schwelle"]:
            return "Waschbär"
        ergebnis["waschbaer_umgestuft"] = True
        return "Katze mit Beute" if ergebnis["beute"] >= cfg["beute_schwelle"] else "Katze ohne Beute"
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
        self.letztes_aktuell = 0.0
        self.letzte_bewegung = time.monotonic()
        self.grau = None
        self.umschalt_bis = 0.0
        self.ruhebild = None
        self.dg_punkte = []
        self.dg_letzter_punkt = 0.0
        self.sensor_offen = False
        self.dg_ref = None
        self.dg_start = None
        self.dg_katzenbilder = 0
        self.dg_tierbilder = 0
        self.dg_merkmale = []
        self.merkmale_offen = {}
        self.puffer = collections.deque()
        self.klappe_gesichert = set()
        self.dg_beutebilder = 0
        self.dg_bilder = []
        self.verpasst = []
        self.klappe_24h = None
        self.letzte_waschbaer_meldung = 0.0
        self.wb_kandidat = None
        self.wb_verworfen = []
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
                "eingerichtet": eingerichtet(),
                "kamera2_eingerichtet": bool(optionen_roh().get("rtsp_url_2")),
                "waschbaer_verworfen": list(self.wb_verworfen),
                "eigene_katzen_bilder": len(B),
                "waschbaer_umgestuft": B.umgestuft,
                "bilder_pro_s_gemessen": bildrate(self.puffer),
            }


def bildrate(puffer):
    """Tatsächlich angekommene Bilder je Sekunde im Ringpuffer, None ohne genug Bilder."""
    if len(puffer) < 2:
        return None
    dauer = (puffer[-1][0] - puffer[0][0]).total_seconds()
    return round((len(puffer) - 1) / dauer, 1) if dauer > 0 else None


ARCHIV = {"dateien": []}


def archiv_dateien(ordner, offset, anzahl):
    wurzel = MEDIEN.resolve()
    basis = (MEDIEN / (ordner or "")).resolve()
    if basis != wurzel and wurzel not in basis.parents:
        return []
    alle = sorted(eigene_bilder(basis), key=lambda p: p.stat().st_mtime, reverse=True)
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
                "status": Q.status, "fehler": Q.fehler, "verbindungsaufbauten": Q.verbindungen,
                "bild_alter_s": Q.bild_alter(), "stillstaende": Q.stillstaende}
    return {"art": "Home-Assistant-Kamera", "adresse": cfg["kamera_entitaet"], "status": None, "fehler": None}


class Hintergrund:
    """Merkmale leerer Bilder (ohne Katze). Bilder, die einem davon sehr ähneln, gelten als leer.

    Gemerkt wird auch der Bildausschnitt, zu dem die Bilder gehören. Ändert er sich, passen die
    alten Bilder nicht mehr und werden verworfen.
    """

    def __init__(self):
        self.lock = threading.Lock()
        self.liste = []
        self.ausschnitt = None
        try:
            self.liste = list(np.load(HINTERGRUND))
        except (OSError, ValueError):
            pass
        try:
            self.ausschnitt = json.loads(HINTERGRUND.with_suffix(".json").read_text()).get("ausschnitt")
        except (OSError, ValueError):
            pass
        self.letztes_lernen = 0.0

    def ausschnitt_pruefen(self, ausschnitt):
        """Verwirft die gemerkten Bilder, wenn sie zu einem anderen Bildausschnitt gehören."""
        ausschnitt = str(ausschnitt or "")
        if self.ausschnitt is None:
            self._ausschnitt_merken(ausschnitt)  # ältere Versionen: Ausschnitt nicht bekannt, übernehmen
        elif ausschnitt != self.ausschnitt:
            print("Bildausschnitt geändert, gemerkte leere Bilder werden verworfen", flush=True)
            self.leeren()
            self._ausschnitt_merken(ausschnitt)

    def _ausschnitt_merken(self, ausschnitt):
        self.ausschnitt = ausschnitt
        try:
            HINTERGRUND.with_suffix(".json").write_text(json.dumps({"ausschnitt": ausschnitt}))
        except OSError:
            pass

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


class BekannteKatzen:
    """Merkmale von Bildern der eigenen Katzen, gelernt aus Durchgängen mit Chipmeldung der Klappe.

    Je Merkmal wird der Durchgang (Startzeit) gemerkt, damit sich die Trennschärfe ohne
    Selbstvergleich auswerten lässt (Bilder eines Durchgangs sind sich fast gleich).
    """

    def __init__(self):
        self.lock = threading.Lock()
        self.merkmale = np.zeros((0, 512), dtype=np.float32)
        self.gruppen = []
        self.umgestuft = 0
        try:
            self.merkmale = np.load(BEKANNTE).astype(np.float32)
            self.gruppen = json.loads(BEKANNTE.with_suffix(".json").read_text())["gruppen"]
        except (OSError, ValueError, KeyError):
            self.merkmale, self.gruppen = np.zeros((0, 512), dtype=np.float32), []
        if len(self.gruppen) != len(self.merkmale):
            self.merkmale, self.gruppen = np.zeros((0, 512), dtype=np.float32), []

    def __len__(self):
        return len(self.gruppen)

    def hinzufuegen(self, merkmale, gruppe):
        if not merkmale:
            return
        with self.lock:
            neu = np.stack(merkmale).astype(np.float32)
            if self.merkmale.shape[1:] != neu.shape[1:]:
                self.merkmale, self.gruppen = np.zeros((0,) + neu.shape[1:], dtype=np.float32), []
            self.merkmale = np.concatenate([self.merkmale, neu])[-BEKANNTE_MAX:]
            self.gruppen = (self.gruppen + [gruppe] * len(neu))[-BEKANNTE_MAX:]
            try:
                np.save(BEKANNTE, self.merkmale)
                BEKANNTE.with_suffix(".json").write_text(json.dumps({"gruppen": self.gruppen}))
            except OSError as exc:
                print("Bilder der eigenen Katzen nicht gespeichert:", exc, flush=True)

    def aehnlichkeit(self, merkmal):
        """Größte Ähnlichkeit zu einem Bild der eigenen Katzen, None ohne gelernte Bilder."""
        with self.lock:
            if not len(self.merkmale) or self.merkmale.shape[1] != len(merkmal):
                return None
            return float(np.max(self.merkmale @ merkmal))

    def auswertung(self, hintergrund, schwelle):
        """Trennschärfe: Ähnlichkeit jedes Katzenbilds zu den Bildern anderer Durchgänge
        im Vergleich zur Ähnlichkeit leerer Bilder."""
        with self.lock:
            m, g = self.merkmale.copy(), list(self.gruppen)
        if len(m) < 2:
            return {"bilder": len(m)}
        g = np.array(g)
        sim = m @ m.T
        sim[g[:, None] == g[None, :]] = -1.0
        katzen = sim.max(axis=1)
        katzen = katzen[katzen > -1.0]
        leer = (np.stack(hintergrund) @ m.T).max(axis=1) if hintergrund else np.array([])

        def verteilung(x):
            if not len(x):
                return None
            q = np.percentile(x, [5, 25, 50, 75, 95])
            return {"anzahl": int(len(x)), "min": round(float(x.min()), 4), "p5": round(float(q[0]), 4),
                    "p25": round(float(q[1]), 4), "median": round(float(q[2]), 4), "p75": round(float(q[3]), 4),
                    "p95": round(float(q[4]), 4), "max": round(float(x.max()), 4),
                    "ab_schwelle": round(float(np.mean(x >= schwelle)), 3)}

        return {"bilder": len(m), "durchgaenge": len(set(g.tolist())), "schwelle": schwelle,
                "katzen_gegen_andere_durchgaenge": verteilung(katzen), "leere_bilder": verteilung(leer)}


B = BekannteKatzen()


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
        Q.sicherstellen(cfg["rtsp_url"], cfg["rtsp_benutzer"], cfg["rtsp_passwort"], cfg["bilder_pro_sekunde"],
                         cfg["bildbreite"])
        roh, zeit = Q.naechstes()
        return (roh, zeit) if roh is not None else (None, letzte_zeit)
    Q.anhalten()
    if not cfg["kamera_entitaet"]:
        return None, letzte_zeit
    return ha.kamerabild(cfg["kamera_entitaet"]), time.monotonic()


def vergleichsbild(verlauf, zeit):
    """Neuestes Bild aus dem Verlauf, das mindestens einen Takt alt ist, sonst das älteste.

    Direkt aufeinanderfolgende Bilder unterscheiden sich bei hoher Bildrate kaum. Der feste Abstand
    hält die Bewegungsschwelle unabhängig von der Bildrate. Ältere Bilder fallen aus dem Verlauf.
    """
    while len(verlauf) > 1 and zeit - verlauf[1][0] >= TAKT_S:
        verlauf.popleft()
    return verlauf[0][1] if verlauf else None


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


# Farbunterschied zwischen den Kanälen: darunter Infrarotbild, darüber Farbbild. Dazwischen gilt weiter,
# was vorher war. Sonst springt die Einstufung in der Dämmerung hin und her und jede Umschaltpause
# verdeckt Bewegungen.
GRAU_BIS = 3.0
FARBE_AB = 6.0


def ist_grau(bild, vorher=None):
    """True bei Infrarot-/Schwarzweißbild (kaum Farbunterschied zwischen den Kanälen)."""
    x = np.asarray(bild.convert("RGB").resize((32, 24)), dtype=np.int16)
    farbe = float(np.mean(x.max(axis=2) - x.min(axis=2)))
    return farbe < (GRAU_BIS if vorher is False else FARBE_AB)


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
    # Die Galerie zeigt nur eine begrenzte Zahl Bilder: dort höchstens eins je Takt, damit sie weit zurückreicht.
    if unterordner is None and status in TIER_STATUS and time.monotonic() - Z.letztes_aktuell >= TAKT_S:
        Z.letztes_aktuell = time.monotonic()
        aktuell_ablegen(bild_bytes, jetzt, name)
    ZAEHLER["gespeichert"] += 1
    if ZAEHLER["gespeichert"] % 1000 == 1:  # nicht bei jedem Bild das ganze Archiv durchzählen
        # Im Hintergrund: Bei großem Archiv dauert das Sekunden, in denen sonst Bilder verloren gingen.
        threading.Thread(target=aufraeumen, args=(cfg["max_bilder"],), daemon=True).start()
    return str((ordner / f"{name}.jpg").relative_to(MEDIEN))


ZAEHLER = {"gespeichert": 0, "aktuell": 0}
# Kopien der neuesten Katzenbilder, damit Bildergalerien mit Höchstzahl immer die jüngsten zeigen.
AKTUELL = MEDIEN / "aktuell"
AKTUELL_MAX = 500
ANDERE_KAMERAS = {"kamera2", "kamera3", "kamera4"} if KAMERA == "1" else set()


def eigene_bilder(basis=None):
    """Alle Archivbilder dieser Kamera, ohne die Kopien in „aktuell“ und ohne Ordner anderer Kameras."""
    basis = basis or MEDIEN
    wurzel = MEDIEN.resolve()
    for p in basis.rglob("*.jpg"):
        teile = p.resolve().relative_to(wurzel).parts
        if teile and (teile[0] == "aktuell" or teile[0] in ANDERE_KAMERAS):
            continue
        yield p


def aktuell_ablegen(bild_bytes, jetzt, name):
    try:
        ziel = AKTUELL / jetzt.strftime("%Y-%m-%d")
        ziel.mkdir(parents=True, exist_ok=True)
        (ziel / f"{name}.jpg").write_bytes(bild_bytes)
        ZAEHLER["aktuell"] += 1
        if ZAEHLER["aktuell"] % 20 == 0:
            aktuell_kuerzen()
    except OSError as exc:
        print("Bild für „aktuell“ nicht abgelegt:", exc, flush=True)


def aktuell_kuerzen():
    """Behält in „aktuell“ nur die neuesten Bilder und entfernt leere Tagesordner."""
    alte = sorted(AKTUELL.rglob("*.jpg"), key=lambda p: p.stat().st_mtime)
    for alt in alte[: max(0, len(alte) - AKTUELL_MAX)]:
        alt.unlink(missing_ok=True)
    for leer in AKTUELL.iterdir():
        if leer.is_dir() and not any(leer.iterdir()):
            leer.rmdir()


def ist_tierbild(pfad):
    """True für Archivbilder mit Katze oder „Waschbär“ (Dateiname endet auf den Status)."""
    status = pfad.stem.split("_", 2)[-1]
    return status.startswith("Katze") or status.startswith("Waschbaer")


def aktuell_auffuellen():
    """Ergänzt „aktuell“ beim Start um die neuesten Tierbilder, die dort noch fehlen.

    Bis 0.7.5 kamen Bilder mit dem Status „Waschbär“ nicht nach „aktuell“. Nachts im Infrarotbild
    und seit der Waschbär-Klasse auch tagsüber oft sind das aber die eigenen Katzen, deshalb blieb
    die Galerie fast leer. Fehlende Bilder werden hier nachgetragen.
    """
    wurzel = MEDIEN.resolve()
    bilder = sorted((p for p in eigene_bilder() if ist_tierbild(p) and p.parent.parent.resolve() == wurzel),
                    key=lambda p: p.stat().st_mtime, reverse=True)[:AKTUELL_MAX]
    neu = 0
    for p in bilder:
        ziel = AKTUELL / p.parent.name
        if (ziel / p.name).exists():
            continue
        ziel.mkdir(parents=True, exist_ok=True)
        try:
            (ziel / p.name).write_bytes(p.read_bytes())
            st = p.stat()
            os.utime(ziel / p.name, (st.st_atime, st.st_mtime))  # Alter erhalten, sonst kürzt „aktuell“ falsch
            neu += 1
        except OSError:
            pass
    if neu:
        aktuell_kuerzen()
    print(f"„aktuell“ um {neu} Bilder ergänzt", flush=True)


def aufraeumen(maximal):
    bilder = sorted(eigene_bilder(), key=lambda p: p.stat().st_mtime)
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
    if not liste or not eingerichtet():
        return
    erg = {k: v for k, v in liste[-1].items() if k != "bildliste"}
    ha.zustand_setzen(f"sensor.cat_prey_guard{ZUSATZ}_durchgang", erg.get("richtung"),
                      {"friendly_name": NAME_VORN + "letzter Durchgang", "icon": "mdi:swap-horizontal",
                       "modus": "Schattenmodus", "kamera": KAMERA, **erg,
                       "letzte": [{k: d.get(k) for k in ("zeit", "richtung", "dauer_s", "bilder", "beutebilder", "beute_wert")}
                                  | {"katze": (d.get("klappe") or {}).get("katze")}
                                  for d in reversed(liste[-10:])]})


def durchgang_abschliessen(cfg):
    """Wertet die gesammelten Bilder eines Durchgangs aus und meldet Richtung und Eckdaten."""
    punkte, start = Z.dg_punkte, Z.dg_start
    katzenbilder, beutebilder, bilder = Z.dg_katzenbilder, Z.dg_beutebilder, Z.dg_bilder
    tierbilder, merkmale = Z.dg_tierbilder, Z.dg_merkmale
    Z.dg_punkte, Z.dg_ref, Z.dg_start, Z.dg_katzenbilder, Z.dg_beutebilder, Z.dg_bilder = [], None, None, 0, 0, []
    Z.dg_tierbilder, Z.dg_merkmale = 0, []
    erg = durchgang.auswerten(punkte, cfg["klappe_seite"])
    if erg is None or tierbilder == 0:
        return
    erg["bilder"] = len(bilder)
    ende = dt.datetime.now()
    # Merkmale bis zur Chipmeldung aufheben; bestätigt die Klappe eine eigene Katze, werden sie gelernt.
    with Z.lock:
        Z.merkmale_offen[start.isoformat(timespec="seconds")] = merkmale
        for alt in sorted(Z.merkmale_offen)[:-20]:
            del Z.merkmale_offen[alt]
    erg.update({"zeit": start.isoformat(timespec="seconds"),
                "dauer_s": round(max(0.0, (ende - start).total_seconds() - DURCHGANG_ENDE_S), 1),
                "katzenbilder": katzenbilder, "beutebilder": beutebilder,
                "waschbaerbilder": tierbilder - katzenbilder})
    # Beute für den ganzen Durchgang bewerten (nur Schattenmodus: wird gemeldet, nichts gesperrt).
    erg.update(durchgang.beute_bewerten(bilder, cfg["katzen_schwelle"]) or {})
    erg["beute_verdacht"] = bool(erg.get("beute_wert") is not None and erg["beute_wert"] >= cfg["beute_schwelle"])
    erg["bildliste"] = [b for b in bilder if b.get("bild")]
    with Z.lock:
        Z.durchgaenge = (Z.durchgaenge + [erg])[-DURCHGAENGE_MAX:]
        liste = list(Z.durchgaenge)
    try:
        DURCHGAENGE.write_text(json.dumps(liste))
    except OSError:
        pass
    durchgang_sensor_senden()
    ha.ereignis("cat_prey_guard_durchgang", {"kamera": KAMERA, **{k: v for k, v in erg.items() if k != "bildliste"}})
    print(f"Durchgang: {erg['richtung']} ({erg['bilder']} Bilder, {erg['dauer_s']} s, Beute {erg.get('beute_wert')})", flush=True)


def durchgaenge_speichern():
    with Z.lock:
        liste = list(Z.durchgaenge)
    try:
        DURCHGAENGE.write_text(json.dumps(liste))
    except OSError as exc:
        print("Durchgänge nicht gespeichert:", exc, flush=True)


def puffer_anhaengen(roh):
    jetzt = dt.datetime.now()
    grenze = jetzt - dt.timedelta(seconds=PUFFER_S)
    with Z.lock:
        Z.puffer.append((jetzt, roh))
        while Z.puffer and Z.puffer[0][0] < grenze:
            Z.puffer.popleft()


def klappe_bilder_sichern(meldungen, cfg):
    """Sichert Bilder rund um Klappenmeldungen, zu denen die Kamera keinen Durchgang aufgezeichnet hat.

    Die Bewegungserkennung verpasst manchmal eine Katze (z. B. sehr schneller Durchgang). Die Bilder
    kommen dann aus dem Ringpuffer und liegen im Ordner „klappe/<Tag>“.
    """
    if not cfg["bilder_speichern"]:
        return
    jetzt = dt.datetime.now()
    grenze = (jetzt - dt.timedelta(seconds=PUFFER_S + 60)).isoformat(timespec="seconds")
    with Z.lock:
        puffer = list(Z.puffer)
        dgs = [d for d in Z.durchgaenge if d["zeit"] >= grenze]
        Z.klappe_gesichert = {z for z in Z.klappe_gesichert if z >= grenze}
        erledigt = set(Z.klappe_gesichert)
    frisch = [m for m in meldungen if m["zeit"] >= grenze]
    auswahl = klappe.zu_sichern(puffer, frisch, dgs, jetzt, erledigt)
    with Z.lock:
        Z.klappe_gesichert |= erledigt
    for m, bilder in auswahl:
        ordner = MEDIEN / "klappe" / m["zeit"][:10]
        ordner.mkdir(parents=True, exist_ok=True)
        wer = (m["katze"] or "unbekannt").replace(" ", "_")
        for zeit, roh in bilder:
            name = zeit.strftime("%H%M%S_%f")[:-3] + f"_Klappe_{wer}"
            (ordner / f"{name}.jpg").write_bytes(roh)
            (ordner / f"{name}.json").write_text(json.dumps({"zeit": zeit.isoformat(), "status": "Klappe", "klappe": m}))
        print(f"Klappenmeldung ohne Kamera-Durchgang ({m['text'] or m['aktion']}): {len(bilder)} Bilder gesichert", flush=True)


def bekannte_nachlernen():
    """Lernt beim ersten Start die Bilder älterer Durchgänge mit Chipmeldung einer eigenen Katze."""
    if len(B):
        return
    cfg = einstellungen()
    with Z.lock:
        liste = [d for d in reversed(Z.durchgaenge) if (d.get("klappe") or {}).get("katze") and d.get("bildliste")]
    anzahl = 0
    for d in liste[:BEKANNTE_NACHLERNEN]:
        merkmale = []
        for b in d["bildliste"]:
            pfad = MEDIEN / b["bild"]
            if not ist_tierbild(pfad) or not pfad.is_file():
                continue
            try:
                bild = Image.open(pfad)
                bild.load()
                merkmale.append(D.merkmal(ausschnitt(bild, cfg["ausschnitt"])))
            except Exception as exc:  # noqa: BLE001
                print("Bild nicht gelernt:", pfad.name, exc, flush=True)
            time.sleep(0.2)  # Live-Erkennung hat Vorrang
        B.hinzufuegen(merkmale, d["zeit"])
        anzahl += len(merkmale)
    print(f"Eigene Katzen: {anzahl} Bilder aus {min(len(liste), BEKANNTE_NACHLERNEN)} Durchgängen gelernt", flush=True)


def klappe_abgleichen():
    """Holt die Meldungen der Klappe und hängt sie an die Durchgänge (Katze und Richtung laut Chip)."""
    cfg = einstellungen()
    jetzt = dt.datetime.now()
    with Z.lock:
        offen = [d for d in Z.durchgaenge if "klappe" not in d]
    seit = jetzt - dt.timedelta(hours=24)
    if offen:
        seit = min(seit, dt.datetime.fromisoformat(offen[0]["zeit"]) - dt.timedelta(minutes=2))
    meldungen = klappe.ereignisse(seit, cfg["klappen_entitaet"])
    if meldungen is None:
        return
    with Z.lock:
        geaendert = klappe.zuordnen(Z.durchgaenge, meldungen, jetzt)
        geaendert += klappe.verdacht_beim_rausgehen_loeschen(Z.durchgaenge)
        # Für die Übersicht: Klappenmeldungen der letzten 24 Stunden ohne Kamerabilder.
        grenze = (jetzt - dt.timedelta(hours=24)).isoformat()
        letzte = [m for m in meldungen if m["zeit"] >= grenze]
        Z.verpasst = klappe.verpasst([d for d in Z.durchgaenge if d["zeit"] >= grenze[:19]], letzte)
        Z.klappe_24h = len([m for m in letzte if m["katze"]])
        bestaetigt = [(d["zeit"], Z.merkmale_offen.pop(d["zeit"])) for d in Z.durchgaenge
                      if d["zeit"] in Z.merkmale_offen and (d.get("klappe") or {}).get("katze")]
    for zeit, merkmale in bestaetigt:
        B.hinzufuegen(merkmale, zeit)
    klappe_bilder_sichern(meldungen, cfg)
    if geaendert:
        durchgaenge_speichern()
        durchgang_sensor_senden()


def alte_nachtragen():
    """Ergänzt ältere Durchgänge (vor 0.7.0) um ihre Bilder und den Beute-Wert pro Durchgang.

    Die Bilder liegen mit Uhrzeit im Namen im Tagesordner bzw. unter „bewegung“; die Werte je Bild
    stehen in der JSON-Datei daneben.
    """
    cfg = einstellungen()
    with Z.lock:
        offen = [d for d in Z.durchgaenge if "bildliste" not in d]
    if not offen:
        return
    for d in offen:
        beginn = dt.datetime.fromisoformat(d["zeit"])
        ende = beginn + dt.timedelta(seconds=float(d.get("dauer_s") or 0) + 2)
        bilder = []
        tage = {beginn.date().isoformat(), ende.date().isoformat()}
        for tag in tage:
            for basis in (MEDIEN / tag, MEDIEN / "bewegung" / tag):
                if not basis.is_dir():
                    continue
                for j in basis.glob("*.json"):
                    try:
                        w = json.loads(j.read_text())
                        t = dt.datetime.fromisoformat(w["zeit"])
                    except (OSError, ValueError, KeyError):
                        continue
                    if beginn - dt.timedelta(seconds=1) <= t <= ende and j.with_suffix(".jpg").exists():
                        bilder.append((t, {"bild": str(j.with_suffix(".jpg").relative_to(MEDIEN)), "katze": w.get("katze"),
                                           "beute": w.get("beute"), "flaeche": w.get("flaeche")}))
        bilder = [b for _, b in sorted(bilder, key=lambda x: x[0])]
        with Z.lock:
            d["bildliste"] = bilder
            d.update(durchgang.beute_bewerten(bilder, cfg["katzen_schwelle"]) or {})
            if d.get("beute_wert") is not None:
                d["beute_verdacht"] = d["beute_wert"] >= cfg["beute_schwelle"]
    durchgaenge_speichern()
    print(f"{len(offen)} ältere Durchgänge um Bilder und Beute-Wert ergänzt", flush=True)


KLAPPE_NEU_PRUEFEN = Path(f"/data/klappe_neu_geprueft{ZUSATZ}")


def klappe_neu_pruefen():
    """0.7.0 hat nur den ersten Tag des Verlaufs gelesen. Durchgänge ohne gefundene Meldung einmal neu prüfen."""
    if KLAPPE_NEU_PRUEFEN.exists():
        return
    with Z.lock:
        for d in Z.durchgaenge:
            if "klappe" in d and d["klappe"] is None:
                del d["klappe"]
    durchgaenge_speichern()
    try:
        KLAPPE_NEU_PRUEFEN.write_text("1")
    except OSError:
        pass


def klappe_schleife():
    try:
        klappe_neu_pruefen()
        alte_nachtragen()
    except Exception:  # noqa: BLE001
        traceback.print_exc()
    while True:
        cfg = einstellungen()
        if not cfg["rtsp_url"] and not cfg["kamera_entitaet"]:
            time.sleep(KLAPPE_ABGLEICH_S)
            continue
        try:
            klappe_abgleichen()
        except Exception:  # noqa: BLE001
            traceback.print_exc()
        time.sleep(KLAPPE_ABGLEICH_S)


BEUTE_ARTEN = ("keine", "maus", "vogel", "sonstiges")


def training_name(eintrag):
    """Ordnername eines markierten Durchgangs unter TRAINING/<beute>."""
    name = eintrag["zeit"].replace(":", "").replace("-", "") + (f"_k{KAMERA}" if KAMERA != "1" else "")
    katze = (eintrag.get("klappe") or {}).get("katze")
    if katze:
        name += "_" + "".join(c for c in katze if c.isalnum())[:20]
    return name


def markieren(zeit, beute):
    """Markiert einen Durchgang von Hand (Beute ja/nein) und sichert seine Bilder als Trainingsbilder.

    Die Bilder werden nach TRAINING/<beute>/<Durchgang> kopiert, mit einer info.json dazu.
    Ohne Beuteangabe wird die Markierung wieder entfernt.
    """
    if beute not in BEUTE_ARTEN and beute not in ("", None):
        return None
    with Z.lock:
        d = next((x for x in Z.durchgaenge if x.get("zeit") == zeit), None)
        if d is None:
            return None
        if beute:
            d["markierung"] = {"beute": beute, "am": dt.datetime.now().isoformat(timespec="seconds")}
        else:
            d.pop("markierung", None)
        eintrag = json.loads(json.dumps(d))
    name = training_name(eintrag)
    alte = [p for p in TRAINING.glob(f"*/{name}") if p.is_dir()] if TRAINING.exists() else []
    if beute:
        ziel = TRAINING / beute / name
        if alte and alte[0] != ziel:
            ziel.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(alte[0]), str(ziel))
            alte = alte[1:]
        ziel.mkdir(parents=True, exist_ok=True)
        kopiert = 0
        for b in eintrag.get("bildliste", []):
            quelle = (MEDIEN / b["bild"]).resolve()
            if MEDIEN.resolve() in quelle.parents and quelle.exists():
                (ziel / quelle.name).write_bytes(quelle.read_bytes())
                kopiert += 1
        (ziel / "info.json").write_text(json.dumps({**eintrag, "kamera": KAMERA}, ensure_ascii=False, indent=1))
        eintrag["trainingsbilder"] = sum(1 for _ in ziel.glob("*.jpg"))
    for p in alte:
        shutil.rmtree(p, ignore_errors=True)
    durchgaenge_speichern()
    try:
        fang_aus_markierung(eintrag)
    except OSError as exc:
        print("Fang nicht in die Galerie übernommen:", exc, flush=True)
    return eintrag


FANG_NAMEN = {"maus": "Maus", "vogel": "Vogel", "sonstiges": "Beute"}


def fang_name(zeit, katze, beute):
    """Ordnername eines Fangs, z. B. 2026-01-31_081500_Mieze_mit_Maus (nach Zeit sortierbar)."""
    wer = "".join(c for c in (katze or "") if c.isalnum())[:20] or "Katze"
    return f"{zeit[:10]}_{zeit[11:19].replace(':', '')}_{wer}_mit_{FANG_NAMEN[beute]}"


def fang_entfernen(zeit):
    """Entfernt den Fang dieser Kamera mit genau dieser Zeit aus der Galerie."""
    entfernt = False
    for info in list(FAENGE.glob("serien/*/info.json")):
        try:
            d = json.loads(info.read_text())
        except (OSError, ValueError):
            continue
        if d.get("zeit") == zeit and d.get("kamera") == KAMERA:
            shutil.rmtree(info.parent, ignore_errors=True)
            if d.get("titelbild"):
                (FAENGE / "titelbilder" / Path(d["titelbild"]).name).unlink(missing_ok=True)
            entfernt = True
    return entfernt


def fang_ablegen(zeit, katze, beute, bilder, titelbild=None):
    """Legt einen bestätigten Fang mit seiner Bildserie für die Galerie ab.

    bilder: Pfade in zeitlicher Reihenfolge, Dateinamen beginnen mit HHMMSS_mmm. Datum und Uhrzeit
    stehen danach vorn im Dateinamen, damit Bildergalerien sie lesen und richtig sortieren können.
    titelbild: Dateiname aus der Serie, sonst das Bild mit dem höchsten Beute-Wert.
    """
    bilder = [p for p in bilder if p.is_file()]
    if beute not in FANG_NAMEN or not bilder:
        return None
    if titelbild and titelbild not in {p.name for p in bilder}:
        return None

    def beute_wert(p):
        try:
            return float(json.loads(p.with_suffix(".json").read_text()).get("beute") or 0)
        except (OSError, ValueError, TypeError):
            return 0.0

    titel = next((p for p in bilder if p.name == titelbild), None) or max(bilder, key=beute_wert)
    fang_entfernen(zeit)
    name = fang_name(zeit, katze, beute)
    text = name[18:]
    serie = FAENGE / "serien" / name
    serie.mkdir(parents=True, exist_ok=True)
    (FAENGE / "titelbilder").mkdir(parents=True, exist_ok=True)

    def neuer_name(p):
        return f"{zeit[:10].replace('-', '')}_{p.stem[:10]}_{text}.jpg"

    for p in bilder:
        shutil.copy2(p, serie / neuer_name(p))
    shutil.copy2(titel, FAENGE / "titelbilder" / neuer_name(titel))
    info = {"name": name, "zeit": zeit, "katze": katze or None, "beute": beute, "kamera": KAMERA,
            "bilder": len(bilder), "titelbild": neuer_name(titel)}
    (serie / "info.json").write_text(json.dumps(info, ensure_ascii=False, indent=1))
    return info


def fang_aus_archiv(von, bis, katze, beute, titelbild=None):
    """Fang aus älteren Archivbildern nachtragen, auch wenn es dazu keinen gespeicherten Durchgang gibt."""
    try:
        a, b = dt.datetime.fromisoformat(von), dt.datetime.fromisoformat(bis)
    except (TypeError, ValueError):
        return None
    if a.date() != b.date() or b < a:
        return None
    tag, erste, letzte = a.strftime("%Y-%m-%d"), a.strftime("%H%M%S"), b.strftime("%H%M%S")
    bilder = [p for ordner in (MEDIEN / tag, MEDIEN / "bewegung" / tag) for p in ordner.glob("*.jpg")
              if erste <= p.name[:6] <= letzte]
    return fang_ablegen(a.isoformat(timespec="seconds"), katze, beute, sorted(bilder, key=lambda p: p.name), titelbild)


def faenge_liste():
    """Alle bestätigten Fänge (aller Kameras), neueste zuerst."""
    liste = []
    for info in FAENGE.glob("serien/*/info.json"):
        try:
            liste.append(json.loads(info.read_text()))
        except (OSError, ValueError):
            pass
    return sorted(liste, key=lambda d: d.get("zeit", ""), reverse=True)


def fang_aus_markierung(eintrag):
    """Übernimmt einen als Beute markierten Durchgang in die Galerie, sonst wird er dort entfernt."""
    zeit = eintrag["zeit"]
    beute = (eintrag.get("markierung") or {}).get("beute")
    if beute not in FANG_NAMEN:
        fang_entfernen(zeit)
        return None
    # Hat das Aufräumen das Archivbild schon gelöscht, gibt es noch die Kopie bei den Trainingsbildern.
    training = {p.name: p for p in TRAINING.glob(f"{beute}/{training_name(eintrag)}/*.jpg")}
    bilder, werte = [], {}
    for b in eintrag.get("bildliste") or []:
        if not b.get("bild"):
            continue
        p = MEDIEN / b["bild"]
        p = p if p.is_file() else training.get(p.name)
        if p:
            bilder.append(p)
            werte[p.name] = b.get("beute") or 0
    if not bilder:
        return None
    return fang_ablegen(zeit, (eintrag.get("klappe") or {}).get("katze"), beute, bilder, max(werte, key=werte.get))


def faenge_auffuellen():
    """Trägt beim Start markierte Fänge nach, die noch nicht in der Galerie liegen."""
    vorhanden = {(d.get("zeit"), d.get("kamera")) for d in faenge_liste()}
    with Z.lock:
        liste = json.loads(json.dumps([d for d in Z.durchgaenge if d.get("markierung")]))
    for d in liste:
        if d["markierung"].get("beute") in FANG_NAMEN and (d["zeit"], KAMERA) not in vorhanden:
            try:
                fang_aus_markierung(d)
            except OSError as exc:
                print("Fang nicht in die Galerie übernommen:", exc, flush=True)


def beute_auswertung():
    """Wie gut trennt der Beute-Wert pro Durchgang die von Hand markierten Durchgänge?"""
    with Z.lock:
        markiert = [d for d in Z.durchgaenge if d.get("markierung") and d.get("beute_wert") is not None]
    mit = sorted(d["beute_wert"] for d in markiert if d["markierung"]["beute"] in ("maus", "vogel", "sonstiges"))
    ohne = sorted(d["beute_wert"] for d in markiert if d["markierung"]["beute"] == "keine")
    schwellen = []
    for i in range(30, 91, 2):
        s = i / 100
        schwellen.append({"schwelle": s, "erkannt": sum(v >= s for v in mit), "fehlalarme": sum(v >= s for v in ohne)})
    return {"mit_beute": len(mit), "ohne_beute": len(ohne), "werte_mit": mit, "werte_ohne": ohne, "schwellen": schwellen}


def sammlung():
    """Überblick über den Stand der Bildersammlung."""
    with Z.lock:
        liste = list(Z.durchgaenge)
        verpasst = list(Z.verpasst)
        klappe_24h = Z.klappe_24h
    marken = {}
    for d in liste:
        b = (d.get("markierung") or {}).get("beute")
        if b:
            marken[b] = marken.get(b, 0) + 1
    katzen = {}
    for d in liste:
        k = (d.get("klappe") or {}).get("katze")
        if k:
            katzen[k] = katzen.get(k, 0) + 1
    return {"durchgaenge": len(liste), "mit_klappenmeldung": sum(1 for d in liste if d.get("klappe")),
            "je_katze": katzen, "markiert": marken, "klappe_24h": klappe_24h,
            "ohne_kamerabilder_24h": verpasst}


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
        erg["verlauf"] = [[round(p[0], 0), None if p[1] is None else round(p[1], 2), round(p[2], 1),
                           None if len(p) < 4 or p[3] is None else round(p[3], 2)] for p in punkte]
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


def waschbaer_vormerken(ergebnis, bildpfad):
    """Merkt ein Waschbär-Bild vor. Gemeldet wird erst nach der Gegenprüfung mit der Klappe."""
    jetzt = dt.datetime.now()
    with Z.lock:
        k = Z.wb_kandidat
        if k is None:
            k = Z.wb_kandidat = {"erste": jetzt, "bilder": 0, "ergebnis": ergebnis, "bild": bildpfad}
        k["letzte"] = jetzt
        k["bilder"] += 1
        if (ergebnis.get("waschbaer") or 0) >= (k["ergebnis"].get("waschbaer") or 0):
            k["ergebnis"], k["bild"] = ergebnis, bildpfad


def waschbaer_pruefen(k, meldungen):
    """Entscheidet über einen abgeschlossenen Waschbär-Verdacht. Gibt den Grund zurück, oder None,
    wenn gemeldet werden soll."""
    if k["bilder"] < WASCHBAER_MIN_BILDER:
        return f"nur {k['bilder']} Bild(er)"
    if meldungen is None:
        return None  # Klappe nicht lesbar: lieber melden als einen echten Waschbären verpassen
    von = k["erste"] - dt.timedelta(seconds=WASCHBAER_CHIP_VOR_S)
    bis = k["letzte"] + dt.timedelta(seconds=WASCHBAER_CHIP_NACH_S)
    m = klappe.katze_per_chip(meldungen, von, bis)
    if m:
        return f"{m['katze']} per Chip ({m['aktion']}, {m['zeit'][11:19]})"
    return None


def waschbaer_schleife():
    while True:
        time.sleep(10)
        with Z.lock:
            k = Z.wb_kandidat
            if k is None or (dt.datetime.now() - k["letzte"]).total_seconds() < WASCHBAER_WARTEN_S:
                continue
            Z.wb_kandidat = None
        try:
            meldungen = None
            if k["bilder"] >= WASCHBAER_MIN_BILDER:
                seit = k["erste"] - dt.timedelta(seconds=WASCHBAER_CHIP_VOR_S)
                meldungen = klappe.ereignisse(seit, einstellungen()["klappen_entitaet"])
            grund = waschbaer_pruefen(k, meldungen)
            if grund:
                print(f"Waschbär-Verdacht verworfen: {grund}", flush=True)
                with Z.lock:
                    Z.wb_verworfen = (Z.wb_verworfen + [{"zeit": k["erste"].isoformat(timespec="seconds"),
                                                         "bilder": k["bilder"], "bild": k["bild"],
                                                         "grund": grund}])[-20:]
                continue
            jetzt = time.monotonic()
            if jetzt - Z.letzte_waschbaer_meldung > WASCHBAER_PAUSE_S:
                Z.letzte_waschbaer_meldung = jetzt
                waschbaer_melden(k["ergebnis"], k["bild"])
        except Exception:  # noqa: BLE001
            traceback.print_exc()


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
    verlauf = collections.deque()
    letzte_zeit = 0.0
    letzte_pruefung = 0.0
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
                    # Fehler einer früher eingetragenen Kamera nicht weiter anzeigen.
                    Z.fehler = None
                time.sleep(5)
                continue
            roh, letzte_zeit_neu = bild_holen(cfg, letzte_zeit)
            if roh is None:
                if cfg["rtsp_url"] and Q.status != "verbunden":
                    with Z.lock:
                        Z.status = "Kamera: " + Q.status
                if not cfg["rtsp_url"]:
                    time.sleep(0.5)
                continue
            letzte_zeit = letzte_zeit_neu
            puffer_anhaengen(roh)
            # Ohne Bewegung reicht ein Bild je Takt. Das spart Strom, solange niemand da ist.
            aktiv = bool(Z.dg_punkte) or start - Z.letzte_bewegung < 1
            if not aktiv and letzte_zeit - letzte_pruefung < TAKT_S:
                continue
            letzte_pruefung = letzte_zeit
            bild = Image.open(io.BytesIO(roh))
            # Gespeichert wird in voller Größe, für die Erkennung reicht eine kleine Fassung. Das JPEG
            # gleich verkleinert zu lesen spart Rechenzeit.
            bild.draft("RGB", (640, 360))
            bild.load()
            H.ausschnitt_pruefen(cfg["ausschnitt"])
            bild = ausschnitt(bild, cfg["ausschnitt"])
            klein = mini(bild)
            diff = bewegung(vergleichsbild(verlauf, letzte_zeit), klein)
            verlauf.append((letzte_zeit, klein))
            with Z.lock:
                Z.letztes_bild = roh
                Z.fehler = None
            jetzt0 = time.monotonic()
            grau = ist_grau(bild, Z.grau)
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
            im_takt = False
            if diff >= cfg["bewegungsschwelle"] and Z.ruhebild is not None:
                if not Z.dg_punkte:
                    Z.dg_start, Z.dg_ref = dt.datetime.now(), Z.ruhebild
                punkt = durchgang.lage(klein, Z.dg_ref)
                flaeche = punkt[0]
                if not Z.dg_punkte or letzte_zeit - Z.dg_letzter_punkt >= TAKT_S:
                    im_takt = True
                    Z.dg_letzter_punkt = letzte_zeit
                    Z.dg_punkte.append(punkt)
            elif Z.dg_punkte and ruhig >= DURCHGANG_ENDE_S:
                durchgang_abschliessen(cfg)
            elif (not Z.dg_punkte and ruhig >= RUHE_FUER_VERGLEICH_S and jetzt0 >= Z.umschalt_bis
                  and (Z.ruhebild is None or Z.status == "keine Katze")):
                Z.ruhebild = klein
            faellig = jetzt0 - Z.letzte_analyse > HERZSCHLAG_S
            lernen = ruhig >= RUHE_FUER_LERNEN_S and jetzt0 - H.letztes_lernen > LERNEN_ABSTAND_S
            # Sitzt das Tier während eines Durchgangs still, sind die Bilder am schärfsten: im Takt weiter auswerten.
            still = bool(Z.dg_punkte) and jetzt0 - Z.letzte_analyse >= TAKT_S
            if still and flaeche is None:
                flaeche = durchgang.lage(klein, Z.dg_ref)[0]
            nachmelden = Z.sensor_offen and jetzt0 - Z.letzter_sensor >= TAKT_S
            if diff < cfg["bewegungsschwelle"] and not (faellig or lernen or still or nachmelden):
                with Z.lock:
                    Z.uebersprungen += 1
            else:
                ergebnis, dauer, merkmal = D.analysieren(bild, H.kopie())
                if lernen:
                    a = ergebnis.get("hintergrund_aehnlichkeit")
                    # Nur lernen, wenn das ruhige Bild wirklich nach „keine Katze“ aussieht oder
                    # dem bekannten Hintergrund schon sehr ähnelt (z. B. Lichtwechsel).
                    # Ohne gemerkte Bilder gäbe es sonst nie einen Anfang, wenn das Modell das leere
                    # Bild für eine Katze hält; dann reicht eine lange Ruhe ohne Durchgang.
                    ohne = not H.liste and ruhig >= RUHE_OHNE_HINTERGRUND_S and not Z.dg_punkte
                    if ergebnis["katze"] < 0.5 or (a is not None and a >= 0.85) or ohne:
                        H.hinzufuegen(merkmal)
                        ergebnis["hintergrund_aehnlichkeit"] = 1.0
                    else:
                        H.letztes_lernen = jetzt0
                ergebnis["bewegung"] = round(diff, 2)
                if flaeche is not None:
                    ergebnis["flaeche"] = round(flaeche, 1)
                eigene = B.aehnlichkeit(merkmal)
                if eigene is not None:
                    ergebnis["eigene_katze"] = round(eigene, 4)
                status = status_aus(ergebnis, cfg, flaeche)
                if ergebnis.get("waschbaer_umgestuft"):
                    B.umgestuft += 1
                if Z.dg_punkte:
                    if im_takt and status in TIER_STATUS:
                        Z.dg_merkmale.append(merkmal)
                    Z.dg_katzenbilder += status in KATZEN_STATUS
                    Z.dg_tierbilder += status in TIER_STATUS
                    Z.dg_beutebilder += status == "Katze mit Beute"
                bildpfad = None
                jetzt = time.monotonic()
                geaendert = status != Z.letzter_status_gesendet
                if status != "keine Katze":
                    bildpfad = speichern(roh, ergebnis, status, cfg)
                elif (cfg["bewegung_sammeln"] and diff >= cfg["bewegungsschwelle"]
                      and (ergebnis.get("hintergrund_aehnlichkeit") or 0) < SAMMELN_MAX_AEHNLICHKEIT):
                    # Sammelmodus: jede Bewegung festhalten, auch wenn keine Katze erkannt wurde.
                    # Daraus entstehen später die Trainingsbilder.
                    bildpfad = speichern(roh, ergebnis, "Bewegung", cfg,
                                         unterordner="bewegung/" + dt.date.today().isoformat())
                if Z.dg_punkte and (bildpfad or diff >= cfg["bewegungsschwelle"]):
                    Z.dg_bilder.append({"bild": bildpfad, "katze": ergebnis["katze"], "beute": ergebnis["beute"],
                                        "flaeche": ergebnis.get("flaeche")})
                if status == "Waschbär" and (im_takt or not Z.dg_punkte or diff < cfg["bewegungsschwelle"]):
                    waschbaer_vormerken(ergebnis, bildpfad)
                # Statuswechsel höchstens einmal je Takt melden; der letzte Stand wird nachgereicht.
                Z.sensor_offen = geaendert and jetzt - Z.letzter_sensor < TAKT_S
                geaendert = geaendert and not Z.sensor_offen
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
        # Beim direkten Kamerastrom gibt die Kamera den Takt vor (Q.naechstes wartet auf das nächste Bild).
        pause = cfg["intervall_sekunden"] if not cfg["rtsp_url"] else 0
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
        if pfad == "/api/eigene_katzen":
            return self._senden(200, B.auswertung(H.kopie(), einstellungen()["eigene_katzen_schwelle"]))
        if pfad == "/api/durchgaenge":
            from urllib.parse import parse_qs, urlparse
            q = parse_qs(urlparse(self.path).query)
            anzahl = int(q.get("anzahl", ["100"])[0])
            mit_bildern = q.get("bilder", ["0"])[0] == "1"
            with Z.lock:
                liste = list(reversed(Z.durchgaenge))[:max(1, anzahl)]
            if not mit_bildern:
                liste = [{k: v for k, v in d.items() if k != "bildliste"} for d in liste]
            else:
                # Gelöschte Bilder (Aufräumen oder von Hand) nicht als leere Kästchen anzeigen.
                liste = [{**d, "bildliste": [b for b in d.get("bildliste") or []
                                             if b.get("bild") and (MEDIEN / b["bild"]).is_file()]} for d in liste]
            return self._senden(200, liste)
        if pfad == "/api/sammlung":
            return self._senden(200, sammlung())
        if pfad == "/api/beute_auswertung":
            return self._senden(200, beute_auswertung())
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
        if pfad == "/api/faenge":
            return self._senden(200, faenge_liste())
        if pfad.startswith("/bestof/"):
            ziel = (BESTOF / pfad[len("/bestof/"):]).resolve()
            if ziel.parent == BESTOF.resolve() and ziel.suffix == ".jpg" and ziel.exists():
                return self._senden(200, ziel.read_bytes(), "image/jpeg")
            return self._senden(404, {"fehler": "nicht gefunden"})
        if pfad == "/api/ereignisse":
            liste = []
            jsons = [j for j in MEDIEN.rglob("*.json") if j.with_suffix(".jpg").is_file()
                     and j.relative_to(MEDIEN).parts[0] not in ANDERE_KAMERAS | {"aktuell"}]
            for j in sorted(jsons, key=lambda p: p.stat().st_mtime, reverse=True)[:30]:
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
            gesamt = sum(1 for _ in eigene_bilder(MEDIEN / str(w.get("ordner", "")))) if dateien else 0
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
        if pfad == "/api/durchgang_markieren":
            try:
                w = json.loads(daten or b"{}")
            except ValueError:
                return self._senden(400, {"fehler": "ungültig"})
            erg = markieren(str(w.get("zeit", "")), w.get("beute") or "")
            if erg is None:
                return self._senden(404, {"fehler": "Durchgang oder Angabe unbekannt"})
            return self._senden(200, {k: v for k, v in erg.items() if k != "bildliste"})
        if pfad in ("/api/fang", "/api/fang_entfernen"):
            try:
                w = json.loads(daten or b"{}")
            except ValueError:
                return self._senden(400, {"fehler": "ungültig"})
            if pfad == "/api/fang_entfernen":
                if not fang_entfernen(str(w.get("zeit", ""))):
                    return self._senden(404, {"fehler": "Fang nicht gefunden"})
            elif not fang_aus_archiv(w.get("von"), w.get("bis"), str(w.get("katze") or ""), w.get("beute"), w.get("titelbild")):
                return self._senden(404, {"fehler": "keine Bilder in diesem Zeitraum oder Angabe unbekannt"})
            return self._senden(200, faenge_liste())
        if pfad == "/api/hintergrund_loeschen":
            H.leeren()
            return self._senden(200, {"hintergrund_bilder": 0})
        if pfad == "/api/einstellungen":
            try:
                werte = json.loads(daten or b"{}")
            except ValueError:
                return self._senden(400, {"fehler": "ungültig"})
            erlaubt = {"kamera_entitaet", "bewegungsschwelle", "katzen_schwelle", "beute_schwelle", "intervall_sekunden",
                       "ausschnitt", "hintergrund_schwelle", "waschbaer_schwelle", "eigene_katzen_schwelle"}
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
    threading.Thread(target=aktuell_auffuellen, daemon=True).start()
    threading.Thread(target=faenge_auffuellen, daemon=True).start()
    server = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    if KAMERA == "1":
        threading.Thread(target=kamera2_betreiben, daemon=True).start()
    threading.Thread(target=klappe_schleife, daemon=True).start()
    threading.Thread(target=waschbaer_schleife, daemon=True).start()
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
    threading.Thread(target=bekannte_nachlernen, daemon=True).start()
    schleife()


if __name__ == "__main__":
    main()
