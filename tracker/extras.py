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


def contracts(find):
    """New federal contract money over the past year, from USAspending.gov. (Military contracts appear there about 90 days late.)"""
    end = dt.date.today()
    out = defaultdict(float)
    for page in range(1, 31):
        q = dict(filters=dict(time_period=[dict(start_date=(end - dt.timedelta(days=365)).isoformat(), end_date=end.isoformat())], award_type_codes=["A", "B", "C", "D"]), category="recipient", limit=100, page=page)
        r = json.loads(get("https://api.usaspending.gov/api/v2/search/spending_by_category/recipient/", headers={"Content-Type": "application/json"}, data=json.dumps(q).encode(), timeout=120))
        for x in r["results"]:
            t = find(x["name"])
            if t:
                out[t] += x["amount"]
        if not r["page_metadata"]["hasNext"]:
            break
    return {t: dict(gc=v) for t, v in out.items()}, end.isoformat()


def lobbying(find, minutes=15):
    """Lobbying spending reported for the latest finished quarter, from the government's lobbying disclosure site.
    Without a key the site allows 15 requests a minute, so a new quarter is read over several runs."""
    today = dt.date.today() - dt.timedelta(days=25)
    y, q = (today.year, (today.month - 1) // 3) if today.month > 3 else (today.year - 1, 4)
    path, stop = STATE / f"lobbying_{y}q{q}.json", time.monotonic() + 60 * minutes
    s = json.loads(path.read_text()) if path.exists() else dict(page=1, spent={}, done=False)
    period = ["first", "second", "third", "fourth"][q - 1] + "_quarter"
    while not s["done"] and time.monotonic() < stop:
        r = json.loads(get(f"https://lda.gov/api/v1/filings/?filing_year={y}&filing_period={period}&ordering=dt_posted&page_size=25&page={s['page']}", pace=LDA))
        for x in r["results"]:
            t = find((x.get("client") or {}).get("name", ""))
            if t:
                s["spent"][t] = s["spent"].get(t, 0) + float(x.get("expenses") or x.get("income") or 0)
        s["page"], s["done"] = s["page"] + 1, not r.get("next")
        path.write_text(json.dumps(s))
    return {t: dict(lb=v) for t, v in s["spent"].items()}, f"{y} Q{q}" + ("" if s["done"] else ", still loading")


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
