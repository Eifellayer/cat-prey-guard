# SureFlap Hub (lokal)

Ersetzt den SureFlap-Hub durch einen ESP32-C5. Der ESP32 spricht per Funk (IEEE 802.15.4) mit der Klappe, diese App übersetzt die Daten nach MQTT. Home Assistant legt die Geräte über MQTT-Discovery selbst an: Ort jedes Tiers, letzter Durchgang, Batterie und der Sperrmodus.

Grundlage ist das Projekt [sureflap-esp32-hub](https://github.com/simondo/sureflap-esp32-hub) (MIT). Die App nutzt dessen fertiges Abbild unverändert und ergänzt nur den Start mit den Home-Assistant-Einstellungen.

> **Alpha:** Getestet ist das Ursprungsprojekt mit der Cat Flap Connect. Die Pet Door Connect gilt dort als ungetestet.

## Voraussetzungen

- Mosquitto-Broker als App installiert.
- ESP32-C5-Board mit mindestens 4 MB Flash.
- Den originalen SureFlap-Hub vom Strom trennen. Klappe und Hub dürfen nicht mehr verbunden sein.

## 1. Firmware aufspielen

Variante A, direkt am Home-Assistant-Rechner:

1. ESP32-C5 per USB an den Home-Assistant-Rechner stecken.
2. Option **Firmware aufspielen** einschalten, App starten.
3. Im Protokoll erscheint „Firmware erfolgreich aufgespielt“. Wird das Board nicht gefunden, steht dort die Liste der seriellen Geräte. Den passenden Pfad bei **Flash-Port** eintragen und neu starten.

Variante B, am PC mit Chrome oder Edge: Die Datei liegt unter `http://<home-assistant>:8000/firmware/sureflap_hub_merged.bin`. Sie wird mit dem Espressif-Webflasher an Adresse `0x0` geschrieben.

## 2. WLAN einrichten

1. ESP32 mit Strom versorgen. Er öffnet das offene WLAN `SureFlap-Hub-Setup`.
2. Mit dem Handy verbinden und `http://192.168.4.1/` öffnen.
3. WLAN-Name, WLAN-Passwort und als Server die IP-Adresse des Home-Assistant-Rechners eintragen, speichern.

## 3. Klappe koppeln

1. Im Protokoll der App muss der ESP32 auftauchen (Kanal 15).
2. Kopplungstaste der Klappe drücken. Hing sie vorher an einem Hub: Batterien kurz herausnehmen.
3. Im Protokoll folgen `beaconreq`, `assoc` und `start`, danach regelmäßig `online`.
4. Sperrbefehle werden erst angenommen, wenn die Uhrzeit der Klappe bestätigt ist. Das kann bis zu einer Stunde dauern.

## Funkprotokoll

Jede Meldung der Klappe wird entschlüsselt in `/data/protokoll.jsonl` mitgeschrieben: Zeit, Länge, Register, Platz, Richtungsbyte und das daraus erkannte Ereignis. Auch Meldungen, die die Bridge nicht auswertet, stehen darin. Abruf als JSON über `http://<Home-Assistant>:8001/protokoll?stunden=6`. Die Datei wird bei 8 MB auf die letzten 20 000 Einträge gekürzt.

## Richtung der Durchgänge

Nach jedem Durchgang meldet die Klappe pro Platz ein Statusbyte. Es bedeutet:

| Wert | Bedeutung | Ereignis |
| --- | --- | --- |
| 61, 81 | durchgegangen, rein | `Name in` |
| 62, 82 | durchgegangen, raus | `Name out` |
| 40 | von außen hineingeschaut, nicht durchgegangen | `Name looked in` |
| d3 | unbekannter Chip raus | `A pet went out` |

Die Werte stammen aus dem Projekt pethublocal. Der Schlüssel für dieses Byte wird aus der Uhrzeit gelernt und kann im untersten Bit falsch sein; die App misst den Fehler an der Minute der Bewegungsmeldung und rechnet ihn heraus.

## Sicherheit

- Die App sperrt nichts von sich aus. Eigene Sperrzeiten der Bridge sind abgeschaltet.
- Gesperrt wird nur, was in Home Assistant ausdrücklich eingestellt wird.
- Bei Funkstörung oder leerem Akku kann die Klappe in ihrem letzten Zustand bleiben. Sperrfunktionen erst nach gründlichem Test nutzen.
