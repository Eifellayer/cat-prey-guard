"""Meldungen der Katzenklappe aus Home Assistant lesen und den Kamera-Durchgängen zuordnen.

Die Klappe weiß per Chip, welche Katze durchgeht und in welche Richtung. Die Kamera weiß das
nicht zuverlässig. Jeder Durchgang der Kamera bekommt deshalb die passende Klappenmeldung
angehängt. So entstehen Bilder, die automatisch mit der richtigen Katze beschriftet sind.
Es wird nur gelesen, nichts gesteuert.
"""

import datetime as dt
import json
import re
import urllib.error
import urllib.parse

import ha

STANDARD_ENTITAET = "sensor.catflap_last_event"
# Zeitfenster um einen Durchgang, in dem eine Klappenmeldung als zugehörig gilt (Sekunden).
VOR_BEGINN_S = 30
NACH_ENDE_S = 40
# Erst so lange nach dem Ende eines Durchgangs zuordnen (die Meldung kann etwas später kommen).
WARTEN_S = 90
# Danach gilt ein Durchgang ohne Meldung endgültig als „ohne Klappenmeldung“.
AUFGEBEN_S = 30 * 60
# Weiter zurück liefert Home Assistant meist keinen Verlauf mehr.
MAX_RUECKBLICK = dt.timedelta(days=10)

AKTIONEN = (
    ("looked in", "reingeschaut"),
    ("tried to go out", "wollte raus"),
    ("went out", "raus"),
    ("in", "rein"),
    ("out", "raus"),
)
MUSTER = re.compile(r"^\s*(?P<wer>.+?)\s+(?P<was>looked in|tried to go out|went out|in|out)\b")


def zerlegen(text):
    """„Name in · 08:00“ -> („Name“, „rein“). Unbekannte Tiere („A pet …“, „slot_0 …“) ohne Namen."""
    m = MUSTER.match(str(text or ""))
    if not m:
        return None, None
    wer, was = m.group("wer"), m.group("was")
    aktion = dict(AKTIONEN)[was]
    if wer.lower() in ("a pet", "unknown", "unbekannt") or wer.startswith("slot_"):
        wer = None
    return wer, aktion


def lokal(zeitstempel):
    """ISO-Zeit aus Home Assistant (mit Zeitzone) -> lokale Zeit ohne Zeitzone, wie in den Durchgängen."""
    t = dt.datetime.fromisoformat(str(zeitstempel).replace("Z", "+00:00"))
    if t.tzinfo is not None:
        t = t.astimezone().replace(tzinfo=None)
    return t


def ereignisse(seit, entitaet=STANDARD_ENTITAET):
    """Klappenmeldungen seit dem Zeitpunkt (lokal, ohne Zeitzone), älteste zuerst."""
    seit = max(seit, dt.datetime.now() - MAX_RUECKBLICK)
    beginn = seit.astimezone().isoformat(timespec="seconds")
    # Ohne Endzeit liefert Home Assistant nur einen Tag ab Beginn.
    ende = dt.datetime.now().astimezone().isoformat(timespec="seconds")
    pfad = (f"/history/period/{urllib.parse.quote(beginn)}?filter_entity_id={urllib.parse.quote(entitaet)}"
            f"&end_time={urllib.parse.quote(ende)}&minimal_response&no_attributes")
    try:
        daten = json.loads(ha._anfrage(pfad, zeitlimit=30))
    except (urllib.error.URLError, OSError, ValueError) as exc:
        print(f"Verlauf der Klappe nicht lesbar: {exc}", flush=True)
        return None
    liste = []
    for z in (daten[0] if daten else []):
        zustand = z.get("state")
        if zustand in (None, "unknown", "unavailable"):
            continue
        katze, aktion = zerlegen(zustand)
        if aktion is None:
            continue
        try:
            zeit = lokal(z.get("last_changed") or z.get("last_updated"))
        except ValueError:
            continue
        if zeit < seit:
            continue  # Anfangszustand des Zeitraums, gehört zu früher
        liste.append({"zeit": zeit.isoformat(timespec="seconds"), "katze": katze, "aktion": aktion, "text": zustand})
    return liste


def _ende(d):
    beginn = dt.datetime.fromisoformat(d["zeit"])
    return beginn, beginn + dt.timedelta(seconds=float(d.get("dauer_s") or 0))


