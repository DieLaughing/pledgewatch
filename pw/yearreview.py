"""The store's year in review (/year): a public page about what the RSI pledge store did this year.

Two sources, used for what each is good for:
- Pledge Watch's own log (the events table, since it started watching on Oct 25, 2026): exact times, so it gives what
  came in, came back and left, the biggest price drops and the busiest week.
- The Star Citizen Wiki's store history the app saves per ship (ingame.history: [date, dollars, warbond?, store|upgrade,
  title]): the whole year, but its dates are when the wiki recorded a price (on 2026-11-28 it recorded 221 at once), not
  when a sale ran, and its pledge-store records only begin in 2026 (2024-25 rows are the upgrade store). So only what
  hangs on neither: which ships were on sale this year and the biggest warbond savings. No "first time on sale" or
  "back after N months": there's no earlier store record to compare with.
- Best upgrade deals: the warbond upgrades (CCUs) Pledge Watch saw since it started, by value minus price.

Opens by itself at midnight on Dec 24 (Eastern) with the sibling apps' year-end pages; the Dec 24 What's new entry
links it and the bot's What's new post at 9 AM announces it.
"""
import datetime
import html
import json
import os
from collections import Counter, defaultdict
from zoneinfo import ZoneInfo

EASTERN = ZoneInfo("America/New_York")
UNLOCK = (12, 24)
FIRST_YEAR = 2026
TOP = 5


def _today(now=None):
    return datetime.datetime.fromtimestamp(now, EASTERN).date() if now else datetime.datetime.now(EASTERN).date()


def open_year(now=None):
    """The year whose review is up, or None before the first. PW_YEAR_SHOW=1 opens this year's early (staging)."""
    t = _today(now)
    if os.environ.get("PW_YEAR_SHOW") == "1":
        return t.year
    y = t.year if (t.month, t.day) >= UNLOCK else t.year - 1
    return y if y >= FIRST_YEAR else None


def _ships(db):
    """[(name, history rows)] for every ship the wiki has a store history for."""
    out = []
    for name, hist in db.execute("SELECT c.name, g.history FROM ingame g JOIN catalog c ON c.mid = g.mid"):
        rows = [h for h in json.loads(hist or "[]") if len(h) >= 4 and h[3] == "store"]
        if rows:
            out.append((name, sorted(rows)))
    return out


def build(db, year):
    """Everything the page shows, as one dict."""
    y = str(year)
    on_sale, warbond, savings = set(), set(), []
    for name, rows in _ships(db):
        this = [r for r in rows if r[0].startswith(y)]
        if not this:
            continue
        on_sale.add(name)
        if any(r[2] for r in this):
            warbond.add(name)
        # A warbond against the standard price of the same edition ("Liberator - 10 Year" with "Liberator - 10 Year"),
        # never a pricier special edition (a "Showdown Edition" would make the saving look bigger than it was).
        title = lambda r: (r[4] if len(r) > 4 else "") or name
        best = None
        for w in (r for r in this if r[2]):
            same = [r[1] for r in this if not r[2] and title(r) == title(w)]
            if same and max(same) > w[1] and (not best or max(same) - w[1] > best["save"]):
                best = {"name": name, "warbond": w[1], "standard": max(same), "save": max(same) - w[1]}
        if best:
            savings.append(best)
    start = int(datetime.datetime(year, 1, 1, tzinfo=EASTERN).timestamp())
    end = int(datetime.datetime(year + 1, 1, 1, tzinfo=EASTERN).timestamp())
    events = [(ts, kind, json.loads(data)) for ts, kind, data in
              db.execute("SELECT ts, kind, data FROM events WHERE ts >= ? AND ts < ? ORDER BY ts", (start, end))]
    counts = Counter(k for _, k, _ in events)
    weeks = Counter()
    for ts, kind, _ in events:
        if kind in ("new", "back", "gone", "price", "sold_out", "restock"):
            d = datetime.datetime.fromtimestamp(ts, EASTERN).date()
            weeks[d - datetime.timedelta(days=d.weekday())] += 1
    busy = weeks.most_common(1)[0] if weeks else None
    drops = sorted(({"name": d.get("name"), "was": d.get("was"), "now": d.get("price"), "drop": d["was"] - d["price"]}
                    for _, k, d in events if k == "price" and d.get("was") and d.get("price") and d["price"] < d["was"]),
                   key=lambda x: -x["drop"])
    deals = {}
    for _, k, d in events:   # the best deal per upgrade (a warbond CCU can come round more than once)
        if k == "upgrade" and d.get("msrp") and d.get("price") and d["msrp"] > d["price"]:
            key = (d.get("name"), d.get("title"))
            save = d["msrp"] - d["price"]
            if save > deals.get(key, {}).get("save", 0):
                deals[key] = {"name": d.get("name"), "title": (d.get("title") or "").replace(" Edition", ""),
                              "price": d["price"], "value": d["msrp"], "save": save}
    since = db.execute("SELECT MIN(first_seen) FROM ships").fetchone()[0]
    return {
        "year": year, "on_sale": len(on_sale), "warbond": len(warbond),
        "savings": sorted(savings, key=lambda s: -s["save"])[:TOP],
        "ccu": sorted(deals.values(), key=lambda x: -x["save"])[:TOP],
        "log": {"since": since, "new": counts["new"], "back": counts["back"], "gone": counts["gone"],
                "upgrades": counts["upgrade"], "drops": drops[:TOP],
                "busy": {"week": busy[0].isoformat(), "changes": busy[1]} if busy else None},
    }


