"""Extra facts per stock from free government and exchange sources. Each one can fail without stopping the site."""
import datetime as dt, functools, io, json, re, time, urllib.error
from collections import defaultdict
import pandas as pd
from .common import STATE, Pace, get
from .congress import CLASSES, ticker


def short_interest():
    """FINRA's twice-monthly short interest: shares sold short, days to cover, change since the last report."""
    day = dt.date.today()
    for _ in range(45):
        try:
            body = get(f"https://cdn.finra.org/equity/otcmarket/biweekly/shrt{day:%Y%m%d}.csv", tries=3) if day.weekday() < 5 else None
        except urllib.error.HTTPError as e:
            if e.code != 403:                      # FINRA answers 403 for a date that has no file
                raise
            body = None
        if body:
            break
        day -= dt.timedelta(days=1)
    else:
        return {}, None
    d = pd.read_csv(io.BytesIO(body), sep="|", dtype=str)
    out = {}
    for r in d.itertuples():
        t = ticker(r.symbolCode)
        if t:
            out[t] = dict(si=float(r.currentShortPositionQuantity or 0), sd=min(float(r.daysToCoverQuantity or 0), 999) if r.daysToCoverQuantity != "999.99" else None, sg=float(r.changePercent or 0))
    return out, day.isoformat()


LDA = Pace(0.24)
STOP = r"\b(incorporated|inc|corporation|corp|company|co|llc|l\.?l\.?c|ltd|limited|plc|holdings?|group|the|lp|l\.?p|international|technologies|technology|systems|services|usa|us)\b"


SHORT = dict(whsl="wholesale", amer="america", labs="laboratories", hldgs="holdings", hldg="holdings", pptys="properties", ppty="property", intl="international", finl="financial", svcs="services", svc="service",
             mtr="motor", mtrs="motors", tr="trust", ins="insurance", mgmt="management", natl="national", pharmaceutical="pharmaceuticals", grp="group", bancorporation="bancorp", instrs="instruments", instrument="instruments",
             elec="electric", inds="industries", ind="industries", lab="laboratories", mfg="manufacturing", prods="products", res="resources", sys="systems", tech="technologies", technology="technologies", hlth="health", fin="financial",
             pac="pacific", matls="materials", matl="materials", entmt="entertainment", cmnty="community", bk="bank", pers="personal", chem="chemical", chems="chemicals", machs="machines", labratories="laboratories", tel="telephone", pwr="power", eqty="equity", mkts="markets",
             comms="communications", communicatns="communications", serv="services", bldg="building", rlty="realty", invt="investment", mtg="mortgage", un="union", rubr="rubber", cap="capital", hosp="hospital", dev="development", ctrs="centers", ctr="center")
TAIL = r"\b(new|del|com|common|stock|class [a-c]|cl [a-c]|ord|shs|f|ireland|sponsored|adr|i|in|equity|reit|formerly|unsolicited)$"


def key(name):
    s = re.sub(r"[^a-z0-9]+|\band\b", " ", re.sub(r"[']|(?<=\b[a-z])\.(?=[a-z]\b)", "", str(name).lower())).strip()
    while (t := re.sub(TAIL, "", s).strip()) != s and t:
        s = t
    s = " ".join(SHORT.get(w, w) for w in s.split())
    return re.sub(r"[^a-z0-9]", "", re.sub(STOP, " ", s))


def matcher(names, holders=None):
    """Company name to ticker, only when one listed company has that name.

    With `holders` (how many funds own each stock) a far more widely held company wins a shared name,
    and names that a brokerage statement cut short are matched on their beginning."""
    seen = defaultdict(set)
    for t, n in names.items():
        k = key(n)
        if len(k) > 2 and ("-" not in t or t in CLASSES.values()):
            seen[k].add(t)

    def best(v):
        v = [t for t in v if t in CLASSES.values() or not any(x != t and t.startswith(x) and (holders or {}).get(x, 0) >= (holders or {}).get(t, 0) for x in v)] if holders else v     # BAPRA is a preferred share of BA
        r = sorted(v, key=lambda t: -(holders or {}).get(t, 0))
        return r[0] if len(r) == 1 or holders and holders.get(r[0], 0) >= 20 * max(holders.get(r[1], 0), 1) else None
    one = {k: t for k, v in seen.items() if (t := best(v))}

    @functools.lru_cache(None)
    def find(n):
        k = key(n)
        if k in one or not holders or len(k) < 10:
            return one.get(k)
        near = {t for x, v in seen.items() if len(x) >= 10 and (k.startswith(x) and len(k) - len(x) <= 2 or len(n) >= 20 and len(k) >= 12 and x.startswith(k)) for t in v}
        return best(near) if near else None
    return find


