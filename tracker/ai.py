"""Small, labelled files for AI assistants, made from the website's own data.

The lookup program in mcp/ reads them. Its free plan allows very little work per question, so everything is
sorted, cut and named here, and each question needs only one or two small files.
"""
import json, re, shutil, unicodedata, zlib
from collections import defaultdict
from .build import SITE
from .common import OUT

MOST = 25                       # trades listed for one person and day among the newest disclosures
FILES = 800                     # people and stocks are spread over this many files each; a multiple of build.SHARDS
KIND = dict(congress="Congress", executive="Trump and the administration", fund="Fund manager", insider="Company insider", activist="Owner of more than 5%")
ACT = dict(new="new", add="added", cut="reduced", exit="sold out", held="unchanged")
VERDICT = dict(good="Beat the S&P 500 by more than luck explains", maybe="Ahead of the S&P 500, but could be luck", even="About the same as the S&P 500", bad="Didn't beat the S&P 500", early="Too early to tell")
# Words in thousands of names. The lookup program ignores them too, so this list is published with the files.
COMMON = "the of and inc llc lp llp ltd corp co company capital management partners advisors advisers advisory group trust fund funds holdings financial investment investments wealth asset associates services international plc na sa".split()

NOTES = dict(
    congress="Members have up to 45 days to disclose a trade and report only a dollar range. copy_vs_sp500 is in percentage points a year: buying each disclosed purchase the day after it was filed and selling when a sale was disclosed, against the S&P 500, before costs and taxes. Past results don't predict future ones.",
    executive="From reports to the Office of Government Ethics, which can arrive weeks late. The reports don't say who made each decision, and the President's run to thousands of trades, so read them as what the accounts did, not as personal picks.",
    fund="Quarterly Form 13F, filed up to 45 days after the quarter ends, so positions may have changed since. Short positions, cash and most foreign stocks aren't reported. tested_edge_vs_sp500 is the long-run result of copying each filing, in points a year.",
    insider="Open-market trades in the insider's own company, reported within two business days. dollars is empty where the numbers in the filing don't fit the stock's price. A pre-scheduled plan means the trade was arranged in advance.",
    activist="Anyone who reported owning more than 5% of a company. A 13D means they may push for changes; a 13G means they say they won't.",
    post="Tone is a computer's guess. Price moves run from the last close before the post; a move after a post doesn't show that the post caused it.")


def words(s):
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower().replace("'", "")
    return re.findall(r"[a-z0-9]+", s)


def spot(key):
    return zlib.crc32(key.encode()) % FILES


def write(name, data):
    p = OUT / "ai" / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, separators=(",", ":"), ensure_ascii=False, allow_nan=False))


def read(name):
    return json.loads((OUT / name).read_text())


def rows(name):
    d = read(name)
    return [dict(zip(d["cols"], r)) for r in d["rows"]]


def full(d):
    """Leave out what is empty: it costs the reader words and says nothing."""
    return {k: v for k, v in d.items() if v is not None and v != "" and v != [] and v != {}}


def some(d):
    """Only the counts above zero."""
    return {k: v for k, v in d.items() if v}


def table(columns, data):
    data = list(data)
    return dict(columns=columns.split(), rows=data) if data else None


def r1(x):
    return None if x is None else round(x, 1)


def safe(u):
    return u if str(u or "").startswith("https://") else None


