# Changelog

## 0.1.3

- Klare Anzeige „Kamera nicht erreichbar“, gleiche Fehlermeldungen nicht mehr ständig im Protokoll.
- Testlauf beim Start mit Anzeige der Rechenzeit.

## 0.1.2

- Erkennung auf ONNX Runtime mit 8-Bit-Modell umgestellt: deutlich weniger Arbeitsspeicher, Start ohne Download.

## 0.1.1

- Ausführlichere Startmeldungen und Speicheranzeige zur Fehlersuche.

## 0.1.0

- Erste Version im Schattenmodus: Katzen- und Beuteerkennung aus einem Kamerabild von Home Assistant.
- Analyse nur bei Bewegung im Bild, ein CPU-Kern, niedrige Priorität.
- Testseite mit Livebild, Einstellungen, Leistungsanzeige und Upload eigener Fotos.
- Sensoren für Status, Wahrscheinlichkeiten und Rechenzeit, Ereignis bei Statuswechsel.
