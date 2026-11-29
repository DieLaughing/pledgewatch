"""The site's "What's new" page: changes visitors and bot users can see, newest first. Backend-only work isn't listed.
Add an entry here with each user-facing release; the header shows a dot until a visitor has seen the newest one."""
import html

ENTRIES = [
    ("2026-12-24", [
        "The store's 2026 in review is up at pledgewatch.inpints.com/year: how many ships went on sale this year, the "
        "biggest warbond savings, the best upgrade deals, the busiest week, and what Pledge Watch saw come and go since "
        "it started watching in October.",
    ]),
    ("2026-11-28", [
        "Bot: after each update, Pledge Watch posts what's new in your server's alert channel, like this list. It "
        "never pings anyone. Server admins can turn these posts off with `/alerts updates off`.",
        "Site: My list. Tap the star next to any ship's name to save it. Your ships get their own tab with today's "
        "prices, what's on a warbond or sale price, and the total for the lot. No account: the list stays in your "
        "browser.",
        "Share link turns your list into a link anyone can open, with the prices of the day they open it. On "
        "Discord and Fluxer the link's preview names the ships and their prices.",
        "Bot: `/watching` now ends with a link to the ships you watch as one page.",
        "Site: a little frost for December. From December 1 to New Year's Day the header and the ship list get an icy "
        "edge. Nothing else changes.",
    ]),
    ("2026-11-27", [
        "Bot: when RSI changes a big part of the store at once, like a sale ending, you get one Store lineup changed "
        "post listing what came and went instead of an alert for every ship. If you watch one of those ships, you "
        "still get your own ping.",
        "Fixed: when the 10-Year editions left the store, the bot took the shorter store for an outage and paused "
        "alerts. It now trusts a smaller store once it looks the same a few checks in a row.",
    ]),
    ("2026-11-18", [
        "Fixed weapons on about 20 ships where the wiki's summary counted turret guns as the pilot's. The Tiburon's "
        "pilot now has its S10 laser beam and the four C-07T cannons sit in remote turrets. Pilot firepower is lower "
        "but correct on the Corsair, Constellation Mk V Centaurus, Hull B and C, Valkyrie, Zeus Mk II, Prowler, Shiv, "
        "Apollo, A1 Spirit, Hermes, Starlite and Nova, and the Liberator's point defence turrets are no longer pilot guns.",
        "Fixed missile counts that left out racks inside turrets and pods and bombs (Nova, Storm AA, Ballista, A1 "
        "Spirit, Polaris, Super Hornets, Starlancer TAC and others). Rockets are listed too.",
        "Fixed a few gun sizes (F7C Hornet Wildfire, F8C Lightning Executive, Javelin).",
        "Turrets the pilot can slave now show under Pilot or gunner on those ships too: the Corsair's tail turret, the "
        "Tiburon's four cannon turrets, and turrets on the Valkyrie, Hull B and C, Constellation Mk V Centaurus, Zeus "
        "Mk II, Prowler, Shiv, Nova, A1 Spirit, Apollo and Hermes. Their Pilot alone figures include them.",
    ]),
    ("2026-11-13", [
        "Modular ships (Galaxy, Aurora Mk II): a new Modules row lists the modules sold on their own and the ship + "
        "module packs, so the packs no longer crowd the price boxes.",
        "The cargo grid in Details can switch to a module's layout, like the Galaxy with its Cargo module (720 SCU).",
        "New Loadouts box in Details: Build your own opens the ship in Erkul's loadout calculator, and Community builds "
        "shows the loadouts players have shared for it, most popular first.",
        "Bot: alerts for a ship + module pack now say which modules it comes with.",
        "Fixed: some ship pictures didn't load (Eclipse, C8R Pisces, the Mustangs and others), and store alerts for "
        "those ships could fail to post.",
    ]),
    ("2026-10-27", [
        "New sort: Value, most aUEC per $ (in-game price divided by pledge price). While it's on, each card's In game "
        "box shows that figure instead of hours of play.",
        "Ships RSI only sells during sales or in limited runs get a Sale only or Limited runs tag (ships on their way "
        "out get Retiring), and Filters has a new How it's sold group (Always in store, Sale only). This comes from the "
        "Star Citizen Wiki, not RSI, so treat it as a good guess.",
        "The Limited filter is now called Limited stock, to tell it apart from sale-only ships.",
    ]),
    ("2026-10-26", [
        "Upgrades (CCUs): every ship card lists the upgrades to it on sale now, standard and warbond, with what the "
        "warbond ones save.",
        "Pick a ship you own under Filters → Upgrades and each card shows exactly what it can upgrade into and what it "
        "costs from your ship, straight from RSI's upgrade tool. Some warbond upgrades only apply from certain ships, "
        "and this tells you which.",
        "New filters: Upgrade deals and Upgradable. They include ships you can currently only get by upgrading.",
        "Filters now live in one panel, grouped, so the list starts higher up the page, especially on phones.",
        "Bot: `/watch above:520` pings you when any ship or upgrade worth more than $520 comes in or gets cheaper, and "
        "`/watch from:<ship>` pings you about upgrades a ship you own can take, with the cost from it. "
        "On Fluxer: `!watch above:520`, `!watch from:M2`.",
        "Clearer upgrades: each card shows the ship's upgrade value with a ? that explains it, a \"What would I pay?\" "
        "shortcut, and a link to your RSI hangar, where upgrades are actually bought.",
        "This What's new page.",
        "Upgrade planner (Upgrade planner, top right): pick the ship you own and the one you want, and it finds the "
        "cheapest chain of upgrades on sale right now, with what each step costs and which ones need new money. Add "
        "upgrades you already have and routes can use them as free steps. Each card's upgrade line links to it.",
    ]),
    ("2026-10-25", [
        "Pledge Watch launched: every ship in the public RSI store, every edition side by side (standard, warbond, "
        "10 Year) with price and insurance.",
        "In game vs pledge: in-game buy and rent prices, hours of play at your own aUEC rate, insurance claim and "
        "expedite times, and price history.",
        "Weapons per ship, gold standard status, cargo grids, loaners for ships that aren't flyable yet, and sorting by "
        "newest release.",
        "Discord and Fluxer bot: store alerts in your channel and `/watch <ship>` pings. Any Discord server can add it.",
    ]),
]

