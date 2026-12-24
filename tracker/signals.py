"""Alerts, and a report card that tests each kind of alert on the past.

Every purchase counts from the first close after it was made public, never from the trade itself.
A track record on any day uses only purchases that had already run their six months by that day.
"""
import datetime as dt, hashlib, math, re
from collections import defaultdict
import numpy as np, pandas as pd
from .common import STATE, STATIC, CACHE, fetch

HALF, WINDOW = 126, 45                    # six months in trading days; how close together, in days, trades must become public
MIN_RECORD, MIN_DATES, STRONG = 20, 4, 0.01    # a strong record: 20 finished purchases from 4 or more filings, and a point ahead of the S&P 500 after shrinking towards zero
STALE = 120                               # days: reports also reveal trades from years ago, which say nothing about today
FOCUS = 50                                # someone who trades more stocks than this in one filing is spreading money around, not picking
SECTORS = "https://raw.githubusercontent.com/JerBouma/FinanceDatabase/main/compression/equities.bz2"

# What each committee writes the rules for, as sectors or industries
ENERGY, HEALTH, MONEY, DEFENSE = {"Energy", "Utilities"}, {"Health Care"}, {"Financials"}, {"Aerospace & Defense"}
MOVE = {"Airlines", "Rail & Road Transport", "Freight & Logistics", "Shipping", "Transport Infrastructure"}
MEDIA = {"Communication Services"}
FARM = {"Food Products", "Tobacco"}
OVERSEES = dict(HSAG=FARM, SSAF=FARM, HSAS=DEFENSE, SSAS=DEFENSE, HLIG=DEFENSE, SLIN=DEFENSE, HSHM=DEFENSE, SSGA=DEFENSE, HSBA=MONEY, SSBK=MONEY, HSIF=ENERGY | HEALTH | MEDIA, HSII=ENERGY | {"Mining & Metals"},
                SSEG=ENERGY | {"Mining & Metals"}, HSPW=MOVE, SSCM=MOVE | MEDIA | {"Automobiles"}, SSHR=HEALTH, HSVR=HEALTH, SSVA=HEALTH, SSEV=ENERGY, HSSY=DEFENSE)
NAMES = dict(HSAG="House Agriculture", SSAF="Senate Agriculture", HSAS="House Armed Services", SSAS="Senate Armed Services", HLIG="House Intelligence", SLIN="Senate Intelligence", HSHM="House Homeland Security",
             SSGA="Senate Homeland Security", HSBA="House Financial Services", SSBK="Senate Banking", HSIF="House Energy and Commerce", HSII="House Natural Resources", SSEG="Senate Energy", HSPW="House Transportation",
             SSCM="Senate Commerce", SSHR="Senate Health", HSVR="House Veterans' Affairs", SSVA="Senate Veterans' Affairs", SSEV="Senate Environment", HSSY="House Science")


def sectors():
    """{ticker: (sector, industry)} for US-listed companies, from the open FinanceDatabase."""
    d = pd.read_csv(fetch(SECTORS, CACHE / "equities.bz2", timeout=180), compression="bz2", usecols=["symbol", "sector", "industry"], dtype=str).dropna(subset=["symbol", "sector"])
    return {s: (a, b if isinstance(b, str) else "") for s, a, b in d.drop_duplicates("symbol").itertuples(index=False) if re.fullmatch(r"[A-Z]{1,5}(-[A-Z])?", s)}


def fund_moves(funds):
    """Large purchases and sales by tracked managers: the saved history plus every report seen since."""
    h, ids = funds["holdings"], funds["tracked"].index
    filed = funds["managers"].set_index("cik").filed
    h = h[h.m.isin(ids) & h.t.notna()]
    big = ((h.w >= .01) & ((h.act == "new") | (h.act == "add") & (h.dsh >= .5))) | ((h.pw >= .01) & ((h.act == "exit") | (h.act == "cut") & (h.dsh <= -.5)))
    now = h[big][["m", "t", "w", "pw", "act"]].assign(filed=lambda x: x.m.map(filed))
    path = STATE / "fund_moves.csv.gz"
    parts = [pd.read_csv(STATIC / "fund_history.csv.gz", dtype={"m": str})] + ([pd.read_csv(path, dtype={"m": str})] if path.exists() else [])
    old = pd.concat(parts)
    seen = set(zip(old.m, old.filed))
    new = now[[k not in seen for k in zip(now.m, now.filed)]]
    if len(new):
        pd.concat(parts[1:] + [new]).to_csv(path, index=False, compression={"method": "gzip", "mtime": 1})
    return pd.concat([old, new], ignore_index=True)