def person(p, d):
    """Everything about one person or firm, cut to what fits in an answer."""
    k, t = p["k"], d["trades"]
    out = dict(name=p["n"], about=p["sub"], last_filed=p["last"])                 # the lookup program adds the group's note and the page's address
    if k in ("congress", "executive"):
        by = defaultdict(lambda: [0, 0, ""])
        for x in d["top"]:
            by[x[0]] = [x[2], x[3], x[4]]
        if not by:
            for x in t:
                if x[2] and x[4] in ("buy", "sell"):
                    y = by[x[2]]
                    y[x[4] == "sell"] += ((x[5] or 0) + (x[6] or x[5] or 0)) / 2
                    y[2] = max(y[2], x[0])
        top = sorted(by.items(), key=lambda x: -x[1][0] - x[1][1])[:15]
        out |= dict(committees=p["com"], trades_past_year=p["cnt"], dollars_traded_past_year_estimate=p["vol"], late_filings_past_year=p["late"],
                    copy_vs_sp500={f"{y}_year": r1(v[0] - v[1]) for y, v in d["score"].items()}, scanned_reports_not_read_yet=[u for u in map(safe, d["scans"]) if u],
                    most_traded=table("ticker bought_estimate sold_estimate last_filed", ([a, *b] for a, b in top)),
                    trades_on_file=d["total"], trades=table("made_public traded ticker asset action min_dollars max_dollars owner filing", ([*x[:4], x[4], x[5], x[6], (x[7] or "").replace("not_indicated", "") or None, safe(x[8])] for x in t[:60])))
        if p.get("n1") and p["n1"] >= 5:
            out["purchases_past_year_vs_sp500"] = dict(count=p["n1"], average_gap_points=r1(p["avg1"]), percent_ahead=r1(p["win1"]))
    elif k == "fund":
        line = lambda h: [h[0], h[1], r1(h[4]), r1(h[5]), h[3], ACT[h[6]], r1(h[7]) if h[6] in ("add", "cut") else None, h[8]]
        cols = "ticker company percent_of_portfolio percent_before value_dollars change share_change_percent dollars_bought_or_sold"
        # the lookup program picks the biggest buys and sales out of these rows
        rank = lambda key: sorted(range(len(t)), key=lambda i: key(t[i]))
        rest = set(rank(lambda h: -(h[3] or 0))[:50]) | set(rank(lambda h: -(h[8] or 0))[:10]) | set(rank(lambda h: h[8] or 0)[:10])
        out |= dict(holdings_on=p["q"], portfolio_dollars=p["val"], holdings_count=p["cnt"], top5_percent=r1(p["top5"]), new_positions=p["new"], sold_out_positions=p["out"], vs_sp500_since_filing_points=r1(p["since"]),
                    tested_edge_vs_sp500=r1(p["gapL"]), tested_years=p["yrs"], values_look_wrong_at_source=p["bad"] or None, filing=safe(d["url"]),
                    trades=table(cols, (line(t[i]) for i in sorted(rest, key=lambda i: -(t[i][3] or 0)))),
                    options=table("ticker company type value_of_shares_covered", (o for o in d["opts"][:15])))
    elif k == "insider":
        out |= dict(bought_past_year=p["vol"], sold_past_year=p["sold"], purchases_vs_sp500_points=r1(p["avg1"]),
                    trades=table("made_public traded ticker company action dollars shares price role pre_scheduled_plan shares_owned_after filing", ([*x[:8], x[9], bool(x[10]), x[11], safe(x[8])] for x in t[:40])))
    else:
        out["trades"] = table("made_public event_date ticker company form percent_owned shares filing", ([*x[:7], safe(x[7])] for x in t[:40]))
    return full(out)


def told(card, kind, side="buy"):
    r = card.get(kind + "sell") if side == "sell" else card.get(kind)
    return full(dict(verdict=VERDICT[r["verdict"]], average_vs_sp500_after_6_months_points=r1(r.get("m6")), times_tested=r["n"])) if r else dict(verdict="Not tested")


def post(x):
    """[id, day, time, ticker, where, tone, text, archive page, deleted, moves, bought, sold]"""
    m = [r1(v) for v in x[9]]
    return [x[1], x[2], x[3], (x[6] or "")[:400], dict(own="his own words", shared="quoted or reposted", media="in a video or picture he shared")[x[4]], {1: "positive", -1: "critical"}.get(x[5], "neutral"), *m[:6],
            bool(x[8]), f"https://truthsocial.com/@realDonaldTrump/{x[0]}" if not x[8] else f"https://www.trumpstruth.org/statuses/{x[7]}" if x[7] else None]


