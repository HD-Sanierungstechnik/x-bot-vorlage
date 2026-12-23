# X-Bot

Dieser Bot veröffentlicht deine vorbereiteten Posts automatisch auf X. Auf Wunsch schickt er Leuten, die mit einem Stichwort antworten, eine private Nachricht. Er läuft bei GitHub, dein Computer kann aus sein.

**Du brauchst:** einen Computer mit Browser, ein X-Konto, ein kostenloses [GitHub-Konto](https://github.com/signup) und eine Zahlungskarte für das Guthaben bei X. Installieren musst du nichts. Plane etwa 45 Minuten ein.

Menüs bei X und GitHub können etwas anders heißen als hier, weil beide sie öfter umbauen.

## Einrichten

### 1. Eigene Kopie anlegen
1. Melde dich bei GitHub an und öffne diese Seite. (Hast du eine Einladung per E-Mail bekommen, nimm sie zuerst an.)
2. Klicke über der Dateiliste auf **Use this template** und dann auf **Create a new repository**.
3. Gib einen Namen ein, zum Beispiel `mein-x-bot`.
4. Wähle unbedingt **Private** und klicke auf **Create repository from template**.

Ab hier arbeitest du nur noch in deiner eigenen Kopie.

### 2. Entwicklerkonto bei X
1. Öffne [console.x.com](https://console.x.com) und melde dich mit dem X-Konto an, das posten soll.
2. Stimme den Bedingungen zu und lege eine neue App an (**New App** oder **Create App**). Name und Beschreibung sind frei.
3. Öffne in der App die Einstellungen für **OAuth 2.0** (User authentication) und trage ein:
   - Rechte: **Read, write, and DMs**
   - Art der App: **Native App**
   - Callback URL, genau so: `http://127.0.0.1:8765/callback`
   - Website: irgendeine eigene Adresse, zum Beispiel dein X-Profil
4. Speichere und kopiere die **Client ID**. Andere Schlüssel brauchst du nicht.

### 3. Guthaben und Schutz vor Überraschungen
Die Schnittstelle von X kostet Geld pro Aktion. In der Konsole unter Billing:

1. Lade einen **kleinen Betrag** auf, zum Beispiel 5 oder 10 Dollar.
2. Lass **Auto-Recharge ausgeschaltet**. Sonst bucht X automatisch nach. X wirbt dafür mit Gratisguthaben, sicherer ist es ohne.
3. Setze ein **Spending Limit**, zum Beispiel 5 Dollar.

Ist das Guthaben leer, sperrt X weitere Aktionen und der Bot postet nicht mehr. Zusätzlich hat der Bot eine eigene Bremse: `monatslimit_usd` in `config.json`, eingestellt auf 5 Dollar. Sie beruht auf geschätzten Preisen. Verlässlich ist das Limit bei X.

| Aktion | Preis bei X (Stand Dezember 2026) |
|---|---|
| Post ohne Link | 0,015 $ |
| Post mit Link | 0,20 $ |
| Private Nachricht | 0,015 $ |

Zwei Posts am Tag ohne Links kosten etwa 1 Dollar im Monat. [Aktuelle Preise](https://docs.x.com/x-api/getting-started/pricing)

### 4. X-Konto verbinden
1. Klicke in deiner GitHub-Kopie auf **Code**, dann auf den Reiter **Codespaces** und auf **Create codespace on main**. Es öffnet sich ein Fenster mit einem Textfeld unten (**Terminal**).
2. Tippe dort `python3 verbinden.py` und drücke Enter.
3. Füge die Client ID ein, öffne den angezeigten Link und klicke auf **App autorisieren**.
4. Der Browser zeigt danach eine **Fehlerseite. Das ist richtig so.** Kopiere sofort die ganze Adresse aus der Adresszeile und füge sie im Terminal ein. Du hast dafür nur 30 Sekunden. War es zu langsam, starte Punkt 2 neu.
5. Bestätige dein Konto mit `j`. Das Terminal zeigt dir jetzt zwei Werte. Lass das Fenster offen.
6. Öffne in einem neuen Tab deine Kopie: **Settings** > **Secrets and variables** > **Actions** > **New repository secret**. Lege beide Werte einzeln an, mit genau diesen Namen: `X_CLIENT_ID` und `X_TOKEN_KEY`.

`X_TOKEN_KEY` ist wie ein Passwort. Schick ihn niemandem. Danach kannst du das Codespace-Fenster schließen.

### 5. Erste Posts eintragen
1. Öffne `queue/posts.json` und klicke auf den Stift.
2. Trage deine Posts ein. Die Form siehst du in `queue/BEISPIEL.json`, eine Vorlage für KI steht in `POSTS-SCHREIBEN.md`.
3. Klicke auf **Commit changes**.

Die Uhrzeit gilt für Deutschland, Sommerzeit inklusive. Zeilenumbrüche schreibst du als `\n`. Posts über 280 Zeichen brauchen X Premium. Bilder lädst du in den Ordner `images` hoch, Videos in `videos` (dann `"video"` statt `"image"`).

### 6. Testen und einschalten
1. Öffne **Actions** > **X-Bot** > **Run workflow**. Das ist ein Probelauf, es wird nichts gesendet. Unter „Bot ausführen“ siehst du deine geplanten Posts.
2. Passt alles? Öffne **Settings** > **Secrets and variables** > **Actions** > Reiter **Variables** > **New repository variable**. Name `BOT_ENABLED`, Wert `true`.

Jetzt läuft der Bot. Er schaut etwa alle 30 Minuten nach. GitHub verspätet sich oft, ein Post kann bis zu einer Stunde später kommen, manchmal mehr.

**Ausschalten:** `BOT_ENABLED` auf `false` stellen.

## Private Nachricht auf Stichwort (optional)

Am Anfang ist das aus. Zum Einschalten trägst du in `config.json` ein:

- `keyword`: das Stichwort, zum Beispiel `INFO`
- `dm_text`: die Nachricht. Schreib dazu, dass sie nur einmal kommt.
- `closed_dm_reply`: öffentliche Antwort, falls jemand keine Nachrichten annimmt. Leer lassen, wenn du das nicht willst.

Sag in deinem Post dazu, was passiert: „Antworte mit INFO und ich schicke dir den Link.“ Jede Person bekommt die Nachricht nur einmal.

## Was du selbst machen musst

- **Posts nachlegen.** Der Bot schreibt keine Texte. Ist die Liste leer, postet er nichts.
- **Guthaben im Blick behalten** und bei Bedarf aufladen.
- **Auf Antworten reagieren.** Das macht der Bot nicht.

Die Anmeldung bei X erneuert der Bot selbst.

## Regeln von X

- Schalte im X-Profil die Kennzeichnung als automatisiertes Konto (**Automated**) ein und schreib in die Bio, dass ein Bot postet und wer ihn betreibt.
- Keine gleichen oder fast gleichen Posts, auch nicht auf mehreren Konten.
- Nachrichten nur an Leute, die danach gefragt haben. Wer „Stopp“ schreibt, bekommt nichts mehr.

[Automatisierungsregeln von X](https://help.x.com/en/rules-and-policies/x-automation)

## Wenn etwas nicht klappt

Bei einem Fehler schlägt der Lauf fehl, und GitHub schickt dir normalerweise eine E-Mail. Den Grund findest du unter **Actions**, im letzten Lauf bei „Bot ausführen“, und in `state/state.json` ganz unten unter `log`.

| Meldung | Lösung |
|---|---|
| `402` | Guthaben leer: auf console.x.com aufladen |
| `Monatslimit … erreicht` | `monatslimit_usd` in `config.json` erhöhen oder auf den nächsten Monat warten |
| `FEHLER Anmeldung` | Schritt 4 wiederholen und `X_TOKEN_KEY` mit dem neuen Wert überschreiben |
| `posts.json ist kaputt` | meist fehlt ein Komma oder Anführungszeichen, eine KI findet den Fehler schnell |
| `übersprungen (zu spät)` | der Post war mehr als 3 Stunden überfällig, mit neuer Uhrzeit eintragen |