def events(congress, leg, admin, funds):
    """One row per person, stock, direction and filing."""
    from .build import together
    out = []
    for prefix, d, who in [("c-", congress, leg)] + ([("e-", *admin)] if admin else []):
        d = d[d.ticker.notna() & d.side.isin(["buy", "sell"]) & ~d.code.isin(["OP", "Stock Option"]) & d.pid.isin(who)]
        d = d[(pd.to_datetime(d.filed) - pd.to_datetime(d.traded)).dt.days <= STALE]
        d = d.assign(low=d.low.fillna(0), high=d.high.fillna(d.low).fillna(0)).groupby(["pid", "ticker", "side", "filed"], sort=False).agg(low=("low", "sum"), high=("high", "sum"), traded=("traded", "max"), first=("traded", "min"), url=("url", "first")).reset_index()
        out.append(pd.DataFrame(dict(who=prefix + d.pid, grp="gov", t=d.ticker, side=d.side, filed=d.filed, traded=d.traded, first=d["first"], amt=(d.low + d.high) / 2, low=d.low, url=d.url, act="")))
    f = fund_moves(funds)
    out.append(pd.DataFrame(dict(who="f-" + f.m, grp="fund", t=f.t, side=f.act.map({"new": "buy", "add": "buy", "cut": "sell", "exit": "sell"}), filed=f.filed, traded=None, first=None, amt=f.w.where(f.act.isin(["new", "add"]), f.pw), low=np.nan, url=None, act=f.act)))
    return pd.concat(out, ignore_index=True).sort_values(["filed", "who", "t"], kind="stable").reset_index(drop=True)


class Paths:
    """Growth of each stock against the S&P 500 after a date."""
    def __init__(self, m):
        self.m = m
        self.days = m.days.strftime("%Y-%m-%d").to_numpy().astype(str)

    def place(self, t, filed):
        """Row of the first close after `filed`, and the stock's column; -1 where there is no price."""
        i = np.searchsorted(self.days, np.asarray(filed, dtype=str), side="right")
        j = np.array([self.m.col.get(x, -1) for x in t])
        n = len(self.days)
        ok = (j >= 0) & (i < n) & (np.asarray(filed, dtype=str) >= self.days[0])
        ok[ok] &= np.isfinite(self.m.a[i[ok], j[ok]]) & (self.m.a[i[ok], j[ok]] > 0) & (i[ok] <= self.m.last[j[ok]])
        return np.where(ok, i, -1), np.where(ok, j, -1)

    def gap(self, i, j, hold):
        """Stock minus S&P 500 over `hold` trading days; NaN until those days have passed. A stock that stops trading is sold at its last price."""
        out = np.full(len(i), np.nan)
        ok = (i >= 0) & (i + hold < len(self.days))
        a, b = i[ok], j[ok]
        e = np.minimum(a + hold, self.m.last[b])
        out[ok] = self.m.a[e, b] / self.m.a[a, b] - self.m.spy[e] / self.m.spy[a]
        return out


