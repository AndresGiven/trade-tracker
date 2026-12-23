"""The permanent copy: original files from every source, kept as files attached to this repository's GitHub releases.

Nothing here is ever deleted or overwritten. A file that changed at the source is added beside the older copy with the date in its name.
Set S3_ENDPOINT, S3_BUCKET, AWS_ACCESS_KEY_ID and AWS_SECRET_ACCESS_KEY to keep a second copy with any S3-compatible storage company.
usage: python -m tracker.archive [minutes]
"""
import datetime as dt, gzip, hashlib, io, json, os, re, subprocess, sys, tarfile, time, urllib.error, urllib.parse, zipfile
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from .common import CACHE, HF, STATE, Pace, get

API, TODAY = "https://api.github.com/repos/" + os.environ.get("GITHUB_REPOSITORY", "AndresGiven/trade-tracker"), dt.date.today()
STOP = time.monotonic() + 60 * float(sys.argv[1] if len(sys.argv) > 1 and __name__ == "__main__" else 60)
TITLES = {"archive-funds": "Fund holdings (13F), every file of the source dataset", "archive-congress": "Trades by Congress: dataset versions and original House reports", "archive-administration": "Trades by the President and officials: dataset versions and original reports",
          "archive-insiders": "Company insiders (Form 3, 4, 5), the SEC's quarterly files", "archive-short-interest": "Short interest, FINRA's twice-monthly files", "archive-prices": "Daily prices, one copy a month",
          "archive-posts": "Trump's Truth Social posts: CNN's archive, one copy a month",
          "archive-tracker": "Everything the tracker collected itself, one copy a month"}


class Late(Exception):
    pass


def on_time():
    if time.monotonic() > STOP:
        raise Late


def github(url, data=None, kind="application/json", method=None, tries=5):
    import urllib.request
    for a in range(tries):
        try:
            r = urllib.request.Request(url, data=data, method=method, headers={"Authorization": "Bearer " + os.environ["GITHUB_TOKEN"], "Accept": "application/vnd.github+json", "Content-Type": kind, "User-Agent": "trade-tracker"})
            with urllib.request.urlopen(r, timeout=900) as f:
                return json.loads(f.read() or b"null")
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            if e.code not in (403, 429, 500, 502, 503, 504) or a == tries - 1:
                raise RuntimeError(f"GitHub {e.code}: {e.read()[:300]}")
        except OSError:
            if a == tries - 1:
                raise
        time.sleep(10 * 2 ** a)


class Shelf:
    """One release and the files attached to it."""
    def __init__(self, tag):
        self.tag = tag
        r = github(f"{API}/releases/tags/{tag}") or github(f"{API}/releases", json.dumps(dict(tag_name=tag, name=TITLES[tag], body="Kept by the tracker. Files are only ever added.", make_latest="false")).encode())
        self.id, self.files = r["id"], {}
        for page in range(1, 11):
            got = github(f"{API}/releases/{self.id}/assets?per_page=100&page={page}")
            self.files |= {x["name"]: x for x in got if x["state"] == "uploaded"}
            for x in got:
                if x["state"] != "uploaded":                       # an upload that was cut off left an empty entry
                    github(f"{API}/releases/assets/{x['id']}", method="DELETE")
            if len(got) < 100:
                break

    def has(self, name):
        return name in self.files

    def add(self, name, body):
        name, digest = re.sub(r"[^\w.@-]+", "_", name), "sha256:" + hashlib.sha256(body).hexdigest()
        stem, dot, ext = name.partition(".")
        mine = [x for n, x in self.files.items() if n == name or n.startswith(stem + "@") and n.endswith(dot + ext)]
        if any(x.get("digest") == digest for x in mine):
            return False
        if name in self.files:
            name = f"{stem}@{TODAY}{dot}{ext}"
            if name in self.files:
                return False                                       # one version a day is enough
        x = github(f"https://uploads.github.com/repos/{API.split('/repos/')[1]}/releases/{self.id}/assets?name={urllib.parse.quote(name)}", body, "application/octet-stream")
        if x["size"] != len(body) or x.get("digest", digest) != digest:
            raise RuntimeError(f"{name} did not arrive complete")
        self.files[name] = x
        print(f"archived {self.tag}/{name} ({len(body) / 1e6:.1f} MB)", flush=True)
        return True


def listing(repo):
    out, url = [], f"https://huggingface.co/api/datasets/{repo}/tree/main/data?recursive=true&limit=1000"
    return [x for x in json.loads(get(url)) if x["type"] == "file" and x["path"].endswith(".parquet")]