def owner(name, find):
    """The listed company behind a contractor, which often signs as a subsidiary."""
    n = re.sub(r"^the ", "", str(name).lower())
    return next((t for k, t in OWNED if n.startswith(k) or k in n and len(k) > 9), None) or find(name)


def contracts(find):
    """New federal contract money over the past year, from USAspending.gov. (Military contracts appear there about 90 days late.)"""
    end = dt.date.today()
    out = defaultdict(float)
    for page in range(1, 31):
        q = dict(filters=dict(time_period=[dict(start_date=(end - dt.timedelta(days=365)).isoformat(), end_date=end.isoformat())], award_type_codes=["A", "B", "C", "D"]), category="recipient", limit=100, page=page)
        r = json.loads(get("https://api.usaspending.gov/api/v2/search/spending_by_category/recipient/", headers={"Content-Type": "application/json"}, data=json.dumps(q).encode(), timeout=120))
        for x in r["results"]:
            t = owner(x["name"], find)
            if t:
                out[t] += x["amount"]
        if not r["page_metadata"]["hasNext"]:
            break
    return {t: dict(gc=v) for t, v in out.items()}, end.isoformat()


# Subsidiaries that sign contracts under their own name
OWNED = [("electric boat", "GD"), ("bath iron works", "GD"), ("general dynamics", "GD"), ("raytheon", "RTX"), ("pratt & whitney", "RTX"), ("rockwell collins", "RTX"), ("sikorsky", "LMT"), ("lockheed martin", "LMT"), ("northrop grumman", "NOC"),
         ("orbital sciences", "NOC"), ("huntington ingalls", "HII"), ("newport news shipbuilding", "HII"), ("boeing", "BA"), ("optum", "UNH"), ("humana", "HUM"), ("accenture federal", "ACN"), ("l3harris", "LHX"), ("l3 technologies", "LHX"),
         ("harris corporation", "LHX"), ("bell textron", "TXT"), ("oshkosh defense", "OSK"), ("leidos", "LDOS"), ("science applications", "SAIC"), ("booz allen", "BAH"), ("mckesson", "MCK"), ("merck sharp", "MRK"), ("pfizer", "PFE"),
         ("moderna", "MRNA"), ("dell federal", "DELL"), ("international business machines", "IBM"), ("amazon web services", "AMZN"), ("microsoft", "MSFT"), ("honeywell", "HON"), ("centene", "CNC"), ("health net federal", "CNC"), ("fluor", "FLR"),
         ("jacobs", "J"), ("aecom", "ACM"), ("kbr", "KBR"), ("caci", "CACI"), ("kellogg brown", "KBR"), ("palantir", "PLTR"), ("space exploration technologies", "SPCX"),
         ("amerisourcebergen", "COR"), ("national steel and shipbuilding", "GD"), ("hii mission", "HII"), ("qtc medical", "LDOS"), ("oracle", "ORCL"), ("cgi federal", "GIB")]


