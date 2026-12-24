"""Trades disclosed by the President and senior officials to the Office of Government Ethics (OGE Forms 278-T and 278e).

Source: Open Cabinet (github.com/tbrown034/open-cabinet, MIT licence), which reads the official PDFs, many of them scans,
and checks each row. It also records the day the ethics office posted each filing.
"""
import json, re
from concurrent.futures import ThreadPoolExecutor
import pandas as pd
from .common import CACHE, fetch, get
from .congress import COLS, ticker
from .extras import matcher

RAW = "https://raw.githubusercontent.com/tbrown034/open-cabinet/main/"
LISTED = {"common_stock", "etf", "preferred", "mutual_fund"}
SIDE = {"Purchase": "buy", "Sale": "sell", "Sale (Partial)": "sell", "Exchange": "exchange"}

# Names the matching can't settle: other spellings, very short names, or several share classes
ALSO = [(r"alphabet.*(cl|class) c", "GOOG"), (r"alphabet", "GOOGL"), (r"(ibm corp|international business machines)", "IBM"), (r"bank of america", "BAC"), (r"hp inc", "HPQ"), (r"3m co", "MMM"), (r"heico corp(?!.*(cl|class) a)", "HEI"), (r"constellation energy", "CEG"), (r"elevance", "ELV"), (r"microstrategy", "MSTR"), (r"first citizens banc", "FCNCA"), (r"hologic", "HOLX"), (r"lennar corp(?!.*(cl|class) b)", "LEN"),
        (r"berkshire hathaway(?!.*(cl|class) a)", "BRK-B"), (r"united parcel s", "UPS"), (r"crh p", "CRH")]


def company(name, find, listed=()):
    printed = re.search(r"\(([A-Z]{2,5})\)", name)
    if printed and printed[1] in listed:
        return printed[1]
    n = re.sub(r"\s*\([^)]*\)", "", name).strip()
    return next((t for p, t in ALSO if re.match(p, n.lower())), None) or find(n)


def person(o):
    last, _, first = o["name"].partition(", ")
    title, agency = o["title"], o.get("agency") or ""
    if agency and title in ("Secretary", "Deputy Secretary", "Administrator", "Commissioner", "Director", "Chairman", "Deputy Director for Management", "Deputy Commissioner", "Member, Board of Governors"):
        title = f"{title}, {agency}"
    return dict(name=f"{first} {last}".strip(), last=last, party="", state="", district=None, chamber="Administration", serving=not o.get("formerOfficial"), committees=[], title=title, since=o.get("confirmedDate"))


def one_each(people):
    """The source is late to mark people who left, so of two holders of one cabinet post the one confirmed last is serving."""
    posts = {}
    for k, p in people.items():
        if p["serving"] and re.match(r"Secretary|Attorney General|Director of National Intelligence", p["title"]):
            posts.setdefault(p["title"], []).append(k)
    for ks in posts.values():
        for k in sorted(ks, key=lambda k: people[k]["since"] or "")[:-1]:
            people[k]["serving"] = False


def collect(stocks, holders):
    """`stocks` maps tickers to company names, `holders` to how many funds own them, to find the ticker when a filing prints only the name."""
    d = json.loads(fetch(RAW + "public/data/full-dataset.json", CACHE / "open_cabinet.json", timeout=180).read_text())
    find = matcher(stocks, holders)

    def posted(o):
        x = json.loads(get(f"{RAW}data/officials/{o['slug']}.json", timeout=120))
        return {f["url"]: f["date"] for f in x.get("sourceFilings", [])}
    with ThreadPoolExecutor(4) as ex:
        dates = {u: v for m in ex.map(posted, d["officials"]) for u, v in m.items()}
    people, rows, undated = {}, [], 0
    for o in d["officials"]:
        people[o["slug"]] = p = person(o)
        for t in o["transactions"]:
            filed = (dates.get(t.get("sourceUrl")) or "")[:10]
            if not filed or not t.get("date"):
                undated += 1
                continue
            kind, name = t.get("instrumentType"), t["description"]
            tick = ticker(t.get("resolvedTicker"), name) or (company(name, find, stocks) if kind in ("common_stock", "etf") else None) if kind in LISTED else None
            n = [float(x.replace(",", "")) for x in re.findall(r"\$([\d,]+)", t.get("amount") or "")]
            rows.append(dict(pid=o["slug"], name=p["name"], filed=filed, traded=t["date"], ticker=tick, asset=name, code="OP" if kind == "option" else kind, side=SIDE.get(t["type"], "other"),
                             low=n[0] if n else None, high=n[1] if len(n) > 1 else None, owner=None, url=(t["sourceUrl"] or "").replace(" ", "%20"), doc=t["sourceUrl"], late=bool(t.get("lateFilingFlag"))))
    one_each(people)
    t = pd.DataFrame(rows, columns=COLS + ["late"])
    t = t[t.filed >= t.traded].sort_values(["filed", "traded", "pid"]).reset_index(drop=True)
    print(f"administration: {len(t):,} trades by {t.pid.nunique()} officials, {t.ticker.notna().sum():,} with a ticker, {undated} without a date, newest filing {t.filed.max()}")
    return t, people
