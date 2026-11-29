"""Durchgänge erkennen: zusammenhängende Bewegung zu einem Ereignis bündeln und die Richtung schätzen.

Grundlage ist der Vergleich jedes Bildes mit einem ruhigen Vergleichsbild. Aus den veränderten
Bildpunkten ergibt sich, wo im Bild sich etwas befindet. Beginnt ein Durchgang auf der Seite der
Klappe und endet auf der anderen, ist das Tier hinausgegangen, umgekehrt hereingekommen.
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
# Mindestabstand zwischen Anfangs- und Endlage (Anteil der Bildbreite) für eine klare Richtung.
MIN_WEG = 0.15
# Ab diesem Helligkeitswert gilt ein Bildpunkt als sehr hell (weißes Fell im Infrarotbild).
HELL = 215


def lage(klein, ruhe):
    """Liefert (Fläche in Prozent, waagerechter Schwerpunkt 0..1, Anteil neu heller Punkte in Prozent)."""
    a = ruhe.astype(np.float32)
    b = klein.astype(np.float32)
    maske = np.abs((b - b.mean()) - (a - a.mean())) > PUNKT_SCHWELLE
    anzahl = int(maske.sum())
    if anzahl == 0:
        return 0.0, None, 0.0
    spalten = maske.sum(axis=0)
    x = float((spalten * np.arange(maske.shape[1])).sum() / anzahl / max(1, maske.shape[1] - 1))
    hell = float(np.mean((b > HELL) & (a <= HELL) & maske) * 100.0)
    return anzahl * 100.0 / maske.size, x, hell


def auswerten(punkte, klappe_seite="rechts"):
    """punkte: Liste aus (Fläche, x, hell) in zeitlicher Reihenfolge. Liefert ein Ergebnis oder None."""
    gut = [(f, x, h) for f, x, h in punkte if x is not None and f >= MIN_FLAECHE]
    if len(gut) < MIN_BILDER or max(f for f, _, _ in gut) < MIN_FLAECHE_MAX:
        return None
    n = max(1, min(3, len(gut) // 3))

    def mittel(teil):
        gewicht = sum(f for f, _, _ in teil)
        return sum(f * x for f, x, _ in teil) / gewicht

    x_start, x_ende = mittel(gut[:n]), mittel(gut[-n:])
    weg = x_ende - x_start
    if klappe_seite == "links":
        weg = -weg
    if weg >= MIN_WEG:
        richtung = "rein"
    elif weg <= -MIN_WEG:
        richtung = "raus"
    else:
        richtung = "unklar"
    return {
        "richtung": richtung,
        "x_start": round(x_start, 2),
        "x_ende": round(x_ende, 2),
        "bilder": len(gut),
        "flaeche_max": round(max(f for f, _, _ in gut), 1),
        "hell_max": round(max(h for _, _, h in gut), 2),
    }
