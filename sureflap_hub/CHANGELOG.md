# Changelog

## 0.1.2

- Protokoll aller Funkmeldungen der Klappe: Jede Meldung wird entschlüsselt mit Zeit, Register, Platz, Richtungsbyte und dem erkannten Ereignis mitgeschrieben, auch Meldungen, die die Bridge nicht auswertet. Abruf über `http://<Home-Assistant>:8001/protokoll?stunden=6`.

## 0.1.1

- Durchgänge eines Chips auf Platz 0 werden jetzt ausgewertet. Die Pet Door Connect legt neu angelernte Tiere teils dort ab; bisher wurden diese Meldungen verworfen.
- Platz 0 kann in den Haustier-Einstellungen vergeben werden, z. B. `0:Katze3`.

## 0.1.0

- Erste Version: Bridge aus sureflap-esp32-hub als Home-Assistant-App, MQTT-Zugang automatisch vom Supervisor.
- Firmware kann direkt vom Home-Assistant-Rechner auf einen per USB angeschlossenen ESP32-C5 aufgespielt werden.
- Eigene Sperrzeiten der Bridge abgeschaltet.