POSTS = "day time_eastern ticker text where tone_guess next_close_percent sp500_next_close 5_day_percent sp500_5_day 21_day_percent sp500_21_day deleted link"


def stock(r, d, card):
    f = d.get("funds", [])
    # tracked managers first: they are the ones people ask about
    f = sorted(f, key=lambda x: (-x[7], -x[2]))[:20]
    return full(dict(ticker=r["t"], name=r["n"], sector=r["sec"], price=r["p"], change_percent=full(dict(week=r1(r["d5"]), month=r1(r["m1"]), quarter=r1(r["m3"]), year=r1(r["y1"]), from_1_year_high=r1(r["hi"]))),
        agreement_score_of_100=r["sc"], groups_buying=r["src"],
        past_90_days=some(dict(congress_buyers=r["cb"], congress_sellers=r["cs"], administration_buyers=r["eb"], administration_sellers=r["es"], insiders_buying=r["ib"], insider_dollars_bought=r["iv"], insider_dollars_sold=r["isv"])),
        fund_managers=some(dict(holding=r["fh"], opened=r["fn"], sold_out=r["fx"], tracked_holding=r["th"], tracked_opened=r["tn"], tracked_added=r["ta"], tracked_reduced=r["tc"], tracked_sold_out=r["tx"])),
        short_interest_days_to_cover=r1(r.get("sd")), federal_contracts_past_year=r.get("gc"), lobbying_last_quarter=r.get("lb"),
        alerts=[full(dict(date=a[0], direction=a[2], what=a[3], why=a[4], who=[w[1] for w in a[5]], how_this_kind_of_alert_has_done=told(card, a[1], a[2]))) for a in d.get("alerts", [])[:6]],
        congress=table("made_public name action min_dollars max_dollars party filing", ([x[0], x[2], x[3], x[4], x[5], x[7], safe(x[6])] for x in d.get("congress", [])[:30])),
        administration=table("made_public name action min_dollars max_dollars title trades filing", ([x[0], x[2], x[3], x[4], x[5], x[7], x[8], safe(x[6])] for x in d.get("executive", [])[:20])),
        insiders=table("made_public name role action dollars price pre_scheduled_plan filing", ([x[0], x[2], x[3], x[4], x[5], x[6], bool(x[8]), safe(x[7])] for x in d.get("insiders", [])[:30])),
        owners_above_5_percent=table("made_public name form percent_owned filing", ([x[0], x[2], x[3], x[4], safe(x[5])] for x in d.get("stakes", [])[:15])),
        fund_holders=table("name value_dollars percent_of_their_portfolio change share_change_percent tracked_closely", ([x[1], x[2], r1(x[3]), ACT[x[4]], r1(x[5]) if x[4] in ("add", "cut") else None, bool(x[7])] for x in f)),
        trump_posts=table(POSTS, (post(x[1:]) for x in d.get("posts", [])[:12]))))


