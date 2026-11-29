"""What's new posts: only new items, only in daytime Eastern, once per server, and never where it's switched off."""
import json
from datetime import datetime
from zoneinfo import ZoneInfo

from pw import announce, servers, whatsnew
from pw import db as store_db
from pw.post import flush, message

ENTRIES = [("2026-11-28", ["c", "b", "a"]), ("2026-11-20", ["x"])]
NOON = int(datetime(2026, 11, 28, 12, tzinfo=ZoneInfo("America/New_York")).timestamp())
NIGHT = int(datetime(2026, 11, 28, 23, tzinfo=ZoneInfo("America/New_York")).timestamp())


class Fake:
    def __init__(self, name):
        self.name, self.sent = name, []

    def send(self, channel, msg):
        self.sent.append((channel, msg))
        return {"id": str(len(self.sent))}


def test_pending_items():
    assert announce.pending("2026-11-28#1", ENTRIES) == [("2026-11-28", "c"), ("2026-11-28", "b")]
    assert announce.pending("2026-11-20#1", ENTRIES) == [("2026-11-28", t) for t in "cba"]
    assert announce.pending("2026-11-28#3", ENTRIES) == []


def test_queue_and_post(tmp_path, monkeypatch):
    # As on 2026-11-29, whatever today's date is: entries written ahead (Dec 24) stay out until their day.
    monkeypatch.setattr(whatsnew, "visible", lambda today=None: [e for e in whatsnew.ENTRIES if e[0] <= "2026-11-29"])
    monkeypatch.setattr(whatsnew, "newest", lambda today=None: f"{whatsnew.visible()[0][0]}#{len(whatsnew.visible()[0][1])}")
    db = store_db.connect(str(tmp_path / "t.db"))
    servers.save(db, "discord", "g1", "c1", "r1")
    servers.save(db, "discord", "g2", "c2", "")
    db.execute("UPDATE servers SET added=0")
    db.commit()
    assert servers.set_news(db, "discord", "g2", False) and not servers.set_news(db, "discord", "nope", False)
    first = announce.queue(db, NOON)                            # first run: only the newest day's items
    assert first == [(whatsnew.visible()[0][0], t) for t in whatsnew.visible()[0][1]]   # never a day written ahead
    db.execute("DELETE FROM events")
    db.commit()
    monkeypatch.setattr(whatsnew, "ENTRIES", [("2026-11-29", ["Site: new thing with `code`."])] + whatsnew.ENTRIES)
    assert announce.queue(db, NIGHT) == []                      # 11 pm Eastern: waits for morning
    assert announce.queue(db, NOON + 86400) and announce.queue(db, NOON + 86400 + 60) == []   # once
    app = Fake("discord")
    flush(db, [app], now=NOON + 86400 + 60)
    flush(db, [app], now=NOON + 86400 + 120)
    assert [c for c, _ in app.sent] == ["c1"]                   # g2 turned them off; nothing posted twice
    embed = app.sent[0][1]["embeds"][0]
    assert embed["title"] == "What's new on Pledge Watch" and embed["description"] == "• Site: new thing with `code`."
    assert "content" not in app.sent[0][1]                      # never pings the role
    assert json.loads(db.execute("SELECT value FROM state WHERE key='announced'").fetchone()[0]) == "2026-11-29#1"


def test_long_release_is_cut_to_fit():
    e = {"items": [("d", "x" * 900)] * 6}
    text = message({"kind": "news", **e}, NOON)["embeds"][0]["description"]
    assert len(text) < 4096 and text.endswith("…and 2 more on the What's new page.")