def records(E, P):
    """Adds each person's track record as it stood when each trade became public: n finished purchases and their shrunk average gap."""
    E["i"], E["j"] = P.place(E.t, E.filed)
    E["g"] = P.gap(E.i.to_numpy(), E.j.to_numpy(), HALF)
    n, r, dates = np.zeros(len(E), int), np.zeros(len(E)), np.zeros(len(E), int)
    today = {}
    now = np.searchsorted(P.days, E.filed.to_numpy().astype(str), side="right") - 1        # last close before the news
    for who, g in E.groupby("who", sort=False):
        b = g[(g.side == "buy") & g.g.notna()]
        end, order = b.i.to_numpy() + HALF, None
        order = np.argsort(end, kind="stable")
        end, tot = end[order], np.r_[0, np.cumsum(np.clip(b.g.to_numpy()[order], -1, 1))]   # one lucky multi-bagger shouldn't make a record
        k = np.searchsorted(end, now[g.index], side="right")
        # purchases from one filing share the same months, so the number of filings decides how far an average can be trusted
        many = np.r_[0, np.cumsum(np.r_[True, end[1:] != end[:-1]])] if len(end) else np.zeros(1, int)
        n[g.index], dates[g.index], r[g.index] = k, many[k], tot[k] / np.maximum(k, 1) * many[k] / (many[k] + 5)
        today[who] = (len(end) if many[-1] >= MIN_DATES else 0, float(tot[-1] / max(len(end), 1) * many[-1] / (many[-1] + 5)))
    E["n"], E["rec"] = np.where(dates >= MIN_DATES, n, 0), r
    wide = E.groupby(["who", "filed"]).t.transform("nunique")
    E["strong"] = (E.n >= MIN_RECORD) & (E.rec >= STRONG) & (wide <= FOCUS)
    return today


def weight(rec):
    """1 for a record that just qualifies, up to 3 for the best."""
    return np.clip(rec / STRONG, 1, 3)