LISTS = dict(       # name: (what it is, who qualifies, sort key, columns)
    several_groups=("Stocks that several groups (fund managers, Congress, insiders, activists) are buying now. The score adds up to 25 points for each group; it is a summary of activity, not a tested signal.", lambda r: r["src"] >= 2, lambda r: r["sc"], dict(score="sc", groups="src", tracked_funds_opened="tn", tracked_funds_added="ta", congress_buyers_90_days="cb", insider_dollars_bought_90_days="iv")),
    fund_buying=("Stocks the most tracked fund managers opened or added last quarter.", lambda r: r["tn"] + r["ta"], lambda r: r["tn"] * 2 + r["ta"] - r["tc"] - 2 * r["tx"], dict(tracked_opened="tn", tracked_added="ta", tracked_reduced="tc", tracked_sold_out="tx", all_managers_holding="fh")),
    fund_selling=("Stocks the most tracked fund managers cut or left last quarter.", lambda r: r["tc"] + r["tx"], lambda r: r["tx"] * 2 + r["tc"] - r["ta"] - 2 * r["tn"], dict(tracked_sold_out="tx", tracked_reduced="tc", tracked_opened="tn", tracked_added="ta", all_managers_holding="fh")),
    fund_most_held=("Stocks held by the most fund managers.", lambda r: r["fh"], lambda r: r["fh"], dict(all_managers_holding="fh", value_dollars="fv", tracked_holding="th")),
    congress_buying=("Stocks the most members of Congress bought in the past 90 days.", lambda r: r["cb"], lambda r: (r["cb"], -r["cs"]), dict(members_buying="cb", members_selling="cs")),
    congress_selling=("Stocks the most members of Congress sold in the past 90 days.", lambda r: r["cs"], lambda r: (r["cs"], -r["cb"]), dict(members_selling="cs", members_buying="cb")),
    administration_buying=("Stocks the President and senior officials bought most, net, in the past 90 days.", lambda r: (r["en"] or 0) > 0, lambda r: r["en"], dict(net_dollars="en", officials_buying="eb", officials_selling="es")),
    administration_selling=("Stocks the President and senior officials sold most, net, in the past 90 days.", lambda r: (r["en"] or 0) < 0, lambda r: -r["en"], dict(net_dollars="en", officials_buying="eb", officials_selling="es")),
    insider_buying=("Companies whose insiders bought the most stock on the open market in the past 90 days.", lambda r: r["iv"], lambda r: r["iv"], dict(insiders_buying="ib", dollars_bought="iv", dollars_sold="isv", chief_executives_buying="ceo")),
    insider_selling=("Companies whose insiders sold the most stock in the past 90 days.", lambda r: r["isv"], lambda r: r["isv"], dict(dollars_sold="isv", dollars_bought="iv", insiders_buying="ib")),
    short_interest=("Stocks that would take short sellers the most days to buy back.", lambda r: r.get("sd"), lambda r: r["sd"], dict(days_to_cover="sd", shares_short="si")),
    federal_contracts=("Companies with the most federal contract money in the past year.", lambda r: r.get("gc"), lambda r: r["gc"], dict(contract_dollars="gc", congress_buyers_90_days="cb")),
    lobbying=("Companies that spent the most on lobbying last quarter.", lambda r: r.get("lb"), lambda r: r["lb"], dict(lobbying_dollars="lb", contract_dollars="gc")),
    near_high=("Widely held stocks closest to their one-year high.", lambda r: r["hi"] is not None and r["fh"] >= 100, lambda r: (r["hi"], r["fh"]), dict(percent_from_high="hi", year_percent="y1")),
    far_below_high=("Widely held stocks furthest below their one-year high.", lambda r: r["hi"] is not None and r["fh"] >= 100, lambda r: -r["hi"], dict(percent_from_high="hi", year_percent="y1")))


def rankings(people):
    """The people worth listing for each group, with the figures an assistant can sort by."""
    pick = lambda k: [p for p in people if p["k"] == k]
    gov = dict(name="n", about="sub", trades_past_year="cnt", dollars_traded_past_year="vol", copy_vs_sp500_1_year="gap1", copy_vs_sp500_3_years="gap3", copy_vs_sp500_5_years="gap5", late_filings_past_year="late", last_filed="last", serving="on", id="id")
    return dict(
        congress=([p for p in pick("congress") if p["on"] or p["cnt"]], gov),
        executive=(pick("executive"), {k: v for k, v in gov.items() if not k.startswith("copy_vs_sp500_3") and not k.startswith("copy_vs_sp500_5")}),
        fund=([p for p in pick("fund") if p["tr"]], dict(name="n", firm="sub", portfolio_dollars="val", holdings="cnt", tested_edge_vs_sp500="gapL", tested_years="yrs", vs_sp500_since_filing="since", well_known="star", last_filed="last", id="id")),
        insider=(sorted((p for p in pick("insider") if p["vol"]), key=lambda p: -p["vol"])[:400], dict(name="n", about="sub", ticker="t", bought_past_year="vol", sold_past_year="sold", purchases_vs_sp500="avg1", last_filed="last", id="id")),
        activist=(sorted((p for p in pick("activist") if p["act13d"]), key=lambda p: p["last"], reverse=True)[:400], dict(name="n", about="sub", reports="cnt", activist_reports_13d="act13d", last_filed="last", id="id")))