def visible(today=None):
    """The entries up to today (Eastern): one written ahead (the year in review, for Dec 24) stays off the page, out of
    the header's dot and out of the bot's What's new post until its day."""
    import datetime
    from zoneinfo import ZoneInfo
    today = today or datetime.datetime.now(ZoneInfo("America/New_York")).date().isoformat()
    return [(d, items) for d, items in ENTRIES if d <= today]


def newest(today=None):
    """The date plus how many items it has, so adding to today's entry shows the dot again: "2026-10-26" < "2026-10-26#8"."""
    v = visible(today)
    return f"{v[0][0]}#{len(v[0][1])}" if v else ""


def _date(d):
    import datetime
    t = datetime.date.fromisoformat(d)
    return f"{t:%B} {t.day}, {t.year}"


def _item(text):
    parts = html.escape(text).split("`")
    return "".join(f"<code>{p}</code>" if i % 2 else p for i, p in enumerate(parts))


def page():
    sections = "".join(
        f'<h2><time datetime="{d}">{_date(d)}</time></h2><ul>' + "".join(f"<li>{_item(t)}</li>" for t in items) + "</ul>"
        for d, items in visible())
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>What's new · Pledge Watch</title>
<link rel="icon" href="/favicon.svg" type="image/svg+xml"><meta name="color-scheme" content="light dark">
<style>body{{max-width:42rem;margin:0 auto;padding:32px 16px;font:16px/1.6 system-ui,sans-serif}}
h1{{font-size:26px}}h2{{font-size:17px;margin-top:28px}}li{{margin:6px 0}}a{{color:#b26b00}}code{{font-size:14px}}</style></head><body>
<p><a href="/">← Pledge Watch</a></p>
<h1>What's new</h1>
<p>Changes you can see on the site or in the bot, newest first.</p>
{sections}
</body></html>"""
