# Changelog

## Noch nicht veröffentlicht

- Kein Beuteverdacht mehr, wenn die Katze laut Chip hinausgegangen ist. Bisher kam ein großer Teil der Fehlalarme von dort. Der Beute-Wert bleibt zum Auswerten sichtbar. Bereits gespeicherte Durchgänge werden angepasst.

## 0.10.0

- Schärfere Bilder möglich: Mit der neuen Option `bildbreite` (Standard 640) speichert die App größere Bilder, wenn die RTSP-Adresse den großen Strom der Kamera liefert. Die Erkennung rechnet weiter mit einer kleinen Fassung.

## 0.9.1

- Keine Lücken mehr in der Dämmerung: Bei schwachem Licht sprang die Erkennung zwischen Farb- und Infrarotbild hin und her. Nach jedem Wechsel wird Bewegung acht Sekunden lang ignoriert, dadurch fehlten Bilder. Jetzt zählt nur noch ein deutlicher Wechsel.
- `/api/zustand` zeigt unter `bilder_pro_s_gemessen`, wie viele Bilder pro Sekunde wirklich ankommen.

## 0.9.0

- Deutlich mehr Bilder je Durchgang: Jedes Bild der Kamera wird jetzt ausgewertet und gespeichert. Vorher gingen immer wieder einzelne verloren, weil die App zwischen zwei Abfragen zu lange wartete, und mehr als fünf pro Sekunde wurden nie gespeichert.
- `bilder_pro_sekunde` geht bis 15. Standard bleibt 3, auf schnellen Rechnern sind 10 sinnvoll. Gerechnet wird weiterhin nur bei Bewegung.
- Sitzt eine Katze während eines Durchgangs still, entstehen weiter Bilder. Diese sind oft am schärfsten und fehlten bisher.
- Bewegungsschwelle, Richtung, Waschbär-Prüfung und das Lernen der eigenen Katzen hängen nicht mehr von der Bildrate ab.
- Testseite: zwölf statt sechs Vorschaubilder je Durchgang und ein Knopf für die ganze Serie. Die Galerie „aktuell“ behält 500 statt 300 Bilder.
- Zu Klappenmeldungen ohne Kamera-Durchgang werden bis zu 150 statt 45 Bilder gesichert.
- Weiterhin Schattenmodus: An der Klappe wird nichts gesteuert.

## 0.8.0

- Bestätigte Fänge für die Bildergalerie: Ein Durchgang, der als Maus, Vogel oder sonstige Beute markiert wird, landet mit Titelbild und ganzer Bildserie unter `cat_prey_guard_faenge`. Diese Bilder löscht das Aufräumen nie. Wird die Markierung geändert oder entfernt, passt sich der Ordner an. Bereits markierte Fänge werden beim Start nachgetragen.
- Ältere Fänge lassen sich über `/api/fang` aus dem Archiv nachtragen, auch wenn es dazu keinen gespeicherten Durchgang gibt. `/api/faenge` listet alle Fänge.
- Weiterhin Schattenmodus: An der Klappe wird nichts gesteuert.

## 0.7.7

- Weniger Fehlalarme „Waschbär“: Die App lernt die eigenen Katzen aus Durchgängen, zu denen die Klappe per Chip eine angelernte Katze meldet. Bilder, die diesen Aufnahmen sehr ähneln, gelten als Katze statt als Waschbär. Beim ersten Start werden ältere Durchgänge mit Chipmeldung nachgelernt.
- Neue Einstellung `eigene_katzen_schwelle` (Standard 0,97) und Auswertung unter `/api/eigene_katzen`. Im Status stehen die Zahl der gelernten Bilder und der umgestuften Bilder.
- Weiterhin Schattenmodus: An der Klappe wird nichts gesteuert.

## 0.7.6

- Bildergalerie („aktuell“) wieder vollständig: Bilder mit dem Status „Waschbär“ werden jetzt ebenfalls dorthin kopiert. Seit 0.7.3 erkennt das Modell die eigenen Katzen oft als Waschbär, vor allem nachts im Infrarotbild. Diese Bilder lagen zwar im Tagesarchiv, fehlten aber in der Galerie, die deshalb kaum noch neue Bilder zeigte.
- Beim Start werden fehlende Bilder der letzten Tage in „aktuell“ nachgetragen.
- Weiterhin Schattenmodus: An der Klappe wird nichts gesteuert.

