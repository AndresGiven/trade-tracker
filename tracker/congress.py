"""Every disclosed trade by members of Congress.

Main source: the daily Hugging Face dataset austin-starks/congressional-stock-trades, which covers both
chambers and has scanned filings already transcribed. It runs a few days behind for the House, so the
newest House filings are also read straight from the House Clerk.
"""
import datetime as dt, io, json, re, zipfile
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
import pandas as pd
from .common import CACHE, HF, fetch, get

DS = HF + "austin-starks/congressional-stock-trades/resolve/main/data/"
CLERK = "https://disclosures-clerk.house.gov/public_disc/"
LEG = "https://raw.githubusercontent.com/unitedstates/congress-legislators/gh-pages/"
COLS = ["pid", "name", "filed", "traded", "ticker", "asset", "code", "side", "low", "high", "owner", "url", "doc"]
SIDE = {"purchase": "buy", "sale": "sell", "exchange": "exchange"}
NOT_TICKERS = {"ANT": "anthropic"}      # private companies written with a made-up ticker
ROW = re.compile(r"^(?P<a>.*?)\s*\b(?P<t>P|S \(partial\)|S|E)\s+(?P<d>\d\d/\d\d/\d{4})\s+\d\d/\d\d/\d{4}\s+(?P<m>(?:\$|Over)[\d,$ -]*)\s*$")
STOP = re.compile(r"^(F\s+S\s*:|S\s+O\s*:|D\s*:|L\s*:|C\s*:|\* For the)")
HEADER = re.compile(r"^(Filing ID|ID Owner Asset|Type Date|\$200\?)")      # a new page can start in the middle of a trade


# Share classes that some sources print without the dash
CLASSES = {x.replace("-", ""): x for x in "BRK-A BRK-B BF-A BF-B HEI-A LEN-B MOG-A MOG-B UHAL-B AKO-A AKO-B GEF-B CWEN-A CRD-A CRD-B WSO-B BIO-B GTN-A STZ-B TAP-A PBR-A MKC-V BH-A".split()}


def ticker(t, asset=""):
    if not isinstance(t, str):
        return None
    t = re.sub(r"[./]", "-", t.upper().strip())
    if not re.fullmatch(r"[A-Z]{1,5}(-[A-Z]{1,2})?", t) or t in ("NAN", "NONE", "N-A", "NA"):
        return None
    return None if NOT_TICKERS.get(t, "\0") in str(asset).lower() else CLASSES.get(t, t)


def legislators():
    """One row per member: party, state, chamber, committees, whether serving."""
    cur = json.loads(fetch(LEG + "legislators-current.json", CACHE / "leg_current.json").read_text())
    old = json.loads(fetch(LEG + "legislators-historical.json", CACHE / "leg_old.json", fresh=False).read_text())
    names = {}
    for c in json.loads(fetch(LEG + "committees-current.json", CACHE / "committees.json").read_text()):
        names[c["thomas_id"]] = c["name"]
    seats, codes = {}, {}
    for cid, members in json.loads(fetch(LEG + "committee-membership-current.json", CACHE / "seats.json").read_text()).items():
        if cid in names:                                              # full committees only
            for m in members:
                codes.setdefault(m["bioguide"], []).append(cid)
                seats.setdefault(m["bioguide"], []).append(names[cid] + (f" ({m['title']})" if m.get("title") else ""))
    out = {}
    for serving, group in ((False, old), (True, cur)):
        for p in group:
            t = p["terms"][-1]
            if t["end"] < "2012":
                continue
            b = p["id"]["bioguide"]
            out[b] = dict(name=p["name"].get("official_full") or f"{p['name']['first']} {p['name']['last']}", last=p["name"]["last"],
                          party=t.get("party", "")[:1], state=t["state"], district=t.get("district"),
                          chamber="Senate" if t["type"] == "sen" else "House", serving=serving, committees=seats.get(b, []), seats=codes.get(b, []))
    return out


def dataset():
    year, parts = dt.date.today().year, []
    for y in range(2012, year + 1):
        p = fetch(f"{DS}political_trade_events/{y}-00000-of-00001.parquet", CACHE / f"congress_{y}.parquet", fresh=y >= year - 1)
        if p:
            parts.append(pd.read_parquet(p))
    e = pd.concat(parts, ignore_index=True)
    e = e[e.supersededAt.isna()]                                      # latest version of each trade
    filed = e.firstAvailableAt.dt.tz_localize("UTC").dt.tz_convert("America/New_York").dt.strftime("%Y-%m-%d")
    d = pd.DataFrame(dict(pid=e.memberId, name=e.displayName, filed=filed, traded=e.transactionDate.astype(str).str[:10], ticker=e.ticker,
                          asset=e.assetDescription, code=e.assetTypeCode.fillna(e.assetTypeLabel), side=e.action.map(SIDE).fillna("other"),
                          low=e.amountLow, high=e.amountHigh, owner=e.owner, url=e.sourceUrl, doc=e.sourceDocId.astype(str)))
    d["ticker"] = [ticker(t, a) for t, a in zip(d.ticker, d.asset)]
    return d[d.pid.notna()]


def known_docs():
    docs, year = set(), dt.date.today().year
    for y in (year - 1, year):
        p = fetch(f"{DS}political_filings/{y}-00000-of-00001.parquet", CACHE / f"filings_{y}.parquet")
        if p:
            f = pd.read_parquet(p)
            docs |= set(f[f.extractionStatus == "ok"].docId.astype(str))
    return docs