def congress(shelf):
    for x in listing("austin-starks/congressional-stock-trades"):
        on_time()
        kind, name = x["path"].split("/")[1:]
        shelf.add(f"{kind}_{name[:4]}.parquet", get(f"{HF}austin-starks/congressional-stock-trades/resolve/main/{x['path']}", timeout=300))


def reports(shelf):
    """The House Clerk's original trade reports, one zip per month. The law lets the Clerk destroy them after six years."""
    pace = Pace(4)
    for y in range(TODAY.year, 2007, -1):
        on_time()
        if y < TODAY.year - 1 and shelf.has(f"house_{y}_done.txt"):
            continue
        body = get(f"https://disclosures-clerk.house.gov/public_disc/financial-pdfs/{y}FD.zip")
        if not body:
            continue
        months = {}
        for m in ET.fromstring(zipfile.ZipFile(io.BytesIO(body)).read(f"{y}FD.xml")):
            d = re.match(r"(\d+)/\d+/(\d{4})", m.findtext("FilingDate") or "")
            if m.findtext("FilingType") == "P" and d:
                months.setdefault(f"{d[2]}-{int(d[1]):02d}", set()).add(m.findtext("DocID"))
        lost = []
        for month, docs in sorted(months.items(), reverse=True):
            name = f"house_{y}_filed_{month}.zip"
            if shelf.has(name) or month >= (TODAY - dt.timedelta(days=10)).isoformat()[:7]:
                continue
            on_time()
            with ThreadPoolExecutor(4) as ex:
                got = dict(zip(sorted(docs), ex.map(lambda n: get(f"https://disclosures-clerk.house.gov/public_disc/ptr-pdfs/{y}/{n}.pdf", pace=pace), sorted(docs))))
            lost += [n for n, b in got.items() if not b]
            z = io.BytesIO()
            with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as f:
                for n, b in got.items():
                    if b:
                        f.writestr(f"{n}.pdf", b)
            shelf.add(name, z.getvalue())
        if y < TODAY.year:
            shelf.add(f"house_{y}_index.zip", body)
            shelf.add(f"house_{y}_done.txt", f"{sum(map(len, months.values()))} reports, {len(lost)} no longer on the Clerk's site: {' '.join(lost)}\n".encode())


def administration(shelf):
    body = get("https://raw.githubusercontent.com/tbrown034/open-cabinet/main/public/data/full-dataset.json", timeout=300)
    shelf.add("open-cabinet.json.gz", gzip.compress(body, mtime=1))
    for u in sorted({t["sourceUrl"] for o in json.loads(body)["officials"] for t in o["transactions"] if t.get("sourceUrl")}):
        on_time()
        name = hashlib.sha1(u.encode()).hexdigest()[:8] + "_" + re.sub(r"[^\w.-]+", "_", urllib.parse.unquote(u).split("/")[-1])
        if not shelf.has(name):
            b = get(urllib.parse.quote(urllib.parse.unquote(u), safe=":/$+()"), tries=3, timeout=300)
            if b and b[:4] == b"%PDF":
                shelf.add(name, b)


def funds(shelf):
    """The holdings themselves and the lists of filings and managers. The dataset also has tables that are worked out from these."""
    for x in listing("ZipLime/institutional-portfolio-13f"):
        kind, rest = x["path"].split("/", 2)[1:]
        name = re.sub(r"[^\w.-]+", "_", f"{kind}_{rest}")
        if kind not in ("positions", "filings", "managers") or kind == "positions" and shelf.has(name):    # position files never change
            continue
        on_time()
        shelf.add(name, get(f"{HF}ZipLime/institutional-portfolio-13f/resolve/main/{x['path']}", timeout=600))


def insiders(shelf):
    from .sec import form345
    y, q = TODAY.year, (TODAY.month + 2) // 3
    while (y, q) > (2006, 1):
        y, q = (y, q - 1) if q > 1 else (y - 1, 4)
        on_time()
        if not shelf.has(f"{y}q{q}_form345.zip"):
            body = form345(y, q)
            if body:
                shelf.add(f"{y}q{q}_form345.zip", body)


