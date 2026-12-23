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

Erkennt die App einen Waschbären, wartet sie eine Minute nach dem letzten Waschbär-Bild und prüft die Meldungen der Klappe. Hat die Klappe in dieser Zeit eine angelernte Katze per Chip gesehen, war es eine eigene Katze und es wird nichts gemeldet. Ebenso bei weniger als drei Waschbär-Bildern. Sonst wird das Ereignis `cat_prey_guard_waschbaer` ausgelöst (mit Wahrscheinlichkeit, Bildpfad und Medienpfad für Benachrichtigungen). Trägt man unter „Benachrichtigung bei Waschbär“ einen Dienst wie `notify.mobile_app_<handy>` ein, schickt die App selbst eine Nachricht mit Foto, höchstens alle 10 Minuten. Die Klappe wird dabei nicht gesteuert.

Das allgemeine Bildmodell hält die eigenen Katzen oft für Waschbären, vor allem im Infrarotbild. Deshalb lernt die App die eigenen Katzen dazu: Meldet die Klappe zu einem Durchgang eine angelernte Katze per Chip, werden die Bildmerkmale dieses Durchgangs gemerkt (höchstens 400 Bilder). Beim ersten Start werden die Bilder älterer Durchgänge mit Chipmeldung nachgelernt. Ähnelt ein „Waschbär“-Bild einem dieser Bilder mindestens so stark wie die Schwelle `eigene_katzen_schwelle` (Standard 0,97, auf der Testseite bzw. über `/api/einstellungen` änderbar), gilt es als Katze. Wie gut das trennt, zeigt `/api/eigene_katzen`: Ähnlichkeit der Katzenbilder zu Bildern anderer Durchgänge und zum Vergleich die der leeren Bilder.

Bei jedem Statuswechsel wird das Ereignis `cat_prey_guard_erkennung` ausgelöst. Bilder liegen unter **Medien → cat_prey_guard**.

## Rechenlast

- Ein Standbild wird alle paar Sekunden geholt, gerechnet wird aber nur bei Bewegung im Bild (sonst einmal pro Minute).
- Bei direktem Kamerastrom bestimmt `bilder_pro_sekunde`, wie viele Bilder je Durchgang entstehen. Standard ist 3, auf schnellen Rechnern sind 10 sinnvoll. Ohne Bewegung prüft die App weiterhin nur etwa drei Bilder pro Sekunde auf Bewegung. Bewegungsschwelle, Richtung und Waschbär-Prüfung hängen nicht von der Bildrate ab.
- Für schärfere Bilder den großen Strom der Kamera eintragen (bei vielen Kameras `/stream1` statt `/stream2`) und `bildbreite` erhöhen, z. B. auf 1280. Der große Strom wird dauerhaft dekodiert und braucht deshalb mehr Strom. Die Erkennung rechnet weiter mit einer kleinen Fassung.
- Standardmäßig nutzt die Erkennung einen CPU-Kern mit niedriger Priorität.
- Schlanke Laufzeit (ONNX Runtime, 8-Bit-Modell): rund 250 MB Arbeitsspeicher statt über 1,5 GB mit PyTorch.
- Die Testseite zeigt Rechenzeit und Systemlast.

## Erkennung

Version 0.1 nutzt ein allgemeines Bild-Text-Modell (CLIP, ohne eigenes Training). Das reicht zum Ausprobieren und zum Sammeln von Bildern. Für zuverlässige Beuteerkennung wird später mit eigenen Bildern nachtrainiert.

## Bilder sammeln und Beute markieren (ab 0.7.0)

Ziel ist ein eigener Satz echter Bilder, mit dem die Beuteerkennung später zuverlässig wird. Bis dahin wird nichts gesperrt.

1. Die Kamera zeichnet jeden Durchgang auf. Die App holt sich aus Home Assistant die passende Meldung der Katzenklappe (Option „Meldungen der Klappe“) und schreibt Katze und Richtung laut Chip dazu.
2. Auf der Testseite unter „Durchgänge prüfen und markieren“ je Durchgang angeben: keine Beute, Maus, Vogel oder sonstige Beute. „Alle Bilder zeigen“ öffnet die ganze Serie.
3. Markierte Durchgänge landen mit allen Bildern und einer `info.json` unter **Medien → cat_prey_guard_training**, je Beuteart ein Ordner. Diese Bilder löscht das Aufräumen nie.
4. Die Auswertung darunter zeigt, wie gut der Beute-Wert pro Durchgang die markierten Fälle trennt. Daraus ergibt sich, ob und mit welcher Schwelle eine Sperre später sinnvoll wäre.

### Bestätigte Fänge ansehen (ab 0.8.0)

Mit Maus, Vogel oder sonstiger Beute markierte Durchgänge liegen zusätzlich unter **Medien → cat_prey_guard_faenge**: in `titelbilder` ein Bild je Fang, in `serien` je Fang ein Ordner mit allen Bildern. Datum und Uhrzeit stehen vorn im Dateinamen (`JJJJMMTT_HHMMSS`), damit Galerie-Karten sie lesen können.

Ältere Fänge aus dem Archiv nachtragen: `POST /api/fang` mit `von`, `bis` (z. B. `2026-01-31T08:15:00`), `katze`, `beute` (`maus`, `vogel`, `sonstiges`) und auf Wunsch `titelbild` (Dateiname im Archiv). Entfernen: `POST /api/fang_entfernen` mit `zeit`.

Der **Beute-Wert** eines Durchgangs ist der Mittelwert des oberen Drittels der Einzelwerte aller Bilder, auf denen sicher eine Katze zu sehen ist. Er steht im Sensor „letzter Durchgang“ (`beute_wert`, `beute_verdacht`) und im Ereignis `cat_prey_guard_durchgang`.

