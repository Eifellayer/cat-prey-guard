"""Tests für Bildersammlung, Klappenzuordnung und Beute pro Durchgang (ohne Modell und Kamera)."""

import datetime as dt
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

import durchgang  # noqa: E402
import klappe  # noqa: E402


@pytest.mark.parametrize("text,erwartet", [
    ("Mieze in · 08:00", ("Mieze", "rein")),
    ("Minka out · 22:00", ("Minka", "raus")),
    ("Tiger looked in · 09:00", ("Tiger", "reingeschaut")),
    ("Mieze tried to go out · 01:00", ("Mieze", "wollte raus")),
    ("A pet went out · 23:00", (None, "raus")),
    ("slot_0 out · 06:00", (None, "raus")),
    ("unknown", (None, None)),
    ("", (None, None)),
])
def test_zerlegen(text, erwartet):
    assert klappe.zerlegen(text) == erwartet


def _dg(zeit, dauer=5.0):
    return {"zeit": zeit, "dauer_s": dauer, "richtung": "rein"}


def _m(zeit, katze, aktion="rein"):
    return {"zeit": zeit, "katze": katze, "aktion": aktion, "text": ""}


def test_zuordnen_naechste_meldung_mit_namen_bevorzugt():
    d = [_dg("2026-01-01T08:00:10", 7.4)]
    m = [_m("2026-01-01T08:00:18", None, "raus"), _m("2026-01-01T08:00:18", "Mieze"), _m("2026-01-01T08:10:00", "Minka")]
    jetzt = dt.datetime(2026, 1, 1, 8, 10)
    assert klappe.zuordnen(d, m, jetzt) == 1
    assert d[0]["klappe"]["katze"] == "Mieze"
    assert d[0]["klappe"]["aktion"] == "rein"


def test_zuordnen_wartet_und_gibt_spaeter_auf():
    d = [_dg("2026-01-01T07:00:00")]
    assert klappe.zuordnen(d, [], dt.datetime(2026, 1, 1, 7, 0, 30)) == 0
    assert "klappe" not in d[0]
    assert klappe.zuordnen(d, [], dt.datetime(2026, 1, 1, 7, 10)) == 0
    assert klappe.zuordnen(d, [], dt.datetime(2026, 1, 1, 8, 0)) == 1
    assert d[0]["klappe"] is None


def test_zuordnen_fenster():
    d = [_dg("2026-01-01T07:00:00", 5)]
    m = [_m("2026-01-01T06:59:00", "Mieze"), _m("2026-01-01T07:01:00", "Minka")]
    klappe.zuordnen(d, m, dt.datetime(2026, 1, 1, 9, 0))
    assert d[0]["klappe"] is None  # beide Meldungen außerhalb des Fensters


def test_kein_beuteverdacht_beim_rausgehen():
    def dg(aktion, verdacht=True):
        return {"beute_wert": 0.9, "beute_verdacht": verdacht, "klappe": aktion and {"katze": "Mieze", "aktion": aktion}}
    liste = [dg("raus"), dg("rein"), dg("reingeschaut"), dg(None), dg("raus", False), {"beute_wert": 0.9, "beute_verdacht": True}]
    assert klappe.verdacht_beim_rausgehen_loeschen(liste) == 1
    assert [d["beute_verdacht"] for d in liste] == [False, True, True, True, False, True]
    assert liste[0]["beute_wert"] == 0.9
    assert klappe.verdacht_beim_rausgehen_loeschen(liste) == 0


def test_verpasst():
    d = [_dg("2026-01-01T08:00:10", 7)]
    m = [_m("2026-01-01T08:00:18", "Mieze"), _m("2026-01-01T18:00:00", "Mieze", "raus"), _m("2026-01-01T18:00:10", None)]
    assert [x["zeit"] for x in klappe.verpasst(d, m)] == ["2026-01-01T18:00:00"]


def test_lokal_wandelt_zeitzone():
    t = klappe.lokal("2026-01-01T06:00:00.500+00:00")
    assert t.tzinfo is None
    assert t == dt.datetime(2026, 1, 1, 6, 0, 0, 500000, tzinfo=dt.timezone.utc).astimezone().replace(tzinfo=None)


