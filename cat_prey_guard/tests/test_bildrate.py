"""Tests für viele Bilder je Durchgang: Warteschlange der Kamera und Ablauf bei hoher Bildrate."""

import collections
import io
import sys
import time
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")
Image = pytest.importorskip("PIL.Image")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

import kamera  # noqa: E402


def _jpeg(x=None):
    """Graues Bild, auf Wunsch mit dunklem Tier an der Stelle x (0..1)."""
    a = np.full((180, 320), 120, dtype=np.uint8)
    a[:, ::16] = 150
    if x is not None:
        links = int(x * 248)
        a[10:170, links:links + 72] = 60
    puffer = io.BytesIO()
    Image.fromarray(a).convert("RGB").save(puffer, "JPEG")
    return puffer.getvalue()


def test_warteschlange_verliert_kein_bild_und_begrenzt_rueckstand():
    q = kamera.RtspQuelle()
    q._schlange = collections.deque(maxlen=20)
    bilder = [_jpeg(i / 10) for i in range(10)]
    q._lesen(io.BytesIO(b"".join(bilder)), q._stopp)
    assert [q.naechstes(0)[0] for _ in range(10)] == bilder
    assert q.naechstes(0) == (None, None)
    q._schlange = collections.deque(maxlen=3)
    q._bild = None
    q._lesen(io.BytesIO(b"".join(bilder)), q._stopp)
    assert [q.naechstes(0)[0] for _ in range(3)] == bilder[-3:]


def test_vergleichsbild_haelt_abstand():
    main = pytest.importorskip("main")
    verlauf = collections.deque()
    assert main.vergleichsbild(verlauf, 0.0) is None
    for i in range(20):
        verlauf.append((i * 0.1, i))
    assert main.vergleichsbild(verlauf, 2.0) == 17
    assert len(verlauf) == 3


class _Ende(BaseException):
    pass


class _Modell:
    def analysieren(self, bild, hintergrund=None):
        tier = float((np.asarray(bild.convert("L")) < 90).mean()) > 0.05
        merkmal = np.zeros(512, dtype=np.float32)
        merkmal[0] = 1
        return ({"klassen": {}, "katze": 0.9 if tier else 0.1, "beute": 0.2, "waschbaer": 0.0, "top": "katze",
                 "hintergrund_aehnlichkeit": None}, 1, merkmal)


def _durchgang(main, tmp_path, monkeypatch, fps):
    """Läuft 2 s leer, 2 s Katze in Bewegung, 1 s Katze still, dann leer. Liefert den Durchgang."""
    monkeypatch.setattr(main, "MEDIEN", tmp_path / "medien")
    monkeypatch.setattr(main, "AKTUELL", tmp_path / "medien" / "aktuell")
    monkeypatch.setattr(main, "DURCHGAENGE", tmp_path / "durchgaenge.json")
    monkeypatch.setattr(main, "OPTIONEN", tmp_path / "options.json")
    monkeypatch.setattr(main, "EIGENE", tmp_path / "eigene.json")
    monkeypatch.setattr(main, "Z", main.Zustand())
    monkeypatch.setattr(main, "D", _Modell())
    monkeypatch.setattr(main, "RUHE_FUER_VERGLEICH_S", 0.5)
    monkeypatch.setattr(main, "DURCHGANG_ENDE_S", 1.5)
    gesendet = []
    monkeypatch.setattr(main, "sensoren", lambda *a: gesendet.append(a[0]))
    for name in ("ereignis", "zustand_setzen"):
        monkeypatch.setattr(main.ha, name, lambda *a, **k: None)
    monkeypatch.setitem(main.STANDARD, "rtsp_url", "rtsp://test/")
    monkeypatch.setitem(main.STANDARD, "bewegungsschwelle", 4)
    start = time.monotonic()
    zaehler = [0]

    def bild_holen(cfg, letzte):
        n = zaehler[0] = zaehler[0] + 1
        time.sleep(max(0.0, start + n / fps - time.monotonic()))
        t = n / fps
        if t > 7.5:
            raise _Ende
        x = None if t < 2 or t > 5 else min(1.0, (t - 2) / 2)
        return _jpeg(x), time.monotonic()

    monkeypatch.setattr(main, "bild_holen", bild_holen)
    with pytest.raises(_Ende):
        main.schleife()
    assert len(main.Z.durchgaenge) == 1
    assert gesendet[-1] == "keine Katze"
    return main.Z.durchgaenge[0]


def test_hohe_bildrate_mehr_bilder_gleiche_richtung(tmp_path, monkeypatch):
    main = pytest.importorskip("main")
    wenig = _durchgang(main, tmp_path / "a", monkeypatch, 3)
    viel = _durchgang(main, tmp_path / "b", monkeypatch, 10)
    assert wenig["richtung"] == viel["richtung"] == "rein"
    assert len(viel["bildliste"]) >= 2 * len(wenig["bildliste"])
    # Alle Bilder der Bewegung plus Bilder der still sitzenden Katze.
    assert viel["katzenbilder"] >= 22
    assert all((tmp_path / "b" / "medien" / b["bild"]).is_file() for b in viel["bildliste"])


def test_grau_springt_in_der_daemmerung_nicht():
    main = pytest.importorskip("main")

    def bild(unterschied):
        return Image.new("RGB", (64, 48), (100 + unterschied, 100, 100))

    grau, verlauf = None, []
    for u in (12, 5, 7, 4, 5, 1, 4, 5, 7):
        grau = main.ist_grau(bild(u), grau)
        verlauf.append(grau)
    assert verlauf == [False, False, False, False, False, True, True, True, False]


def test_grosse_bilder_werden_fuer_die_erkennung_klein_gelesen():
    puffer = io.BytesIO()
    Image.new("RGB", (1280, 720), (90, 90, 90)).save(puffer, "JPEG")
    bild = Image.open(io.BytesIO(puffer.getvalue()))
    bild.draft("RGB", (640, 360))
    bild.load()
    assert bild.size == (640, 360)
