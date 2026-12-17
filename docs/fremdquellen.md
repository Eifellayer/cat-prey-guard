# Fremdquellen und Lizenzen

Jede übernommene Quelle (Code, Modellgewichte, Datensätze) bekommt hier einen geprüften Lizenzvermerk, **bevor** sie ins Repository kommt.

Stand der Prüfung: 2026-12-17.

## Grundsätze

- Dieses Projekt steht unter MIT. Übernommen werden nur Quellen mit verträglicher Lizenz (MIT, BSD, Apache 2.0, CC BY für Daten).
- Kein GPL- oder AGPL-Code in MIT-Teile.
- GPL-Firmware darf als **eigenständiges Programm** auf eigener Hardware laufen und nur über offene Schnittstellen (z. B. MQTT) angebunden werden. Sie wird dann unverändert bezogen und nicht in dieses Repository kopiert.
- Modellgewichte haben eigene Lizenzen, unabhängig vom Code, der sie lädt. Sie werden einzeln geprüft.

## Code

| Quelle | Lizenz | Bewertung |
| --- | --- | --- |
| [Cat_Prey_Analyzer](https://github.com/niciBume/Cat_Prey_Analyzer) | MIT (Lizenzdatei direkt gelesen 2026-12-17: unveränderter MIT-Text, „Copyright (c) 2020 niciBume“) | übernehmbar, mit diesem Copyright-Vermerk; bisher nichts übernommen |
| [BalrogCatPreyAnalyzer](https://github.com/dieriver/BalrogCatPreyAnalyzer) | MIT | übernehmbar, mit Copyright-Vermerk |
| [catflap-prey-detector](https://github.com/fl2o/catflap-prey-detector) | Apache 2.0 | Code übernehmbar mit NOTICE-Hinweis; nutzt aber YOLO11 (siehe unten) |
| [meowpass](https://github.com/hb9ezs/meowpass) | GPL-3.0 | keine Übernahme, nur Referenz |
| [Catflap-Monitor-for-SureFlap---FDX-B](https://github.com/Myriameter/Catflap-Monitor-for-SureFlap---FDX-B) | GPL-3.0 | keine Übernahme; Betrieb als eigenständige Firmware mit MQTT-Anbindung möglich |
| [sureflap-esp32-hub](https://github.com/simondo/sureflap-esp32-hub), Stand 75ef830 | MIT | geprüft 2026-12-10; App `sureflap_hub` nutzt das fertige Abbild; ab 0.1.1 wird beim Bau eine Zeile angepasst (Auswertung ab Platz 0), ab 0.1.3 eine Zeile ergänzt (Richtung aus dem Statusbyte), kein Code kopiert |
| [pethublocal](https://github.com/PetHubLocal/pethublocal) | MIT | geprüft 2026-12-13; nur die Bedeutung der Statuswerte der Pet Door übernommen (Zahlenwerte, kein Code) |
| [esptool](https://github.com/espressif/esptool) (im Abbild von sureflap-esp32-hub enthalten) | GPL-2.0 | nur als eigenständiges Programm aufgerufen, nicht im Repository |

## Modelle

| Modell | Lizenz | Bewertung |
| --- | --- | --- |
| SSD MobileNetV2 (COCO), TensorFlow Model Zoo | Apache 2.0 | nutzbar |
| VGG16 ImageNet-Gewichte (Basis der Beute-Klassifikation in Cat_Prey_Analyzer) | Creative Commons Attribution (Oxford VGG), noch zu bestätigen | nutzbar mit Namensnennung, falls bestätigt |
| Eigene .h5-Modelle aus Cat_Prey_Analyzer | keine eigene Angabe, liegen im MIT-Repository | vorerst als MIT behandeln; vor Übernahme beim Autor nachfragen oder selbst neu trainieren |
| Ultralytics YOLO11 / YOLO26 | AGPL-3.0, auch für selbst trainierte Modelle | **nicht verwenden**: würde das ganze Projekt unter AGPL zwingen |

## In Version 0.1.0 verwendet

| Quelle | Art | Lizenz | Verwendung |
| --- | --- | --- | --- |
| CLIP ViT-B/32 ([OpenAI](https://github.com/openai/CLIP)) | Modellgewichte | MIT | Bild-Text-Erkennung |
| [Xenova/clip-vit-base-patch32](https://huggingface.co/Xenova/clip-vit-base-patch32) | ONNX-Umwandlung der CLIP-Gewichte (8 Bit) | Lizenz der Umwandlung noch bestätigen; Gewichte selbst MIT | wird beim Bauen der App geladen, nicht im Repository |
| [ONNX Runtime](https://github.com/microsoft/onnxruntime) | Bibliothek | MIT | Laufzeit |
| [tokenizers](https://github.com/huggingface/tokenizers) | Bibliothek | Apache 2.0 | Textzerlegung |
| Pillow, NumPy | Bibliothek | MIT-CMU bzw. BSD-3-Clause | Bildverarbeitung |

## Datensätze

| Datensatz | Lizenz | Bewertung |
| --- | --- | --- |
| [Cat door prey detection](https://universe.roboflow.com/my-workspace-q14y5/cat-door-prey-detection) (Roboflow Universe) | CC BY 4.0 | nutzbar mit Namensnennung |
| Weitere Roboflow-Datensätze zu Katze mit Beute | meist CC BY 4.0 | einzeln prüfen |
