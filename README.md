# Cat Prey Guard

Lokale KI-Katzenklappensteuerung für Home Assistant mit Beuteerkennung und Mikrochip-Identifikation.

> **Status:** Version 0.1.0 – Bilderkennung im Schattenmodus als Home-Assistant-App. Die Klappe wird noch nicht gesteuert.

## Installation

In Home Assistant unter **Einstellungen → Apps → App-Store → Repositories** diese Adresse hinzufügen:

```
https://github.com/Eifellayer/cat-prey-guard
```

Danach die App **Cat Prey Guard** installieren und starten.

## Ziel

- Eine Kamera erkennt, ob eine Katze mit Beute im Maul vor der Klappe steht.
- Ein RFID-Leser (134,2 kHz, FDX-B) identifiziert die Katze über ihren Mikrochip.
- Home Assistant entscheidet, ob der Einlass freigegeben wird, und protokolliert jeden Durchgang.
- Alles läuft lokal, ohne Cloud-Dienste.

## Sicherheit der Katzen

Die Sicherheit der Katzen hat Vorrang vor der Beuteerkennung:

- Eine Verriegelung während des Durchgangs ist ausgeschlossen.
- Bei Beute wird nur der Einlass gesperrt, hinaus geht es weiter.
- Sitzt ein fremdes Tier vor der Klappe (z. B. ein Waschbär), wird sie ganz gesperrt, auch der Ausgang, bis der Weg wieder frei ist. So lässt sie sich nicht von außen aufziehen.
- Fällt ein Teil des Systems aus, verhält sich die Klappe wie eine normale Mikrochip-Klappe.

## Aufbau

| Ordner | Inhalt |
| --- | --- |
| `cat_prey_guard/` | Home-Assistant-App: Bilderkennung (Katze, Beute) und Testseite |
| `sureflap_hub/` | Home-Assistant-App: lokaler Ersatz für den SureFlap-Hub mit ESP32-C5 (Alpha) |
| `vision/` | Training und Experimente zur Bilderkennung |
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
