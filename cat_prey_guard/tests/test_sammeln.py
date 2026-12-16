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
    ("Luna in · 07:33", ("Luna", "rein")),
    ("Ginny out · 22:39", ("Ginny", "raus")),
    ("Hermine looked in · 08:06", ("Hermine", "reingeschaut")),
    ("Luna tried to go out · 01:00", ("Luna", "wollte raus")),
    ("A pet went out · 22:20", (None, "raus")),
    ("slot_0 out · 05:33", (None, "raus")),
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
    d = [_dg("2026-12-15T07:33:14", 7.4)]
    m = [_m("2026-12-15T07:33:22", None, "raus"), _m("2026-12-15T07:33:22", "Luna"), _m("2026-12-15T07:40:00", "Ginny")]
    jetzt = dt.datetime(2026, 12, 15, 7, 40)
    assert klappe.zuordnen(d, m, jetzt) == 1
    assert d[0]["klappe"]["katze"] == "Luna"
    assert d[0]["klappe"]["aktion"] == "rein"


def test_zuordnen_wartet_und_gibt_spaeter_auf():
    d = [_dg("2026-12-15T07:00:00")]
    assert klappe.zuordnen(d, [], dt.datetime(2026, 12, 15, 7, 0, 30)) == 0
    assert "klappe" not in d[0]
    assert klappe.zuordnen(d, [], dt.datetime(2026, 12, 15, 7, 10)) == 0
    assert klappe.zuordnen(d, [], dt.datetime(2026, 12, 15, 8, 0)) == 1
    assert d[0]["klappe"] is None


def test_zuordnen_fenster():
    d = [_dg("2026-12-15T07:00:00", 5)]
    m = [_m("2026-12-15T06:59:00", "Luna"), _m("2026-12-15T07:01:00", "Ginny")]
    klappe.zuordnen(d, m, dt.datetime(2026, 12, 15, 9, 0))
    assert d[0]["klappe"] is None  # beide Meldungen außerhalb des Fensters


def test_verpasst():
    d = [_dg("2026-12-15T07:33:14", 7)]
    m = [_m("2026-12-15T07:33:22", "Luna"), _m("2026-12-15T17:09:51", "Luna", "raus"), _m("2026-12-15T17:10:00", None)]
    assert [x["zeit"] for x in klappe.verpasst(d, m)] == ["2026-12-15T17:09:51"]


def test_lokal_wandelt_zeitzone():
    t = klappe.lokal("2026-12-15T06:33:22.458+00:00")
    assert t.tzinfo is None
    assert t == dt.datetime(2026, 12, 15, 6, 33, 22, 458000, tzinfo=dt.timezone.utc).astimezone().replace(tzinfo=None)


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
    (medien / "2026-12-15").mkdir(parents=True)
    for i, (katze, beute) in enumerate([(0.8, 0.5), (0.9, 0.7), (0.7, 0.4)]):
        name = f"073315_{i}00_Katze"
        (medien / "2026-12-15" / f"{name}.jpg").write_bytes(b"\xff\xd8bild\xff\xd9")
        (medien / "2026-12-15" / f"{name}.json").write_text(json.dumps(
            {"zeit": f"2026-12-15T07:33:1{5 + i}", "katze": katze, "beute": beute}))
    monkeypatch.setattr(main, "MEDIEN", medien)
    monkeypatch.setattr(main, "TRAINING", tmp_path / "training")
    monkeypatch.setattr(main, "DURCHGAENGE", tmp_path / "durchgaenge.json")
    monkeypatch.setattr(main, "einstellungen", lambda: dict(main.STANDARD))
    main.Z.durchgaenge = [{"zeit": "2026-12-15T07:33:14", "dauer_s": 7.4, "richtung": "rein",
                           "klappe": {"katze": "Luna", "aktion": "rein"}}]

    main.alte_nachtragen()
    d = main.Z.durchgaenge[0]
    assert len(d["bildliste"]) == 3
    assert d["beute_wert"] == pytest.approx((0.7 + 0.5 + 0.4) / 3, abs=1e-4)

    erg = main.markieren("2026-12-15T07:33:14", "maus")
    ordner = tmp_path / "training" / "maus" / "20261215T073314_Luna"
    assert erg["trainingsbilder"] == 3
    assert len(list(ordner.glob("*.jpg"))) == 3
    assert json.loads((ordner / "info.json").read_text())["markierung"]["beute"] == "maus"

    # Umentscheiden verschiebt den Ordner
    main.markieren("2026-12-15T07:33:14", "keine")
    assert not ordner.exists()
    assert (tmp_path / "training" / "keine" / "20261215T073314_Luna" / "info.json").exists()
    assert main.beute_auswertung()["ohne_beute"] == 1

    # Markierung entfernen löscht die Trainingskopie
    main.markieren("2026-12-15T07:33:14", "")
    assert not list((tmp_path / "training").glob("*/*"))
    assert "markierung" not in main.Z.durchgaenge[0]
    assert main.markieren("2026-12-15T07:33:14", "elefant") is None
