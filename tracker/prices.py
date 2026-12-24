"""Daily prices from Yahoo Finance: eleven years for every stock the site shows, so that each signal can be tested on the past."""
import datetime as dt, json, time, urllib.parse, zlib
from concurrent.futures import ThreadPoolExecutor
import numpy as np, pandas as pd
from .common import CACHE, Pace, get

FILE, NONE = CACHE / "prices.pkl", CACHE / "no_prices.json"
PACE = Pace(12)
START = "2016-01-01"
AGAIN = 14                      # days before a stock without prices, or one that stopped trading, is asked for again


def read(body, now):
    """One stock from Yahoo's answer, up to the last finished trading day, or None if it holds no prices."""
    try:
        r = json.loads(body)["chart"]["result"][0]
        q, meta = r["indicators"]["quote"][0], r["meta"]
        day = pd.to_datetime(np.array(r["timestamp"]) + meta.get("gmtoffset", 0), unit="s").normalize()
        s = pd.DataFrame({"adj": r["indicators"]["adjclose"][0]["adjclose"], "close": q["close"], "volume": q["volume"]}, index=day, dtype="float32")
    except (KeyError, IndexError, TypeError, ValueError):
        return None
    s = s[~s.index.duplicated(keep="last")]
    end = meta.get("currentTradingPeriod", {}).get("regular", {}).get("end")
    if end and len(s) and s.index[-1] == pd.Timestamp(end + meta.get("gmtoffset", 0), unit="s").normalize():
        if now < end + 20 * 60:
            s = s.iloc[:-1]                                            # today's trading isn't over
        elif pd.isna(s.close.iloc[-1]) and meta.get("regularMarketPrice") and (meta.get("regularMarketTime") or 0) >= end - 60:
            s.iloc[-1, :2] = meta["regularMarketPrice"]                    # the close is out before it is in the table
    s = s.dropna(subset=["adj", "close"])
    jump = np.flatnonzero((s.adj.pct_change().abs() > 4).to_numpy())    # mostly reverse splits Yahoo didn't adjust for: what came before can't be compared
    if len(jump):
        s = s.iloc[jump[-1]:]
    if not len(s):
        return None
    splits = [(str(pd.Timestamp(x["date"], unit="s").date()), x["numerator"] / x["denominator"]) for x in r.get("events", {}).get("splits", {}).values() if x.get("numerator") and x.get("denominator")]
    return s, dict(name=meta.get("longName") or meta.get("shortName"), type=meta.get("instrumentType"), splits=sorted(splits), daily=float((s.close * s.volume).tail(250).median()))


def one(t, start):
    """The stock's prices, None if Yahoo has none, or False if it didn't answer."""
    now = int(time.time())
    u = f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(t)}?period1={start}&period2={now}&interval=1d&events=div,splits"
    try:
        body = get(u, pace=PACE, timeout=30, tries=4)
    except OSError as e:
        return None if getattr(e, "code", 0) in (400, 422) else False    # Yahoo's answers for a symbol or period it doesn't know
    return read(body, now) if body else None


def due(t, x, session, none, today):
    """Whether to ask for a stock again: until it has the last finished trading day, but only now and then for one that is gone."""
    if x and x["adj"].index[-1] >= session and x.get("start") == START:
        return x.get("got") != str(session.date())                       # an older format, or a day that wasn't over
    if x and x.get("start") == START and (session - x["adj"].index[-1]).days <= 10:
        return True
    seen = none.get(t)
    return seen is None or (today - dt.date.fromisoformat(seen)).days >= AGAIN + zlib.crc32(t.encode()) % 7


def collect(tickers):
    """Returns (adjusted closes, latest real closes, names, stock splits, dollars traded on a usual day), all up to the S&P 500's last finished trading day.
    A failed download keeps the last good copy."""
    start = int(pd.Timestamp(START).timestamp())
    old = pd.read_pickle(FILE) if FILE.exists() else {}
    none = json.loads(NONE.read_text()) if NONE.exists() else {}
    today = dt.date.today()

    def keep(t, r, session):
        old[t] = dict(got=str(session.date()), start=START, adj=r[0].adj, last=float(r[0].close.iloc[-1]), **r[1])

    spy = one("SPY", start)
    if spy:
        session = spy[0].index[-1]
        keep("SPY", spy, session)
    else:
        session = old["SPY"]["adj"].index[-1]
    todo = [t for t in tickers if t != "SPY" and due(t, old.get(t), session, none, today)]
    failed = 0
    with ThreadPoolExecutor(12) as ex:
        for t, r in zip(todo, ex.map(lambda t: one(t, start), todo)):
            failed += r is False
            if r:
                keep(t, r, session)
                none.pop(t, None)
            if r is None or r and (session - r[0].index[-1]).days > 10:
                none[t] = today.isoformat()
    pd.to_pickle(old, FILE)                                          # keeps stocks that Yahoo has since removed
    NONE.write_text(json.dumps(none))
    old = {t: old[t] for t in tickers if t in old}
    adj = pd.concat({t: x["adj"] for t, x in old.items()}, axis=1).sort_index().loc[:session]
    adj = adj.dropna(axis=1, how="all")
    live = {t for t, x in old.items() if t in adj and x["adj"].index[-1] >= session - pd.Timedelta(days=10)}
    now = sum(old[t]["adj"].index[-1] >= session for t in live)
    print(f"prices: {len(old):,} of {len(tickers):,} stocks, {len(live):,} still trading, {now:,} with the last trading day, {session.date()}; asked for {len(todo):,}, {failed} didn't answer")
    return adj, {t: old[t]["last"] for t in live}, {t: x["name"] for t, x in old.items()}, {t: x["splits"] for t, x in old.items() if x.get("splits")}, {t: x["daily"] for t, x in old.items() if x.get("daily")}
