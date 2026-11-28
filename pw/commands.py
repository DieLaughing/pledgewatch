"""What /watch, /unwatch, /watching and /store do. Shared by both apps; each returns the reply text."""
import difflib
import re
import time

from .post import ago, money

MAX_WATCHES = 20
SITE = "https://pledgewatch.inpints.com"
LIST_MAX = 60  # ships a wishlist link holds
REPLY_MAX = 2000  # Discord's limit for one message
LINK_MAX = 700  # characters of a /watching list link, so the reply stays under REPLY_MAX
ACCESS_NOTE = "-# I only see the public store, the one you see when logged out. Concierge and subscriber early access isn't visible to me."

# Changes that ping the people watching a ship.
WATCH_KINDS = {"new", "back", "restock", "low", "price", "status", "loaners"}
# Changes that ping price watches (above:520, from:M2) when the price is over theirs. "upgrade" = the upgrade store.
PRICE_KINDS = {"new", "back", "restock", "price", "upgrade"}
SPECIAL = re.compile(r"^\s*(above|over|from)\s*[:=]?\s*(.*)$", re.I)


def norm(s):
    return " ".join(re.sub(r"[^a-z0-9]+", " ", s.lower()).split())


def matches(query, name):
    return norm(query) in norm(name)


def special(db, query):
    """Parse `above:520` or `from:M2`. Returns None for a plain ship name, an error message (str), or a dict with the
    watch's key (what /watching and /unwatch show) and its columns."""
    m = SPECIAL.match(query or "")
    if not m:
        return None
    what, arg = m.group(1).lower(), m.group(2).strip()
    if what in ("above", "over"):
        digits = re.sub(r"[$,\s]|usd", "", arg.lower())
        if not digits.isdigit() or not 0 < int(digits) < 100000:
            return "Give a dollar amount, like `above:520`."
        return {"key": f"above:${int(digits)}", "kind": "above", "amount": int(digits) * 100, "ref": None}
    if not arg:
        return "Which ship do you own? Like `from:M2 Hercules`."
    found = _upgrade_ships(db, arg)
    if isinstance(found, str):
        return found
    return {"key": f"from:{found['name']}", "kind": "from", "amount": found["msrp"], "ref": found["id"],
            "name": found["name"]}


def _upgrade_ships(db, arg):
    rows = db.execute("SELECT id, name, msrp FROM upgrade_ships ORDER BY name").fetchall()
    if not rows:
        return "I haven't read the upgrade store yet. Try again in a few minutes."
    q = norm(arg)
    exact = [r for r in rows if norm(r["name"]) == q]
    hits = exact or [r for r in rows if q in norm(r["name"])]
    if len(hits) == 1:
        return dict(hits[0])
    if hits:
        return (f"Which one? " + ", ".join(f"**{r['name']}**" for r in hits[:6])
                + (f" and {len(hits) - 6} more" if len(hits) > 6 else "") + ". Give the full name.")
    close = difflib.get_close_matches(q, [norm(r["name"]) for r in rows], n=3, cutoff=0.6)
    names_ = [r["name"] for r in rows if norm(r["name"]) in close]
    return f"I don't know a ship called **{arg}**." + (" Did you mean " + " or ".join(f"**{n}**" for n in names_) + "?"
                                                      if names_ else "")


def _watch_special(db, platform, user, w, now, guild):
    if isinstance(w, str):
        return w
    mine = _mine(db, platform, user)
    with db:
        if w["key"] in mine:
            db.execute("UPDATE watches SET guild_id=? WHERE platform=? AND user_id=? AND query=?",
                       (guild, platform, user, w["key"]))
            return f"You're already watching **{w['key']}**."
        if len(mine) >= MAX_WATCHES:
            return f"You're watching {MAX_WATCHES} things, which is the limit. Remove one with `unwatch` first."
        db.execute("INSERT INTO watches (platform, user_id, query, created, guild_id, kind, amount, ref) "
                   "VALUES (?,?,?,?,?,?,?,?)",
                   (platform, user, w["key"], int(now or time.time()), guild, w["kind"], w["amount"], w["ref"]))
    if w["kind"] == "above":
        return (f"Watching **{w['key']}**. I'll ping you when a ship or an upgrade worth more than "
                f"{money(w['amount'])} comes into the public store, comes back or gets cheaper.\n" + _above_now(db, w))
    return (f"Watching **{w['key']}** ({money(w['amount'])}). I'll ping you when an upgrade it can take comes into "
            f"the store, comes back or gets cheaper, with what it costs from your ship.\n" + _from_now(db, w))


