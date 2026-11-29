"""Tell servers what changed after a release: one "What's new" post with the items added to the What's new page since
the last post (pw/whatsnew.py), in each server's alert channel. Servers can turn these off with /alerts updates.

The post goes in as an event, so post.flush() delivers it like a store alert: once per server, retried if a post
fails, never to a server that blocked the bot. Posts wait for daytime (Eastern), so a late deploy announces itself
the next morning instead of in the middle of the night.
"""
import datetime
import json
import time
from zoneinfo import ZoneInfo

from . import whatsnew

STATE = "announced"  # whatsnew.newest() at the last post
EASTERN = ZoneInfo("America/New_York")
HOURS = (9, 21)  # posts go out between 9 am and 9 pm Eastern
SITE = "https://pledgewatch.inpints.com/whats-new"


def _count(newest):
    """'2026-11-28#4' -> ('2026-11-28', 4)."""
    day, _, n = newest.partition("#")
    return day, int(n or 0)


def pending(since, entries=None):
    """Items added since `since` (a whatsnew.newest() value), newest first, as [(date, text)]. New items go at the top of a
    day's list, so on the same day only the first ones are new."""
    day, seen = _count(since)
    out = []
    for d, items in entries or whatsnew.visible():
        if d > day:
            out += [(d, t) for t in items]
        elif d == day:
            out += [(d, t) for t in items[:max(0, len(items) - seen)]]
    return out


def daytime(now):
    return HOURS[0] <= datetime.datetime.fromtimestamp(now, EASTERN).hour < HOURS[1]


def queue(db, now=None):
    """Add a "news" event for anything new on the What's new page, if it's daytime. The first run announces only
    the newest day's items, not every release before it. Returns the items queued."""
    now = int(now or time.time())
    row = db.execute("SELECT value FROM state WHERE key=?", (STATE,)).fetchone()
    entries = whatsnew.visible()
    since = json.loads(row[0]) if row else (f"{entries[1][0]}#{len(entries[1][1])}" if len(entries) > 1 else "")
    items = pending(since)
    if not items or not daytime(now):
        return []
    _mark(db, now, {"kind": "news", "items": items, "newest": whatsnew.newest()})
    return items


def _mark(db, now, event):
    with db:  # the event and the new mark together, so a crash can't post it twice or lose it
        if event:
            db.execute("INSERT INTO events (ts, kind, ship_id, data) VALUES (?, 'news', NULL, ?)", (now, json.dumps(event)))
        db.execute("INSERT INTO state (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                   (STATE, json.dumps(whatsnew.newest())))


def message(e, ts, colour, iso):
    """The post: each new item as a line, cut to fit an embed with a pointer to the page for the rest."""
    lines, room = [], 3800
    for i, (_, text) in enumerate(e["items"]):
        line = f"• {text}"
        if sum(len(x) + 1 for x in lines) + len(line) > room:
            lines.append(f"…and {len(e['items']) - i} more on the What's new page.")
            break
        lines.append(line)
    return {"embeds": [{"title": "What's new on Pledge Watch", "url": SITE, "description": "\n".join(lines),
                        "color": colour, "footer": {"text": "Server admins: /alerts updates off stops these posts"},
                        "timestamp": iso(ts)}],
            "allowed_mentions": {"parse": []}}