def test_beute_bewerten_einzelner_ausreisser_zaehlt_wenig():
    bilder = [{"katze": 0.8, "beute": 0.45}] * 11 + [{"katze": 0.8, "beute": 0.95}]
    erg = durchgang.beute_bewerten(bilder, 0.5)
    assert erg["beute_max"] == 0.95
    assert erg["beute_median"] == 0.45
    assert erg["beute_wert"] == pytest.approx((0.95 + 0.45 * 3) / 4, abs=1e-4)
    assert erg["bilder_gewertet"] == 12


def test_beute_bewerten_ohne_katze():
    assert durchgang.beute_bewerten([{"katze": 0.2, "beute": 0.9}], 0.5) is None
    assert durchgang.beute_bewerten([], 0.5) is None


def test_markieren_und_alte_nachtragen(tmp_path, monkeypatch):
    import main

    medien = tmp_path / "medien"
    (medien / "2026-01-01").mkdir(parents=True)
    for i, (katze, beute) in enumerate([(0.8, 0.5), (0.9, 0.7), (0.7, 0.4)]):
        name = f"080011_{i}00_Katze"
        (medien / "2026-01-01" / f"{name}.jpg").write_bytes(b"\xff\xd8bild\xff\xd9")
        (medien / "2026-01-01" / f"{name}.json").write_text(json.dumps(
            {"zeit": f"2026-01-01T08:00:1{1 + i}", "katze": katze, "beute": beute}))
    monkeypatch.setattr(main, "MEDIEN", medien)
    monkeypatch.setattr(main, "TRAINING", tmp_path / "training")
    monkeypatch.setattr(main, "FAENGE", tmp_path / "faenge")
    monkeypatch.setattr(main, "DURCHGAENGE", tmp_path / "durchgaenge.json")
    monkeypatch.setattr(main, "einstellungen", lambda: dict(main.STANDARD))
    main.Z.durchgaenge = [{"zeit": "2026-01-01T08:00:10", "dauer_s": 7.4, "richtung": "rein",
                           "klappe": {"katze": "Mieze", "aktion": "rein"}}]

    main.alte_nachtragen()
    d = main.Z.durchgaenge[0]
    assert len(d["bildliste"]) == 3
    assert d["beute_wert"] == pytest.approx((0.7 + 0.5 + 0.4) / 3, abs=1e-4)

    erg = main.markieren("2026-01-01T08:00:10", "maus")
    ordner = tmp_path / "training" / "maus" / "20260101T080010_Mieze"
    assert erg["trainingsbilder"] == 3
    assert len(list(ordner.glob("*.jpg"))) == 3
    assert json.loads((ordner / "info.json").read_text())["markierung"]["beute"] == "maus"

    # Umentscheiden verschiebt den Ordner
    main.markieren("2026-01-01T08:00:10", "keine")
    assert not ordner.exists()
    assert (tmp_path / "training" / "keine" / "20260101T080010_Mieze" / "info.json").exists()
    assert main.beute_auswertung()["ohne_beute"] == 1

    # Markierung entfernen löscht die Trainingskopie
    main.markieren("2026-01-01T08:00:10", "")
    assert not list((tmp_path / "training").glob("*/*"))
    assert "markierung" not in main.Z.durchgaenge[0]
    assert main.markieren("2026-01-01T08:00:10", "elefant") is None


def _kandidat(erste, letzte, bilder=5):
    return {"erste": dt.datetime.fromisoformat(erste), "letzte": dt.datetime.fromisoformat(letzte),
            "bilder": bilder, "ergebnis": {"waschbaer": 0.7}, "bild": None}


def test_waschbaer_verworfen_wenn_eigene_katze_per_chip():
    main = pytest.importorskip("main")
    k = _kandidat("2026-01-01T06:10:55", "2026-01-01T06:11:04")
    m = [_m("2026-01-01T06:11:15", "Mieze", "raus")]
    assert "Mieze" in main.waschbaer_pruefen(k, m)


def test_waschbaer_gemeldet_ohne_chip():
    main = pytest.importorskip("main")
    k = _kandidat("2026-01-01T06:10:55", "2026-01-01T06:11:04")
    m = [_m("2026-01-01T06:11:15", None, "raus"), _m("2026-01-01T07:00:00", "Mieze")]
    assert main.waschbaer_pruefen(k, m) is None


def test_waschbaer_gemeldet_wenn_klappe_nicht_lesbar():
    main = pytest.importorskip("main")
    assert main.waschbaer_pruefen(_kandidat("2026-01-01T06:10:55", "2026-01-01T06:11:04"), None) is None