## 0.7.5

- Durchgänge, auf denen nur „Waschbär“ erkannt wurde, werden jetzt auch gespeichert und erscheinen unter „Durchgänge prüfen“. Nachts im Infrarotbild hält das Modell eigene Katzen oft für Waschbären; solche Durchgänge fehlten bisher in der Liste, obwohl die Bilder im Archiv lagen.
- Meldet die Klappe einen Durchgang (auch einen ohne erkannten Chip), zu dem die Kamera nichts aufgezeichnet hat, werden die Bilder von 20 Sekunden vorher bis 10 Sekunden danach aus einem Zwischenspeicher gesichert, Ordner `klappe/<Tag>`. So gibt es auch dann Bilder, wenn die Bewegungserkennung eine Katze verpasst.
- Weiterhin Schattenmodus: An der Klappe wird nichts gesteuert.

## 0.7.4

- Waschbär-Meldung nur noch, wenn wirklich ein fremdes Tier da ist: Das Modell hält eigene Katzen im Infrarotbild oft für Waschbären. Die App wartet deshalb nach dem letzten Waschbär-Bild eine Minute und fragt die Klappe. Hat sie in dieser Zeit eine angelernte Katze per Chip erkannt, wird nichts gemeldet. Einzelne Ausreißer (weniger als drei Waschbär-Bilder) werden ebenfalls nicht gemeldet.
- Verworfene Verdachtsfälle stehen mit Grund im Protokoll und unter `waschbaer_verworfen` in `/api/status`.

## 0.7.3

- Waschbär-Meldung im Schattenmodus: eigene Erkennungsklasse „Waschbär“. Bei einem Treffer gibt es den Status „Waschbär“, das Bild wird im Archiv mit dieser Kennzeichnung gespeichert, das Ereignis `cat_prey_guard_waschbaer` wird ausgelöst und der Sensor „letzter Waschbär“ gesetzt. Ist ein Benachrichtigungsdienst eingetragen, kommt eine Nachricht mit Foto aufs Handy, höchstens alle 10 Minuten. An der Klappe wird nichts gesteuert.
- Neue Einstellungen: Waschbär-Schwelle und Benachrichtigungsdienst.
- Bilder mit Waschbär zählen bei einem Durchgang nicht als Katzenbilder.
- Beim ersten Start nach dem Update werden die Textmerkmale einmalig neu berechnet (neue Klasse).

## 0.7.2

- Ist die erste Kamera nicht eingerichtet, die zweite aber schon, öffnet das Panel gleich die Seite der zweiten Kamera statt einer leeren ersten.
- Eine nicht eingerichtete erste Kamera meldet keine alten Durchgänge mehr an Home Assistant und zeigt keinen Fehler einer früher eingetragenen Kamera mehr an.
- „Durchgänge prüfen“ und „Letzte Erkennungen“ zeigen nur noch Bilder, die es noch gibt. Gelöschte Bilder erscheinen nicht mehr als leere Kästchen.
- „Letzte Erkennungen“ der ersten Kamera zeigt nur noch deren eigene Bilder.

## 0.7.1

- Klappenmeldungen werden für den ganzen Zeitraum gelesen, nicht nur für den ersten Tag. Ältere Durchgänge ohne gefundene Meldung werden einmal neu geprüft.

## 0.7.0

Bilder sammeln für eine zuverlässigere Beuteerkennung. Weiterhin Schattenmodus: Es wird nichts gesperrt.

