from pw import db as store_db
from pw.watcher import FAILS_BEFORE_ALERT, check


def ship(sid, name, price=10000, available=True, limited=False, level="high"):
    return {"id": sid, "name": name, "url": f"https://example/{sid}", "image": "", "category": "Standalone Ships",
            "price": price, "list_price": price, "available": available, "limited": limited, "level": level, "qty": 0}


BASE = [ship("1", "Carrack", 60000), ship("2", "Gladius", 9000), ship("3", "Arrow", 7500)]


def kinds(events):
    return sorted((e["kind"], e.get("name")) for e in events)


def fresh(tmp_path, items=BASE):
    db = store_db.connect(str(tmp_path / "t.db"))
    assert check(db, items, now=1) == []  # first look is the baseline
    return db


def test_first_run_is_quiet(tmp_path):
    db = fresh(tmp_path)
    assert len(store_db.known(db)) == 3


def test_new_ship(tmp_path):
    db = fresh(tmp_path)
    assert kinds(check(db, BASE + [ship("9", "Idris-P", 150000, limited=True)], now=2)) == [("new", "Idris-P")]


def test_gone_needs_two_misses_then_back(tmp_path):
    db = fresh(tmp_path)
    assert check(db, BASE[:2], now=2) == []
    assert kinds(check(db, BASE[:2], now=3)) == [("gone", "Arrow")]
    assert check(db, BASE[:2], now=4) == []  # only said once
    assert kinds(check(db, BASE, now=5)) == [("back", "Arrow")]


def test_one_missed_read_is_forgiven(tmp_path):
    db = fresh(tmp_path)
    check(db, BASE[:2], now=2)
    assert check(db, BASE, now=3) == []
    assert store_db.known(db)["3"]["misses"] == 0


def test_sold_out_low_restock_price(tmp_path):
    idris = ship("9", "Idris-P", 150000, limited=True, level="high")
    db = fresh(tmp_path, BASE + [idris])
    assert kinds(check(db, BASE + [{**idris, "level": "low"}], now=2)) == [("low", "Idris-P")]
    assert kinds(check(db, BASE + [{**idris, "available": False}], now=3)) == [("sold_out", "Idris-P")]
    assert kinds(check(db, BASE + [idris], now=4)) == [("restock", "Idris-P")]
    events = check(db, [{**BASE[0], "price": 54000}] + BASE[1:] + [idris], now=5)
    assert kinds(events) == [("price", "Carrack")] and events[0]["was"] == 60000


def test_unlimited_level_changes_are_ignored(tmp_path):
    db = fresh(tmp_path)
    assert check(db, [{**BASE[0], "level": "low"}] + BASE[1:], now=2) == []


def test_bad_read_is_not_a_mass_exodus(tmp_path):
    db = fresh(tmp_path)
    assert check(db, [], now=2) == []
    assert all(s["listed"] for s in store_db.known(db).values())


def test_store_down_alerts_once_then_recovers(tmp_path):
    db = fresh(tmp_path)
    results = [check(db, [], now=10 + i) for i in range(FAILS_BEFORE_ALERT + 2)]
    assert sum(len(r) for r in results) == 1 and results[FAILS_BEFORE_ALERT - 1][0]["kind"] == "store_down"
    assert kinds(check(db, BASE, now=100)) == [("store_ok", None)]


def test_modules_failing_never_fails_the_ship_check(tmp_path, monkeypatch):
    from pw import store, watcher
    from pw import db as store_db

    class Page:
        def read(self):
            return b""

    class Opener:
        def open(self, *a, **k):
            return Page()

    class Cookie:
        name, value = "Rsi-Token", "t"

    monkeypatch.setattr(store, "_opener", lambda: (Opener(), [Cookie()]))
    ship = {"id": 1, "name": "Galaxy - 10 Year", "url": "/x", "price": {"amount": 36000}, "stock": {}, "gameItems": []}
    module = {"id": 2, "name": "Galaxy - Cargo Module - 10 Year", "url": "/m", "price": {"amount": 7000}, "stock": {},
              "gameItems": [{"kind": "SHIPMOD", "name": "Galaxy - Cargo Module"}]}
    kit = {"id": 3, "name": "Kruger Laser Weapons Kit", "url": "/k", "price": {"amount": 1250}, "stock": {},
           "gameItems": [{"kind": "SHIPMOD", "name": "Kruger Laser Weapons Kit"}]}
    addons = {"ok": True}

    def listing(opener, token, product, timeout):
        if product == store.ADDONS:
            if not addons["ok"]:
                raise TimeoutError("add-ons timed out")
            return [module, kit]
        return [ship]

    monkeypatch.setattr(store, "_listing", listing)
    monkeypatch.setattr(watcher, "fetch", store.fetch)
    db = store_db.connect(str(tmp_path / "t.db"))
    watcher.check(db, now=100)
    assert [r["name"] for r in db.execute("SELECT name FROM modules")] == ["Galaxy - Cargo Module - 10 Year"]
    addons["ok"] = False
    watcher.check(db, now=400)  # the ship check still counts, and the last good module list stays
    assert store_db.get_state(db, "last_ok") == 400 and store_db.get_state(db, "fails") == 0
    assert db.execute("SELECT COUNT(*) FROM modules").fetchone()[0] == 1


def big(n, start=100, suffix=""):
    return [ship(str(start + i), f"Ship {start + i}{suffix}") for i in range(n)]


def test_a_shorter_store_that_stays_short_is_real(tmp_path):
    from pw.watcher import BULK, SAME_READS_TO_TRUST
    base, sale = big(30), big(70, start=500, suffix=" - 10 Year")
    db = fresh(tmp_path, base + sale)
    for i in range(SAME_READS_TO_TRUST - 1):  # looks like a bad read at first
        assert check(db, base, now=10 + i) == []
    assert store_db.get_state(db, "fails") == SAME_READS_TO_TRUST - 1
    check(db, base, now=20)  # the same again: taken as real (first miss)
    events = check(db, base, now=21)  # second miss: they've left
    assert store_db.get_state(db, "fails") == 0
    assert len(events) == 71 > BULK and events[0]["kind"] == "lineup"
    assert len(events[0]["groups"]["gone"]) == 70 and all(e["bulk"] for e in events[1:])
    assert sum(s["listed"] for s in store_db.known(db).values()) == 30


def test_a_short_store_that_keeps_changing_or_is_tiny_is_not_trusted(tmp_path):
    from pw.watcher import MIN_SHIPS
    db = fresh(tmp_path, big(100))
    for i in range(6):
        check(db, big(30, start=100 + i), now=10 + i)  # a different short list each time
        check(db, big(MIN_SHIPS - 1), now=50 + i)  # the same list, but too short to believe
    assert all(s["listed"] for s in store_db.known(db).values())


def test_a_few_changes_are_still_one_alert_each(tmp_path):
    db = fresh(tmp_path)
    events = check(db, BASE + [ship("9", "Idris-P"), ship("10", "Polaris")], now=2)
    assert kinds(events) == [("new", "Idris-P"), ("new", "Polaris")] and not any(e.get("bulk") for e in events)
