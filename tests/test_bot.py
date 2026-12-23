import json
import sys
from datetime import timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import bot  # noqa: E402

CFG = {"max_posts_per_run": 2, "max_late_hours": 3, "max_dms_per_day": 2, "monatslimit_usd": 5,
       "keyword": "INFO", "closed_dm_reply": "zu", "dm_text": "link"}


class HttpError(RuntimeError):
    def __init__(self, status):
        super().__init__(str(status))
        self.response = type("R", (), {"status_code": status})()


class Fake:
    def __init__(self, mentions=None, closed=(), fail=None):
        self.tweets, self.dms, self.mentions, self.closed = [], [], mentions or [], set(closed)
        self.fail, self.media, self.reads = fail, [], 0

    def create_tweet(self, text, in_reply_to_tweet_id=None, media_ids=None):
        if self.fail:
            raise HttpError(self.fail)
        self.tweets.append((text, in_reply_to_tweet_id))
        self.media.append(media_ids)
        return {"id": str(len(self.tweets))}

    def upload_media(self, path):
        if not Path(path).exists():
            raise FileNotFoundError(path)
        return "m1"

    upload_video = upload_media

    def get_me(self):
        return {"id": "me"}

    def get_users_mentions(self, user_id, since_id=None):
        self.reads += 1
        return [m for m in self.mentions if since_id is None or int(m["id"]) > int(since_id)]

    def create_direct_message(self, participant_id, text):
        if self.fail:
            raise HttpError(self.fail)
        if participant_id in self.closed:
            raise HttpError(403)
        self.dms.append(participant_id)


def iso(delta_min):
    return (bot.now_utc() + timedelta(minutes=delta_min)).isoformat()


def m(i, author, text, reply=True):
    refs = [{"type": "replied_to", "id": "100"}] if reply else []
    return {"id": str(i), "author_id": author, "text": text, "referenced_tweets": refs}


def test_posts_only_due_and_not_twice():
    q = [{"at": iso(-10), "text": "A"}, {"at": iso(60), "text": "B"}, {"at": iso(-500), "text": "C"}]
    s, c = bot.new_state(), Fake()
    bot.post_due(c, q, s, CFG, dry=False)
    bot.post_due(c, q, s, CFG, dry=False)
    assert [t[0] for t in c.tweets] == ["A"]
    assert s["posted"][q[2]["at"]]["skipped"]


def test_max_posts_per_run():
    q = [{"at": iso(-5 - i), "text": f"T{i}"} for i in range(5)]
    c = Fake()
    bot.post_due(c, q, bot.new_state(), CFG, dry=False)
    assert len(c.tweets) == 2


def test_time_without_zone_is_local_time():
    cfg = {"zeitzone": "Europe/Berlin"}
    assert bot.parse_time("2027-01-15 09:15", cfg).hour == 8
    assert bot.parse_time("2027-07-15 09:15", cfg).hour == 7


@pytest.mark.parametrize("status", [401, 402, 429])
def test_empty_credit_keeps_post_and_dm(status):
    q = [{"at": iso(-5), "text": "A"}]
    s, c = bot.new_state(), Fake([m(1, "u1", "info")], fail=status)
    bot.post_due(c, q, s, CFG, dry=False)
    bot.handle_mentions(c, s, CFG, dry=False)
    assert not s["posted"] and not s["dm_failed"]
    c.fail = None
    bot.post_due(c, q, s, CFG, dry=False)
    bot.handle_mentions(c, s, CFG, dry=False)
    assert len(c.tweets) == 1 and c.dms == ["u1"]


def test_monthly_limit_stops_everything():
    s, c = bot.new_state(), Fake([m(1, "u1", "info")])
    s["costs_usd"][bot.now_utc().strftime("%Y-%m")] = 5.0
    bot.post_due(c, [{"at": iso(-5), "text": "A"}], s, CFG, dry=False)
    bot.handle_mentions(c, s, CFG, dry=False)
    assert not c.tweets and not c.dms and c.reads == 0