- Wächter für den Kamerastrom: Kommt 30 Sekunden lang kein neues Bild oder immer wieder genau dasselbe, wird die Verbindung neu aufgebaut. Vorher konnte ein stehendes Bild unbemerkt bleiben, und Durchgänge wurden nicht aufgezeichnet. Die Testseite zeigt, wie alt das letzte neue Bild ist.
- Jeder Durchgang bekommt die Meldung der Katzenklappe angehängt: welche Katze laut Chip und in welche Richtung. So sind die Bilder automatisch mit der richtigen Katze beschriftet. Ältere Durchgänge werden aus dem Verlauf von Home Assistant nachgetragen.
- Beute wird pro Durchgang bewertet statt pro Einzelbild: Mittelwert des oberen Drittels aller Bilder mit sicher erkannter Katze. Einzelne Ausreißer lösen so keinen Verdacht mehr aus. Ältere Durchgänge werden aus den gespeicherten Bildern nachberechnet.
- Neuer Bereich „Durchgänge prüfen und markieren“ auf der Testseite: Bilder je Durchgang, Katze laut Klappe, Beute-Wert und Knöpfe für keine Beute, Maus, Vogel oder sonstige Beute. Markierte Durchgänge werden mit allen Bildern unter `cat_prey_guard_training` gesichert und nie automatisch gelöscht.
- Auswertung der Markierungen: wie viele Durchgänge mit Beute je Schwelle erkannt würden und wie viele Fehlalarme es gäbe.
- Übersicht, wie viele Meldungen der Klappe in den letzten 24 Stunden keine Kamerabilder haben.
- Leeres Bild: Ändert sich der Bildausschnitt, werden die gemerkten leeren Bilder verworfen. Ohne gemerkte Bilder lernt die App nach zehn ruhigen Minuten selbst eins, auch wenn das Modell das leere Bild für eine Katze hält.
- Bis zu 2000 Durchgänge werden gespeichert (vorher 100).
- Neue Schnittstellen: `/api/sammlung`, `/api/beute_auswertung`, `/api/durchgang_markieren`; `/api/durchgaenge` mit `anzahl` und `bilder=1`.
- Neue Option „Meldungen der Klappe“ (Standard `sensor.catflap_last_event`).

## 0.6.4

- Die Richtung eines Durchgangs kann jetzt auch senkrecht bestimmt werden: Für „Seite der Klappe im Bild“ gibt es zusätzlich „oben“ und „unten“. Das passt für Kameras, in denen die Katze von oben nach unten durchs Bild läuft.
- Beispiel in der Beschreibung der Option „RTSP-Adresse der Kamera“ verwendet jetzt einen neutralen Platzhalter statt einer konkreten Adresse.

## 0.6.3

- Neuer Ordner „aktuell“ je Kamera mit Kopien der neuesten 300 Katzenbilder. Bildergalerien mit einer Höchstzahl an Bildern zeigen damit immer die jüngsten Aufnahmen statt älterer Tage.
- Die erste Kamera zählt und löscht beim Aufräumen nur noch ihre eigenen Bilder, nicht mehr die Ordner weiterer Kameras.

## 0.6.2

- Weniger Arbeitsspeicher: Die Textmerkmale des Erkennungsmodells werden einmal berechnet und gespeichert. Bei späteren Starts wird das Textmodell nicht mehr geladen, dadurch fällt die kurzzeitige Speicherspitze beim Start weg.
- Weniger Arbeitsspeicher im Betrieb: ONNX Runtime arbeitet ohne eigenen Speichervorrat, und freigewordener Speicher wird nach dem Laden an das System zurückgegeben.
- Sensor „letzter Durchgang“: wird beim Start und danach jede Minute aus der gespeicherten Liste neu gemeldet. Nach einem Neustart von Home Assistant ist er damit sofort wieder da, statt erst beim nächsten Durchgang.

## 0.6.1

- Lieblingsbilder: Archivbilder lassen sich in einen eigenen Ordner kopieren, den das automatische Aufräumen nicht löscht. Abrufbar als Liste und einzeln als Bild, auch für Dashboards über die Medienbibliothek.

## 0.6.0

- Zweite Kamera: optional eine weitere RTSP-Adresse. Sie wird getrennt ausgewertet, mit eigenem leeren Bild, eigenem Bildausschnitt, eigenem Archivordner, eigenen Sensoren und eigener Testseite. Ohne eingetragene Adresse läuft alles wie bisher.
- Passwörter aller Kameras werden in der Zustandsanzeige maskiert.
- Richtung eines Durchgangs wird schon bei etwas kürzerem Weg im Bild als eindeutig gewertet.

