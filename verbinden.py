"""Verbindet dein X-Konto einmalig mit dem Bot. Aufruf: python3 verbinden.py

Am einfachsten im Browser über GitHub Codespaces (siehe README).
Die Anmeldung wird verschlüsselt in state/token.enc gespeichert. Der Schlüssel
dazu steht nur in deinen GitHub-Secrets.
"""
import base64
import hashlib
import json
import secrets
import sys
import urllib.error
import urllib.parse
import urllib.request

import x_auth

REDIRECT = "http://127.0.0.1:8765/callback"
SCOPES = "tweet.read tweet.write users.read dm.read dm.write media offline.access"


def auth_url(client_id, state, verifier):
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return "https://x.com/i/oauth2/authorize?" + urllib.parse.urlencode(
        {"response_type": "code", "client_id": client_id, "redirect_uri": REDIRECT, "scope": SCOPES,
         "state": state, "code_challenge": challenge, "code_challenge_method": "S256"},
        quote_via=urllib.parse.quote)


def read_code(address, state):
    q = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(address.strip()).query))
    if q.get("error"):
        raise x_auth.AuthError("Bei X wurde nicht zugestimmt")
    if not q.get("code") or not secrets.compare_digest(q.get("state", ""), state):
        raise x_auth.AuthError("Das war nicht die richtige Adresse. Sie beginnt mit " + REDIRECT)
    return q["code"]


def username(access_token):
    req = urllib.request.Request("https://api.x.com/2/users/me",
                                 headers={"Authorization": "Bearer " + access_token, "User-Agent": "x-bot"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.load(r)["data"]["username"]
    except urllib.error.HTTPError as e:
        hint = " Ist Guthaben auf console.x.com aufgeladen?" if e.code == 402 else ""
        raise x_auth.AuthError(f"X verweigert die Kontoabfrage: HTTP {e.code}.{hint}") from None


def main():
    client_id = input("1) Client ID aus console.x.com einfügen und Enter drücken:\n> ").strip()
    if not client_id:
        print("Keine Client ID eingegeben.")
        return 1
    state, verifier = secrets.token_urlsafe(24), secrets.token_urlsafe(64)
    print("\n2) Diesen Link öffnen und auf \"App autorisieren\" klicken:\n\n" + auth_url(client_id, state, verifier))
    print("\n   Danach zeigt der Browser eine Fehlerseite. Das ist richtig so!"
          "\n   Kopiere sofort die ganze Adresse oben aus der Adresszeile (sie gilt nur ganz kurz).")
    try:
        code = read_code(input("\n3) Adresse hier einfügen und Enter drücken:\n> "), state)
        tok = x_auth.token_request({"grant_type": "authorization_code", "code": code, "client_id": client_id,
                                    "redirect_uri": REDIRECT, "code_verifier": verifier})
        missing = set(SCOPES.split()) - set(tok["scope"].split())
        missing -= {"media"} if "media.write" in tok["scope"].split() else set()
        if missing:
            raise x_auth.AuthError("Es fehlen Rechte: " + ", ".join(sorted(missing)))
        name = username(tok["access_token"])
        if input(f"\n4) Angemeldet als @{name}. Ist das das richtige Konto? (j/n) ").strip().lower() not in ("j", "ja"):
            print("Abgebrochen. Melde dich bei X mit dem richtigen Konto an und starte neu.")
            return 1
        key = secrets.token_urlsafe(48)
        x_auth.TOKEN_FILE.parent.mkdir(exist_ok=True)
        x_auth.TOKEN_FILE.write_bytes(x_auth.encrypt(tok, key))
        x_auth.git_save(x_auth.TOKEN_FILE)
    except x_auth.AuthError as e:
        print(f"\nFEHLER: {e}\nEinfach noch einmal starten: python3 verbinden.py")
        return 1
    print("\nGeschafft! Trage jetzt diese zwei Secrets bei GitHub ein"
          "\n(Settings > Secrets and variables > Actions > New repository secret):"
          f"\n\n   Name:   X_CLIENT_ID\n   Secret: {client_id}"
          f"\n\n   Name:   X_TOKEN_KEY\n   Secret: {key}"
          "\n\nX_TOKEN_KEY ist wie ein Passwort: niemandem schicken.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
