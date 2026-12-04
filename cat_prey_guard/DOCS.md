# Cat Prey Guard

Lokale Beuteerkennung für die Katzenklappe. Version 0.1 läuft im **Schattenmodus**: Sie erkennt und protokolliert, steuert aber nichts.

## Einrichtung

1. App starten. Das Erkennungsmodell ist schon in der App enthalten.
2. Über „Katzenklappe“ in der Seitenleiste die Testseite öffnen.
3. Kamera auswählen und speichern.

## Was die App liefert

| Entität | Inhalt |
| --- | --- |
| `sensor.cat_prey_guard_status` | keine Katze / Katze ohne Beute / Katze mit Beute |
| `sensor.cat_prey_guard_katze` | Katzen-Wahrscheinlichkeit in % |
| `sensor.cat_prey_guard_beute` | Beute-Wahrscheinlichkeit in % |
| `sensor.cat_prey_guard_rechenzeit` | Rechenzeit der letzten Analyse in ms |
| `sensor.cat_prey_guard_waschbaer` | Zeitpunkt des letzten erkannten Waschbären, mit Bild |

## Waschbär-Meldung

Erkennt die App einen Waschbären, wird das Ereignis `cat_prey_guard_waschbaer` ausgelöst (mit Wahrscheinlichkeit, Bildpfad und Medienpfad für Benachrichtigungen). Trägt man unter „Benachrichtigung bei Waschbär“ einen Dienst wie `notify.mobile_app_<handy>` ein, schickt die App selbst eine Nachricht mit Foto, höchstens alle 10 Minuten. Die Klappe wird dabei nicht gesteuert.

Bei jedem Statuswechsel wird das Ereignis `cat_prey_guard_erkennung` ausgelöst. Bilder liegen unter **Medien → cat_prey_guard**.

## Rechenlast

- Ein Standbild wird alle paar Sekunden geholt, gerechnet wird aber nur bei Bewegung im Bild (sonst einmal pro Minute).
- Standardmäßig nutzt die Erkennung einen CPU-Kern mit niedriger Priorität.
- Schlanke Laufzeit (ONNX Runtime, 8-Bit-Modell): rund 250 MB Arbeitsspeicher statt über 1,5 GB mit PyTorch.
- Die Testseite zeigt Rechenzeit und Systemlast.

## Erkennung

Version 0.1 nutzt ein allgemeines Bild-Text-Modell (CLIP, ohne eigenes Training). Das reicht zum Ausprobieren und zum Sammeln von Bildern. Für zuverlässige Beuteerkennung wird später mit eigenen Bildern nachtrainiert.
