import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import bot  # noqa: E402
import verbinden  # noqa: E402
import x_auth  # noqa: E402


def tok(exp):
    return {"access_token": "alt", "refresh_token": "r1", "expires_at": int(time.time()) + exp, "scope": ""}


def test_roundtrip_and_wrong_key():
    blob = x_auth.encrypt(tok(1), "k")
    assert b"alt" not in blob and x_auth.decrypt(blob, "k")["refresh_token"] == "r1"
    with pytest.raises(x_auth.AuthError):
        x_auth.decrypt(blob, "falsch")


def test_valid_token_is_reused(tmp_path, monkeypatch):
    f = tmp_path / "t"
    f.write_bytes(x_auth.encrypt(tok(3600), "k"))
    monkeypatch.setattr(x_auth, "TOKEN_FILE", f)
    assert x_auth.access_token("c", "k", save=None, request=None) == "alt"


def test_refresh_is_saved_before_use(tmp_path, monkeypatch):
    f = tmp_path / "t"
    f.write_bytes(x_auth.encrypt(tok(5), "k"))
    monkeypatch.setattr(x_auth, "TOKEN_FILE", f)
    saved = []

    def request(fields):
        assert fields == {"grant_type": "refresh_token", "refresh_token": "r1", "client_id": "c"}
        return {**tok(7200), "access_token": "neu", "refresh_token": "r2"}

    assert x_auth.access_token("c", "k", save=saved.append, request=request) == "neu"
    assert saved == [f] and x_auth.decrypt(f.read_bytes(), "k")["refresh_token"] == "r2"


def test_without_connection_stays_dry(tmp_path, monkeypatch):
    monkeypatch.setattr(x_auth, "TOKEN_FILE", tmp_path / "fehlt")
    monkeypatch.setenv("X_CLIENT_ID", "c")
    monkeypatch.setenv("X_TOKEN_KEY", "k")
    assert bot.make_client(True)[1] is True


def test_connect_flow(tmp_path, monkeypatch, capsys):
    f = tmp_path / "state" / "token.enc"
    monkeypatch.setattr(x_auth, "TOKEN_FILE", f)
    monkeypatch.setattr(verbinden, "username", lambda t: "ich")
    monkeypatch.setattr(verbinden.secrets, "token_urlsafe", lambda n: f"zufall{n}")
    saved = []
    monkeypatch.setattr(x_auth, "git_save", saved.append)
    monkeypatch.setattr(x_auth, "token_request", lambda fields: {**tok(7200), "scope": verbinden.SCOPES})
    answers = iter(["client1", verbinden.REDIRECT + "?state=zufall24&code=abc", "j"])
    monkeypatch.setattr("builtins.input", lambda *_: next(answers))
    assert verbinden.main() == 0
    assert saved == [f]
    assert x_auth.decrypt(f.read_bytes(), "zufall48")["refresh_token"] == "r1"
    assert "client1" in capsys.readouterr().out


def test_connect_rejects_foreign_state():
    with pytest.raises(x_auth.AuthError):
        verbinden.read_code(verbinden.REDIRECT + "?state=falsch&code=abc", "richtig")
