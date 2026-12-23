"""The President's Truth Social posts, from two free public archives, and the companies he names in them.

Trump's Truth (trumpstruth.org, a project of Defending Democracy Together) has every post, what he quoted or reposted, whether a post was
deleted later, and what is said in videos and shown in pictures. CNN's archive has the replies, reposts and likes, and is the backup.
Everything is kept in state/posts, one file per month. Posts are only ever added, also when they are deleted at the source.
"""
import datetime as dt, html, json, random, re, time
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from zoneinfo import ZoneInfo
import pandas as pd
from .common import STATE, Pace, get
from .companies import companies, tone

CNN = "https://ix.cnn.io/data/truth-social/truth_archive.json"
SITE = "https://www.trumpstruth.org/"
FIRST, SPAN = dt.date(2022, 2, 1), 6                       # days per request: the feed gives at most 500 posts at a time
PACE = Pace(0.8)                                           # the site turned visitors away at about three requests a second
NS = {"t": "https://truthsocial.com/ns", "a": SITE + "rss-extensions", "m": "http://search.yahoo.com/mrss/"}
COLS = ["id", "at", "kind", "text", "quoted", "whose", "media", "page", "removed", "replies", "reposts", "likes"]
ET_ZONE = ZoneInfo("America/New_York")
FOLDER = STATE / "posts"


def words(s):
    s = re.sub(r"<(br|/p|/blockquote)[^>]*>", "\n", s or "")
    s = html.unescape(re.sub(r"<[^>]+>", "", s))
    if re.search("[âð][\x80-\xbf]", s):                    # some of CNN's older rows were decoded wrongly
        s = re.sub("[\x80-\xff]+", lambda m: m[0].encode("latin-1").decode("utf-8", "ignore"), s)
    s = re.sub(r"^RT @realDonaldTrump(?=\S)", "RT @realDonaldTrump ", s.strip())     # the source runs the name into the text
    return re.sub(r"\s*\n\s*", "\n", re.sub(r"[ \t\xa0]+", " ", s)).strip()


def read_feed(body):
    out = []
    for i in ET.fromstring(body).iter("item"):
        d = i.findtext("description") or ""
        d = re.sub(r"<p>Removed from Truth Social\..*?</p>", "", d)
        d = re.sub(r'<p><a [^>]*>View (image|video|media|attachment)</a></p>', "", d)
        m = re.search(r"<p>(?:Quoted|Reposted) <a [^>]*>(.*?)</a></p>\s*<blockquote>(.*)</blockquote>", d, re.S)
        own = words(d[:m.start()] if m else d)
        own = re.sub(r"^RT @\w+\s*$|\s*RT: https://truthsocial\S+", "", own).strip()
        gone = i.findtext("a:removalDetectedAt", namespaces=NS) if i.findtext("a:removed", namespaces=NS) == "true" else None
        if i.findtext("a:removed", namespaces=NS) == "true" and not gone:
            gone = "yes"
        out.append(dict(id=i.findtext("t:originalId", namespaces=NS), at=parsedate_to_datetime(i.findtext("pubDate")).astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                        kind=i.findtext("a:postType", namespaces=NS) or "original", text=own, quoted=words(m[2]) if m else "", whose=words(m[1]) if m else "",
                        media=" ".join(x.get("url") for x in i.findall("m:content", NS)), page=i.findtext("link").rsplit("/", 1)[-1], removed=gone))
    return [r for r in out if r["id"]]


