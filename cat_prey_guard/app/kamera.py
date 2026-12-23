"""Direkter RTSP-Abruf mit genau einer dauerhaften Verbindung zur Kamera.

Viele günstige Kameras erlauben nur wenige gleichzeitige Verbindungen. Deshalb hält die App
eine einzige Verbindung offen, statt für jedes Bild neu anzuklopfen.

Leistung: Standardmäßig dekodiert ffmpeg nur Schlüsselbilder (meist alle 1–4 Sekunden)
und verkleinert sie auf die eingestellte Breite (Standard 640 Pixel). Das kostet nur wenige Prozent eines CPU-Kerns.
"""

import collections
import subprocess
import threading
import time
import urllib.parse

WARTEZEIT_NEUVERBINDUNG = (5, 15, 30, 60)
# Kommt so lange kein neues Bild (oder immer wieder genau dasselbe), wird die Verbindung neu aufgebaut.
# Das Kamerabild trägt eine sekündlich wechselnde Uhrzeit; gleiche Bilder heißen: der Strom steht.
STILLSTAND_S = 30
# So viele Sekunden an Bildern warten höchstens auf die Auswertung. Kommt sie nicht nach, fallen die
# ältesten weg, damit die Erkennung nie weit hinter dem Kamerabild herläuft.
WARTESCHLANGE_S = 2


def url_mit_zugang(url, benutzer, passwort):
    if not benutzer and not passwort:
        return url
    teile = urllib.parse.urlsplit(url)
    host = teile.hostname or ""
    if teile.port:
        host += f":{teile.port}"
    zugang = urllib.parse.quote(benutzer or "", safe="") + ":" + urllib.parse.quote(passwort or "", safe="")
    return urllib.parse.urlunsplit((teile.scheme, f"{zugang}@{host}", teile.path, teile.query, teile.fragment))


def maskiert(url):
    teile = urllib.parse.urlsplit(url)
    return urllib.parse.urlunsplit((teile.scheme, teile.hostname or "", teile.path, "", ""))


class RtspQuelle:
    def __init__(self):
        self._lock = threading.Condition()
        self._schlange = collections.deque(maxlen=2)
        self._bild = None
        self._neu = 0.0
        self.stillstaende = 0
        self._parameter = None
        self._thread = None
        self._stopp = threading.Event()
        self._prozess = None
        self.status = "nicht verbunden"
        self.fehler = None
        self.verbindungen = 0

    def sicherstellen(self, url, benutzer, passwort, bilder_pro_sekunde, breite=640):
        parameter = (url, benutzer, passwort, float(bilder_pro_sekunde or 0), int(breite))
        if parameter == self._parameter and self._thread and self._thread.is_alive():
            return
        self.anhalten()
        self._parameter = parameter
        with self._lock:
            self._schlange = collections.deque(maxlen=max(2, round(parameter[3] * WARTESCHLANGE_S)))
        self._stopp = threading.Event()
        self._thread = threading.Thread(target=self._lauf, args=(parameter, self._stopp), daemon=True)
        self._thread.start()

    def anhalten(self):
        self._stopp.set()
        if self._prozess and self._prozess.poll() is None:
            self._prozess.terminate()
        if self._thread:
            self._thread.join(timeout=5)
        self._thread = None

    def naechstes(self, wartezeit=0.5):
        """Ältestes noch nicht abgeholtes Bild als (jpeg, zeit). Wartet höchstens so viele Sekunden,
        dann (None, None). So geht zwischen zwei Abfragen kein Bild verloren."""
        with self._lock:
            if not self._schlange:
                self._lock.wait(wartezeit)
            return self._schlange.popleft() if self._schlange else (None, None)

    def bild_alter(self):
        """Sekunden seit dem letzten neuen (nicht gleichen) Bild, None ohne Bild."""
        return round(time.monotonic() - self._neu, 1) if self._neu else None

    def _waechter(self, prozess, stopp, start):
        """Beendet ffmpeg, wenn der Strom steht: keine neuen Bilder oder nur noch dasselbe Bild."""
        while not stopp.wait(5) and prozess.poll() is None:
            if time.monotonic() - max(self._neu, start) > STILLSTAND_S:
                self.stillstaende += 1
                print(f"Kamerabild steht seit über {STILLSTAND_S} s still, Verbindung wird neu aufgebaut", flush=True)
                prozess.terminate()
                return

    def _lauf(self, parameter, stopp):
        url, benutzer, passwort, rate, breite = parameter
        quelle = url_mit_zugang(url, benutzer, passwort)
        versuch = 0
        while not stopp.is_set():
            befehl = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin",
                      "-rtsp_transport", "tcp", "-timeout", "10000000",
                      # Manche Kameras liefern springende Zeitstempel; eigene, stetige Zeit verwenden.
                      "-use_wallclock_as_timestamps", "1", "-fflags", "+genpts+discardcorrupt"]
            if rate <= 0:  # nur Schlüsselbilder: sparsam, aber nur alle paar Sekunden ein Bild
                befehl += ["-skip_frame", "nokey"]
            groesse = f"scale='min({breite},iw)':-2"
            filter_ = groesse if rate <= 0 else f"fps={rate:g},{groesse}"
            befehl += ["-i", quelle, "-an", "-sn", "-dn", "-fps_mode", "vfr",
                       "-vf", filter_, "-f", "image2pipe", "-c:v", "mjpeg", "-q:v", "5", "pipe:1"]
            self.status = f"verbinde mit {maskiert(url)}"
            self.verbindungen += 1
            start = time.monotonic()
            try:
                self._prozess = subprocess.Popen(befehl, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                threading.Thread(target=self._waechter, args=(self._prozess, stopp, start), daemon=True).start()
                self._lesen(self._prozess.stdout, stopp)
                fehler = (self._prozess.stderr.read() or b"").decode(errors="replace").strip()
                self._prozess.wait(timeout=5)
                if not fehler and self._prozess.returncode and self._prozess.returncode < 0:
                    fehler = "Kamerabild stand still"
            except Exception as exc:  # noqa: BLE001
                fehler = f"{type(exc).__name__}: {exc}"
            if stopp.is_set():
                break
            # Passwort niemals in Meldungen ausgeben.
            fehler = (fehler or "Verbindung beendet").replace(quelle, maskiert(url))[-300:]
            self.fehler = fehler
            if time.monotonic() - start > 60:
                versuch = 0  # lief eine Weile stabil
            warte = WARTEZEIT_NEUVERBINDUNG[min(versuch, len(WARTEZEIT_NEUVERBINDUNG) - 1)]
            versuch += 1
            self.status = f"getrennt, neuer Versuch in {warte} s"
            print(f"Kameraverbindung getrennt: {fehler}", flush=True)
            stopp.wait(warte)
        self.status = "nicht verbunden"

    def _lesen(self, strom, stopp):
        puffer = b""
        while not stopp.is_set():
            stueck = strom.read1(65536)
            if not stueck:
                return
            puffer += stueck
            while True:
                anfang = puffer.find(b"\xff\xd8")
                ende = puffer.find(b"\xff\xd9", anfang + 2)
                if anfang < 0 or ende < 0:
                    break
                bild = puffer[anfang:ende + 2]
                puffer = puffer[ende + 2:]
                if bild == self._bild:
                    continue  # gleiches Bild wie zuvor: zählt nicht als neu
                self._neu = time.monotonic()
                with self._lock:
                    self._bild = bild
                    self._schlange.append((bild, self._neu))
                    self._lock.notify()
                self.status = "verbunden"
                self.fehler = None
            if len(puffer) > 5_000_000:
                puffer = b""
