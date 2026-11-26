# Cat Prey Guard

Lokale KI-Katzenklappensteuerung für Home Assistant mit Beuteerkennung und Mikrochip-Identifikation.

> **Status:** Phase 1 (Vorbereitung). Es gibt noch keinen lauffähigen Code.

## Ziel

- Eine Kamera erkennt, ob eine Katze mit Beute im Maul vor der Klappe steht.
- Ein RFID-Leser (134,2 kHz, FDX-B) identifiziert die Katze über ihren Mikrochip.
- Home Assistant entscheidet, ob der Einlass freigegeben wird, und protokolliert jeden Durchgang.
- Alles läuft lokal, ohne Cloud-Dienste.

## Sicherheit der Katzen

Die Sicherheit der Katzen hat Vorrang vor der Beuteerkennung:

- Der Ausgang aus dem Haus bleibt jederzeit möglich.
- Eine Verriegelung während des Durchgangs ist ausgeschlossen.
- Fällt ein Teil des Systems aus, verhält sich die Klappe wie eine normale Mikrochip-Klappe.

## Aufbau

| Ordner | Inhalt |
| --- | --- |
| `vision/` | Bilderkennung (Katze, Beute) auf einem Raspberry Pi |
| `firmware/` | Firmware für den Mikrocontroller an der Klappe (RFID, Sensoren, Verriegelung) |
| `homeassistant/` | Integration, Automationen und Dashboard-Beispiele für Home Assistant |
| `hardware/` | Schaltpläne, Verdrahtung, 3D-Druckteile |
| `docs/` | Projektdokumentation, Architektur, Lizenzprüfung der Fremdquellen |

## Phasen

1. Vorbereitung: Referenzprojekte, Lizenzen, Hardware, Kameraschnittstelle
2. Prototyp der Bilderkennung im Schattenmodus (nur beobachten, nicht sperren)
3. RFID-Erkennung und Anbindung an Home Assistant
4. Sperrlogik mit Sicherheitsregeln
5. Langzeitbetrieb und Feinschliff

## Lizenz

MIT, siehe [LICENSE](LICENSE). Übernommene Fremdquellen und Modellgewichte stehen mit ihrer Lizenz in [`docs/fremdquellen.md`](docs/fremdquellen.md).