def awards(find, first=2015, least=50e6):
    """Single federal contract actions of $50 million or more, as (ticker, day, dollars, agency, day it could be known).
    Finished years are kept in state/; the past year is read again because military contracts appear about 90 days late."""
    out, today = [], dt.date.today()
    for y in range(first, today.year + 1):
        path = STATE / "contracts" / f"{y}.csv.gz"
        if not path.exists() or y == today.year or (y == today.year - 1 and today.month <= 6):
            rows = []
            for page in range(1, 100):
                q = dict(filters=dict(time_period=[dict(start_date=f"{y}-01-01", end_date=f"{y}-12-31")], award_type_codes=["A", "B", "C", "D"], award_amounts=[dict(lower_bound=least)]),
                         fields=["Recipient Name", "Action Date", "Transaction Amount", "Awarding Agency", "Award ID", "Transaction Description"], sort="Transaction Amount", order="desc", limit=100, page=page)
                r = json.loads(get("https://api.usaspending.gov/api/v2/search/spending_by_transaction/", headers={"Content-Type": "application/json"}, data=json.dumps(q).encode(), timeout=120))
                rows += [(x["Recipient Name"], x["Action Date"], x["Transaction Amount"], x["Awarding Agency"], x["Award ID"], x["Transaction Description"]) for x in r["results"] if (x["Transaction Amount"] or 0) >= least]
                if not r["results"] or (r["results"][-1]["Transaction Amount"] or 0) < least or not r["page_metadata"]["hasNext"]:
                    break
            path.parent.mkdir(exist_ok=True)
            pd.DataFrame(rows, columns=["company", "day", "usd", "agency", "award", "what"]).to_csv(path, index=False, compression={"method": "gzip", "mtime": 1})
        for x in pd.read_csv(path, dtype={"company": str}).itertuples():
            t = owner(x.company, find)
            if t:
                wait = 90 if "Defense" in str(x.agency) else 7
                out.append((t, x.day, x.usd, x.agency, (dt.date.fromisoformat(x.day) + dt.timedelta(days=wait)).isoformat()))
    return out


def lobbying(find, minutes=15):
    """Lobbying spending per company in the latest finished quarter, from the government's lobbying disclosure site.
    Every report is kept in state/lobbying. The site allows 15 requests a minute without a key, so each run reads
    what it can: the latest quarter first, then older ones, back to 2008."""
    today, stop = dt.date.today() - dt.timedelta(days=25), time.monotonic() + 60 * minutes
    y, q = (today.year, (today.month - 1) // 3) if today.month > 3 else (today.year - 1, 4)
    latest, folder = f"{y}q{q}", STATE / "lobbying"
    folder.mkdir(exist_ok=True)
    book = folder / "progress.json"
    done = json.loads(book.read_text()) if book.exists() else {}
    cols = ["id", "posted", "type", "client", "firm", "spent", "earned"]
    while y >= 2008 and time.monotonic() < stop:
        k, period = f"{y}q{q}", ["first", "second", "third", "fourth"][q - 1] + "_quarter"
        page, rows = done.get(k, 1), []
        while page and time.monotonic() < stop:
            r = json.loads(get(f"https://lda.gov/api/v1/filings/?filing_year={y}&filing_period={period}&ordering=dt_posted&page_size=25&page={page}", pace=LDA))
            rows += [(x["filing_uuid"], x["dt_posted"], x["filing_type"], (x.get("client") or {}).get("name"), (x.get("registrant") or {}).get("name"), x.get("expenses"), x.get("income")) for x in r["results"]]
            page = page + 1 if r.get("next") else 0                # 0: finished
        if rows:
            p = folder / f"{k}.csv.gz"
            pd.concat(([pd.read_csv(p, dtype=str)] if p.exists() else []) + [pd.DataFrame(rows, columns=cols).astype(object)]).drop_duplicates("id").to_csv(p, index=False, compression={"method": "gzip", "mtime": 1})
            done[k] = page
            book.write_text(json.dumps(done))
        y, q = (y, q - 1) if q > 1 else (y - 1, 4)
    out = defaultdict(float)
    if (folder / f"{latest}.csv.gz").exists():
        for x in pd.read_csv(folder / f"{latest}.csv.gz").itertuples():
            t = find(x.client)
            if t:
                out[t] += x.spent if x.spent > 0 else x.earned if x.earned > 0 else 0
    return {t: dict(lb=v) for t, v in out.items() if v}, latest[:4] + " Q" + latest[-1] + ("" if done.get(latest) == 0 else ", still loading")


def collect(names):
    find, merged, status = matcher(names), defaultdict(dict), []
    for label, link, f in (("Short interest (FINRA)", "https://www.finra.org/finra-data/browse-catalog/equity-short-interest", short_interest),
                           ("Government contracts (USAspending)", "https://www.usaspending.gov", lambda: contracts(find)),
                           ("Lobbying (Senate disclosures)", "https://lda.gov", lambda: lobbying(find))):
        try:
            got, newest = f()
            for t, v in got.items():
                merged[t].update(v)
            status.append(dict(name=label, url=link, newest=newest, ok=bool(got), rows=len(got)))
        except Exception as e:                     # shown on the site's status page
            status.append(dict(name=label, url=link, newest=None, ok=False, error=str(e)[:160]))
        print("extras:", status[-1])
    return dict(merged), status