def feed(book):
    """New posts, everything never read before, and a few older weeks again to see what has been deleted since."""
    today, rows = dt.datetime.now(ET_ZONE).date(), []
    weeks = [FIRST + dt.timedelta(days=SPAN * k) for k in range((today - FIRST).days // SPAN + 1)]
    seen = book.setdefault("weeks", {})
    old = sorted((w for w in weeks if str(w) in seen and (today - w).days > 40), key=lambda w: seen[str(w)])[:8]
    for w in reversed([w for w in weeks if (today - w).days <= 40 or str(w) not in seen or w in old]):
        got = read_feed(get(f"{SITE}feed?start_date={w}&end_date={w + dt.timedelta(days=SPAN - 1)}&limit=500", pace=PACE))
        if len(got) >= 500:                                # more than one answer can hold: day by day
            for k in range(SPAN):
                d = w + dt.timedelta(days=k)
                got += read_feed(get(f"{SITE}feed?start_date={d}&end_date={d}&limit=500", pace=PACE))
        rows += got
        seen[str(w)] = str(today)
    return rows


def cnn():
    out = []
    for x in json.loads(get(CNN, timeout=300)):
        t = words(x["content"])
        kind = "repost" if re.match(r"RT @\w", t) else "quote" if t.startswith("RT: http") or "RT: https://truthsocial.com" in t else "original"
        out.append(dict(id=str(x["id"]), at=x["created_at"][:19] + "Z", kind=kind, text=re.sub(r"\s*RT: https://truthsocial\S+", "", t).strip(), media=" ".join(x.get("media") or []),
                        replies=x.get("replies_count"), reposts=x.get("reblogs_count"), likes=x.get("favourites_count")))
    return out


def merge(old, fresh, counts, now):
    """Adds what is new. A saved text is never replaced; CNN's text is used only until the other archive has the post."""
    by = {r["id"]: r for r in old}
    for r in fresh:
        x = by.setdefault(r["id"], dict.fromkeys(COLS))
        if not x.get("page"):                              # first seen here: this archive also keeps quotes and pictures
            x.update({k: v for k, v in r.items() if k != "removed"})
        elif not x.get("quoted") and r["quoted"]:
            x.update(quoted=r["quoted"], whose=r["whose"])
        x["removed"] = x.get("removed") or r["removed"]    # stays marked, whatever the source says later
    settled = (now - dt.timedelta(days=60)).strftime("%Y-%m-%d")
    for r in counts:
        x = by.get(r["id"])
        if x is None:
            by[r["id"]] = {**dict.fromkeys(COLS), **r}
        elif r["at"] >= settled or x.get("likes") is None:
            x.update({k: r[k] for k in ("replies", "reposts", "likes")})
    return sorted(by.values(), key=lambda r: (r["at"], r["id"]))


def load(name="posts"):
    f = sorted(FOLDER.glob(f"{name}-*.csv.gz"))
    d = pd.concat([pd.read_csv(p, dtype=str, keep_default_na=False) for p in f], ignore_index=True) if f else pd.DataFrame(columns=COLS if name == "posts" else ["id", "month", "text", "read"])
    return d


def save(name, d, month):
    for m, g in d.groupby(month, sort=True):
        g.to_csv(FOLDER / f"{name}-{m}.csv.gz", index=False, compression={"method": "gzip", "mtime": 1})


def read_page(body):
    """What is said in the video or shown in the picture, from a post's own page."""
    s = body.decode("utf-8", "ignore")
    parts = re.findall(r"(Video Transcript|Image Description):</h5>\s*<div[^>]*>(.*?)</div>", s, re.S)
    return "\n".join(f"[{'Video' if k.startswith('Video') else 'Picture'}] " + re.sub(r"\s+", " ", words(v)) for k, v in parts if words(v))


def media(posts, minutes):
    """Reads the pages of posts with a video or picture, newest first, as many as fit in the time. Later runs go on from there."""
    have, stop, today = load("media"), time.monotonic() + 60 * minutes, dt.date.today()
    done = {i: (t, r) for i, t, r in zip(have.id, have.text, have["read"])}
    recent = str(today - dt.timedelta(days=10))
    todo = [r for r in reversed(posts) if r["media"] and r["page"] and (r["id"] not in done or not done[r["id"]][0] and r["at"][:10] >= recent and done[r["id"]][1] < str(today))]
    new, failed = [], 0
    for r in todo:
        if time.monotonic() > stop or failed >= 5:
            break
        try:
            body = get(f"{SITE}statuses/{r['page']}", pace=PACE, tries=3)
            new.append(dict(id=r["id"], month=r["at"][:7], text=read_page(body) if body else "", read=str(today)))
        except OSError as e:                               # HTTPError is one too
            failed += 1
            print("posts: page", r["page"], repr(e))
    if new:
        have = pd.concat([have[~have.id.isin({x["id"] for x in new})], pd.DataFrame(new)]).sort_values(["month", "id"])
        touched = {x["month"] for x in new}
        save("media", have[have.month.isin(touched)], "month")
    print(f"posts: read {len(new)} pages with a video or picture, {len(todo) - len(new):,} to go")
    return dict(zip(have.id, have.text))


def collect(minutes=25):
    """Returns (posts as a table, newest first; what each archive gave; problems). Raises only if neither archive answers."""
    FOLDER.mkdir(parents=True, exist_ok=True)
    now, path, notes, errors = dt.datetime.now(dt.timezone.utc), FOLDER / "progress.json", {}, {}
    book = json.loads(path.read_text()) if path.exists() else {}
    fresh, counts = [], []
    for name, f in (("truth", lambda: feed(book)), ("cnn", cnn)):
        try:
            got = f()
            (fresh if name == "truth" else counts).extend(got)
            notes[name] = dict(newest=max(r["at"] for r in got)[:10], rows=len(got))
        except Exception as e:
            errors[name] = repr(e)[:160]
            print("posts:", name, "failed:", repr(e))
    d = load()
    old = d.replace({"": None}).to_dict("records")
    if not fresh and not counts and not old:
        raise RuntimeError(str(errors))
    rows = merge(old, fresh, counts, now)
    d = pd.DataFrame(rows, columns=COLS)
    save("posts", d.assign(m=d["at"].str[:7]).set_index("m"), "m")
    if "truth" not in errors:
        path.write_text(json.dumps(book))
    rows = d.astype(object).where(d.notna(), None).to_dict("records")
    try:
        seen = media(rows, minutes)
    except Exception as e:
        print("posts: pages failed:", repr(e))
        seen = dict(zip(load("media").id, load("media").text))
    d["media_text"] = d.id.map(seen).fillna("")
    for c in ("text", "quoted", "whose", "media", "page"):
        d[c] = d[c].fillna("")
    local = pd.to_datetime(d["at"], utc=True).dt.tz_convert("America/New_York")
    d["day"], d["clock"] = local.dt.strftime("%Y-%m-%d"), local.dt.strftime("%H:%M")
    print(f"posts: {len(d):,} kept, {d.removed.notna().sum():,} since deleted, newest {d['at'].max()}")
    if "truth" in notes:
        notes["truth"]["rows"] = int((d.page != "").sum())
    return d.sort_values(["at", "id"], ascending=False).reset_index(drop=True), notes, errors


# ---- the companies he names

TRUMP = "trump-donald-j"


def named(d, known):
    """One row per post and company. `where`: his own words, something he quoted or reposted, or a video or picture he shared."""
    out = []
    for r in d.itertuples():
        had = set()
        for where, text in (("own" if r.kind != "repost" else "shared", r.text), ("shared", r.quoted), ("media", r.media_text)):
            for t, span in companies(text, known).items():
                if t not in had and not (where == "media" and t in ("META", "GOOGL")):      # pictures are often screenshots of Facebook or YouTube
                    had.add(t)
                    a = max(0, span[0] - 160)
                    out.append(dict(id=r.id, day=r.day, clock=r.clock, t=t, where=where, tone=tone(text, span), bit=("…" if a else "") + text[a:span[1] + 200].strip() + ("…" if span[1] + 200 < len(text) else ""), page=r.page, removed=r.removed, likes=r.likes))
    return pd.DataFrame(out, columns=["id", "day", "clock", "t", "where", "tone", "bit", "page", "removed", "likes"])


def moves(m, t, day, clock):
    """Percent change of a stock and of the S&P 500 from the last close before the post: at the next close, after 5 and after 21 trading days."""
    j = m.col.get(t)
    i = m.days.searchsorted(pd.Timestamp(day), side="left" if clock < "16:00" else "right") - 1
    if j is None or i < m.first[j] or not m.a[i, j] > 0:
        return [None] * 6
    out = []
    for k in (1, 5, 21):
        ok = i + k < len(m.days) and i + k <= m.last[j]
        out += [100 * (m.a[i + k, j] / m.a[i, j] - 1), 100 * (m.spy[i + k] / m.spy[i] - 1)] if ok else [None, None]
    return out


def own_trades(admin, near=90):
    """A function that gives his accounts' purchases in the `near` days up to a post, and their first sale after it."""
    d = admin[0]
    d = d[(d.pid == TRUMP) & d.ticker.notna() & d.side.isin(["buy", "sell"]) & (d.code != "OP")].sort_values("traded")
    by = {k: g for k, g in d.groupby(["ticker", "side"])}

    def look(t, day):
        a, b = (str((pd.Timestamp(day) + pd.Timedelta(days=x)).date()) for x in (-near, near))
        g, s = by.get((t, "buy")), by.get((t, "sell"))
        g = g[(g.traded >= a) & (g.traded <= day)] if g is not None else []
        s = s[(s.traded > day) & (s.traded <= b)] if s is not None else []
        buy = dict(first=g.traded.min(), last=g.traded.max(), n=len(g), low=float(g.low.fillna(0).sum()), high=float(g.high.fillna(g.low).fillna(0).sum()), filed=g.filed.min(), url=g.url.iloc[-1]) if len(g) else None
        return buy, dict(first=s.traded.min(), n=len(s), filed=s.filed.min()) if len(s) else None
    return look


def by_chance(named, look, first, last, tries=20):
    """(share of the companies he named that his accounts had bought shortly before, the same share with the dates of the posts shuffled)."""
    x = named[(named["where"] == "own") & (named.day >= first) & (named.day <= last)].drop_duplicates(["t", "day"])
    if len(x) < 30:
        return None
    pick = random.Random(1)
    days = list(x.day)
    return [float(x.bought.notna().mean()), sum(look(t, pick.choice(days))[0] is not None for t in x.t for _ in range(tries)) / len(x) / tries]