def _money(dollars):
    return f"${dollars:,.0f}"


def page(r):
    """The page, server-rendered like /whats-new (no script needed), light and dark."""
    e = html.escape
    log = r["log"]
    since = datetime.datetime.fromtimestamp(log["since"], EASTERN).strftime("%B %-d") if log["since"] else "October"

    def rows(items, fmt):
        return "".join(f"<li>{fmt(x)}</li>" for x in items) or "<li class=muted>Nothing to show.</li>"
    busy = ""
    if log["busy"]:
        wk = datetime.date.fromisoformat(log["busy"]["week"])
        busy = f"<p class=note>Busiest week: the week of {wk:%B} {wk.day}, with {log['busy']['changes']} changes.</p>"
    def drop(d):
        return f"<b>{e(d['name'] or '?')}</b><span><s>{_money(d['was'] / 100)}</s> {_money(d['now'] / 100)}</span>"
    drops = f"<h2>Biggest price drops</h2><ul class=list>{rows(log['drops'], drop)}</ul>" if log["drops"] else ""
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>The store in {r['year']} · Pledge Watch</title>
<meta name="description" content="What the Star Citizen pledge store did in {r['year']}: ships on sale, the biggest warbond savings and the best upgrade deals.">
<link rel="icon" href="/favicon.svg" type="image/svg+xml"><meta name="color-scheme" content="light dark">
<style>
:root{{--bg:#f5f7fa;--card:#fff;--fg:#14181f;--muted:#5b6574;--line:#e3e7ee;--accent:#b26b00}}
@media (prefers-color-scheme:dark){{:root{{--bg:#0d1117;--card:#161b22;--fg:#e6edf3;--muted:#8b949e;--line:#262d36;--accent:#f0a030}}}}
body{{margin:0;background:var(--bg);color:var(--fg);font:16px/1.55 system-ui,sans-serif}}
main{{max-width:44rem;margin:0 auto;padding:28px 16px 48px}}a{{color:var(--accent)}}
.k{{font-size:12px;font-weight:700;letter-spacing:.14em;text-transform:uppercase;color:var(--accent)}}
h1{{margin:4px 0 6px;font-size:clamp(30px,6vw,42px);line-height:1.1}}h2{{font-size:18px;margin:30px 0 10px}}
.lede{{margin:0;color:var(--muted);font-size:17px}}.lede b{{color:var(--fg)}}
.tiles{{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:8px;margin-top:12px}}
.tiles div{{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:12px 8px;text-align:center}}
.tiles b{{display:block;font-size:24px;font-variant-numeric:tabular-nums}}.tiles span{{font-size:12.5px;color:var(--muted)}}
.list{{list-style:none;margin:0;padding:0 14px;background:var(--card);border:1px solid var(--line);border-radius:12px}}
.list li{{display:flex;justify-content:space-between;gap:12px;padding:10px 0;border-top:1px solid var(--line)}}
.list li:first-child{{border-top:0}}.list span{{color:var(--muted);text-align:right;white-space:nowrap}}.list s{{opacity:.7;margin-right:4px}}
.note,.muted{{color:var(--muted);font-size:14px}}.cols{{columns:2;column-gap:24px;padding:12px 16px}}.cols li{{border:0;padding:4px 0;break-inside:avoid}}
@media (max-width:520px){{.tiles{{grid-template-columns:repeat(2,minmax(0,1fr))}}.cols{{columns:1}}}}
footer{{margin-top:36px;padding-top:14px;border-top:1px solid var(--line);font-size:13px;color:var(--muted)}}
</style></head><body><main>
<p><a href="/">← Pledge Watch</a></p>
<div class="k">Year in review</div>
<h1>The store in {r['year']}</h1>
<p class="lede"><b>{r['on_sale']} ships</b> went on sale this year, <b>{r['warbond']}</b> of them with a warbond price at some point.</p>

<h2>Since Pledge Watch started watching on {since}</h2>
<div class="tiles"><div><b>{log['new']}</b><span>came in</span></div><div><b>{log['back']}</b><span>came back</span></div>
<div><b>{log['gone']}</b><span>left the store</span></div><div><b>{log['upgrades']}</b><span>upgrades on sale</span></div></div>
{busy}
{drops}
<h2>Biggest warbond savings</h2>
<ul class="list">{rows(r['savings'], lambda s: f"<b>{e(s['name'])}</b><span>{_money(s['warbond'])} warbond vs {_money(s['standard'])}: save {_money(s['save'])}</span>")}</ul>

<h2>Best upgrade deals</h2>
<ul class="list">{rows(r['ccu'], lambda c: f"<b>{e(c['name'] or '?')}</b><span>{e(c['title'])}: {_money(c['price'] / 100)} for {_money(c['value'] / 100)} of value</span>")}</ul>
<p class="note">Upgrades (CCUs) turn a ship you own into this one; you pay the price minus your ship's value. These are the ones Pledge Watch saw since it started watching.</p>

<footer>From Pledge Watch's own log since {since}, and the <a href="https://starcitizen.tools">Star Citizen Wiki</a>'s store
history (<a href="https://creativecommons.org/licenses/by-sa/4.0/">CC BY-SA 4.0</a>) for the rest of the year. The wiki's dates
are when it recorded a price, not when a sale ran, so this page doesn't date sales from it. Prices in US dollars before tax.
Fan project, not affiliated with Cloud Imperium or Roberts Space Industries.</footer>
</main></body></html>"""
