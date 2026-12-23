"""Company insiders (Form 4) and stakes above 5% (Schedules 13D and 13G), straight from the SEC.

The SEC publishes one index per day. Every filing in it is opened once and remembered in state/, so a daily run only
reads what is new. Older insider trades come from the SEC's own quarterly bulk files.
The SEC allows 10 requests a second and asks for a contact address in SEC_CONTACT.
"""
import csv, datetime as dt, io, json, os, re, time, zipfile
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
import pandas as pd
from .common import STATE, Pace, get
from .congress import ticker

ARCH = "https://www.sec.gov/Archives/"
UA = {"User-Agent": ("trade-tracker " + os.environ.get("SEC_CONTACT", "")).strip()}
PACE = Pace(8)
INS = ["acc", "filed", "traded", "ticker", "company", "who_cik", "who", "role", "side", "shares", "price", "value", "after", "plan", "url"]
STK = ["acc", "filed", "traded", "ticker", "company", "cusip", "co_cik", "who_cik", "who", "form", "pct", "shares", "url"]
FORMS = {"4": "ins", "SCHEDULE 13D": "stk", "SCHEDULE 13D/A": "stk", "SCHEDULE 13G": "stk", "SCHEDULE 13G/A": "stk"}


def sec(url, **kw):
    return get(url, headers=UA, pace=PACE, **kw)