def test_waschbaer_einzelbild_verworfen():
    main = pytest.importorskip("main")
    k = _kandidat("2026-01-01T06:10:55", "2026-01-01T06:10:55", bilder=1)
    assert main.waschbaer_pruefen(k, []) is not None


def test_katze_per_chip_fenster():
    m = [_m("2026-01-01T06:00:00", "Mieze"), _m("2026-01-01T06:11:10", "Minka")]
    t = dt.datetime.fromisoformat
    assert klappe.katze_per_chip(m, t("2026-01-01T06:10:00"), t("2026-01-01T06:12:00"))["katze"] == "Minka"
    assert klappe.katze_per_chip(m, t("2026-01-01T06:20:00"), t("2026-01-01T06:30:00")) is None


def _puffer(beginn, sekunden, fps=3):
    t0 = dt.datetime.fromisoformat(beginn)
    return [(t0 + dt.timedelta(seconds=i / fps), b"x") for i in range(int(sekunden * fps))]


def test_zu_sichern_meldung_ohne_durchgang():
    puffer = _puffer("2026-01-01T02:54:00", 120)
    jetzt = dt.datetime.fromisoformat("2026-01-01T02:56:00")
    erledigt = set()
    auswahl = klappe.zu_sichern(puffer, [_m("2026-01-01T02:55:00", None, "raus")], [], jetzt, erledigt)
    assert len(auswahl) == 1
    m, bilder = auswahl[0]
    assert 0 < len(bilder) <= klappe.SICHERN_MAX_BILDER
    assert bilder[0][0] >= dt.datetime.fromisoformat("2026-01-01T02:54:40")
    assert bilder[-1][0] <= dt.datetime.fromisoformat("2026-01-01T02:55:10")
    assert "2026-01-01T02:55:00" in erledigt
    # Beim nächsten Abgleich nicht noch einmal.
    assert klappe.zu_sichern(puffer, [m], [], jetzt, erledigt) == []


def test_zu_sichern_nicht_bei_durchgang_und_wartet_auf_nachlauf():
    puffer = _puffer("2026-01-01T02:54:00", 120)
    erledigt = set()
    jetzt = dt.datetime.fromisoformat("2026-01-01T02:56:00")
    assert klappe.zu_sichern(puffer, [_m("2026-01-01T02:55:00", "Mieze")], [_dg("2026-01-01T02:54:55")], jetzt, erledigt) == []
    assert "2026-01-01T02:55:00" in erledigt
    erledigt = set()
    frueh = dt.datetime.fromisoformat("2026-01-01T02:55:05")
    assert klappe.zu_sichern(puffer, [_m("2026-01-01T02:55:00", "Mieze")], [], frueh, erledigt) == []
    assert not erledigt


def test_zu_sichern_zu_alt_fuer_puffer():
    puffer = _puffer("2026-01-01T03:00:00", 60)
    erledigt = set()
    jetzt = dt.datetime.fromisoformat("2026-01-01T03:01:00")
    assert klappe.zu_sichern(puffer, [_m("2026-01-01T02:55:00", "Mieze")], [], jetzt, erledigt) == []
    assert "2026-01-01T02:55:00" in erledigt


def test_galerie_bekommt_auch_waschbaer_bilder(tmp_path, monkeypatch):
    """Bilder mit Status „Waschbär“ (oft eigene Katzen im Infrarotbild) landen auch in „aktuell“."""
    pytest.importorskip("numpy")
    pytest.importorskip("PIL")
    try:
        import main
    except ImportError:
        pytest.skip("Modellbibliotheken fehlen")
    monkeypatch.setattr(main, "MEDIEN", tmp_path)
    monkeypatch.setattr(main, "AKTUELL", tmp_path / "aktuell")
    cfg = {"bilder_speichern": True, "max_bilder": 1000}
    monkeypatch.setattr(main, "TAKT_S", 0)
    main.speichern(b"a", {}, "Waschbär", cfg)
    main.speichern(b"b", {}, "Katze ohne Beute", cfg)
    main.speichern(b"c", {}, "Bewegung", cfg, unterordner="bewegung/2026-01-01")
    namen = sorted(p.stem.split("_", 2)[-1] for p in (tmp_path / "aktuell").rglob("*.jpg"))
    assert namen == ["Katze_ohne_Beute", "Waschbaer"]