def clusters(E, need, window=WINDOW, unusual=2.0):
    """Days when at least `need` different people had traded a stock the same way within `window` days,
    and at least `unusual` times as many as is normal for that stock over the two years before."""
    out = []
    num = pd.to_datetime(E.filed).to_numpy().astype("datetime64[D]").astype(int)
    for (t, side), g in E.assign(d=num).groupby(["t", "side"], sort=False):
        if g.who.nunique() < need:
            continue
        d, who, idx = g.d.to_numpy(), g.who.to_numpy(), g.index.to_numpy()
        quiet = -1
        for k in np.flatnonzero(np.r_[d[1:] != d[:-1], True]):                              # the last row of each day
            if d[k] <= quiet:
                continue
            a = np.searchsorted(d, d[k] - window, side="right")
            people = set(who[a:k + 1])
            if len(people) < need:
                continue
            b = np.searchsorted(d, d[k] - window - 730, side="right")
            usual = len(set(zip(who[b:a], (d[b:a] - d[k]) // window))) / (730 / window)
            if len(people) >= unusual * usual:
                out.append((t, side, d[k], idx[a:k + 1]))
                quiet = d[k] + window
    return [(t, s, str(np.datetime64(int(d), "D")), i) for t, s, d, i in out]


def quiet_first(E, years=2):
    """First purchase after at least `years` without one, by people whose earlier trades are on file."""
    b = E[E.side == "buy"].drop_duplicates(["who", "filed"])
    prev = b.groupby("who").filed.shift()
    away = (pd.to_datetime(b.filed) - pd.to_datetime(prev)).dt.days
    k = b[["who", "filed"]].assign(away=away)[away >= years * 365]
    return E[E.side == "buy"].merge(k, on=["who", "filed"])


def oversized(E, times, least, prior):
    """Purchases at least `times` a person's typical earlier purchase."""
    b = E[(E.side == "buy") & (E.amt > 0)].copy()
    b["usual"] = b.groupby("who").amt.transform(lambda x: x.expanding(prior).median().shift())
    b["times"] = b.amt / b.usual
    # a filing often holds many trades, so compare only with filings made earlier
    first = b.drop_duplicates(["who", "filed"]).set_index(["who", "filed"]).usual
    b["usual"] = first.reindex(pd.MultiIndex.from_frame(b[["who", "filed"]])).to_numpy()
    b["times"] = b.amt / b.usual
    return b[(b.times >= times) & (b.amt >= least)]


def seats(leg):
    """(member, committee, from, to): the saved past, then today's lists, which are remembered in state/ as they change."""
    h = pd.read_csv(STATIC / "committee_history.csv", dtype=str)
    path, today = STATE / "committees.csv", dt.date.today().isoformat()
    now = {(m, c) for m, x in leg.items() for c in x.get("seats", []) if c in OVERSEES}
    s = pd.read_csv(path, dtype=str) if path.exists() else h[h.to.isna()].copy()
    if now:
        s.loc[[x not in now and pd.isna(t) for x, t in zip(zip(s.member, s.committee), s.to)], "to"] = today
        known = {(m, c) for m, c, t in zip(s.member, s.committee, s.to) if pd.isna(t)}
        s = pd.concat([s, pd.DataFrame([(m, c, today, None) for m, c in sorted(now - known)], columns=["member", "committee", "from", "to"])])
        s.to_csv(path, index=False)
    return pd.concat([h[h.to.notna()], s]).fillna({"to": "9999"})


def conflicts(E, sector, leg, least=15_001):
    """Purchases in an industry that the buyer's committee oversees."""
    S = defaultdict(list)
    for m, c, a, b in seats(leg).itertuples(index=False):
        S["c-" + m].append((c, a, b))
    rows, why = [], []
    for r in E[(E.side == "buy") & E.who.str.startswith("c-") & (E.low >= least)].itertuples():
        sec = sector.get(r.t)
        hit = [c for c, a, b in S.get(r.who, []) if a <= r.traded < b and sec and set(sec) & OVERSEES[c]] if sec else []
        if hit:
            rows.append(r.Index)
            why.append(", ".join(NAMES[c] for c in hit))
    return E.loc[rows].assign(why=why)


def before_contract(E, awards, days=60):
    """Purchases made up to `days` before the company's largest federal contract in at least a year.
    `awards`: (ticker, day, dollars, agency, day it could be known)."""
    A = defaultdict(list)
    for a in sorted(awards, key=lambda a: a[1]):
        if not any(x[2] >= a[2] and (dt.date.fromisoformat(a[1]) - dt.date.fromisoformat(x[1])).days < 365 for x in A[a[0]][-60:]):
            A[a[0]].append(tuple(a))
    out = []
    for r in E[(E.side == "buy") & E.who.str.startswith(("c-", "e-")) & E.t.isin(A)].itertuples():
        d = dt.date.fromisoformat(r.traded)
        for t, day, usd, agency, known in A[r.t]:
            if 0 < (dt.date.fromisoformat(day) - d).days <= days:
                out.append((r.Index, max(known, r.filed), day, usd, agency))
                break
    x = E.loc[[o[0] for o in out]].copy()
    x["known"], x["award"], x["usd"], x["agency"] = [[o[k] for o in out] for k in (1, 2, 3, 4)]
    return x


# ---- the report card

def normal(z):
    return 0.5 * math.erfc(-z / math.sqrt(2))


def test(P, t, filed, side="buy"):
    """How stocks did against the S&P 500 after a signal. `luck` is the chance that pure luck would look at least this good, from the
    monthly results of holding every signal for six months (overlapping signals share the same market weeks, so they aren't counted as independent)."""
    u = pd.DataFrame(dict(t=list(t), f=list(filed))).drop_duplicates()
    i, j = P.place(u.t, u.f)
    ok = i >= 0
    out = dict(n=int(ok.sum()), all=len(u), first=str(u.f[ok].min()) if ok.any() else None)
    for name, hold in (("m3", 63), ("m6", HALF), ("m12", 252)):
        g = P.gap(i[ok], j[ok], hold)
        g = g[np.isfinite(g)]
        out[name] = 100 * float(np.mean(g)) if len(g) >= 10 else None
        if name == "m6" and len(g):
            out["mid"] = 100 * float(np.median(g))
            out["done"], out["win"] = len(g), 100 * float(np.mean(g > 0 if side == "buy" else g < 0))
    a, spy = P.m.a, P.m.spy
    total, held = np.zeros(len(P.days)), np.zeros(len(P.days))
    for x, y in zip(i[ok], j[ok]):
        e = min(x + HALF, P.m.last[y])
        if e > x:
            r = a[x + 1:e + 1, y] / a[x:e, y] - 1
            r = np.where(np.isfinite(r), r, 0)
            total[x + 1:e + 1] += r
            held[x + 1:e + 1] += 1
    live = held > 0
    if live.sum() < 252:
        return out
    d = pd.DataFrame(dict(a=np.where(live, total / np.maximum(held, 1), 0), b=np.r_[0, spy[1:] / spy[:-1] - 1]), index=P.m.days)[live]
    mth = (1 + d).groupby(d.index.to_period("M")).prod() - 1
    x = (mth.a - mth.b).to_numpy() * (1 if side == "buy" else -1)
    out["luck"] = 100 * (1 - normal(x.mean() / (x.std(ddof=1) / math.sqrt(len(x))))) if x.std() > 0 else None
    out["months"], half = len(x), len(x) // 2
    out["both"] = bool(x[:half].mean() > 0 and x[half:].mean() > 0)
    return out


def verdict(r, tests):
    if r.get("done", 0) < 30 or r.get("luck") is None or r["months"] < 24:
        return "early"                                        # too few to judge
    if r["luck"] < 5 / tests and r["both"]:
        return "good"                                         # would stand out even after testing this many signals
    if abs(r["m6"]) < 0.5:
        return "even"
    if r["luck"] < 50 and r["m6"] * (1 if r["side"] == "buy" else -1) > 0:
        return "maybe"
    return "bad"


# ---- putting it together

def people_names(leg, admin, funds, names):
    out = {"c-" + p: x["name"] for p, x in leg.items()}
    out |= {"e-" + p: x["name"] for p, x in admin[1].items()} if admin else {}
    return out | {"f-" + p: n for p, n in names.items()}


def build(m, congress, leg, admin, funds, fund_names, insiders=None, awards=(), today=None, posts=None):
    """Returns (alerts of the past 120 days, report card, track records, ticker sectors)."""
    P, sector = Paths(m), sectors()
    today = today or dt.date.today().isoformat()
    since = (dt.date.fromisoformat(today) - dt.timedelta(days=120)).isoformat()
    who = people_names(leg, admin, funds, fund_names)
    E = events(congress, leg, admin, funds)
    record = records(E, P)
    began = P.days[0]
    E = E[(E.filed <= today)]
    late = E[E.filed >= began]
    card, alerts = [], []

    def person(r):
        return dict(id=r.who, n=who.get(r.who, r.who), amt=None if r.grp == "fund" else r.amt, w=100 * r.amt if r.grp == "fund" else None, act=r.act or None, f=r.filed, d=r.traded,
                    rec=100 * r.rec if r.n >= MIN_RECORD else None, k=int(r.n))

    def add(key, name, about, t, filed, side="buy", base=None):
        x = test(P, t, filed, side)
        card.append(dict(key=key, name=name, about=about, side=side, base=base, **x))

    def alert(kind, t, side, date, title, people, strength, why="", url=None):
        if date >= since:
            alerts.append(dict(id=hashlib.sha1(f"{kind}|{t}|{side}|{date}|{people[0]['id'] if len(people) == 1 else ''}".encode()).hexdigest()[:12], kind=kind, t=t, side=side, date=date, title=title, who=people, s=round(float(strength), 1), why=why, url=url))

    # what everyone does, as the yardstick
    gov, fund = late[late.grp == "gov"], late[late.grp == "fund"]
    b = gov[gov.side == "buy"]
    add("gov", "Any purchase by Congress or the administration", f"The yardstick for the signals below: every stock purchase made public within {STALE} days.", b.t, b.filed)
    b = fund[fund.side == "buy"]
    add("fund", "Any large purchase by a tracked fund manager", "The yardstick for managers: a new holding, or one raised by half or more, worth at least 1% of the portfolio.", b.t, b.filed)

    # 1. people with strong records doing the same thing
    strong = E[E.strong]
    b = strong[(strong.side == "buy") & (strong.filed >= began)]
    add("strong", "One person with a strong record buys", f"Their earlier purchases averaged at least a point ahead of the S&P 500 over six months, across {MIN_RECORD} or more, and they traded no more than {FOCUS} stocks in that filing.", b.t, b.filed)
    found = {"buy": [], "sell": []}
    for t, side, date, idx in clusters(strong, 3):
        found[side].append((t, date))
        if date >= since:
            g = strong.loc[idx].drop_duplicates("who", keep="last").sort_values("rec", ascending=False)
            kinds = {"gov": "from Congress or the administration", "fund": "fund managers"}
            mix = " and ".join(f"{n} {kinds[k]}" for k, n in g.grp.value_counts().items())
            alert("heavy", t, side, date, f"{len(g)} strong performers {'bought' if side == 'buy' else 'sold'} within {WINDOW} days", [person(r) for r in g.itertuples()], weight(g.rec).sum(), mix)
    for side, verb in (("buy", "buy"), ("sell", "sell")):
        x = [f for f in found[side] if f[1] >= began]
        add("heavy" if side == "buy" else "heavysell", f"Heavy hitters {verb} together", f"Three or more people with strong records {verb} the same stock within {WINDOW} days, at least twice as many as is normal for that stock.", [f[0] for f in x], [f[1] for f in x], side, "strong")
    x = [f for f in clusters(E, 3) if f[1] == "buy" and f[2] >= began]
    add("crowd", "Anyone buys together", "The same rule without looking at track records. If this does as well as the line above, the records add nothing.", [f[0] for f in x], [f[2] for f in x])

    # 2. different groups at once
    ins = None
    if insiders is not None and len(insiders):
        ins = insiders[(insiders.side == "buy") & insiders.ticker.notna() & (insiders.value >= 25_000)].sort_values("filed").reset_index(drop=True)
        ins = pd.DataFrame(dict(who="i-" + ins.who_cik, grp="ins", t=ins.ticker, side="buy", filed=ins.filed, traded=ins.traded, first=ins.traded, amt=ins.value, low=ins.value, url=ins.url, act="", n=0, rec=0.0, name=ins.who, role=ins.role.fillna(""), shares=ins.shares, price=ins.price))
        # a fund, its manager and its directors each report the same purchase, which is one purchase
        apart = ins.drop_duplicates(["t", "traded", "shares", "price"]).reset_index(drop=True)
    both = pd.concat([E[E.side == "buy"], apart]).sort_values("filed").reset_index(drop=True) if ins is not None else E[E.side == "buy"].reset_index(drop=True)
    if ins is not None:
        from .build import nice
        who |= dict(zip(ins.who, ins.name.map(nice)))
    x = []
    for t, side, date, idx in clusters(both, 4, unusual=1.5):
        g = both.loc[idx].drop_duplicates("who", keep="last")
        c = g.grp.value_counts()
        if sum(c.get(k, 0) >= 2 for k in ("gov", "fund", "ins")) >= 2:
            x.append((t, date))
            words = dict(gov="in Congress or the administration", fund="fund managers", ins="company insiders")
            alert("groups", t, "buy", date, "Several groups are buying", [person(r) for r in g.sort_values("rec", ascending=False).itertuples()], len(g), ", ".join(f"{n} {words[k]}" for k, n in c.items()))
    add("groups", "Several groups buy at once", f"At least two people from each of two groups (government, fund managers, company insiders) buy within {WINDOW} days.", [f[0] for f in x if f[1] >= began], [f[1] for f in x if f[1] >= began])

    # 3. unusual for that person
    big = pd.concat([oversized(E[E.grp == "gov"], 8, 50_000, 20), oversized(E[(E.grp == "fund") & (E.act == "new")], 3, .08, 8)])
    for r in big[big.filed >= since].sort_values("times", ascending=False).groupby(["who", "filed"]).head(3).itertuples():
        size = f"about ${r.amt:,.0f}" if r.grp == "gov" else f"{100 * r.amt:.0f}% of the portfolio"
        alert("size", r.t, "buy", r.filed, f"A purchase {r.times:.0f} times their normal size", [person(r)], r.times, f"Bought {size}", r.url)
    b = big[big.filed >= began]
    add("size", "A purchase far above their normal size", "Congress and the administration: at least 8 times their typical purchase and $50,000. Managers: a new holding at least 3 times their usual starting size and 8% of the portfolio.", b.t, b.filed)
    first = quiet_first(E[E.grp == "gov"])
    first = first[first.low >= 1_001]
    for r in first[first.filed >= since].itertuples():
        alert("first", r.t, "buy", r.filed, f"First purchase in {r.away / 365.25:.0f} years", [person(r)], r.away / 365.25, "", r.url)
    b = first[first.filed >= began]
    add("first", "First purchase in two years or more", "Someone in Congress or the administration who had stopped buying stocks starts again.", b.t, b.filed)

    # 4. possible conflicts
    x = conflicts(E, sector, leg)
    recent = x[x.filed >= since]
    for (w, filed, why), g in recent.groupby(["who", "filed", "why"], sort=False):
        for r in g.sort_values("amt", ascending=False).head(3).itertuples():
            alert("committee", r.t, "buy", r.filed, f"Bought a company their committee oversees ({r.why})", [person(r)], r.amt / 1e5, " / ".join(k for k in sector.get(r.t, ()) if k), r.url)
    b = x[x.filed >= began]
    add("committee", "A committee member buys what they oversee", "Purchases above $15,000 in an industry the member's committee writes the rules for. An overlap alone isn't wrongdoing.", b.t, b.filed)
    if awards:
        x = before_contract(E, awards)
        for (t, award, usd, agency), g in x[x.known >= since].groupby(["t", "award", "usd", "agency"], sort=False):
            few = g.sort_values("traded").drop_duplicates("who", keep="last")
            alert("contract", t, "buy", g.known.max(), "Bought before the company's largest federal contract in a year", [person(r) for r in few.itertuples()], usd / 1e8,
                  f"${usd / 1e6:,.0f} million from the {agency} on {award}, bought " + (f"{g.traded.min()} to " if g.traded.min() != g.traded.max() else "") + g.traded.max())
        b = x[x.known >= began]
        add("contract", "Bought shortly before a big contract", "Up to 60 days before the company's largest federal contract in a year. Tested from the day both facts were public. The timing alone doesn't show that anyone knew.", b.t, b.known)

    # the President's posts: his own words only, one a day for each company
    if posts is not None and len(posts):
        x = posts[(posts["where"] == "own") & (posts.day <= today)].sort_values(["day", "clock"]).drop_duplicates(["t", "day"])
        b = x[x.day >= began]
        add("post", "Trump names a company in a post", "Any listed company named in his own words on Truth Social, whatever he says about it.", b.t, b.day)
        own = x[x.bought.notna() & (x.tone >= 0)]
        # no alert for this one: his accounts trade so much that posts on random days overlap with purchases just as often
        b = own[own.day >= began].assign(known=lambda z: [max(d, g["filed"]) for d, g in zip(z.day, z.bought)])
        add("posts", "Trump posts about a company he had bought", "His accounts bought it in the 90 days before, and the post doesn't sound critical. Tested from the day both were public.", b.t, b.known, base="post")

    # 5. company insiders
    if ins is not None:
        begin = max(began, (dt.date.fromisoformat(ins.filed.min()) + dt.timedelta(days=60)).isoformat())
        add("insider", "Any insider purchase", "The yardstick for insiders: open-market purchases of $25,000 or more.", ins.t, ins.filed)
        x = [f for f in clusters(apart, 3, 30, 0) if f[2] >= begin]
        for t, side, date, idx in x:
            g = apart.loc[idx].drop_duplicates("who", keep="last").sort_values("amt", ascending=False)
            alert("insiders", t, "buy", date, f"{len(g)} insiders bought within 30 days", [person(r) for r in g.itertuples()], len(g), f"${g.amt.sum():,.0f} in total")
        add("insiders", "Insiders buy together", "Three or more insiders of one company buy within 30 days, $25,000 or more each.", [f[0] for f in x], [f[2] for f in x], base="insider")
        b = ins[ins.role.str.contains(r"chief exec|chief fin|\bceo\b|\bcfo\b", case=False, regex=True) & (ins.amt >= 100_000)]
        add("chief", "A chief executive or finance chief buys", "Open-market purchases of $100,000 or more.", b.t, b.filed, base="insider")
        for r in b[b.filed >= since].sort_values("amt").drop_duplicates(["who", "t"], keep="last").itertuples():
            if r.amt >= 500_000:
                alert("chief", r.t, "buy", r.filed, f"{r.role.split(',')[0][:40]} bought ${r.amt:,.0f}", [person(r)], r.amt / 1e6, "", r.url)
    tests = len(card)
    for r in card:
        r["verdict"] = verdict(r, tests)
    alerts.sort(key=lambda a: (a["date"], a["s"]), reverse=True)
    print("signals:", len(alerts), "alerts in 120 days;", ", ".join(f"{r['key']} {r['n']} {r['m6'] if r['m6'] is None else round(r['m6'], 1)} {r['verdict']}" for r in card))
    return alerts, card, record, sector