def _above_now(db, w):
    n = db.execute("SELECT COUNT(*) FROM upgrade_skus WHERE listed=1 AND price > ?", (w["amount"],)).fetchone()[0]
    return f"Right now {n} upgrade(s) over {money(w['amount'])} are on sale." if n else ""


def _from_now(db, w):
    rows = db.execute("SELECT name, title, price FROM upgrade_skus WHERE listed=1 AND price > ? ORDER BY price",
                      (w["amount"],)).fetchall()
    if not rows:
        return "Nothing pricier than it is in the upgrade store right now."
    top = ", ".join(f"{r['name']} ({r['title'].replace(' Edition', '')}, {money(r['price'])})" for r in rows[:4])
    return (f"Upgrades priced over it right now: {top}" + (f" and {len(rows) - 4} more" if len(rows) > 4 else "")
            + ". Some warbond ones only apply from certain ships; I'll only ping you about ones yours can take.")


def watch(db, platform, user, query, now=None, guild=""):
    if (w := special(db, query)) is not None:
        return _watch_special(db, platform, user, w, now, guild)
    q = norm(query)
    if len(q) < 2:
        return "Give me at least two letters of a ship name, like `Idris` or `Carrack`."
    if len(q) > 40:
        return "That's a long name. Try a shorter part of it, like `Polaris`."
    mine = _mine(db, platform, user)
    if q in mine:
        with db:  # pings follow you to the server you last asked from
            db.execute("UPDATE watches SET guild_id=? WHERE platform=? AND user_id=? AND query=?", (guild, platform, user, q))
        return f"You're already watching **{q}**. " + _now_line(db, q)
    if len(mine) >= MAX_WATCHES:
        return f"You're watching {MAX_WATCHES} ships, which is the limit. Remove one with `unwatch` first."
    unknown = not _ships(db, q) and not _catalog(db, q)
    if unknown and (dym := _did_you_mean(db, q)):
        return f"I don't know a ship called **{q}**. {dym} I didn't save it, so try again with the right name."
    with db:
        db.execute("INSERT INTO watches (platform, user_id, query, created, guild_id) VALUES (?,?,?,?,?)",
                   (platform, user, q, int(now or time.time()), guild))
    reply = (f"Watching **{q}**. I'll ping you when a ship matching it comes into the public store, restocks, "
             f"runs low or changes price.\n" + _now_line(db, q))
    if unknown:
        reply += ("\nI don't know a ship with that name yet, so check the spelling. If it's a ship that hasn't been "
                  "announced, I'll still catch it when it shows up.")
    return reply


def unwatch(db, platform, user, query):
    w = special(db, query)
    q = w["key"] if isinstance(w, dict) else query.strip() if SPECIAL.match(query or "") else norm(query)
    with db:
        if q == "all":
            n = db.execute("DELETE FROM watches WHERE platform=? AND user_id=?", (platform, user)).rowcount
            return f"Stopped watching all {n} ship(s)." if n else "You weren't watching anything."
        n = db.execute("DELETE FROM watches WHERE platform=? AND user_id=? AND query=?", (platform, user, q)).rowcount
    if n:
        return f"Stopped watching **{q}**."
    mine = _mine(db, platform, user)
    return f"You weren't watching **{q}**." + (f" You're watching: {', '.join(mine)}." if mine else "")


