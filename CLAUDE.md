# Arbeitsregeln für dieses Repository

- Sprache: immer Deutsch, auch in Commits, Kommentaren und Zwischenmeldungen.
- Commit-Nachrichten und Pull-Request-Texte enthalten keine Zeile „Claude-Session:“ und keinen Link auf eine Sitzung. Auch keine Zeile „Co-Authored-By“ für KI-Werkzeuge.
- Autor und Committer jedes Commits: Eifellayer mit der GitHub-Noreply-Adresse, nie eine private Mailadresse. Eine Prüfung auf GitHub kontrolliert das bei jedem neuen Commit.
- Öffentliche Texte (README, Changelog, Commits, Code-Kommentare) bleiben allgemein: keine Personennamen, Zitate, Uhrzeiten oder Gerätenamen.
- Keine Rohbilder mit Seriennummern einchecken. Bilddaten gehören nach `data/`, das per `.gitignore` ausgeschlossen ist.
- Keine Zugangsdaten, Tokens oder Passwörter im Repository. Konfiguration über `.env` oder `secrets.yaml` (beide ignoriert).
- Lizenzprüfung vor jeder Übernahme fremden Codes oder fremder Modelle, Eintrag in `docs/fremdquellen.md`. Kein GPL-Code in MIT-Teile.
- Sicherheit der Katzen vor Beuteerkennung: nie während eines Durchgangs verriegeln.
- Bei Beute wird nur der Einlass gesperrt, der Ausgang bleibt frei.
- Sitzt ein fremdes Tier (z. B. ein Waschbär) vor der Klappe, darf sie ganz gesperrt werden, auch der Ausgang, bis die Kamera den Weg wieder frei sieht.
- Neue Funktionen zuerst im Schattenmodus (beobachten und protokollieren, nicht sperren), außer es wird ausdrücklich anders verlangt.
- Releases bündeln; nur kritische Fehler („gar nichts geht mehr“) einzeln veröffentlichen.