def test_galerie_wird_beim_start_nachgetragen(tmp_path, monkeypatch):
    try:
        import main
    except ImportError:
        pytest.skip("Modellbibliotheken fehlen")
    monkeypatch.setattr(main, "MEDIEN", tmp_path)
    monkeypatch.setattr(main, "AKTUELL", tmp_path / "aktuell")
    tag = tmp_path / "2026-01-02"
    tag.mkdir()
    for name in ("080000_000_Waschbaer", "080001_000_Katze_ohne_Beute", "080002_000_Bewegung"):
        (tag / f"{name}.jpg").write_bytes(b"x")
    (tmp_path / "aktuell" / "2026-01-02").mkdir(parents=True)
    (tmp_path / "aktuell" / "2026-01-02" / "080001_000_Katze_ohne_Beute.jpg").write_bytes(b"x")
    main.aktuell_auffuellen()
    namen = sorted(p.name for p in (tmp_path / "aktuell").rglob("*.jpg"))
    assert namen == ["080000_000_Waschbaer.jpg", "080001_000_Katze_ohne_Beute.jpg"]


def _cfg_status():
    return {"hintergrund_schwelle": 0.93, "waschbaer_schwelle": 0.6, "katzen_schwelle": 0.5,
            "beute_schwelle": 0.6, "eigene_katzen_schwelle": 0.97}


def test_waschbaer_wird_bei_aehnlichkeit_zu_eigenen_katzen_umgestuft():
    try:
        import main
    except ImportError:
        pytest.skip("Modellbibliotheken fehlen")
    erg = {"katze": 0.3, "beute": 0.2, "waschbaer": 0.8, "eigene_katze": 0.98}
    assert main.status_aus(erg, _cfg_status()) == "Katze ohne Beute"
    assert erg["waschbaer_umgestuft"] is True
    assert main.status_aus({"katze": 0.3, "beute": 0.2, "waschbaer": 0.8, "eigene_katze": 0.8}, _cfg_status()) == "Waschbär"
    assert main.status_aus({"katze": 0.3, "beute": 0.2, "waschbaer": 0.8}, _cfg_status()) == "Waschbär"


def test_bekannte_katzen_lernen_und_auswerten(tmp_path, monkeypatch):
    try:
        import main
    except ImportError:
        pytest.skip("Modellbibliotheken fehlen")
    import numpy as np
    monkeypatch.setattr(main, "BEKANNTE", tmp_path / "eigene.npy")
    b = main.BekannteKatzen()
    assert b.aehnlichkeit(np.ones(4, dtype=np.float32) / 2) is None
    e = np.eye(4, dtype=np.float32)
    b.hinzufuegen([e[0], e[0]], "d1")
    b.hinzufuegen([e[0]], "d2")
    assert len(b) == 3
    assert b.aehnlichkeit(e[0]) == pytest.approx(1.0)
    assert b.aehnlichkeit(e[1]) == pytest.approx(0.0)
    aw = b.auswertung([e[2]], 0.9)
    assert aw["durchgaenge"] == 2
    assert aw["katzen_gegen_andere_durchgaenge"]["ab_schwelle"] == 1.0
    assert aw["leere_bilder"]["max"] == pytest.approx(0.0)
    # Nach Neustart wieder da
    assert len(main.BekannteKatzen()) == 3


def _faenge_umgebung(tmp_path, monkeypatch):
    try:
        import main
    except ImportError:
        pytest.skip("Modellbibliotheken fehlen")
    monkeypatch.setattr(main, "MEDIEN", tmp_path / "medien")
    monkeypatch.setattr(main, "TRAINING", tmp_path / "training")
    monkeypatch.setattr(main, "FAENGE", tmp_path / "faenge")
    monkeypatch.setattr(main, "DURCHGAENGE", tmp_path / "durchgaenge.json")
    for ordner, name, beute in (("2026-01-01", "080010_100_Katze_ohne_Beute", 0.2),
                                ("2026-01-01", "080011_100_Katze_mit_Beute", 0.9),
                                ("bewegung/2026-01-01", "080010_600_Bewegung", 0.1),
                                ("2026-01-01", "081500_000_Katze_ohne_Beute", 0.95)):
        d = tmp_path / "medien" / ordner
        d.mkdir(parents=True, exist_ok=True)
        (d / f"{name}.jpg").write_bytes(name.encode())
        (d / f"{name}.json").write_text(json.dumps({"beute": beute}))
    return main