## 0.5.3

- Durchgänge: überstrahlte Bildstellen werden nicht mehr mitgewertet. Regelt die Kamera die Belichtung nach, verfälscht das die Richtung nicht mehr.
- Ein Bild mit großer veränderter Fläche gilt nicht mehr als leer, auch wenn es dem gemerkten leeren Bild noch ähnelt. Dadurch werden Bilder erkannt, auf denen das Tier erst teilweise zu sehen ist.
- Kennwert für helle Fellstellen misst nur noch Stellen, die im ruhigen Bild dunkel sind.

## 0.5.2

- Der Sensor für den letzten Durchgang enthält zusätzlich eine Liste der letzten zehn Durchgänge.

## 0.5.1

- Richtung eines Durchgangs wird aus der Lage zu Beginn und am Ende bestimmt statt aus dem Mittel aller Bilder. Kurze Pausen innerhalb eines Durchgangs teilen ihn nicht mehr.

## 0.5.0

- Durchgänge: zusammenhängende Bewegung wird zu einem Ereignis gebündelt und die Richtung (rein, raus, unklar) geschätzt. Neuer Sensor für den letzten Durchgang und ein Ereignis je Durchgang. Reine Beobachtung, es wird nichts gesteuert.
- Neue Einstellung für die Seite der Klappe im Bild.
- Archiv wird nicht mehr bei jedem Bild komplett durchgezählt.

## 0.4.2

- Während eines Durchgangs wird jedes ausgewertete Bild gespeichert, damit der kurze Moment mit sichtbarem Kopf nicht zwischen zwei Aufnahmen verloren geht.

## 0.4.1

- Einstellbare Bildrate (Standard 3 Bilder pro Sekunde) statt nur Schlüsselbilder, damit schnelle Durchgänge erfasst werden.
- Während einer Bewegung werden Bilder dichter gespeichert.

## 0.4.0

- Bewegungserkennung neu: gezählt wird der Anteil örtlich veränderter Bildpunkte. Wird das ganze Bild heller oder dunkler, zählt das nicht mehr als Bewegung.
- Wechsel der Kamera zwischen Farb- und Infrarotbild wird erkannt und für einige Sekunden ignoriert.
- Sammelmodus speichert keine Bilder mehr, die praktisch dem leeren Bild entsprechen.
- Archivabruf: einzelne gespeicherte Bilder oder ein Kontaktbogen lassen sich als Bild abrufen.

## 0.3.2

- Bilder mit rückwärts springenden Zeitstempeln werden verworfen statt die Verbindung abzubrechen.

## 0.3.1

- Verbindungsabbrüche bei Kameras mit springenden Zeitstempeln behoben.

## 0.3.0

- Fehlalarme ohne Katze behoben: „Katze?“ und „Beute?“ sind jetzt zwei getrennte Ja/Nein-Fragen statt einer Abstimmung über alle Klassen.
- Leeres Bild merken (Knopf) und automatisch lernen, wenn sich eine Minute nichts bewegt. Bilder, die dem leeren Bild sehr ähneln, gelten als „keine Katze“.
- Bildausschnitt: Auf der Testseite einen Rahmen um die Klappe ziehen; nur dieser Bereich wird ausgewertet (genauer und sparsamer).
- Sammelmodus: Jedes Bild mit Bewegung wird gespeichert (Ordner „bewegung“), als Grundlage für eigenes Training.

## 0.2.0

- Kamera direkt per RTSP mit genau einer dauerhaften Verbindung, statt für jedes Bild neu anzufragen. Schont Kameras mit wenigen erlaubten Verbindungen.
- Standardmäßig werden nur Schlüsselbilder dekodiert und auf 640 Pixel verkleinert (sehr geringe CPU-Last).
- Automatischer Neuaufbau mit wachsender Wartezeit (5 s bis 60 s), damit die Kamera bei Störungen nicht überlastet wird.
- Passwortfeld für den Zugangscode; das Passwort erscheint nie im Protokoll oder auf der Testseite.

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