def index_days(since):
    """Dates for which the SEC has published an index, newest first."""
    out, y, q = [], since.year, (since.month + 2) // 3
    today = dt.date.today()
    while (y, q) <= (today.year, (today.month + 2) // 3):
        body = sec(f"{ARCH}edgar/daily-index/{y}/QTR{q}/index.json")
        for f in json.loads(body)["directory"]["item"] if body else []:
            m = re.fullmatch(r"form\.(\d{8})\.idx", f["name"])
            if m and m[1] >= since.strftime("%Y%m%d"):
                out.append((m[1], f"{ARCH}edgar/daily-index/{y}/QTR{q}/{f['name']}"))
        y, q = (y, q + 1) if q < 4 else (y + 1, 1)
    return sorted(out, reverse=True)


def filings(url):
    """{accession: (form, path)}; the index repeats a filing once for each person and company in it."""
    out = {}
    for line in sec(url).decode("latin1").splitlines():
        m = re.match(r"^(\S+(?: \S+)?)\s{2,}.*\s(edgar/data/\d+/([\d-]+)\.txt)\s*$", line)
        if m and m[1] in FORMS:
            out[m[3]] = (m[1], m[2])
    return out


def num(x):
    try:
        return float(str(x).replace(",", ""))
    except ValueError:
        return None


def strip(root):
    for e in root.iter():
        e.tag = e.tag.split("}")[-1]
    return root


def xml_of(text, tag):
    m = re.search(rf"<(?:\w+:)?{tag}[\s>].*?</(?:\w+:)?{tag}>", text, re.S)
    if not m:
        return None
    body = re.sub(r"(</?)\w+:", r"\1", m[0])
    return strip(ET.fromstring(re.sub(r"\s\w+:\w+=\"[^\"]*\"", "", body)))


def insider_rows(text, acc, filed, url):
    """Open-market purchases and sales, one row per side."""
    r = xml_of(text, "ownershipDocument")
    if r is None:
        return []
    flag = lambda e, p: (e.findtext(p) or "").strip().lower() in ("1", "true")
    own = r.findall("reportingOwner")
    o = own[0]
    rel = o.find("reportingOwnerRelationship")
    title = (rel.findtext("officerTitle") or "").strip() if rel is not None else ""
    role = ", ".join(x for x in (title or ("Officer" if rel is not None and flag(rel, "isOfficer") else ""), "Director" if rel is not None and flag(rel, "isDirector") else "",
                                 "10% owner" if rel is not None and flag(rel, "isTenPercentOwner") else "") if x)
    sides = {}
    for t in r.iter("nonDerivativeTransaction"):
        code = t.findtext("transactionCoding/transactionCode")
        n, p = num(t.findtext("transactionAmounts/transactionShares/value")), num(t.findtext("transactionAmounts/transactionPricePerShare/value"))
        if code in ("P", "S") and n and p:
            s = sides.setdefault(code, dict(n=0, v=0, d=[], after=None))
            s["n"] += n
            s["v"] += n * p
            s["d"].append((t.findtext("transactionDate/value") or "")[:10])
            s["after"] = num(t.findtext("postTransactionAmounts/sharesOwnedFollowingTransaction/value"))
    return [dict(acc=acc, filed=filed, traded=max(s["d"]), ticker=ticker(re.split(r"[,;/ ]", (r.findtext("issuer/issuerTradingSymbol") or "").strip())[0]), company=r.findtext("issuer/issuerName"),
                 who_cik=(o.findtext("reportingOwnerId/rptOwnerCik") or "").zfill(10), who=flip(o.findtext("reportingOwnerId/rptOwnerName")), role=role, side="buy" if c == "P" else "sell",
                 shares=s["n"], price=round(s["v"] / s["n"], 4), value=round(s["v"]), after=s["after"], plan=int(flag(r, "aff10b5One")), url=url) for c, s in sides.items() if s["v"] < 2e10]


def flip(name):
    """The SEC writes people as 'LAST FIRST MIDDLE'."""
    w = (name or "").split()
    if len(w) not in (2, 3, 4) or re.search(r"\b(llc|l\.?p\.?|inc|corp|ltd|trust|fund|partners|capital|holdings?|group|co|plc|foundation|management|gp|sa|ag|nv|bv|ab|company|ventures|investors?|advisors?)\b\.?", name, re.I):
        return name
    tail = [x for x in w if x.upper().strip(".") in ("JR", "SR", "II", "III", "IV")]
    w = [x for x in w if x not in tail]
    return " ".join(w[1:] + w[:1] + tail)


def stake_rows(text, acc, filed, url, form, symbols):
    r = xml_of(text, "edgarSubmission")
    if r is None:
        return []
    first = lambda *tags: next((e.text.strip() for t in tags for e in r.iter(t) if e.text and e.text.strip()), None)
    co = (first("issuerCIK", "issuerCik") or "").zfill(10)
    who = [e.text.strip() for e in r.iter("reportingPersonName") if e.text]
    pcts = [num(e.text) for t in ("percentOfClass", "classPercent") for e in r.iter(t) if e.text and num(e.text) is not None]
    held = [num(e.text) for t in ("aggregateAmountOwned", "reportingPersonBeneficiallyOwnedAggregateNumberOfShares") for e in r.iter(t) if e.text and num(e.text) is not None]
    filer = re.search(r"FILED BY:.*?COMPANY CONFORMED NAME:\s*(.+?)\n.*?CENTRAL INDEX KEY:\s*(\d+)", text, re.S)
    date = first("dateOfEvent", "eventDateRequiresFilingThisStatement") or ""
    m = re.match(r"(\d\d)/(\d\d)/(\d{4})", date)
    return [dict(acc=acc, filed=filed, traded=f"{m[3]}-{m[1]}-{m[2]}" if m else None, ticker=symbols.get(co), company=first("issuerName"), cusip=first("issuerCusip", "issuerCusipNumber"), co_cik=co,
                 who_cik=filer[2].zfill(10) if filer else "0", who=(filer[1].strip() if filer else None) or (who[0] if who else "Unknown"), form=form,
                 pct=max(pcts, default=None), shares=max(held, default=None), url=url)]


def save(name, rows, cols):
    """Append to state/<name>/<month>.csv.gz without repeating a filing."""
    for month, g in pd.DataFrame(rows, columns=cols).groupby(lambda i: rows[i]["filed"][:7]):
        p = STATE / name / f"{month}.csv.gz"
        p.parent.mkdir(exist_ok=True)
        old = pd.read_csv(p, dtype=str) if p.exists() else None
        pd.concat([old, g.astype(object)]).drop_duplicates(["acc"] + (["side"] if "side" in cols else [])).to_csv(p, index=False, compression={"method": "gzip", "mtime": 1})


def load(name, since):
    files = sorted((STATE / name).glob("*.csv.gz"))
    if not files:
        return None
    d = pd.concat([pd.read_csv(f, dtype=str) for f in files], ignore_index=True)
    for c in ("shares", "price", "value", "after", "plan", "pct"):
        if c in d:
            d[c] = pd.to_numeric(d[c], errors="coerce")
    return d[d.filed >= since].drop_duplicates(["acc"] + (["side"] if "side" in d else []))


def trim(today):
    """Forget what the site no longer shows (it goes back 370 days), so state/ stays the same size year after year."""
    old = (today - dt.timedelta(days=430)).isoformat()[:7]
    for p in (STATE / "insiders").glob("*q?.csv.gz"):
        y, q = int(p.name[:4]), int(p.name[5])
        if f"{y}-{q * 3:02d}" < old:
            p.unlink()
        for m in range(q * 3 - 2, q * 3 + 1):                          # the finished quarter replaces its daily files
            (STATE / "insiders" / f"{y}-{m:02d}.csv.gz").unlink(missing_ok=True)
    for p in (STATE / "stakes").glob("*.csv.gz"):
        if p.name[:7] < old:
            p.unlink()
    for p in sorted(STATE.glob("lobbying_*.json"))[:-1]:
        p.unlink()


def bulk(year, q):
    """A finished quarter of insider trades from the SEC's bulk files."""
    p = STATE / "insiders" / f"{year}q{q}.csv.gz"
    if p.exists():
        return
    for folder in ("datastandardsinnovation", "structureddata"):       # the SEC moved newer files to the first one
        body = sec(f"https://www.sec.gov/files/{folder}/data/insider-transactions-data-sets/{year}q{q}_form345.zip", timeout=300)
        if body:
            break
    else:
        return                                                         # not published yet
    z = zipfile.ZipFile(io.BytesIO(body))
    t = lambda n: pd.read_csv(z.open(n), sep="\t", dtype=str, quoting=csv.QUOTE_NONE, on_bad_lines="skip")
    s, o, x = t("SUBMISSION.tsv"), t("REPORTINGOWNER.tsv"), t("NONDERIV_TRANS.tsv")
    day = lambda c: pd.to_datetime(c, format="%d-%b-%Y", errors="coerce").dt.strftime("%Y-%m-%d")
    x = x[x.TRANS_CODE.isin(["P", "S"])].assign(n=pd.to_numeric(x.TRANS_SHARES, errors="coerce"), p=pd.to_numeric(x.TRANS_PRICEPERSHARE, errors="coerce"), d=day(x.TRANS_DATE))
    x = x[(x.n > 0) & (x.p > 0)].assign(v=lambda a: a.n * a.p, after=lambda a: pd.to_numeric(a.SHRS_OWND_FOLWNG_TRANS, errors="coerce"))
    g = x.groupby(["ACCESSION_NUMBER", "TRANS_CODE"]).agg(shares=("n", "sum"), value=("v", "sum"), traded=("d", "max"), after=("after", "last")).reset_index()
    g = g.merge(s[s.DOCUMENT_TYPE == "4"], on="ACCESSION_NUMBER").merge(o.drop_duplicates("ACCESSION_NUMBER"), on="ACCESSION_NUMBER")
    rel = g.RPTOWNER_RELATIONSHIP.fillna("").str.replace("TenPercentOwner", "10% owner")
    title = g.RPTOWNER_TITLE.fillna("").str.strip()
    out = pd.DataFrame(dict(acc=g.ACCESSION_NUMBER, filed=day(g.FILING_DATE), traded=g.traded, ticker=[ticker(re.split(r"[,;/ ]", str(a).strip())[0]) for a in g.ISSUERTRADINGSYMBOL], company=g.ISSUERNAME,
          who_cik=g.RPTOWNERCIK.str.zfill(10), who=g.RPTOWNERNAME.map(flip), role=[b.replace("Officer", a) if a else b for a, b in zip(title, rel)], side=g.TRANS_CODE.map({"P": "buy", "S": "sell"}), shares=g.shares,
          price=(g.value / g.shares).round(4), value=g.value.round(), after=g.after, plan=g.get("AFF10B5ONE", pd.Series("", g.index)).astype(str).str.lower().isin(["1", "true"]).astype(int),
          url=[f"{ARCH}edgar/data/{int(c)}/{a.replace('-', '')}/{a}-index.htm" for c, a in zip(g.ISSUERCIK, g.ACCESSION_NUMBER)]))
    out = out[out.value < 2e10]
    p.parent.mkdir(exist_ok=True)
    out.to_csv(p, index=False, compression={"method": "gzip", "mtime": 1})
    print(f"insiders: {len(out):,} trades from the {year} Q{q} bulk file")


def collect(minutes=60):
    """Read new filings, newest day first, for at most `minutes`. Anything left over is picked up by the next run."""
    if not os.environ.get("SEC_CONTACT"):
        raise RuntimeError("SEC_CONTACT is not set, and the SEC refuses visitors without a contact address")
    today, stop = dt.date.today(), time.monotonic() + 60 * minutes
    y, q = today.year, (today.month + 2) // 3
    for _ in range(4):
        y, q = (y, q - 1) if q > 1 else (y - 1, 4)
        bulk(y, q)
    trim(today)
    symbols = {str(v["cik_str"]).zfill(10): ticker(v["ticker"]) for v in reversed(json.loads(sec("https://www.sec.gov/files/company_tickers.json")).values())}
    book = STATE / "days.json"
    done = json.loads(book.read_text()) if book.exists() else {}
    done = {d: v for d, v in done.items() if d >= f"{today - dt.timedelta(days=130):%Y%m%d}"}
    quarters = {p.name[:6] for p in (STATE / "insiders").glob("*q?.csv.gz")}
    failed = 0
    for day, url in index_days(today - dt.timedelta(days=100)):
        filed = f"{day[:4]}-{day[4:6]}-{day[6:]}"
        bulk_has = f"{day[:4]}q{(int(day[4:6]) + 2) // 3}" in quarters
        if done.get(day) == "all" or time.monotonic() > stop:
            continue
        todo = {a: x for a, x in filings(url).items() if not (bulk_has and FORMS[x[0]] == "ins")}

        def one(job):
            acc, (form, path) = job
            if time.monotonic() > stop + 120:
                return None
            link = f"{ARCH}{path[:-4].replace('-', '')}/{acc}-index.htm"
            try:
                text = (sec(ARCH + path) or b"").decode("utf8", "replace")
                return FORMS[form], insider_rows(text, acc, filed, link) if form == "4" else stake_rows(text, acc, filed, link, form, symbols)
            except (ET.ParseError, OSError, AttributeError, IndexError, ValueError) as e:
                return "bad", f"{acc}: {e!r}"
        with ThreadPoolExecutor(8) as ex:
            got = list(ex.map(one, todo.items()))
        if any(g is None for g in got):
            break
        bad = [g[1] for g in got if g[0] == "bad"]
        failed += len(bad)
        if len(bad) > 0.05 * len(got) + 5:
            raise RuntimeError(f"{len(bad)} of {len(got)} filings from {filed} could not be read, for example {bad[:3]}")
        for kind, name, cols in (("ins", "insiders", INS), ("stk", "stakes", STK)):
            rows = [r for g in got if g[0] == kind for r in g[1]]
            if rows:
                save(name, rows, cols)
        done[day] = "all"
        book.write_text(json.dumps(done))
    left = sum(done.get(d) != "all" for d, _ in index_days(today - dt.timedelta(days=100)))
    ins, stk = load("insiders", (today - dt.timedelta(days=370)).isoformat()), load("stakes", (today - dt.timedelta(days=370)).isoformat())
    print(f"insiders: {0 if ins is None else len(ins):,} trades; stakes: {0 if stk is None else len(stk):,}; {failed} unreadable filings, {left} days still to read")
    return ins, stk
