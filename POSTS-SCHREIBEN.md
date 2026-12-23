# Posts mit KI schreiben lassen

Kopiere den Text unten in Claude oder ChatGPT, fülle die Stellen in GROSSBUCHSTABEN aus und füge das Ergebnis in `queue/posts.json` ein.

```
Schreibe mir X-Posts für die nächsten 7 Tage, 2 pro Tag.

Mein Thema: THEMA
Meine Leser: WER SOLL DAS LESEN
Mein Ton: ZUM BEISPIEL LOCKER, DIREKT, MIT HUMOR
Sprache: DEUTSCH
Startdatum: DATUM
Uhrzeiten: 09:15 und 18:30

Regeln:
- Höchstens 260 Zeichen pro Post, Emojis zählen doppelt.
- Die erste Zeile muss neugierig machen. Eine Idee pro Post, kurze Zeilen.
- Keine Links, keine Hashtags, keine erfundenen Zahlen, Zitate oder Erlebnisse.
- Kein Post darf einem anderen stark ähneln.

Gib mir nur gültiges JSON in genau dieser Form, ohne Text davor oder danach:
[
  {"at": "2027-01-15 09:15", "text": "Erste Zeile\n\nZweite Zeile"}
]
```

Lies jeden Post, bevor du ihn einfügst. Er erscheint unter deinem Namen.