def watching(db, platform, user):
    mine = _mine(db, platform, user)
    if not mine:
        return "You're not watching any ships. Add one with `watch`, like `watch Idris`."
    lines = [f"You're watching {len(mine)} thing(s):"]
    for q in mine:
        if q.startswith("above:"):
            lines.append(f"- **{q}**: ships and upgrades worth more")
        elif q.startswith("from:"):
            lines.append(f"- **{q}**: upgrades your ship can take")
        else:
            lines.append(f"- **{q}**: " + _now_line(db, q, short=True))
    link = list_link(db, mine)
    line = f"Your ships on one page, with today's prices: <{link}>"  # <...>: no big preview under the reply
    if link and len("\n".join(lines)) + len(line) < REPLY_MAX:
        lines.append(line)
    return "\n".join(lines)


def list_link(db, queries):
    """A shared-list link to the website for the ships these name watches match (`hornet` brings every Hornet), or ""
    if they match none. Ship keys as the site gives them (site.build): the Ship Matrix ship with the store item's id,
    else the closest Ship Matrix name. Long lists are cut to LINK_MAX characters."""
    from .catalog import match_key
    by_id, matrix = {}, set()
    for mid, key in db.execute("SELECT mid, key FROM catalog ORDER BY key"):
        matrix.add(key)
        if mid:
            by_id[mid] = key
    store = [((sid and by_id.get(sid)) or match_key(matrix, name), norm(name))
             for sid, name in db.execute("SELECT ship_id, name FROM ships ORDER BY name")]
    keys = []
    for q in queries:
        if q.startswith(("above:", "from:")):
            continue
        found = sorted(k for k in matrix if q in k) + [k for k, name in store if q in name]
        keys += [k for k in found if k not in keys]
    link, sep = f"{SITE}/?list=", ""
    for k in keys[:LIST_MAX]:
        if len(link) + len(k) + 1 > LINK_MAX:
            break
        link, sep = link + sep + k.replace(" ", "-"), ","
    return link if sep else ""


def store(db, query=None, now=None):
    now = int(now or time.time())
    if not query or not norm(query):
        rows = db.execute("SELECT COUNT(*), SUM(limited) FROM ships WHERE listed=1").fetchone()
        return f"{rows[0]} ships are in the public store right now, {rows[1] or 0} of them limited.\n{ACCESS_NOTE}"
    q = norm(query)
    ships = _ships(db, q)
    since = db.execute("SELECT MIN(first_seen) FROM ships").fetchone()[0] or now
    known = {norm(s["name"]) for s in ships}
    others = [c for c in _catalog(db, q) if c["key"] not in known]
    if not ships and not others:
        return (f"I don't know a ship called **{q}**. "
                + (_did_you_mean(db, q) or "Check the spelling, or try part of the name.") + f"\n{ACCESS_NOTE}")
    lines = []
    for s in ships[:8]:
        if s["listed"]:
            state = "sold out" if not s["available"] else ("limited, " + (s["level"] or "?") if s["limited"] else "in store")
            lines.append(f"- **{s['name']}**: {money(s['price'])}, {state}")
        else:
            lines.append(f"- **{s['name']}**: not in the store, last seen {ago(s['last_seen'], now)}")
    for c in others[:max(0, 8 - len(lines))]:
        status = {"in-concept": ", in concept"}.get(c["status"], "")
        lines.append(f"- **{c['name']}**: not in the store, not seen since I started watching {ago(since, now)}{status}")
    if len(ships) + len(others) > 8:
        lines.append(f"- and {len(ships) + len(others) - 8} more. Try a longer name.")
    return "\n".join(lines) + "\n" + ACCESS_NOTE


def names(db, current, limit=25):
    """Ship names for autocomplete: in the store now first, then every other ship that exists."""
    q = norm(current)
    rows = db.execute("SELECT name FROM ships WHERE listed=1 ORDER BY name").fetchall()
    rows += db.execute("SELECT name FROM catalog ORDER BY name").fetchall()
    rows += db.execute("SELECT name FROM ships WHERE listed=0 ORDER BY name").fetchall()
    out, seen = [], set()
    for (n,) in rows:
        k = norm(n)
        if q in k and k not in seen:
            seen.add(k)
            out.append(n)
    return out[:limit]


