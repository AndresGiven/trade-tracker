"""Emails new alerts. It opens an issue in this repository that mentions the owner, and GitHub emails it to them.

usage: python -m tracker.notify            (GITHUB_TOKEN and GITHUB_REPOSITORY are set by GitHub Actions)
       python -m tracker.notify --show     prints the message and sends nothing
"""
import datetime as dt, json, os, sys
from .common import OUT, STATE

ORDER = ["heavy", "groups", "contract", "committee", "size", "first", "insiders", "chief"]
HEAD = dict(heavy="Heavy hitters moving together", groups="Several groups buying at once", contract="Bought before a big government contract (the timing alone doesn't show anyone knew)", committee="Committee members buying what they oversee",
            size="Far above their normal size", first="First purchase in years", insiders="Insiders buying together", chief="Chief executives and finance chiefs buying")
GROUPS = ("heavy", "groups", "insiders")                # alerts about several people
WORDS = dict(good="It has beaten the S&P 500 by more than luck explains.", maybe="It has been ahead of the S&P 500, but luck could explain it.", even="That is about the same as the S&P 500.", bad="It has not beaten the S&P 500.", early="There isn't enough history to judge it yet.")


def message(new, card, names, site):
    """(title, text) of the email."""
    by = {}
    for a in new:
        by.setdefault(a["kind"], []).append(a)
    test = {r["key"]: r for r in card}
    lines, plain = [], lambda s: str(s or "").replace("|", "/").replace("@", "").replace("<", "").replace(">", "")
    for kind in sorted(by, key=ORDER.index):
        l = sorted(by[kind], key=lambda a: -a["s"])
        r = test.get(kind) or {}
        gap = r.get("m6")
        lines.append(f"### {HEAD[kind]}")
        lines.append("*Past record of this signal: " + (f"stocks it picked were {abs(gap):.1f} points {'ahead of' if gap > 0 else 'behind'} the S&P 500 after six months, on average. " if gap is not None else "") + WORDS[r.get("verdict", "early")] + "*\n")
        for a in l[:8]:
            who = ", ".join(plain(w["n"]) + (f" ({w['rec']:+.1f})" if w.get("rec") is not None else "") for w in a["who"][:6]) + (f" and {len(a['who']) + a['more'] - 6} more" if len(a["who"]) + a["more"] > 6 else "")
            lines.append(f"- **[{a['t']}]({site}#t-{a['t']})** {plain(names.get(a['t'], ''))}: {plain(a['title'])}. {who}." + (f" {plain(a['why'])}." if a["why"] else ""))
        if len(l) > 8:
            lines.append(f"- and {len(l) - 8} more on [the alerts page]({site}#alerts)")
        lines.append("")
    top = sorted(new, key=lambda a: (ORDER.index(a["kind"]), -a["s"]))
    stocks = list(dict.fromkeys(a["t"] for a in top))
    title = f"{len(new)} trade alert{'s' if len(new) > 1 else ''}: " + ", ".join(stocks[:5]) + (f" and {len(stocks) - 5} more" if len(stocks) > 5 else "")
    lines.append("The number after a name is that person's record: how many points their earlier purchases ran ahead of the S&P 500 over six months, on average.")
    lines.append(f"\n[All alerts]({site}#alerts) · [How each signal has done]({site}#report)\n\nTrades are disclosed late, by up to 45 days, so these show agreement after the fact. This is information, not advice.")
    return title, "\n".join(lines)


def main():
    d, book = json.loads((OUT / "signals.json").read_text()), STATE / "alerts_sent.json"
    first = not book.exists()
    sent = {} if first else json.loads(book.read_text())
    since = (dt.date.today() - dt.timedelta(days=4 if first else 30)).isoformat()          # don't start with months of old alerts
    new = [a for a in d["alerts"] if a["id"] not in sent and a["date"] >= since]
    # when late data moves the day a group formed, the alert gets a new id but is no news
    told = {(k, t, side, dt.date.fromisoformat(day)) for _, day, k, t, side, _ in sent.values() if k in GROUPS}
    new = [a for a in new if not any((a["kind"], a["t"], a["side"]) == x[:3] and abs((dt.date.fromisoformat(a["date"]) - x[3]).days) <= 30 for x in told)]
    owner, repo = os.environ.get("GITHUB_REPOSITORY", "owner/trade-tracker").split("/")
    if new:
        title, text = message(new, d["card"], d["names"], f"https://{owner.lower()}.github.io/{repo}/")
        text += f"\n\n@{owner}"
        if "--show" in sys.argv:
            print(title + "\n\n" + text)
            return
        from .archive import github
        x = github(f"https://api.github.com/repos/{owner}/{repo}/issues", json.dumps(dict(title=title, body=text[:60000])).encode())
        print("sent:", x["html_url"])
    elif "--show" in sys.argv:
        return print("nothing new")
    # every alert ever given is kept, with the day it was given: the honest record of how they do from here on
    sent |= {a["id"]: [dt.date.today().isoformat(), a["date"], a["kind"], a["t"], a["side"], a["s"]] for a in d["alerts"] if a["id"] not in sent}
    book.write_text(json.dumps(sent))


if __name__ == "__main__":
    main()
