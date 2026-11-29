"""The store's year in review: what each source gives, the Dec 24 opening, and What's new entries written ahead."""
import datetime
import json
from zoneinfo import ZoneInfo

from pw import announce, catalog, whatsnew, yearreview
from pw import db as store_db

ET = ZoneInfo("America/New_York")


def ts(*a):
    return int(datetime.datetime(*a, tzinfo=ET).timestamp())


def setup(tmp_path):
    db = store_db.connect(str(tmp_path / "t.db"))
    ships = {"1": "Carrack", "2": "Polaris", "3": "Perseus", "4": "Idris-P"}
    rows = [catalog._ship({"id": int(mid), "name": n, "production_status": "flight-ready", "manufacturer": {"name": "M"}, "url": "/x"})
            for mid, n in ships.items()]
    history = {
        "1": [["2024-05-01", 600, False, "store", "Carrack"], ["2026-03-10", 600, False, "store", "Carrack"], ["2026-11-28", 550, True, "store", "Carrack"],
              ["2026-11-28", 900, False, "store", "Carrack - Expedition Edition"]],          # a pricier edition: not the yardstick
        "2": [["2025-01-15", 750, False, "store"], ["2026-11-28", 750, False, "store"]],
        "3": [["2026-11-28", 675, True, "store"], ["2026-11-28", 725, False, "store"]],   # first time on sale
        "4": [["2026-02-01", 1500, False, "upgrade"]],                                    # upgrade store only: not "on sale"
    }
    with db:
        db.executemany("INSERT INTO catalog VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
        for mid, h in history.items():
            db.execute("INSERT INTO ingame (mid, history, buy, rent) VALUES (?,?,'[]','[]')", (mid, json.dumps(h)))
        for when, kind, data in [((2026, 11, 3, 12), "new", {"name": "Perseus"}), ((2026, 11, 4, 12), "back", {"name": "Polaris"}),
                                 ((2026, 11, 5, 12), "gone", {"name": "Hull C"}), ((2026, 11, 25, 12), "price", {"name": "Carrack", "was": 60000, "price": 55000}),
                                 ((2026, 11, 26, 12), "new", {"name": "Zeus"}), ((2026, 10, 30, 12), "upgrade", {"name": "Sabre", "title": "Warbond Edition", "price": 16500, "msrp": 18500})]:
            db.execute("INSERT INTO events (ts, kind, data) VALUES (?,?,?)", (ts(*when), kind, json.dumps(data)))
        db.execute("INSERT INTO ships (id, name, listed, first_seen, last_seen, listed_since) VALUES ('s','Carrack',1,?,?,?)", (ts(2026, 10, 25),) * 3)
    return db


def test_review(tmp_path):
    r = yearreview.build(setup(tmp_path), 2026)
    assert (r["on_sale"], r["warbond"]) == (3, 2)
    assert r["savings"] == [{"name": "Carrack", "warbond": 550, "standard": 600, "save": 50},
                            {"name": "Perseus", "warbond": 675, "standard": 725, "save": 50}]
    assert r["ccu"] == [{"name": "Sabre", "title": "Warbond", "price": 16500, "value": 18500, "save": 2000}]
    log = r["log"]
    assert (log["new"], log["back"], log["gone"], log["upgrades"]) == (2, 1, 1, 1)
    assert log["drops"] == [{"name": "Carrack", "was": 60000, "now": 55000, "drop": 5000}]
    assert log["busy"] == {"week": "2026-11-02", "changes": 3}        # Nov 2-8: Perseus in, Polaris back, Hull C out
    page = yearreview.page(r)
    assert "The store in 2026" in page and "<b>3 ships</b>" in page and "Best upgrade deals" in page and "CC BY-SA" in page


def test_opens_dec_24(monkeypatch):
    monkeypatch.delenv("PW_YEAR_SHOW", raising=False)
    assert yearreview.open_year(ts(2026, 12, 23, 23, 59)) is None
    assert yearreview.open_year(ts(2026, 12, 24, 0, 0)) == 2026 and yearreview.open_year(ts(2027, 6, 1)) == 2026
    monkeypatch.setenv("PW_YEAR_SHOW", "1")
    assert yearreview.open_year(ts(2026, 11, 29)) == 2026


def test_entries_written_ahead_wait_for_their_day(tmp_path, monkeypatch):
    entries = [("2026-12-24", ["Year in review"]), ("2026-11-28", ["My list", "Frost"])]
    monkeypatch.setattr(whatsnew, "ENTRIES", entries)
    assert whatsnew.visible("2026-12-23") == entries[1:] and whatsnew.newest("2026-12-23") == "2026-11-28#2"
    assert whatsnew.newest("2026-12-24") == "2026-12-24#1"
    assert announce.pending("2026-11-28#2", whatsnew.visible("2026-12-23")) == []          # nothing posted early
    assert announce.pending("2026-11-28#2", whatsnew.visible("2026-12-24")) == [("2026-12-24", "Year in review")]
