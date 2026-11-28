"""The store checker: every few minutes, read the store, work out what changed, and log it."""
import logging
import os
import time

from . import announce, cargo, catalog, ingame, release, upgrades
from . import db as store_db
from .diff import diff
from .post import flush
from .store import StoreError, fetch

log = logging.getLogger("pledgewatch")

INTERVAL = int(os.environ.get("PW_INTERVAL", "300"))
# After this many failed checks in a row, log a "can't read the store" event (once), and a "back" event on recovery.
FAILS_BEFORE_ALERT = 3
# If a check returns far fewer ships than we have listed, treat it as a bad read instead of a mass "left the store"...
MIN_SHARE = 0.5
# ...unless the store keeps giving the same shorter list this many checks in a row: then RSI really did take ships
# down (a sale ending, like the 10-Year editions on 2026-11-27). A list shorter than MIN_SHIPS is never trusted.
SAME_READS_TO_TRUST = 3
MIN_SHIPS = 20
# A check with more changes than this is a lineup swap: one summary post instead of an alert per ship. People
# watching one of those ships still get their own ping.
BULK = 12


def check(db, items=None, now=None):
    """Run one check. Returns the events it logged. `items` is for tests; normally the store is fetched."""
    extra = {}
    try:
        items = fetch(extra=extra) if items is None else items
    except StoreError as e:
        return _failed(db, str(e), now)
    known = store_db.known(db)
    listed = sum(1 for s in known.values() if s["listed"])
    if listed and len(items) < listed * MIN_SHARE:
        reason = f"store returned {len(items)} ships, expected about {listed}"
        same = store_db.same_again(db, "short_read", [i["id"] for i in items])
        if len(items) < MIN_SHIPS or same < SAME_READS_TO_TRUST:
            return _failed(db, reason, now)
        log.info("%s, the same %d checks in a row: taking it as real", reason, same)
    else:
        store_db.set_state(db, "short_read", None)

    first_run = not known
    events, updates = diff(known, {i["id"]: i for i in items})
    if first_run:
        events = []  # the first look is the baseline, not 70 "new ship" alerts
    if len(events) > BULK:
        events = [lineup(events)] + [{**e, "bulk": True} for e in events]
    fails = store_db.get_state(db, "fails", 0)
    if fails >= FAILS_BEFORE_ALERT:
        events.append({"kind": "store_ok", "id": None, "fails": fails})
    store_db.save(db, updates, events, now)
    if "modules" in extra:
        store_db.save_modules(db, extra["modules"])
    store_db.set_state(db, "fails", 0)
    store_db.set_state(db, "last_ok", int(now or time.time()))
    return events


def lineup(events):
    """One summary event for a check that changed a lot at once: names grouped by what happened to them."""
    groups = {}
    for e in events:
        names = groups.setdefault(e["kind"], [])
        if e["name"] not in names:
            names.append(e["name"])
    return {"kind": "lineup", "id": None, "groups": groups, "count": len(events)}


def _failed(db, reason, now):
    fails = store_db.get_state(db, "fails", 0) + 1
    store_db.set_state(db, "fails", fails)
    log.warning("check failed (%d in a row): %s", fails, reason)
    if fails == FAILS_BEFORE_ALERT:
        store_db.add_event(db, "store_down", {"reason": reason, "fails": fails,
                                              "since": store_db.get_state(db, "last_ok")}, now)
        return [{"kind": "store_down", "reason": reason}]
    return []


def tick(db, apps):
    cargo.refresh(db)
    ingame.refresh(db)
    release.refresh(db)
    announce.queue(db)
    for e in catalog.refresh(db) + check(db) + _upgrades(db):
        log.info("%s: %s", e["kind"], e.get("name", e.get("reason", "")))
    flush(db, apps)


def _upgrades(db):
    """The upgrade store is extra: whatever goes wrong there, the ship store's alerts and the website carry on."""
    try:
        return upgrades.check(db)
    except Exception:
        log.exception("upgrade check crashed")
        return []


async def run(path, apps, after=None):
    """Check the store every INTERVAL seconds. The blocking work runs in a thread so the bots stay responsive.
    `after` runs on the event loop after each check (the website rebuilds its page there)."""
    import asyncio
    db = store_db.connect(path, check_same_thread=False)  # only ever used by one tick at a time
    log.info("watching the RSI store every %ds, posting to %s", INTERVAL, ", ".join(a.name for a in apps) or "nowhere")
    while True:
        started = time.monotonic()
        try:
            await asyncio.to_thread(tick, db, apps)
            if after:
                after()
        except Exception:
            log.exception("check crashed")
        await asyncio.sleep(max(30, INTERVAL - (time.monotonic() - started)))