def watchers(db, platform, event, guild=""):
    """User ids on `platform` to ping for this event in `guild` (the server each person ran watch from)."""
    if not event.get("name"):
        return []
    rows = db.execute("SELECT user_id, query, kind, amount, ref FROM watches WHERE platform=? AND guild_id=?",
                      (platform, guild)).fetchall()
    return sorted({r["user_id"] for r in rows if _wants(r, event)})


def _wants(w, e):
    if w["kind"] == "name":
        return e["kind"] in WATCH_KINDS and matches(w["query"], e["name"])
    if e["kind"] not in PRICE_KINDS or e.get("price") is None or e["price"] <= (w["amount"] or 0):
        return False
    if e["kind"] == "price" and e["price"] > (e.get("was") or 0):
        return False  # a price watch cares about it getting cheaper, not dearer
    if w["kind"] == "from" and e["kind"] == "upgrade":
        return str(w["ref"]) in (e.get("costs") or {})  # only upgrades this ship can actually take
    return True


def from_costs(db, platform, event, guild, users):
    """[(ship name, cost)] for the from: watches pinged by this upgrade event, to show what it costs from each."""
    costs = event.get("costs") or {}
    rows = db.execute("SELECT DISTINCT query, ref FROM watches WHERE platform=? AND guild_id=? AND kind='from' "
                      "AND user_id IN (%s)" % ",".join("?" * len(users)), (platform, guild, *users)).fetchall()
    return sorted((r["query"][5:], costs[str(r["ref"])]) for r in rows if str(r["ref"]) in costs)


HELP = """**Pledge Watch** posts changes in the public RSI pledge store: ships coming in, selling out, changing price or leaving.
`{p}watch <ship>`: ping me about a ship (part of the name is fine, like `Idris`)
`{p}watch above:520`: ping me about any ship or upgrade (CCU) worth more than $520
`{p}watch from:M2 Hercules`: ping me about upgrades a ship I own can take, with what they cost from it
`{p}unwatch <ship>` or `{p}unwatch all`: stop
`{p}watching`: what I'm watching for you, with a link to those ships on the website
`{p}store [ship]`: is it in the store right now?
""" + ACCESS_NOTE


ADMIN_HELP = """
**Server admins:** `/alerts setup` picks the channel for store alerts (and an optional role to ping), `/alerts status` shows it, `/alerts off` stops them. Add Pledge Watch to another server from """ + SITE


def _mine(db, platform, user):
    return [r[0] for r in db.execute("SELECT query FROM watches WHERE platform=? AND user_id=? ORDER BY created",
                                     (platform, user))]


def _ships(db, q):
    rows = db.execute("SELECT * FROM ships ORDER BY listed DESC, price DESC").fetchall()
    return [r for r in rows if q in norm(r["name"])]


def _did_you_mean(db, q):
    """Close ship names for a typo, matched on whole names and on single words ('idirs' -> Idris-P, Idris-M)."""
    names_ = {r[0] for r in db.execute("SELECT name FROM catalog UNION SELECT name FROM ships")}
    by_word = {}
    for n in names_:
        for w in [norm(n)] + norm(n).split():
            by_word.setdefault(w, set()).add(n)
    close = difflib.get_close_matches(q, list(by_word), n=4, cutoff=0.75)
    found = sorted({n for w in close for n in by_word[w]}, key=len)[:4]
    if not found:
        return ""
    return "Did you mean " + " or ".join(f"**{n}**" for n in found) + "?"


def _catalog(db, q):
    return [r for r in db.execute("SELECT * FROM catalog ORDER BY name").fetchall() if q in r["key"]]


def _now_line(db, q, short=False):
    ships = _ships(db, q)
    listed = [s for s in ships if s["listed"]]
    if listed:
        names_ = ", ".join(f"{s['name']} ({money(s['price'])})" for s in listed[:3])
        more = f" and {len(listed) - 3} more" if len(listed) > 3 else ""
        return ("in store now: " if short else "Right now it's in the store: ") + names_ + more
    return "not in the store right now" if short else "Right now it's not in the public store."