def test_dm_once_per_person_keyword_only():
    ms = [m(1, "u1", "INFO bitte"), m(2, "u1", "info nochmal"), m(3, "u2", "Information"),
          m(4, "u3", "Info!"), m(5, "u4", "info", reply=False), m(6, "me", "info")]
    s, c = bot.new_state(), Fake(ms)
    bot.handle_mentions(c, s, CFG, dry=False)
    bot.handle_mentions(c, s, {**CFG, "max_dms_per_day": 9}, dry=False)
    assert c.dms == ["u1", "u3"] and s["last_mention_id"] == "6"


def test_daily_dm_cap_loses_nobody():
    s, c = bot.new_state(), Fake([m(i, f"u{i}", "info") for i in range(1, 6)])
    bot.handle_mentions(c, s, CFG, dry=False)
    bot.handle_mentions(c, s, CFG, dry=False)
    assert len(c.dms) == 2 and c.reads == 1
    bot.handle_mentions(c, s, {**CFG, "max_dms_per_day": 99}, dry=False)
    assert c.dms == ["u1", "u2", "u3", "u4", "u5"]


def test_dm_off_without_keyword():
    c = Fake([m(1, "u1", "info")])
    bot.handle_mentions(c, bot.new_state(), {**CFG, "keyword": ""}, dry=False)
    assert c.reads == 0


def test_closed_dms_get_one_reply_and_retry_later():
    s, c = bot.new_state(), Fake([m(1, "u1", "info")], closed={"u1"})
    bot.handle_mentions(c, s, CFG, dry=False)
    assert c.tweets == [("zu", "1")]
    c.closed.clear()
    c.mentions.append(m(2, "u1", "INFO jetzt"))
    bot.handle_mentions(c, s, CFG, dry=False)
    assert c.dms == ["u1"] and len(c.tweets) == 1


def test_image_and_video(tmp_path, monkeypatch):
    monkeypatch.setattr(bot, "ROOT", tmp_path)
    (tmp_path / "a.jpg").write_bytes(b"0")
    (tmp_path / "v.mp4").write_bytes(b"0")
    q = [{"at": iso(-9), "text": "A", "image": "a.jpg"}, {"at": iso(-8), "text": "B", "image": "fehlt.jpg"},
         {"at": iso(-7), "text": "C", "video": "v.mp4"}, {"at": iso(-6), "text": "D", "video": "fehlt.mp4"}]
    s, c = bot.new_state(), Fake()
    bot.post_due(c, q, s, {**CFG, "max_posts_per_run": 9}, dry=False)
    assert c.media == [["m1"], None, ["m1"]]
    assert q[3]["at"] not in s["posted"]


def test_check_queue_finds_mistakes():
    bad = [{"at": "2027-01-01 09:00", "text": "A"}, {"at": "2027-01-01 09:00", "text": "A"},
           {"at": "morgen", "text": "B"}, {"text": "C"}, {"at": "2027-01-02 09:00", "text": "D", "image": "x.jpg"}]
    assert len(bot.check_queue(bad, CFG)) == 5


def test_shipped_files_are_valid():
    cfg = bot.load(bot.CONFIG, None)
    assert bot.check_queue(bot.load(bot.QUEUE, None), cfg) == []


def test_main_alerts_once_a_day_and_saves(tmp_path, monkeypatch):
    (tmp_path / "c.json").write_text(json.dumps(CFG))
    (tmp_path / "q.json").write_text(json.dumps([{"at": iso(-5), "text": "A"}]))
    monkeypatch.setattr(bot, "CONFIG", tmp_path / "c.json")
    monkeypatch.setattr(bot, "QUEUE", tmp_path / "q.json")
    monkeypatch.setattr(bot, "STATE", tmp_path / "s.json")
    c = Fake(fail=402)
    monkeypatch.setattr(bot, "make_client", lambda enabled: (c, False))
    assert bot.main() == 1 and bot.main() == 0
    c.fail = None
    assert bot.main() == 0 and len(c.tweets) == 1


def test_dry_run_sends_nothing_by_default(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("BOT_ENABLED", raising=False)
    monkeypatch.setattr(bot, "STATE", tmp_path / "s.json")
    assert bot.main() == 0
    assert "PROBELAUF" in capsys.readouterr().out and not (tmp_path / "s.json").exists()