def names(people, stocks):
    """Search index: one small file for each pair of letters that a word in a name can start with."""
    index = defaultdict(dict)
    entries = []
    for p in people:
        rank = dict(congress=3, executive=4, fund=1, insider=1, activist=0)[p["k"]] + (3 if p.get("star") else 1 if p.get("tr") else 0) + (1 if p.get("on") else 0)
        entries.append(([p["id"], p["n"], KIND[p["k"]], (p["sub"] or "")[:60], rank], words(p["n"]) + (words(p["sub"]) if p["k"] == "fund" else [])))
    for r in stocks:
        entries.append(([r["t"], r["n"], "Stock", "", 6 if r["fh"] >= 1000 else 3 if r["fh"] >= 200 else 2], words(r["n"]) + [r["t"].lower()] + words(r["t"])))
    for i, (e, ws) in enumerate(entries):
        rare = [w for w in ws if w not in COMMON]                   # a firm named only with common words is listed under those
        for w in rare or ws:
            if len(w) > 1:
                index[w[:2]][i] = e
        if e[2] == "Stock" and len(e[0]) == 1:
            index[e[0].lower() + "_"][i] = e
    for k, v in index.items():
        write(f"names/{k}.json", sorted(v.values(), key=lambda e: -e[4]))
    return sorted(index)


