"""X-Bot: veröffentlicht geplante Posts und verschickt auf Wunsch eine DM.

Läuft etwa alle 30 Minuten per GitHub Actions:
  1. Veröffentlicht fällige Posts aus queue/posts.json.
  2. Optional: Wer auf einen Post mit dem Stichwort aus config.json antwortet,
     bekommt genau einmal eine DM.

Gesendet wird nur, wenn BOT_ENABLED auf "true" steht und das X-Konto verbunden ist.
"""
from __future__ import annotations

import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import x_auth

ROOT = Path(__file__).resolve().parent
QUEUE = ROOT / "queue" / "posts.json"
STATE = ROOT / "state" / "state.json"
CONFIG = ROOT / "config.json"

# Geschätzte X-API-Kosten (Pay-per-use, Stand Dez. 2026), nur zur Übersicht.
COST = {"post": 0.015, "post_url": 0.20, "dm": 0.015, "reply": 0.010,
        "read_mention": 0.005, "me": 0.010}


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def load(path: Path, default):
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return default


def save(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def new_state() -> dict:
    return {"user_id": None, "posted": {}, "last_mention_id": None,
            "dm_sent": {}, "dm_failed": {}, "costs_usd": {}, "alert_at": None, "log": []}


def log(state: dict, msg: str) -> None:
    line = f"{now_utc().isoformat(timespec='seconds')} {msg}"
    print(line)
    state["log"] = (state.get("log", []) + [line])[-300:]


def add_cost(state: dict, kind: str, n: int = 1) -> None:
    month = now_utc().strftime("%Y-%m")
    costs = state.setdefault("costs_usd", {})
    costs[month] = round(costs.get(month, 0.0) + COST[kind] * n, 4)


def over_limit(state: dict, cfg: dict) -> bool:
    """Eigene Kostenbremse, zusätzlich zum Ausgabenlimit bei X (Kosten sind geschätzt)."""
    spent = state.get("costs_usd", {}).get(now_utc().strftime("%Y-%m"), 0.0)
    return spent >= cfg.get("monatslimit_usd", 5)


def status_of(e: Exception):
    return getattr(getattr(e, "response", None), "status_code", None)


def post_id(item: dict) -> str:
    return item.get("id") or item["at"]


def check_queue(queue: list, cfg: dict) -> list[str]:
    """Findet Tippfehler in der Warteschlange, bevor sie Ärger machen."""
    problems, ids, texts = [], set(), set()
    for n, item in enumerate(queue, 1):
        try:
            parse_time(item["at"], cfg)
            text = item["text"]
        except (KeyError, TypeError, ValueError) as e:
            problems.append(f"Post {n}: 'at' oder 'text' fehlt oder ist falsch geschrieben ({e})")
            continue
        if post_id(item) in ids:
            problems.append(f"Post {n}: Uhrzeit {item['at']} gibt es doppelt")
        if text in texts:
            problems.append(f"Post {n}: gleicher Text wie ein anderer Post, das verbietet X")
        ids.add(post_id(item))
        texts.add(text)
        for kind in ("image", "video"):
            if item.get(kind) and not (ROOT / item[kind]).exists():
                problems.append(f"Post {n}: Datei {item[kind]} fehlt")
    return problems


class DryClient:
    """Ersatz-Client: sendet nichts, damit Probeläufe gefahrlos sind."""

    def create_tweet(self, text, in_reply_to_tweet_id=None, media_ids=None):
        return {"id": f"dry-{abs(hash(text)) % 10**8}"}

    def upload_media(self, path):
        if not Path(path).exists():
            raise FileNotFoundError(path)
        return "dry-media"

    def get_me(self):
        return {"id": "dry-me"}

    def get_users_mentions(self, user_id, since_id=None):
        return []

    def create_direct_message(self, participant_id, text):
        return {"ok": True}

    def upload_video(self, path):
        if not Path(path).exists():
            raise FileNotFoundError(path)
        return "dry-video"


class XClient:
    """Dünne Hülle um tweepy, damit der Rest testbar bleibt."""

    def __init__(self, token):
        import tweepy  # noqa: WPS433
        self.token = token
        self.c = tweepy.Client(token)  # OAuth-2.0-Token des eigenen Kontos

    def create_tweet(self, text, in_reply_to_tweet_id=None, media_ids=None):
        r = self.c.create_tweet(text=text, in_reply_to_tweet_id=in_reply_to_tweet_id,
                                media_ids=media_ids, user_auth=False)
        return {"id": str(r.data["id"])}

    def upload_media(self, path):
        """Bild über POST /2/media/upload (v2) hochladen, gibt die Media-ID zurück."""
        import base64
        import requests
        data = base64.b64encode(Path(path).read_bytes()).decode()
        r = requests.post("https://api.x.com/2/media/upload",
                   headers={"Authorization": f"Bearer {self.token}"},
                   json={"media": data, "media_category": "tweet_image"}, timeout=60)
        r.raise_for_status()
        body = r.json()
        mid = (body.get("data") or {}).get("id") or body.get("id") or body.get("media_id_string")
        if not mid:
            raise RuntimeError(f"Keine Media-ID in Antwort: {str(body)[:200]}")
        return str(mid)

    def upload_video(self, path, chunk=4 * 1024 * 1024, max_wait=240):
        """Video über den v2-Chunk-Upload (initialize, append, finalize, STATUS) hochladen."""
        import time
        import requests
        base = "https://api.x.com/2/media/upload"
        auth = {"Authorization": f"Bearer {self.token}"}
        data = Path(path).read_bytes()
        mtype = "video/quicktime" if str(path).lower().endswith(".mov") else "video/mp4"
        r = requests.post(f"{base}/initialize", headers=auth, timeout=60,
                          json={"media_type": mtype, "total_bytes": len(data), "media_category": "tweet_video"})
        r.raise_for_status()
        mid = str(r.json()["data"]["id"])
        for i in range(0, len(data), chunk):
            r = requests.post(f"{base}/{mid}/append", headers=auth, timeout=120,
                              data={"segment_index": str(i // chunk)},
                              files={"media": ("chunk", data[i:i + chunk], "application/octet-stream")})
            r.raise_for_status()
        r = requests.post(f"{base}/{mid}/finalize", headers=auth, timeout=60)
        r.raise_for_status()
        info = (r.json().get("data") or {}).get("processing_info")
        waited = 0
        while info and info.get("state") in ("pending", "in_progress"):
            if waited > max_wait:
                raise RuntimeError("Video-Verarbeitung bei X dauert zu lange")
            pause = int(info.get("check_after_secs", 5))
            time.sleep(pause)
            waited += pause
            r = requests.get(base, headers=auth, timeout=60, params={"command": "STATUS", "media_id": mid})
            r.raise_for_status()
            info = (r.json().get("data") or {}).get("processing_info")
        if info and info.get("state") == "failed":
            raise RuntimeError(f"X konnte das Video nicht verarbeiten: {info.get('error', {})}")
        return mid

    def get_me(self):
        r = self.c.get_me(user_auth=False)
        return {"id": str(r.data.id)}

    def get_users_mentions(self, user_id, since_id=None):
        r = self.c.get_users_mentions(
            user_id, since_id=since_id, max_results=100, user_auth=False,
            tweet_fields=["author_id", "referenced_tweets", "conversation_id"],
        )
        out = []
        for t in r.data or []:
            refs = [{"type": x.type, "id": str(x.id)} for x in (t.referenced_tweets or [])]
            out.append({"id": str(t.id), "text": t.text, "author_id": str(t.author_id),
                        "conversation_id": str(t.conversation_id), "referenced_tweets": refs})
        return out

    def create_direct_message(self, participant_id, text):
        self.c.create_direct_message(participant_id=participant_id, text=text, user_auth=False)
        return {"ok": True}


def make_client(enabled: bool):
    missing = [k for k in ("X_CLIENT_ID", "X_TOKEN_KEY") if not os.environ.get(k)]
    if not x_auth.TOKEN_FILE.exists():
        missing.append("state/token.enc")
    if missing:
        print("X-Konto noch nicht verbunden, es fehlt: " + ", ".join(missing))
    if enabled and not missing:
        return XClient(x_auth.access_token(os.environ["X_CLIENT_ID"], os.environ["X_TOKEN_KEY"])), False
    return DryClient(), True


def parse_time(s: str, cfg: dict) -> datetime:
    """Zeiten ohne Zeitzone gelten in der Zeitzone aus config.json (Sommerzeit inklusive)."""
    t = datetime.fromisoformat(s)
    if t.tzinfo is None:
        t = t.replace(tzinfo=ZoneInfo(cfg.get("zeitzone", "Europe/Berlin")))
    return t.astimezone(timezone.utc)


def post_due(client, queue: list, state: dict, cfg: dict, dry: bool) -> int:
    """Veröffentlicht fällige Posts. Verpasste Posts (älter als max_late_hours) werden übersprungen."""
    sent = 0
    now = now_utc()
    for item in sorted(queue, key=lambda x: parse_time(x["at"], cfg)):
        pid = post_id(item)
        if pid in state["posted"]:
            continue
        at = parse_time(item["at"], cfg)
        if at > now:
            continue
        if now - at > timedelta(hours=cfg["max_late_hours"]):
            state["posted"][pid] = {"skipped": True, "reason": "zu spät"}
            log(state, f"übersprungen (zu spät): {pid}")
            continue
        if sent >= cfg["max_posts_per_run"]:
            break
        if not dry and over_limit(state, cfg):
            log(state, f"FEHLER Monatslimit aus config.json erreicht, {pid} wartet")
            break
        if "http" in item["text"]:
            log(state, f"WARNUNG {pid}: Link im Post kostet 0,20 $ statt 0,015 $")
        media_ids = None
        if item.get("video"):
            try:
                media_ids = [client.upload_video(ROOT / item["video"])]
            except Exception as e:  # noqa: BLE001
                # Ein Video-Post ohne Video ergibt keinen Sinn: nächster Lauf versucht es erneut.
                log(state, f"FEHLER Video für {pid} nicht hochgeladen, neuer Versuch beim nächsten Lauf: {e}")
                continue
        elif item.get("image"):
            try:
                media_ids = [client.upload_media(ROOT / item["image"])]
            except Exception as e:  # noqa: BLE001
                log(state, f"Bild für {pid} nicht hochgeladen, poste ohne Bild: {e}")
        try:
            res = client.create_tweet(item["text"], media_ids=media_ids)
        except Exception as e:  # noqa: BLE001
            if status_of(e) in (401, 402, 429):  # Anmeldung, Guthaben, Limit: Post bleibt in der Warteschlange
                log(state, f"FEHLER beim Posten {pid}, neuer Versuch beim nächsten Lauf: {e}")
                break
            state["posted"][pid] = {"error": str(e)[:300], "at": now.isoformat()}
            log(state, f"FEHLER beim Posten {pid}: {e}")
            continue
        state["posted"][pid] = {"tweet_id": res["id"], "at": now.isoformat(), "dry": dry}
        if not dry:
            add_cost(state, "post_url" if "http" in item["text"] else "post")
        log(state, f"{'PROBE ' if dry else ''}gepostet {pid} -> {res['id']}")
        sent += 1
    return sent


def handle_mentions(client, state: dict, cfg: dict, dry: bool) -> int:
    """Schickt jedem, der mit dem Stichwort antwortet, genau einmal die DM."""
    if not cfg.get("keyword") or not cfg.get("dm_text"):
        return 0  # Auto-DM ist ausgeschaltet
    keyword = re.compile(rf"(?<!\w){re.escape(cfg['keyword'])}(?!\w)", re.IGNORECASE)
    today = now_utc().strftime("%Y-%m-%d")
    dms_today = sum(1 for v in state["dm_sent"].values() if v.startswith(today))
    if dms_today >= cfg["max_dms_per_day"] or (not dry and over_limit(state, cfg)):
        return 0  # nichts lesen, nichts bezahlen; die Antworten kommen später dran
    if not state.get("user_id"):
        state["user_id"] = client.get_me()["id"]
        if not dry:
            add_cost(state, "me")
    me = state["user_id"]
    mentions = client.get_users_mentions(me, since_id=state.get("last_mention_id"))
    if not mentions:
        return 0
    if not dry:
        add_cost(state, "read_mention", len(mentions))
    sent = 0
    for m in sorted(mentions, key=lambda m: int(m["id"])):
        author = m["author_id"]
        previous, state["last_mention_id"] = state.get("last_mention_id"), m["id"]
        is_reply = any(r["type"] == "replied_to" for r in m.get("referenced_tweets", []))
        if author == me or not is_reply or not keyword.search(m["text"]):
            continue
        if author in state["dm_sent"]:
            continue  # pro Person genau eine Nachricht (X-Automatisierungsregeln)
        failed_before = author in state["dm_failed"]
        if dms_today >= cfg["max_dms_per_day"] or (not dry and over_limit(state, cfg)):
            state["last_mention_id"] = previous
            log(state, "Limit erreicht, restliche Antworten kommen später dran")
            break
        try:
            client.create_direct_message(author, cfg["dm_text"])
            state["dm_sent"][author] = now_utc().isoformat()
            dms_today += 1
            sent += 1
            if not dry:
                add_cost(state, "dm")
            log(state, f"{'PROBE ' if dry else ''}DM an {author} (Antwort {m['id']})")
        except Exception as e:  # noqa: BLE001
            if status_of(e) in (401, 402, 429):
                state["last_mention_id"] = previous
                log(state, f"FEHLER bei DM, neuer Versuch beim nächsten Lauf: {e}")
                break
            state["dm_failed"][author] = now_utc().isoformat()
            log(state, f"DM an {author} fehlgeschlagen: {e}")
            if cfg.get("closed_dm_reply") and not failed_before:
                try:
                    client.create_tweet(cfg["closed_dm_reply"], in_reply_to_tweet_id=m["id"])
                    if not dry:
                        add_cost(state, "reply")
                except Exception as e2:  # noqa: BLE001
                    log(state, f"Antwort an {author} fehlgeschlagen: {e2}")
    return sent


def alert_due(state: dict, before: int) -> bool:
    """Neuer Fehler? Dann schlägt der Lauf fehl und GitHub schickt eine E-Mail, höchstens eine am Tag."""
    if not any(" FEHLER" in line for line in state["log"][before:]):
        return False
    last = state.get("alert_at")
    if last and now_utc() - datetime.fromisoformat(last) < timedelta(hours=24):
        return False
    state["alert_at"] = now_utc().isoformat()
    return True


def main() -> int:
    try:
        cfg = load(CONFIG, {})
        queue = load(QUEUE, [])
    except ValueError as e:
        print(f"FEHLER: config.json oder queue/posts.json ist kaputt (Komma oder Anführungszeichen?): {e}")
        return 1
    problems = check_queue(queue, cfg)
    if problems:
        print("FEHLER in queue/posts.json, es wird nichts gepostet:\n  " + "\n  ".join(problems))
        return 1

    state = {**new_state(), **load(STATE, {})}
    state["log"] = state["log"][-200:]
    before = len(state["log"])
    try:
        client, dry = make_client(os.environ.get("BOT_ENABLED", "").lower() == "true")
    except x_auth.AuthError as e:
        log(state, f"FEHLER Anmeldung: {e}. Bitte verbinden.py noch einmal ausführen.")
        alert = alert_due(state, before)
        save(STATE, state)
        return int(alert)
    if dry:
        print("PROBELAUF: Es wird nichts gesendet. Geplante Posts:")
        for item in queue:
            done = "schon erledigt" if post_id(item) in state["posted"] else "wartet"
            print(f"  {item['at']} ({done}): {item['text'][:60]!r}")
        return 0

    post_due(client, queue, state, cfg, dry)
    try:
        handle_mentions(client, state, cfg, dry)
    except Exception as e:  # noqa: BLE001
        log(state, f"FEHLER beim Lesen der Antworten: {e}")
    alert = alert_due(state, before)
    save(STATE, state)
    return int(alert)


if __name__ == "__main__":
    sys.exit(main())
