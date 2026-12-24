"""Turn the collected tables into the small JSON files the website reads."""
import datetime as dt, json, math, re, shutil, zlib
from collections import defaultdict
import numpy as np, pandas as pd
from . import posts as truths, signals
from .companies import topics
from .common import OUT

SHARDS = 400                    # a page opens one small file; ai.FILES has to be a multiple of this
SITE = "https://andresgiven.github.io/trade-tracker/"
DAY = lambda n: (dt.date.today() - dt.timedelta(days=n)).isoformat()


def shard(key):
    return zlib.crc32(key.encode()) % SHARDS


def tidy(x):
    """NaN to null, and no needless digits."""
    if isinstance(x, dict):
        return {k: tidy(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [tidy(v) for v in x]
    if isinstance(x, (float, np.floating)):
        return None if not math.isfinite(x) else int(x) if x == int(x) else float(f"{x:.5g}")
    if isinstance(x, np.integer):
        return int(x)
    if isinstance(x, np.bool_):
        return bool(x)
    return None if x is pd.NaT or x is pd.NA else x


def write(name, data):
    p = OUT / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(tidy(data), separators=(",", ":"), ensure_ascii=False, allow_nan=False))


KEEP = {"LLC", "LP", "LTD", "ETF", "USA", "US", "II", "III", "IV", "ADR", "SPDR", "IBM", "AI", "AG", "SA", "NV", "PLC", "REIT", "UK", "AB", "GQG", "JPM", "AMD", "MSCI", "DRAM", "ETFS", "FTSE", "UBS", "BMO", "RBC", "TD", "CI", "HSBC", "ING", "PNC", "AMG", "LLP", "NA", "AQR"}


def nice(s):
    """Filers shout their names in capitals."""
    s = re.sub(r"\s*/[A-Z]{2,3}/?\s*$", "", str(s or "")).strip()
    if s.upper() != s or len(s) < 5:
        return s
    return " ".join(w if w.strip(".,&") in KEEP or re.fullmatch(r"([A-Z]\.)+|\W*|[^AEIOUY]{2,3}", w) and w not in ("MR", "DR", "CO", "LTD", "ST") else w.capitalize() for w in s.split()).replace("Mc ", "Mc")


class Market:
    """Growth of a stock and of the S&P 500 (SPY, dividends included) between two dates."""
    def __init__(self, adj):
        real = np.isfinite(adj.to_numpy("float64"))                    # filled gaps are not closes, so nothing is measured to one
        self.p = adj.ffill(limit=7)
        self.days = self.p.index
        self.a = self.p.to_numpy("float64")
        self.col = {t: i for i, t in enumerate(self.p.columns)}
        self.spy = self.a[:, self.col["SPY"]]
        self.last = np.array([np.flatnonzero(real[:, j])[-1] for j in range(real.shape[1])])
        self.first = np.array([np.flatnonzero(real[:, j])[0] for j in range(real.shape[1])])

    def entry(self, filed):
        """First trading day after the filing."""
        return self.days.searchsorted(pd.Timestamp(filed), side="right")

    def since(self, t, filed):
        """(stock return, S&P 500 return) from the first close after `filed` until now, or None."""
        j = self.col.get(t)
        i = self.entry(filed)
        if j is None or i >= len(self.days) or i < self.first[j] or not self.a[i, j] > 0:
            return None
        e = self.last[j]
        return (self.a[e, j] / self.a[i, j] - 1, self.spy[e] / self.spy[i] - 1) if e > i else None

    def change(self, t, days):
        j = self.col.get(t)
        if j is None or self.last[j] < len(self.days) - 8:
            return None
        i = self.days.searchsorted(self.days[self.last[j]] - pd.Timedelta(days=days))
        return self.a[self.last[j], j] / self.a[i, j] - 1 if i > self.first[j] or days < 9 else None

    def copy(self, buys, sells):
        """Copy a person's trades: $1 per disclosed purchase at the next close, sold when they first disclose selling it.
        Returns daily returns of the copy (NaN when nothing is held)."""
        out = defaultdict(list)
        for t, f in sells:
            out[t].append(self.entry(f))
        for t in out:
            out[t].sort()
        lots = []
        for t, f in buys:
            j, i = self.col.get(t), self.entry(f)
            if j is None or i >= len(self.days) or i < self.first[j] or not self.a[i, j] > 0 or pd.Timestamp(f) < self.days[0]:
                continue
            end = next((s for s in out.get(t, []) if s > i), len(self.days))
            lots.append((j, i, min(end, self.last[j])))
        if not lots:
            return None
        cols = sorted({l[0] for l in lots})
        at = {j: k for k, j in enumerate(cols)}
        units = np.zeros((len(self.days) + 1, len(cols)))
        for j, i, e in lots:
            units[i, at[j]] += 1 / self.a[i, j]
            units[max(e, i), at[j]] -= 1 / self.a[i, j]
        units = np.cumsum(units, 0)[:-1]
        units[np.abs(units) < 1e-12] = 0
        px = np.nan_to_num(self.a[:, cols])
        base = (units[:-1] * px[:-1]).sum(1)
        now = (units[:-1] * px[1:]).sum(1)
        r = np.full(len(self.days), np.nan)
        ok = base > 0
        r[1:][ok] = now[ok] / base[ok] - 1
        return r

    def score(self, r, years):
        """Yearly return of a copy and of the S&P 500 over the days it was invested."""
        i = self.days.searchsorted(self.days[-1] - pd.Timedelta(days=int(365.25 * years)))
        x, s = r[i:], np.r_[np.nan, self.spy[1:] / self.spy[:-1] - 1][i:]
        ok = np.isfinite(x) & np.isfinite(s)
        if ok.sum() < 252 * years * 0.8:
            return None
        k = 252 / ok.sum() if years > 1 else 1
        return (np.prod(1 + x[ok]) ** k - 1) * 100, (np.prod(1 + s[ok]) ** k - 1) * 100


def trades_summary(m, rows):
    """How purchases filed in the past year did against the S&P 500: count, average gap in points, share ahead."""
    g = [a - b for r in rows if r["side"] == "buy" and r["filed"] >= DAY(365) and r["ticker"] for a, b in [m.since(r["ticker"], r["filed"]) or (None, None)] if a is not None]
    return dict(n1=len(g), avg1=100 * float(np.mean(g)) if g else None, win1=100 * float(np.mean([x > 0 for x in g])) if g else None)


def together(rows):
    """One line per stock, direction and filing: the President's reports repeat a stock once for each account and day."""
    out = {}
    for r in rows:
        x = out.setdefault((r["filed"], r["ticker"], r["side"], r["code"] == "OP"), dict(r, low=0, high=0, n=0))
        x["low"] += r["low"] or 0
        x["high"] += r["high"] or r["low"] or 0
        x["n"] += 1
        x["traded"] = max(x["traded"], r["traded"])
    return list(out.values())


def build(congress, leg, scans, funds, prices, insiders=None, stakes=None, extra=None, sources=(), admin=None, awards=(), old_insiders=None, posts=None, named=None):
    adj, last, names = prices[:3]
    m = Market(adj)
    if OUT.exists():
        shutil.rmtree(OUT)
    people, feed = [], []
    detail, stock = defaultdict(dict), defaultdict(lambda: defaultdict(list))
    extra = extra or {}

    # ---- Congress, the President and senior officials
    congress = congress.astype(object).where(congress.notna(), None)
    if admin:
        admin = (admin[0].astype(object).where(admin[0].notna(), None), admin[1])
    groups = [("congress", "c-", leg, x) for x in congress.groupby("pid", sort=False)] + ([("executive", "e-", admin[1], x) for x in admin[0].groupby("pid", sort=False)] if admin else [])
    for kind, prefix, who_is, (pid, g) in groups:
        L = who_is.get(pid)
        if not L:
            continue
        rows = g.to_dict("records")
        key = prefix + pid
        name = L["name"]
        real = [r for r in (rows if kind == "congress" else together(rows)) if r["ticker"] and r["code"] not in ("OP", "Stock Option")]
        ret = m.copy([(r["ticker"], r["filed"]) for r in real if r["side"] == "buy"], [(r["ticker"], r["filed"]) for r in real if r["side"] == "sell"])
        tested = sum(r["side"] == "buy" and r["ticker"] in m.col and r["filed"] >= DAY(5 * 365) for r in real)
        sc = {y: m.score(ret, y) for y in (1, 3, 5)} if ret is not None and tested >= 10 else {}      # too few purchases say nothing
        gap = {y: v[0] - v[1] for y, v in sc.items() if v}
        recent = [r for r in rows if r["filed"] >= DAY(365)]
        late = [r for r in recent if (r["late"] if kind == "executive" else (pd.Timestamp(r["filed"]) - pd.Timestamp(r["traded"])).days > 45)]
        p = dict(id=key, k=kind, n=name, sub=(L["title"] if kind == "executive" else f"{L['party']}, {L['state']}, {L['chamber']}") + ("" if L["serving"] else " (former)"), party=L["party"], state=L["state"],
                 chamber=L["chamber"], on=L["serving"], last=rows[-1]["filed"], cnt=len(recent), gap1=gap.get(1), gap3=gap.get(3), gap5=gap.get(5),
                 vol=sum((r["low"] or 0) + (r["high"] or r["low"] or 0) for r in recent) / 2, late=len(late), com=L["committees"], **trades_summary(m, real))
        people.append(p)
        curve = None
        if ret is not None and np.isfinite(ret).sum() > 60:
            s = int(np.flatnonzero(np.isfinite(ret))[0])
            a = np.cumprod(1 + np.nan_to_num(ret[s:]))
            b = m.spy[s:] / m.spy[max(s - 1, 0)]
            pick = np.r_[np.arange(0, len(a), 10), len(a) - 1]
            curve = dict(d=[str(m.days[s + i].date()) for i in pick], a=[100 * a[i] for i in pick], b=[100 * b[i] for i in pick])
        top = defaultdict(lambda: ["", 0, 0, ""])               # per stock over two years: name, bought, sold, last filed
        for r in rows if len(rows) > 3000 else ():              # the page only gets the latest 3,000 trades, so add these up here
            if r["ticker"] and r["filed"] >= DAY(730) and r["side"] in ("buy", "sell"):
                x = top[r["ticker"]]
                x[0], x[3] = (r["asset"] or "")[:90], r["filed"]
                x[1 if r["side"] == "buy" else 2] += ((r["low"] or 0) + (r["high"] or r["low"] or 0)) / 2
        top = sorted(([t, *x] for t, x in top.items()), key=lambda x: -x[2] - x[3])[:200]
        detail[shard(key)][key] = dict(top=top, curve=curve, score={y: v for y, v in sc.items() if v}, wrong=L.get("wrong", 0), scans=[s["url"] for s in scans if kind == "congress" and s["pid"] == pid],
            trades=[[r["filed"], r["traded"], r["ticker"], r["asset"][:90] if r["asset"] else "", r["side"], r["low"], r["high"], r["owner"], r["url"], r["code"]] for r in reversed(rows)][:3000], total=len(rows))
        if kind == "executive":
            other = defaultdict(list)
            for r in rows:
                if not r["ticker"] and r["filed"] >= DAY(120):
                    other[r["filed"], r["side"], r["url"]].append(r)
            for (filed, side, url), x in other.items():         # bonds, funds and private holdings: one line per report
                text = x[0]["asset"][:90] if len(x) == 1 else f"{len(x):,} bonds, funds and other holdings without a stock ticker"
                feed.append([filed, max(r["traded"] for r in x), key, name, kind, None, text, side, sum(r["low"] or 0 for r in x), sum(r["high"] or r["low"] or 0 for r in x), url, p["sub"]])
            rows = [r for r in together(rows) if r["ticker"]]
        for r in rows:
            many = f" ({r['n']} trades)" if r.get("n", 1) > 1 else ""
            if r["ticker"] and r["filed"] >= DAY(3 * 365):
                stock[r["ticker"]][kind].append([r["filed"], key, name, r["side"], r["low"], r["high"], r["url"], L["party"] or L.get("title"), r.get("n", 1)])
            if r["filed"] >= DAY(120):
                feed.append([r["filed"], r["traded"], key, name, kind, r["ticker"], (r["asset"][:90] if r["asset"] else "") + many, r["side"], r["low"], r["high"], r["url"], p["sub"]])
    for s in scans:
        feed.append([s["filed"], None, "c-" + s["pid"], leg[s["pid"]]["name"], "congress", None, "Scanned report, not readable yet. Open the document.", "scan", None, None, s["url"], ""])

    # ---- fund managers
    tr, mg, hold = funds["tracked"], funds["managers"], funds["holdings"]
    label = {}
    for r in mg.itertuples():
        label[r.cik] = tr.loc[r.cik, "name"] if r.cik in tr.index and tr.loc[r.cik, "famous"] else nice(r.name)
    opts = {k: g for k, g in funds["options"].groupby("m")}
    hold = hold.astype(object).where(hold.notna(), None)
    books = {k: g.to_dict("records") for k, g in hold.groupby("m", sort=False)}
    for r in mg.itertuples():
        key, b = "f-" + r.cik, books.get(r.cik, [])
        T = tr.loc[r.cik] if r.cik in tr.index else None
        url = f"https://www.sec.gov/Archives/edgar/data/{int(r.cik)}/{r.acc.replace('-', '')}/"
        got = [(h["w"], x) for h in b if h["v"] and h["t"] for x in [m.since(h["t"], r.filed)] if x]
        w = sum(a for a, _ in got)
        since = 100 * sum(a * (x[0] - x[1]) for a, x in got) / w if w > .5 else None
        p = dict(id=key, k="fund", n=label[r.cik], sub=nice(r.name) if label[r.cik] != nice(r.name) else "", last=r.filed, q=r.q, val=r.total, cnt=r.n, new=r.news, out=r.exits, top5=100 * r.top5 if r.top5 else None,
                 turn=100 * min(r.buys, r.sells) / r.total if r.total and r.buys is not None else None, since=since, bad=bool(r.bad),
                 star=bool(T is not None and T.famous), tr=T is not None, gapL=T.gap if T is not None else None, yrs=T.years if T is not None else None,
                 pc=T.pick_claude if T is not None else None, pg=T.pick_gpt if T is not None else None)
        people.append(p)
        detail[shard(key)][key] = dict(url=url, trades=[[h["t"], nice(h["nm"]), h["sh"], h["v"], 100 * h["w"], 100 * h["pw"], h["act"], 100 * h["dsh"] if h["dsh"] is not None else None, h["flow"]] for h in b],
            opts=[[o.t, nice(o.nm), o.pc, o.v] for o in opts[r.cik].head(40).itertuples()] if r.cik in opts else [])
        if T is not None and r.filed >= DAY(120):
            top = sorted((h for h in b if h["act"] in ("new", "add")), key=lambda h: -h["flow"])[:3]
            sold = sorted((h for h in b if h["act"] in ("exit", "cut")), key=lambda h: h["flow"])[:3]
            text = f"Report for the quarter ending {r.q}" + (". Biggest buys: " + ", ".join(h["t"] or nice(h["nm"]) for h in top) if top else "") + (". Biggest sales: " + ", ".join(h["t"] or nice(h["nm"]) for h in sold) if sold else "")
            feed.append([r.filed, r.q, key, label[r.cik], "fund", None, text, "report", r.total, None, url, p["sub"]])
    who = funds["holders"]
    who = who.astype(object).where(who.notna(), None)
    for r in who.itertuples():
        stock[r.t]["funds"].append(["f-" + r.m, label[r.m], r.v, 100 * r.w, r.act, 100 * r.dsh if r.dsh is not None else None, r.flow, int(r.m in tr.index)])

    # ---- the President's posts and the companies in them
    if posts is not None and named is not None:
        look = truths.own_trades(admin) if admin else lambda t, day: (None, None)
        got = [look(t, d) for t, d in zip(named.t, named.day)]
        named = named.assign(bought=pd.Series([g[0] for g in got], index=named.index, dtype=object), sold=pd.Series([g[1] for g in got], index=named.index, dtype=object))
        said = []
        for r in named.itertuples():
            said.append([r.id, r.day, r.clock, r.t, r.where, r.tone, r.bit, r.page, r.removed if isinstance(r.removed, str) else None, truths.moves(m, r.t, r.day, r.clock), r.bought, r.sold])
            stock[r.t]["posts"].append([r.day, *said[-1]])
            if r.where == "own" and r.day >= DAY(120):
                feed.append([r.day, None, "e-" + truths.TRUMP, "Donald J. Trump", "post", r.t, r.bit, "posted about", None, None, "https://truthsocial.com/@realDonaldTrump/" + r.id, ""])
        his = admin[0][admin[0].pid == truths.TRUMP] if admin else ()
        overlap = truths.by_chance(named, look, his.traded.min(), his.traded.max()) if len(his) else None
        by_post = named.groupby("id").t.apply(list).to_dict()
        years = defaultdict(list)
        for r in posts.astype(object).where(posts.notna(), None).itertuples():
            full = "\n".join(x for x in (r.text, r.quoted) if x)
            years[r.day[:4]].append([r.id, r.day, r.clock, r.kind, r.text, r.quoted, r.whose, r.page, r.removed, float(r.likes) if r.likes else None, by_post.get(r.id, []), topics(full), r.media_text[:3000], int(bool(r.media)), truths.moves(m, "SPY", r.day, r.clock)[0]])
        for y, rows in years.items():
            write(f"posts/{y}.json", rows)
        write("posts.json", dict(named=said, overlap=overlap, years=sorted(years, reverse=True), count=len(posts), month=int((posts.day >= DAY(30)).sum()), removed=int(posts.removed.notna().sum()), first=posts.day.min(), read=int((posts.media_text != "").sum())))

    # ---- alerts, and how each kind of alert has done
    hints, card, record, sector = [], [], {}, {}
    try:
        hints, card, record, sector = signals.build(m, congress, leg, admin, funds, label, old_insiders if old_insiders is not None else insiders, awards, posts=named if posts is not None else None)
    except Exception as e:                                       # the rest of the site doesn't depend on it
        print("signals failed:", repr(e))
        sources = [*sources, dict(name="Alerts and report card", url="#alerts", newest=None, ok=False, rows=0)]
    for p in people:
        if p["id"] in record and record[p["id"]][0] >= signals.MIN_RECORD:
            p["rn"], p["rec"] = record[p["id"]][0], 100 * record[p["id"]][1]
    for h in hints:
        stock[h["t"]]["alerts"].append([h["date"], h["kind"], h["side"], h["title"], h["why"], [[x["id"], x["n"]] for x in h["who"][:12]]])
        if h["kind"] in ("heavy", "groups"):
            feed.append([h["date"], None, "t:" + h["t"], h["title"], "signal", h["t"], ", ".join(x["n"] for x in h["who"][:4]) + (f" and {len(h['who']) - 4} more" if len(h["who"]) > 4 else ""), h["side"], None, None, None, h["why"]])

    # ---- company insiders
    roles = {}
    if insiders is not None and len(insiders):
        ins = insiders.astype(object).where(insiders.notna(), None).sort_values("filed")
        for cik, g in ins[ins.filed >= DAY(370)].groupby("who_cik", sort=False):
            rows, key = g.to_dict("records"), "i-" + cik
            z = rows[-1]
            people.append(dict(id=key, k="insider", n=nice(z["who"]), sub=f"{z['role']}, {nice(z['company'])}"[:90], t=z["ticker"], last=z["filed"], cnt=len(rows), vol=sum(r["value"] or 0 for r in rows if r["side"] == "buy"),
                               sold=sum(r["value"] or 0 for r in rows if r["side"] == "sell"), **trades_summary(m, rows)))
            detail[shard(key)][key] = dict(trades=[[r["filed"], r["traded"], r["ticker"], nice(r["company"]), r["side"], r["value"], r["shares"], r["price"], r["url"], r["role"], int(bool(r["plan"])), r["after"]] for r in reversed(rows)][:500])
        for r in ins[ins.filed >= DAY(370)].itertuples():
            if r.ticker:
                stock[r.ticker]["insiders"].append([r.filed, "i-" + r.who_cik, nice(r.who), r.role, r.side, r.value, r.price, r.url, int(bool(r.plan))])
            if r.filed >= DAY(30) and (r.value or 0) >= (10_000 if r.side == "buy" else 250_000):
                feed.append([r.filed, r.traded, "i-" + r.who_cik, nice(r.who), "insider", r.ticker, nice(r.company), r.side, r.value, None, r.url, r.role])

    # ---- stakes above 5%
    if stakes is not None and len(stakes):
        st = stakes.astype(object).where(stakes.notna(), None).sort_values("filed")
        for cik, g in st.groupby("who_cik", sort=False):
            rows, key = g.to_dict("records"), "a-" + cik
            z = rows[-1]
            people.append(dict(id=key, k="activist", n=nice(z["who"]), sub=nice(z["company"]) if len({r["co_cik"] for r in rows}) == 1 else f"{len({r['co_cik'] for r in rows})} companies", last=z["filed"], cnt=len(rows), act13d=sum(r["form"].startswith("SCHEDULE 13D") for r in rows)))
            detail[shard(key)][key] = dict(trades=[[r["filed"], r["traded"], r["ticker"], nice(r["company"]), r["form"], r["pct"], r["shares"], r["url"]] for r in reversed(rows)][:500])
        for r in st.itertuples():
            if r.ticker:
                stock[r.ticker]["stakes"].append([r.filed, "a-" + r.who_cik, nice(r.who), r.form, r.pct, r.url])
            if r.filed >= DAY(90) and (r.form.startswith("SCHEDULE 13D") or r.filed >= DAY(14)):
                feed.append([r.filed, r.traded, "a-" + r.who_cik, nice(r.who), "activist", r.ticker, nice(r.company), r.form.replace("SCHEDULE ", ""), r.pct, None, r.url, ""])

    # ---- one row per stock, for the screener and the signals
    S = funds["stocks"].astype(object).where(funds["stocks"].notna(), None).set_index("t").to_dict("index")
    table = []
    for t in sorted(set(stock) | {t for t, r in S.items() if r["holders"] >= 25}):
        if t not in last and t not in S:
            continue
        x, f = stock.get(t, {}), S.get(t, {})
        c90 = [r for r in x.get("congress", []) if r[0] >= DAY(90)]
        e90 = [r for r in x.get("executive", []) if r[0] >= DAY(90) and r[3] in ("buy", "sell")]
        net = sum((1 if r[3] == "buy" else -1) * (r[4] + r[5]) / 2 for r in e90)
        i90 = list({(r[4], r[5], r[6]) if r[5] else i: r for i, r in enumerate(x.get("insiders", [])) if r[0] >= DAY(90)}.values())     # one purchase reported by several related people counts once
        i30 = {r[1] for r in i90 if r[4] == "buy" and r[0] >= DAY(30) and (r[5] or 0) >= 5000}
        boss = [r for r in i90 if r[4] == "buy" and re.search(r"chief exec|chief fin|\bceo\b|\bcfo\b|president", r[3] or "", re.I)]
        a = [r for r in x.get("stakes", []) if r[0] >= DAY(365)]
        double = sum(1 for r in x.get("funds", []) if r[7] and r[4] == "add" and (r[5] or 0) >= 50 and r[3] >= 3)
        row = dict(t=t, sec=(sector.get(t) or (None,))[0], n=nice(names.get(t) or f.get("nm") or t), p=last.get(t), d5=pct(m.change(t, 7)), m1=pct(m.change(t, 30)), m3=pct(m.change(t, 91)), y1=pct(m.change(t, 365)), hi=pct(from_high(m, t)),
                   cb=len({r[1] for r in c90 if r[3] == "buy"}), cs=len({r[1] for r in c90 if r[3] == "sell"}),
                   eb=len({r[1] for r in e90 if r[3] == "buy"}), es=len({r[1] for r in e90 if r[3] == "sell"}), en=net or None,
                   fh=f.get("holders", 0), fn=f.get("n_new", 0), fx=f.get("n_exit", 0), fv=f.get("val"), ff=f.get("flow"),
                   th=f.get("t_holders", 0), tn=f.get("t_new", 0), ta=f.get("t_add", 0), tc=f.get("t_cut", 0), tx=f.get("t_exit", 0), tf=f.get("t_flow"), dd=double,
                   ib=len({r[1] for r in i90 if r[4] == "buy"}), iv=sum(r[5] or 0 for r in i90 if r[4] == "buy"), isv=sum(r[5] or 0 for r in i90 if r[4] == "sell"), ic=len(i30), ceo=len({r[1] for r in boss}),
                   ad=len({r[1] for r in a if r[3].startswith("SCHEDULE 13D")}), **extra.get(t, {}))
        table.append(row)
    agreement(table)
    by = defaultdict(dict)
    row = {r["t"]: r for r in table}
    for t, r in row.items():
        x = stock.get(t, {})
        j = m.col.get(t)
        px = None
        if j is not None:
            s = m.p.iloc[:, j].dropna()
            s = s[s.index >= DAY(5 * 366)]
            if len(s) < 2:
                s = m.p.iloc[:, j].dropna()
            s = s.iloc[::-5].iloc[::-1]
            px = None if len(s) < 4 else [str(s.index[0].date()), str(s.index[-1].date()), [float(v) for v in s]]
        by[shard(t)][t] = dict(px=px, **{k: sorted(v, key=lambda r: r[0], reverse=True)[:400] if k != "funds" else sorted(v, key=lambda r: -r[2])[:120] for k, v in x.items()})
    for p in people:
        detail[shard(p["id"])][p["id"]]["r"] = p                   # the summary goes with the details, so that a page needs one file
    for t, r in row.items():
        by[shard(t)][t]["r"] = r
    for i in range(SHARDS):
        write(f"people/{i}.json", detail[i])
        write(f"stocks/{i}.json", by[i])
    kept = {r["t"] for r in table}
    feed.sort(key=lambda r: (r[0], r[1] or ""), reverse=True)
    write("signals.json", dict(alerts=[h | dict(who=h["who"][:12], more=max(0, len(h["who"]) - 12)) for h in hints], card=card, names={h["t"]: row[h["t"]]["n"] for h in hints if h["t"] in row}))
    alerts(feed)
    feed = [r for r in feed if r[4] not in ("signal", "post")]
    write("feed.json", feed)
    write("people.json", compact(people))
    for k in {p["k"] for p in people}:
        write(f"people-{k}.json", compact([p for p in people if p["k"] == k]))
    write("stocks.json", compact(table))
    backtest_files(m, congress, leg, admin)
    write("meta.json", dict(built=dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"), quarter=funds["quarter"], sources=list(sources), priced=str(m.days[-1].date()), shards=SHARDS,
                            counts=dict(pd.Series([p["k"] for p in people]).value_counts()), stocks=len(table)))
    size = sum(f.stat().st_size for f in OUT.rglob("*") if f.is_file()) / 1e6
    print(f"built: {len(people):,} people, {len(kept):,} stocks, {len(feed):,} recent events, {size:.0f} MB")


def pct(x):
    return None if x is None or not np.isfinite(x) else 100 * x


def from_high(m, t):
    j = m.col.get(t)
    if j is None or m.last[j] < len(m.days) - 8:
        return None
    y = m.a[max(0, m.last[j] - 252): m.last[j] + 1, j]
    return y[-1] / np.nanmax(y) - 1


def agreement(table):
    """0 to 100: how strongly the groups are buying the same stock right now. Up to 25 points for each group."""
    def rank(v):
        s = pd.Series(v, dtype=float)
        return (s.where(s > 0).rank(pct=True).fillna(0) * 25).to_numpy()
    f = rank([(r["tn"] * 2 + r["ta"] - r["tc"] - 2 * r["tx"]) / math.sqrt((r["th"] or 0) + 4) if r["th"] else 0 for r in table])
    c = rank([r["cb"] - r["cs"] for r in table])
    i = rank([math.log10(r["iv"] + 1) + r["ib"] if r["iv"] > 25_000 and r["iv"] > r["isv"] else 0 for r in table])
    a = rank([r["ad"] for r in table])
    for r, *p in zip(table, f, c, i, a):
        r["sc"], r["src"] = round(sum(p)), sum(x > 0 for x in p)


def compact(rows):
    """Column names once, then one list per row."""
    cols = list(dict.fromkeys(k for r in rows for k in r))
    return dict(cols=cols, rows=[[r.get(c) for c in cols] for r in rows])


def backtest_files(m, congress, leg, admin=None):
    """Weekly prices and every priced trade by Congress and the administration, so the browser can test rules by itself."""
    ids = {p: "c-" + p for p in leg}
    if admin:                                                   # slugs and Congress ids never overlap
        ids, leg = ids | {p: "e-" + p for p in admin[1]}, leg | admin[1]
        once = pd.DataFrame([r for _, g in admin[0].groupby("pid", sort=False) for r in together(g.to_dict("records"))])
        congress = pd.concat([congress, once[congress.columns]]) if len(once) else congress
    d = congress[(congress.filed >= DAY(5 * 366)) & congress.ticker.notna() & congress.side.isin(["buy", "sell"]) & ~congress.code.isin(["OP", "Stock Option"])]
    d = d[d.ticker.isin(m.col) & d.pid.isin(leg)]
    ticks, pids = sorted(set(d.ticker) | {"SPY"}), sorted(set(d.pid))
    ti, pi = {t: i for i, t in enumerate(ticks)}, {p: i for i, p in enumerate(pids)}
    weeks = np.arange(len(m.days) - 1, m.days.searchsorted(pd.Timestamp(DAY(5 * 366))), -5)[::-1]
    px = m.a[np.ix_(weeks, [m.col[t] for t in ticks])].T.astype("<f4")
    (OUT / "prices.bin").write_bytes(np.nan_to_num(px).tobytes())
    wk = np.searchsorted(m.days[weeks], pd.to_datetime(d.filed), side="right")
    write("backtest.json", dict(weeks=[str(x.date()) for x in m.days[weeks]], tickers=ticks, people=[[ids[p], leg[p]["name"], leg[p]["party"], leg[p]["chamber"]] for p in pids],
          trades=[[int(w), pi[p], ti[t], 1 if s == "buy" else 0, l or 0] for w, p, t, s, l in zip(wk, d.pid, d.ticker, d.side, d.low) if w < len(weeks)]))


def alerts(feed):
    """RSS feeds: any feed reader or email-from-RSS service can follow them. One item per person and filing."""
    from xml.sax.saxutils import escape
    groups = {}
    for r in feed:
        groups.setdefault((r[0], r[2], r[4], r[10] or r[5]), []).append(r)
    for kind in ("all", "signal", "congress", "executive", "post", "fund", "insider", "activist"):
        x = ""
        for g in [g for k, g in groups.items() if kind in ("all", k[2])][:300]:
            r = g[0]
            title = f"{r[3]}: {r[7]} {r[5] or r[6]}" if len(g) == 1 else f"{r[3]}: {len(g):,} trades made public"
            text = f"{r[6]}. {r[11]}" if len(g) == 1 else ", ".join(f"{t[7]} {t[5] or t[6]}" for t in g[:20]) + (f" and {len(g) - 20:,} more" if len(g) > 20 else "") + f". {r[11]}"
            link = r[10] or SITE + ("#t-" + r[5] if r[2].startswith("t:") else "#p-" + r[2])
            x += (f"<item><title>{escape(title)}</title><link>{escape(link)}</link><guid isPermaLink=\"false\">{zlib.crc32(repr(r if len(g) == 1 else (r[0], r[2], r[10])).encode())}</guid>"
                  f"<pubDate>{dt.datetime.fromisoformat(r[0]).strftime('%a, %d %b %Y 12:00:00 GMT')}</pubDate><description>{escape(text)}</description></item>")
        (OUT / f"alerts-{kind}.xml").write_text(f'<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel><title>Trade tracker: {kind}</title><link>{SITE}</link><description>Newly disclosed trades</description>{x}</channel></rss>')