def build():
    if (OUT / "ai").exists():
        shutil.rmtree(OUT / "ai")
    people, stocks, meta, sig = rows("people.json"), rows("stocks.json"), read("meta.json"), read("signals.json")
    card = {r["key"]: r for r in sig["card"]}
    n = meta["shards"]
    assert FILES % n == 0
    for folder, items, key, make in (("people", people, "id", lambda p, d: person(p, d)), ("stocks", stocks, "t", lambda r, d: stock(r, d, card))):
        groups = defaultdict(list)
        for x in items:
            groups[spot(x[key]) % n].append(x)
        for i, g in groups.items():
            data, out = read(f"{folder}/{i}.json"), defaultdict(dict)
            for x in g:
                if x[key] in data:
                    out[spot(x[key])][x[key]] = make(x, data[x[key]])
            for j, v in out.items():
                write(f"{folder}/{j}.json", v)
    for name, (about, keep, order, cols) in LISTS.items():
        got = sorted((r for r in stocks if keep(r)), key=order, reverse=True)[:100]
        write(f"lists/{name}.json", dict(about=about, **(table("ticker name sector price month_percent " + " ".join(cols), ([r["t"], r["n"], r["sec"], r["p"], r1(r["m1"])] + [r1(v) if isinstance(v := r.get(c), float) else v for c in cols.values()] for r in got)) or dict(columns=[], rows=[]))))
    for k, (got, cols) in rankings(people).items():
        write(f"rankings/{k}.json", dict(kind=KIND[k], note=NOTES[k], columns=list(cols), rows=[[r1(v) if isinstance(v := p.get(c), float) else v for c in cols.values()] for p in got]))
    # feed rows: [made public, traded, id, name, kind, ticker, text, action, amount, upper amount, link, about]
    # one filing can hold a thousand trades, which would crowd out everyone else, so only its largest are listed
    feed, crowd = defaultdict(list), defaultdict(list)
    size = lambda r: r[9] or r[8] or 0
    data = read("feed.json")
    for r in data:
        crowd[r[0], r[2]].append(size(r))
    least = {k: sorted(v, reverse=True)[MOST - 1] for k, v in crowd.items() if len(v) > MOST}
    room = defaultdict(lambda: MOST)
    for r in data:
        k = r[0], r[2]
        if size(r) < least.get(k, 0) or not room[k]:
            continue
        room[k] -= 1
        feed[r[4]].append([r[0], r[1], r[3], r[11], r[5], r[6], r[7], r[8], r[9], safe(r[10])])
    for k in KIND:
        last = "percent_owned _" if k == "activist" else "portfolio_dollars _" if k == "fund" else "dollars _" if k == "insider" else "min_dollars max_dollars"
        when = dict(fund="quarter_end", activist="event_date").get(k, "traded")
        cols = f"made_public {when} name about ticker detail action {last} filing".split()
        drop = cols.index("_") if "_" in cols else None
        write(f"latest/{k}.json", dict(kind=KIND[k], note=NOTES[k], total=len(feed[k]), columns=[c for c in cols if c != "_"], rows=[[v for i, v in enumerate(r) if i != drop] for r in feed[k][:1500]], most=MOST))
    write("alerts.json", dict(kinds={f"{k}_{side}": told(card, k, side) for k, side in sorted({(a["kind"], a["side"]) for a in sig["alerts"]})},
        columns="public_since kind ticker company action what why who filing".split(),
        rows=[[a["date"], a["kind"], a["t"], sig["names"].get(a["t"]), a["side"], a["title"], a["why"], [w["n"] for w in a["who"][:5]], safe(a["url"])] for a in sig["alerts"][:1000]]))
    good = sum(r["verdict"] == "good" for r in sig["card"])
    write("report.json", dict(summary=f"{good or 'None'} of the {len(sig['card'])} signals tested did better than luck could explain." if sig["card"] else "Not available today.",
        method="Each time a signal went off in the past, the stock was bought at the next close after the news was public and compared with the S&P 500, dividends included, before costs and taxes. luck_percent is the chance that luck alone would look this good.",
        columns="signal about action times_tested average_3_months average_6_months average_12_months percent_ahead_after_6_months luck_percent verdict".split(),
        rows=[[r["name"], r["about"], r["side"], r["n"], r1(r.get("m3")), r1(r.get("m6")), r1(r.get("m12")), r1(r.get("win")), r1(r.get("luck")), VERDICT[r["verdict"]]] for r in sig["card"]]))
    if (OUT / "posts.json").exists():
        d = read("posts.json")
        latest = [x for y in d["years"][:2] for x in read(f"posts/{y}.json")]
        latest = sorted(latest, key=lambda x: (x[1], x[2]), reverse=True)[:300]
        write("posts.json", dict(note=NOTES["post"], naming_companies=table(POSTS, (post(x) for x in sorted(d["named"], key=lambda x: (x[1], x[2]), reverse=True)[:400])),
            latest=table("day time_eastern type text quoted_text companies link", ([x[1], x[2], x[3], (x[4] or "")[:600], (x[5] or "")[:300] or None, x[10], f"https://truthsocial.com/@realDonaldTrump/{x[0]}"] for x in latest))))
    write("index.json", dict(files=FILES, site=SITE, kinds=KIND, notes=NOTES, common=COMMON, pairs=names(people, stocks), updated=meta["built"], prices_as_of=meta["priced"], funds_quarter=meta["quarter"], people=meta["counts"], stocks=meta["stocks"],
        sources=[full(dict(name=s["name"], newest=s["newest"], working=s["ok"])) for s in meta["sources"]]))
    size = [f.stat().st_size for f in (OUT / "ai").rglob("*.json")]
    print(f"ai: {len(size):,} files, {sum(size) / 1e6:.0f} MB, largest {max(size) / 1e3:.0f} KB")