def short_interest(shelf):
    """Settlement days fall on the 15th and the last day of each month, or the trading day before."""
    for back in range(0, (TODAY.year - 2017) * 12 + TODAY.month):
        y, m = divmod(TODAY.year * 12 + TODAY.month - 1 - back, 12)
        end = dt.date(y + (m + 1) // 12, (m + 1) % 12 + 1, 1) - dt.timedelta(days=1)
        for d in (end, dt.date(y, m + 1, 15)):
            if d >= TODAY or any(shelf.has(f"shrt{d - dt.timedelta(days=k):%Y%m%d}.csv.gz") for k in range(5)):
                continue
            on_time()
            for k in range(5):
                day = d - dt.timedelta(days=k)
                try:
                    body = get(f"https://cdn.finra.org/equity/otcmarket/biweekly/shrt{day:%Y%m%d}.csv", tries=3) if day.weekday() < 5 else None
                except urllib.error.HTTPError:
                    body = None                                    # no file for this day
                if body:
                    shelf.add(f"shrt{day:%Y%m%d}.csv.gz", gzip.compress(body, mtime=1))
                    break


def prices(shelf):
    p = CACHE / "prices.pkl"
    if p.exists() and not shelf.has(f"prices_{TODAY:%Y-%m}.parquet"):
        import pandas as pd
        d = pd.concat({t: x["adj"] for t, x in pd.read_pickle(p).items()}, axis=1).sort_index()
        b = io.BytesIO()
        d.to_parquet(b, compression="zstd")
        shelf.add(f"prices_{TODAY:%Y-%m}.parquet", b.getvalue())


def posts(shelf):
    """state/posts has every post already and goes into the monthly copy; this keeps the other archive's own file as well."""
    if not shelf.has(f"cnn_{TODAY:%Y-%m}.json.gz"):
        from .posts import CNN
        shelf.add(f"cnn_{TODAY:%Y-%m}.json.gz", gzip.compress(get(CNN, timeout=300), mtime=1))


def tracker(shelf):
    """state/: trades read straight from the SEC, lobbying, contracts, committee seats and every alert given."""
    name = f"state_{TODAY:%Y-%m}.tar.gz"                            # the state branch itself keeps every day in between
    if any(STATE.glob("insiders/*")) and not shelf.has(name):
        b = io.BytesIO()
        with tarfile.open(fileobj=b, mode="w:gz") as t:
            for f in sorted(STATE.rglob("*")):
                if f.is_file() and ".git" not in f.parts:
                    t.add(f, f.relative_to(STATE))
        shelf.add(name, b.getvalue())


def second_copy(shelves):
    """Copies to S3-compatible storage whatever isn't there yet."""
    if not os.environ.get("S3_BUCKET"):
        return
    aws = ["aws", "--endpoint-url", os.environ["S3_ENDPOINT"], "s3"]
    seen = subprocess.run([*aws, "ls", "--recursive", f"s3://{os.environ['S3_BUCKET']}/"], capture_output=True, text=True)
    if seen.returncode and seen.stderr.strip():
        raise RuntimeError(seen.stderr[-300:])
    there = {l.split(None, 3)[3]: int(l.split(None, 3)[2]) for l in seen.stdout.splitlines() if l.strip()}
    for s in shelves:
        for name, x in s.files.items():
            key = f"{s.tag}/{name}"
            if there.get(key) != x["size"]:
                on_time()
                subprocess.run([*aws, "cp", "--only-show-errors", "-", f"s3://{os.environ['S3_BUCKET']}/{key}"], input=get(x["browser_download_url"], timeout=900), check=True)
                print("second copy:", key, flush=True)


def main():
    shelves, broken = [], []
    for tag, *jobs in (("archive-tracker", tracker), ("archive-prices", prices), ("archive-posts", posts), ("archive-administration", administration), ("archive-congress", congress, reports), ("archive-insiders", insiders), ("archive-short-interest", short_interest), ("archive-funds", funds)):
        shelf = Shelf(tag)
        shelves.append(shelf)
        for job in jobs:
            try:
                job(shelf)
            except Late:
                print(f"{job.__name__}: out of time, the next run goes on")
            except Exception as e:
                broken.append(f"{job.__name__}: {e!r}")
    try:
        second_copy(shelves)
    except Late:
        print("second copy: out of time, the next run goes on")
    except Exception as e:
        broken.append(f"second copy: {e!r}")
    total = {s.tag: dict(files=len(s.files), bytes=sum(x["size"] for x in s.files.values())) for s in shelves}
    print(json.dumps(total, indent=1), f"\nall together: {sum(x['bytes'] for x in total.values()) / 1e9:.2f} GB")
    (STATE / "archive.json").write_text(json.dumps(dict(day=TODAY.isoformat(), shelves=total)))
    if broken:
        sys.exit("Needs attention:\n- " + "\n- ".join(broken))


if __name__ == "__main__":
    main()
