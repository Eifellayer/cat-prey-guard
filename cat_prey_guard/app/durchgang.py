"""Durchgänge erkennen: zusammenhängende Bewegung zu einem Ereignis bündeln und die Richtung schätzen.

Grundlage ist der Vergleich jedes Bildes mit einem ruhigen Vergleichsbild. Aus den veränderten
Bildpunkten ergibt sich, wo im Bild sich etwas befindet. Beginnt ein Durchgang auf der Seite der
Klappe und endet auf der anderen, ist das Tier hinausgegangen, umgekehrt hereingekommen.
Die Klappe kann links, rechts, oben oder unten im Bild liegen; bei oben/unten zählt die senkrechte Lage.
Es wird nur beobachtet und gemeldet, nichts gesteuert.
"""

import numpy as np

# Ab dieser Helligkeitsänderung (0–255) gilt ein Bildpunkt als verändert.
PUNKT_SCHWELLE = 22
# Bilder mit weniger veränderter Fläche (Prozent) zählen nicht für die Richtung.
MIN_FLAECHE = 3.0
# Ein Durchgang braucht mindestens so viele Bilder und einmal so viel veränderte Fläche.
MIN_BILDER = 4
MIN_FLAECHE_MAX = 15.0
# Mindestabstand zwischen Anfangs- und Endlage (Anteil der Bildbreite bzw. -höhe) für eine klare Richtung.
MIN_WEG = 0.06
# Bilder am Anfang zählen als Einstieg, solange höchstens so viel Fläche verändert ist.
ANFANG_MAX_FLAECHE = 30.0
# Bilder am Ende zählen ab so viel veränderter Fläche.
ENDE_MIN_FLAECHE = 10.0
# Ist der Weg nicht eindeutig, entscheidet die Lage am Anfang: nahe der Klappe oder weit davon entfernt.
START_KLAPPE = 0.65
START_FERN = 0.45
# Ab diesem Helligkeitswert gilt ein Bildpunkt als sehr hell (weißes Fell im Infrarotbild).
HELL = 215
# Im Vergleichsbild ab diesem Wert überstrahlt (nicht gewertet) bzw. bis zu diesem Wert dunkel.
BODEN_HELL = 200
DUNKEL = 130


def lage(klein, ruhe):
    """Liefert (Fläche in Prozent, waagerechter Schwerpunkt 0..1, Anteil heller Fellstellen in Prozent,
    senkrechter Schwerpunkt 0..1 von oben nach unten).

    Stellen, die im ruhigen Vergleichsbild schon sehr hell sind (überstrahlter Boden, heller Rahmen),
    werden nicht gewertet: Regelt die Kamera die Belichtung nach, sobald ein dunkles Tier im Bild ist,
    ändern sich genau diese Stellen und würden sonst als Teil des Tieres zählen.
    """
    a = ruhe.astype(np.float32)
    b = klein.astype(np.float32)
    gueltig = a < BODEN_HELL
    if gueltig.sum() < 0.2 * gueltig.size:
        gueltig = np.ones_like(gueltig)
    d = np.abs((b - b[gueltig].mean()) - (a - a[gueltig].mean()))
    maske = (d > PUNKT_SCHWELLE) & gueltig
    anzahl = int(maske.sum())
    n = int(gueltig.sum())
    if anzahl == 0:
        return 0.0, None, 0.0, None
    spalten = maske.sum(axis=0)
    x = float((spalten * np.arange(maske.shape[1])).sum() / anzahl / max(1, maske.shape[1] - 1))
    zeilen = maske.sum(axis=1)
    y = float((zeilen * np.arange(maske.shape[0])).sum() / anzahl / max(1, maske.shape[0] - 1))
    # Helles Fell: im Vergleichsbild dunkle Stellen, die jetzt sehr hell sind.
    hell = float(((b > HELL) & (a < DUNKEL)).sum() * 100.0 / n)
    return anzahl * 100.0 / n, x, hell, y


def auswerten(punkte, klappe_seite="rechts"):
    """punkte: Liste aus (Fläche, x, hell[, y]) in zeitlicher Reihenfolge. Liefert ein Ergebnis oder None.

    Bei klappe_seite „oben“ oder „unten“ wird die senkrechte Lage gewertet, sonst die waagerechte.
    """
    senkrecht = klappe_seite in ("oben", "unten")
    gut = []
    for p in punkte:
        f, x, h = p[0], p[1], p[2]
        y = p[3] if len(p) > 3 else None
        pos = y if senkrecht else x
        if pos is not None and f >= MIN_FLAECHE:
            gut.append((f, pos, h))
    if len(gut) < MIN_BILDER or max(f for f, _, _ in gut) < MIN_FLAECHE_MAX:
        return None
    # Anfang: die ersten Bilder, solange das Tier erst einen kleinen Teil des Bildes einnimmt.
    # Dort sieht man am besten, von welcher Seite es kommt.
    anfang = [x for f, x, _ in gut[:2] if f < ANFANG_MAX_FLAECHE] or [gut[0][1]]
    x_start = sum(anfang) / len(anfang)
    # Ende: die letzten Bilder mit nennenswerter Fläche (ohne den letzten kleinen Rest).
    ende = [x for f, x, _ in gut if f >= ENDE_MIN_FLAECHE][-3:] or [gut[-1][1]]
    x_ende = sum(ende) / len(ende)
    weg = x_ende - x_start
    lage_start = x_start
    if klappe_seite in ("links", "oben"):
        weg, lage_start = -weg, 1.0 - x_start
    if weg >= MIN_WEG:
        richtung = "rein"
    elif weg <= -MIN_WEG:
        richtung = "raus"
    elif lage_start >= START_KLAPPE:
        richtung = "raus"
    elif lage_start <= START_FERN:
        richtung = "rein"
    else:
        richtung = "unklar"
    return {
        "richtung": richtung,
        "achse": "senkrecht" if senkrecht else "waagerecht",
        "x_start": round(x_start, 2),
        "x_ende": round(x_ende, 2),
        "bilder": len(gut),
        "flaeche_max": round(max(f for f, _, _ in gut), 1),
        "hell_max": round(max(h for _, _, h in gut), 2),
    }


def beute_bewerten(bilder, katzen_schwelle=0.5):
    """Beute für den ganzen Durchgang statt für jedes Einzelbild.

    bilder: Liste von Dicts mit „katze“ und „beute“ (0..1) je ausgewertetem Bild.
    Einzelne Bilder schlagen oft zufällig aus. Gewertet wird deshalb der Mittelwert des oberen
    Drittels aller Bilder, auf denen sicher eine Katze zu sehen ist (mindestens drei Bilder).
    Liefert None, wenn kein Bild sicher eine Katze zeigt.
    """
    werte = sorted((float(b["beute"]) for b in bilder
                    if b.get("katze") is not None and b.get("beute") is not None and b["katze"] >= katzen_schwelle),
                   reverse=True)
    if not werte:
        return None
    oben = werte[:max(3, len(werte) // 3)]
    mitte = len(werte) // 2
    median = werte[mitte] if len(werte) % 2 else (werte[mitte - 1] + werte[mitte]) / 2
    return {
        "beute_wert": round(sum(oben) / len(oben), 4),
        "beute_median": round(median, 4),
        "beute_max": round(werte[0], 4),
        "bilder_gewertet": len(werte),
    }