def parse_ptr(text):
    """Trades printed in the text of an electronic House report. Scanned reports have no text and give []."""
    rows, cur = [], None
    for line in (x.strip() for x in text.replace("\x00", "").splitlines()):
        m = ROW.match(line)
        if m:
            a = m["a"]
            own = re.match(r"^(SP|JT|DC)\b\s*", a)
            cur = dict(owner={"SP": "spouse", "JT": "joint", "DC": "child"}.get(own[1], None) if own else "self", asset=a[own.end():] if own else a,
                       side={"P": "buy", "E": "exchange"}.get(m["t"], "sell"), traded=dt.datetime.strptime(m["d"], "%m/%d/%Y").date().isoformat(), amount=m["m"])
            rows.append(cur)
        elif cur is not None and not HEADER.match(line):
            if not line or STOP.match(line):
                cur = None
                continue
            tail = re.search(r"\s*(\$[\d,]+)$", line)
            if tail and cur["amount"].rstrip().endswith("-"):
                cur["amount"] += " " + tail[1]
                line = line[:tail.start()]
            cur["asset"] = (cur["asset"] + " " + line).strip()
    for r in rows:
        n = [float(x.replace(",", "")) for x in re.findall(r"\$([\d,]+)", r.pop("amount"))]
        r["low"], r["high"] = (n + [None, None])[0], (n + [None, None])[1]
        code = re.findall(r"\[([A-Z]{2})\]", r["asset"])
        tick = re.findall(r"\(([A-Z][A-Z.\-/]{0,6})\)", r["asset"])
        r["code"], r["ticker"] = code[-1] if code else None, ticker(tick[-1], r["asset"]) if tick else None
        r["asset"] = re.sub(r"\s*\[[A-Z]{2}\]", "", r["asset"]).strip()
    return rows


def pdf_text(body):
    import pdfplumber
    with pdfplumber.open(io.BytesIO(body)) as pdf:
        return "\n".join(p.extract_text() or "" for p in pdf.pages)


def house_direct(leg, skip):
    """House reports the dataset does not have yet. Returns (trades, reports that are scans)."""
    today, todo = dt.date.today(), []
    for y in {today.year, (today - dt.timedelta(days=45)).year}:
        body = get(f"{CLERK}financial-pdfs/{y}FD.zip?day={today}")           # the date avoids a copy of the index that can be a day old
        if not body:
            continue
        root = ET.fromstring(zipfile.ZipFile(io.BytesIO(body)).read(f"{y}FD.xml"))
        for m in root:
            if m.findtext("FilingType") == "P" and m.findtext("DocID") not in skip:
                todo.append((y, {c.tag: c.text or "" for c in m}))
    seat = {}
    for b, p in leg.items():
        if p["serving"] and p["chamber"] == "House":
            seat[p["state"], int(p["district"] or 0)] = b

    def one(job):
        y, f = job
        pid = seat.get((f["StateDst"][:2], int(f["StateDst"][2:] or 0)))
        if not pid or leg[pid]["last"].lower().split()[-1] not in f["Last"].lower():     # left Congress, or a new member
            pid = next((b for b, p in leg.items() if p["state"] == f["StateDst"][:2] and p["last"].lower() == f["Last"].lower()), None)
        if not pid:
            return [], []
        url = f"{CLERK}ptr-pdfs/{y}/{f['DocID']}.pdf"
        base = dict(pid=pid, name=leg[pid]["name"], filed=dt.datetime.strptime(f["FilingDate"], "%m/%d/%Y").date().isoformat(), url=url, doc=f["DocID"])
        body = get(url)
        rows = parse_ptr(pdf_text(body)) if body else []
        return [{**base, **r} for r in rows], [] if rows else [base]
    with ThreadPoolExecutor(4) as ex:
        got = list(ex.map(one, todo))
    return pd.DataFrame([r for g in got for r in g[0]], columns=COLS), [r for g in got for r in g[1]]


def once(d):
    """An amended report repeats trades that were already public. Each trade counts once, from the day it first appeared,
    but identical trades within one report are separate trades."""
    same = ["pid", "traded", "what", "side", "low", "high", "owner"]
    x = d.assign(what=d.ticker.fillna(d.asset.astype(str).str.lower().str.strip()))
    x["nth"] = x.groupby([*same, "doc"], dropna=False).cumcount()
    return d[~x.duplicated([*same, "nth"])]


def collect():
    leg = legislators()
    d = dataset()
    new, scans = house_direct(leg, known_docs() | set(d.doc))
    d = pd.concat([d, new], ignore_index=True) if len(new) else d
    wrong = d[(d.filed < d.traded) & (d.filed >= (dt.date.today() - dt.timedelta(days=365)).isoformat())].groupby("pid").size()      # mistyped dates
    for pid, n in wrong.items():
        if pid in leg:
            leg[pid]["wrong"] = int(n)
    d = d[(d.filed >= d.traded) & (d.traded >= "2012-01-01")].sort_values(["filed", "traded", "pid"], kind="stable")
    n = len(d)
    d = once(d).reset_index(drop=True)
    print(f"congress: {n - len(d)} trades repeated in amended reports and {wrong.sum()} with an impossible date are left out")
    print(f"congress: {len(d):,} trades, {len(new)} read directly from the House, {len(scans)} scans waiting, newest filing {d.filed.max()}")
    return d, leg, scans