def zuordnen(durchgaenge, meldungen, jetzt=None):
    """Hängt an jeden noch offenen Durchgang die nächstgelegene Klappenmeldung an.

    Meldungen mit Namen haben Vorrang vor namenlosen. Gibt die Anzahl geänderter Durchgänge zurück.
    """
    jetzt = jetzt or dt.datetime.now()
    geaendert = 0
    zeiten = [(dt.datetime.fromisoformat(m["zeit"]), m) for m in meldungen]
    for d in durchgaenge:
        if "klappe" in d:
            continue
        beginn, ende = _ende(d)
        if (jetzt - ende).total_seconds() < WARTEN_S:
            continue
        von, bis = beginn - dt.timedelta(seconds=VOR_BEGINN_S), ende + dt.timedelta(seconds=NACH_ENDE_S)
        passend = [(t, m) for t, m in zeiten if von <= t <= bis]
        if passend:
            def abstand(tm):
                t = tm[0]
                return 0.0 if beginn <= t <= ende else min(abs((t - beginn).total_seconds()), abs((t - ende).total_seconds()))
            t, m = min(passend, key=lambda tm: (tm[1]["katze"] is None, abstand(tm)))
            d["klappe"] = {"katze": m["katze"], "aktion": m["aktion"], "zeit": m["zeit"],
                           "abstand_s": round((t - beginn).total_seconds(), 1)}
            geaendert += 1
        elif (jetzt - ende).total_seconds() > AUFGEBEN_S:
            d["klappe"] = None
            geaendert += 1
    return geaendert


def verdacht_beim_rausgehen_loeschen(durchgaenge):
    """Nimmt den Beuteverdacht zurück, wenn die Katze laut Chip hinausgegangen ist.

    Beute wird hereingebracht, nicht hinaus. Der Beute-Wert bleibt zum Auswerten stehen.
    Gibt die Anzahl geänderter Durchgänge zurück.
    """
    geaendert = 0
    for d in durchgaenge:
        if d.get("beute_verdacht") and (d.get("klappe") or {}).get("aktion") == "raus":
            d["beute_verdacht"] = False
            geaendert += 1
    return geaendert


def verpasst(durchgaenge, meldungen):
    """Klappenmeldungen mit Katzennamen, zu denen die Kamera keinen Durchgang aufgezeichnet hat."""
    fenster = []
    for d in durchgaenge:
        beginn, ende = _ende(d)
        fenster.append((beginn - dt.timedelta(seconds=VOR_BEGINN_S), ende + dt.timedelta(seconds=NACH_ENDE_S)))
    ohne = []
    for m in meldungen:
        if m["katze"] is None:
            continue
        t = dt.datetime.fromisoformat(m["zeit"])
        if not any(von <= t <= bis for von, bis in fenster):
            ohne.append(m)
    return ohne


def katze_per_chip(meldungen, von, bis):
    """Erste Klappenmeldung mit Katzennamen zwischen von und bis (lokal, ohne Zeitzone), sonst None.

    Ein Waschbär oder anderes fremdes Tier hat keinen angelernten Chip. Meldet die Klappe in dieser
    Zeit eine eigene Katze, war das Tier vor der Kamera diese Katze.
    """
    for m in meldungen or []:
        if m.get("katze") is None:
            continue
        t = dt.datetime.fromisoformat(m["zeit"])
        if von <= t <= bis:
            return m
    return None


# Bilder rund um eine Klappenmeldung, zu der die Kamera selbst nichts aufgezeichnet hat (Sekunden).
SICHERN_VOR_S = 20
SICHERN_NACH_S = 10
# Höchstens so viele Bilder je Meldung sichern.
SICHERN_MAX_BILDER = 150


def zu_sichern(puffer, meldungen, durchgaenge, jetzt, erledigt):
    """Wählt zu Klappenmeldungen ohne Kamera-Durchgang die Bilder aus dem Ringpuffer.

    puffer: Liste (zeit, jpeg) mit lokaler Zeit, älteste zuerst. Auch namenlose Meldungen zählen,
    denn gerade dann wurde der Chip nicht gelesen. Gibt Liste (meldung, bilder) zurück; erledigte
    Meldungen (auch solche ohne passende Bilder) werden in „erledigt“ (Menge der Zeiten) eingetragen.
    """
    if not puffer:
        return []
    fenster = []
    for d in durchgaenge:
        beginn, ende = _ende(d)
        fenster.append((beginn - dt.timedelta(seconds=VOR_BEGINN_S), ende + dt.timedelta(seconds=NACH_ENDE_S)))
    ergebnis = []
    for m in meldungen:
        if m["zeit"] in erledigt:
            continue
        t = dt.datetime.fromisoformat(m["zeit"])
        if (jetzt - t).total_seconds() < SICHERN_NACH_S:
            continue  # Bilder nach der Meldung fehlen noch, beim nächsten Abgleich
        if any(von <= t <= bis for von, bis in fenster):
            erledigt.add(m["zeit"])
            continue
        von, bis = t - dt.timedelta(seconds=SICHERN_VOR_S), t + dt.timedelta(seconds=SICHERN_NACH_S)
        if von < puffer[0][0]:
            erledigt.add(m["zeit"])  # schon aus dem Puffer gefallen
            continue
        bilder = [(z, roh) for z, roh in puffer if von <= z <= bis]
        schritt = max(1, -(-len(bilder) // SICHERN_MAX_BILDER))
        erledigt.add(m["zeit"])
        if bilder:
            ergebnis.append((m, bilder[::schritt]))
    return ergebnis
