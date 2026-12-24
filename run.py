"""Collect everything and rebuild the website's data. Usage: python run.py"""
import datetime as dt, sys
from tracker import ai, build, congress, executive, extras, funds, posts, prices, sec, signals


def age(day):
    return (dt.date.today() - dt.date.fromisoformat(day)).days


def main():
    status, broken = [], []

    def source(name, url, newest, limit, rows):
        """limit: how many days without anything new is still normal."""
        ok = bool(newest) and age(newest) <= limit
        status.append(dict(name=name, url=url, newest=newest, ok=ok, rows=rows))
        if not ok:
            broken.append(f"{name}: newest data is from {newest}")

    trades, leg, scans = congress.collect()
    for chamber, link, limit in (("House", "https://disclosures-clerk.house.gov/FinancialDisclosure", 21), ("Senate", "https://efdsearch.senate.gov", 28)):
        part = trades[trades.pid.map(lambda p, c=chamber: leg.get(p, {}).get("chamber") == c)]
        source(f"Congress: {chamber}", link, part.filed.max(), limit, len(part))
    f = funds.collect()
    source("Fund holdings (Form 13F)", "https://www.sec.gov/data-research/sec-markets-data/form-13f-data-sets", f["managers"].filed.max(), 10, len(f["managers"]))

    admin = None
    try:
        s = f["stocks"]
        admin = executive.collect(dict(zip(s.t, s.nm)), dict(zip(s.t, s.holders)))
    except Exception as e:                                   # the rest of the site still updates
        print("administration failed:", repr(e))
    source("The President and administration (OGE Forms 278)", "https://www.oge.gov/web/oge.nsf/Officials%20Individual%20Disclosures%20Search%20Collection", admin and admin[0].filed.max(), 45, len(admin[0]) if admin else 0)

    truth = None
    try:
        truth, notes, errors = posts.collect()
    except Exception as e:                                   # the rest of the site still updates
        print("posts failed:", repr(e))
        notes = {}
    for key, name, link in (("truth", "Trump's posts (Trump's Truth)", posts.SITE), ("cnn", "Likes and reposts of Trump's posts (CNN)", posts.CNN)):
        source(name, link, notes.get(key, {}).get("newest"), 7, notes.get(key, {}).get("rows", 0))

    insiders = stakes = None
    try:
        insiders, stakes = sec.collect()
    except Exception as e:                                   # the rest of the site still updates
        print("SEC failed:", repr(e))
        broken.append(f"SEC filings: {e!r}")
        insiders, stakes = sec.load("insiders", build.DAY(370)), sec.load("stakes", build.DAY(370))
    source("Company insiders (Form 4)", "https://www.sec.gov/edgar/search/", None if insiders is None else insiders.filed.max(), 6, 0 if insiders is None else len(insiders))
    source("Stakes above 5% (13D and 13G)", "https://www.sec.gov/edgar/search/", None if stakes is None else stakes.filed.max(), 10, 0 if stakes is None else len(stakes))

    s, h = f["stocks"], f["holdings"]
    named = None
    if truth is not None:
        try:
            named = posts.named(truth, set(s.t))
        except Exception as e:
            print("posts: finding companies failed:", repr(e))
            broken.append("Companies in Trump's posts")
    want = set(s[s.holders >= 25].t) | set(trades[(trades.filed >= prices.START) & trades.ticker.notna()].ticker)
    want |= set(h[h.m.isin(f["tracked"].index) & (h.w > .005)].t.dropna()) | {"SPY"}
    for x in (insiders, stakes, admin and admin[0][admin[0].filed >= build.DAY(5 * 365)]):
        if x is not None:
            want |= set(x.ticker.dropna())
    if named is not None:
        want |= set(named.t)
    old = signals.fund_moves(f)
    want |= set(old[old.filed >= prices.START].t.value_counts()[lambda n: n >= 3].index)
    ins = sec.load("insiders", prices.START)
    if ins is not None:
        want |= set(ins[(ins.side == "buy") & (ins.value >= 25_000)].ticker.dropna())
    p = prices.collect(sorted(want))
    reached = p[0][list(p[1])].apply(lambda s: s.last_valid_index()).median()        # the day most stocks have, not the newest of any one
    source("Prices (Yahoo Finance)", "https://finance.yahoo.com", str(reached.date()), 5, p[0].shape[1])
    if (p[0].index[-1] - reached).days > 0:
        broken.append(f"Prices: most stocks stop at {reached.date()}, the S&P 500 at {p[0].index[-1].date()}")
    insiders, ins = sec.doubtful(insiders, p[0], p[3], p[4]), sec.doubtful(ins, p[0], p[3], p[4])
    more, extra_status = extras.collect(p[2])
    awards = []
    try:
        awards = extras.awards(extras.matcher(p[2]))
    except Exception as e:                                   # one kind of alert is missing until the next run
        print("contract history failed:", repr(e))
        broken.append("Federal contract history")
    build.build(trades, leg, scans, f, p, insiders, stakes, more, status + extra_status, admin, awards, ins, truth, named)
    try:
        ai.build()
    except Exception as e:                                   # the website itself doesn't use these files
        print("files for AI assistants failed:", repr(e))
        broken.append(f"Files for AI assistants: {e!r}")
    broken += sec.PROBLEMS
    broken += [f"{x['name']}: {x.get('error', 'no data')}" for x in extra_status if not x["ok"]]
    if broken:
        print("\nNeeds attention:\n- " + "\n- ".join(broken))
        (build.OUT / "problems.txt").write_text("\n".join(broken))
        sys.exit(3)                                          # the site is still published, and GitHub emails you


if __name__ == "__main__":
    main()
