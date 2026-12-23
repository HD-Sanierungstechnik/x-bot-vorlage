"""Anmeldung bei X über OAuth 2.0 (öffentlicher Client, nur Client ID nötig).

X hat OAuth 1.0a für neue Apps abgeschaltet. Refresh-Tokens gelten genau einmal:
Nach jeder Erneuerung wird das neue Paar sofort verschlüsselt gespeichert
(state/token.enc, Schlüssel nur im GitHub-Secret X_TOKEN_KEY).
"""
from __future__ import annotations

import json
import os
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
TOKEN_FILE = ROOT / "state" / "token.enc"
TOKEN_URL = "https://api.x.com/2/oauth2/token"


class AuthError(RuntimeError):
    pass


def _openssl(data: bytes, key: str, decrypt: bool) -> bytes:
    cmd = ["openssl", "enc", "-aes-256-cbc", "-pbkdf2", "-iter", "200000", "-md", "sha256",
           "-a", "-A", "-pass", "env:X_TOKEN_KEY"] + (["-d"] if decrypt else ["-salt"])
    r = subprocess.run(cmd, input=data, capture_output=True, env={**os.environ, "X_TOKEN_KEY": key})
    if r.returncode:
        raise AuthError("Gespeicherte Anmeldung lässt sich nicht ver-/entschlüsseln")
    return r.stdout


def encrypt(tok: dict, key: str) -> bytes:
    return _openssl(json.dumps(tok).encode(), key, False)


def decrypt(blob: bytes, key: str) -> dict:
    try:
        return json.loads(_openssl(blob, key, True))
    except ValueError as e:
        raise AuthError("Gespeicherte Anmeldung ist unlesbar") from e


def token_request(fields: dict) -> dict:
    """Holt ein Token-Paar. Fehlermeldungen enthalten nie Token-Werte."""
    req = urllib.request.Request(TOKEN_URL, data=urllib.parse.urlencode(fields).encode(),
                                 headers={"Content-Type": "application/x-www-form-urlencoded",
                                          "User-Agent": "x-bot"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            j = json.load(r)
    except urllib.error.HTTPError as e:
        try:
            code = json.load(e).get("error")
        except ValueError:
            code = None
        raise AuthError(f"X lehnt die Anmeldung ab: HTTP {e.code} {code or ''}".strip()) from None
    if not j.get("access_token") or not j.get("refresh_token"):
        raise AuthError("X hat kein vollständiges Token-Paar geliefert")
    return {"access_token": j["access_token"], "refresh_token": j["refresh_token"],
            "expires_at": int(time.time()) + int(j.get("expires_in", 7200)),
            "scope": j.get("scope", "")}


def git_save(path: Path) -> None:
    """Neues Token sofort ins Repo schreiben, sonst wäre die Anmeldung nach einem Absturz verloren."""
    def git(*a):
        return subprocess.run(["git", *a], cwd=ROOT, capture_output=True, text=True)
    git("config", "user.name", "github-actions[bot]")
    git("config", "user.email", "41898282+github-actions[bot]@users.noreply.github.com")
    git("add", str(path))
    git("commit", "-m", "X-Anmeldung erneuert [skip ci]", "--", str(path))
    for i in range(5):
        if git("push").returncode == 0:
            return
        git("pull", "--rebase", "--autostash")
        time.sleep(2 * i)
    raise AuthError("Neue Anmeldung konnte nicht gespeichert werden")


def access_token(client_id: str, key: str, save=git_save, request=token_request) -> str:
    tok = decrypt(TOKEN_FILE.read_bytes(), key)
    if tok["expires_at"] - time.time() > 600:
        return tok["access_token"]
    tok = request({"grant_type": "refresh_token", "refresh_token": tok["refresh_token"],
                   "client_id": client_id})
    TOKEN_FILE.write_bytes(encrypt(tok, key))
    save(TOKEN_FILE)
    return tok["access_token"]