def _namen(ordner):
    return sorted(p.name for p in ordner.rglob("*.jpg"))


def test_fang_aus_markierung_mit_bildserie(tmp_path, monkeypatch):
    main = _faenge_umgebung(tmp_path, monkeypatch)
    zeit = "2026-01-01T08:00:10"
    main.Z.durchgaenge = [{"zeit": zeit, "klappe": {"katze": "Mieze"}, "bildliste": [
        {"bild": "2026-01-01/080010_100_Katze_ohne_Beute.jpg", "beute": 0.2},
        {"bild": "2026-01-01/080011_100_Katze_mit_Beute.jpg", "beute": 0.9}]}]
    main.markieren(zeit, "maus")
    faenge = tmp_path / "faenge"
    assert _namen(faenge / "titelbilder") == ["20260101_080011_100_Mieze_mit_Maus.jpg"]
    assert _namen(faenge / "serien" / "2026-01-01_080010_Mieze_mit_Maus") == [
        "20260101_080010_100_Mieze_mit_Maus.jpg", "20260101_080011_100_Mieze_mit_Maus.jpg"]

    # Umentscheiden klappt auch, wenn das Archivbild inzwischen aufgeräumt wurde
    (tmp_path / "medien" / "2026-01-01" / "080011_100_Katze_mit_Beute.jpg").unlink()
    main.markieren(zeit, "vogel")
    assert _namen(faenge / "titelbilder") == ["20260101_080011_100_Mieze_mit_Vogel.jpg"]
    assert [f["name"] for f in main.faenge_liste()] == ["2026-01-01_080010_Mieze_mit_Vogel"]
    assert main.faenge_liste()[0]["bilder"] == 2

    main.markieren(zeit, "keine")
    assert _namen(faenge) == [] and main.faenge_liste() == []


def test_fang_aus_archiv_nachtragen(tmp_path, monkeypatch):
    main = _faenge_umgebung(tmp_path, monkeypatch)
    info = main.fang_aus_archiv("2026-01-01T08:00:10", "2026-01-01T08:00:20", "Mieze", "maus")
    assert info["bilder"] == 3  # Bild von 08:15 gehört nicht dazu
    assert info["titelbild"] == "20260101_080011_100_Mieze_mit_Maus.jpg"
    info = main.fang_aus_archiv("2026-01-01T08:00:10", "2026-01-01T08:00:20", "Mieze", "maus",
                                "080010_100_Katze_ohne_Beute.jpg")
    assert _namen(tmp_path / "faenge" / "titelbilder") == [info["titelbild"]]
    assert info["titelbild"].startswith("20260101_080010_100")
    # Ungültige Angaben ändern nichts
    for von, bis, beute, titel in (("2026-01-01T09:00:00", "2026-01-01T09:01:00", "maus", None),
                                   ("2026-01-01T08:00:10", "2026-01-01T08:00:20", "keine", None),
                                   ("2026-01-01T08:00:10", "2026-01-01T08:00:20", "maus", "../x.jpg"),
                                   ("quatsch", None, "maus", None)):
        assert main.fang_aus_archiv(von, bis, "Mieze", beute, titel) is None
    assert len(main.faenge_liste()) == 1
    assert main.fang_entfernen("2026-01-01T08:00:10")
    assert not main.fang_entfernen("2026-01-01T08:00:10")
    assert _namen(tmp_path / "faenge") == []


def test_markierte_faenge_werden_beim_start_nachgetragen(tmp_path, monkeypatch):
    main = _faenge_umgebung(tmp_path, monkeypatch)
    bild = [{"bild": "2026-01-01/080011_100_Katze_mit_Beute.jpg", "beute": 0.9}]
    main.Z.durchgaenge = [
        {"zeit": "2026-01-01T08:00:10", "klappe": None, "bildliste": bild, "markierung": {"beute": "sonstiges"}},
        {"zeit": "2026-01-01T08:15:00", "bildliste": bild, "markierung": {"beute": "keine"}}]
    main.faenge_auffuellen()
    main.faenge_auffuellen()
    assert [f["name"] for f in main.faenge_liste()] == ["2026-01-01_080010_Katze_mit_Beute"]
