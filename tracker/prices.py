"""Daily prices from Yahoo Finance: eleven years for every stock the site shows, so that each signal can be tested on the past."""
import datetime as dt, json, time, urllib.error, urllib.parse
from concurrent.futures import ThreadPoolExecutor
import numpy as np, pandas as pd
from .common import CACHE, Pace, get

FILE = CACHE / "prices.pkl"
PACE = Pace(12)
START = "2016-01-01"


def one(t, start):
    u = f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(t)}?period1={start}&period2={int(time.time())}&interval=1d&events=div,splits"
    try:
        r = json.loads(get(u, pace=PACE, timeout=30, tries=4))["chart"]["result"][0]
        q = r["indicators"]["quote"][0]
        day = pd.to_datetime(np.array(r["timestamp"]) + r["meta"].get("gmtoffset", 0), unit="s").normalize()
        s = pd.DataFrame({"adj": r["indicators"]["adjclose"][0]["adjclose"], "close": q["close"]}, index=day, dtype="float32").dropna()
        s = s[~s.index.duplicated(keep="last")]
        if len(s) < 2 or (s.adj.pct_change().abs() > 4).any():          # broken history
            return None
        return s, dict(name=r["meta"].get("longName") or r["meta"].get("shortName"), type=r["meta"].get("instrumentType"))
    except (KeyError, IndexError, TypeError, urllib.error.HTTPError, OSError):
        return None


def collect(tickers):
    """Returns (adjusted closes, latest real closes, names). A failed download keeps the last good copy."""
    start = int(pd.Timestamp(START).timestamp())
    old = pd.read_pickle(FILE) if FILE.exists() else {}
    today = dt.date.today().isoformat()
    todo = [t for t in tickers if old.get(t, {}).get("got") != today + START]
    with ThreadPoolExecutor(12) as ex:
        for t, r in zip(todo, ex.map(lambda t: one(t, start), todo)):
            if r:
                old[t] = dict(got=today + START, adj=r[0].adj, last=float(r[0].close.iloc[-1]), **r[1])
    pd.to_pickle(old, FILE)                                          # keeps stocks that Yahoo has since removed
    old = {t: old[t] for t in tickers if t in old}
    fresh = pd.Timestamp.now().normalize() - pd.Timedelta(days=10)
    adj = pd.concat({t: x["adj"] for t, x in old.items()}, axis=1).sort_index()
    live = [t for t, x in old.items() if x["adj"].index[-1] >= fresh]
    print(f"prices: {len(old):,} of {len(tickers):,} stocks, {len(live):,} still trading, newest day {adj.index[-1].date()}")
    return adj, {t: x["last"] for t, x in old.items() if t in set(live)}, {t: x["name"] for t, x in old.items()}
