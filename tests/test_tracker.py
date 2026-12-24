"""Checks on made-up data with known answers."""
import datetime as dt, json, sys, unittest
from pathlib import Path
import numpy as np, pandas as pd
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tracker import build, congress, executive, extras, notify, prices, sec, signals


class HouseReport(unittest.TestCase):
    def test_rows(self):
        t = """ID Owner Asset Transaction Date Notification Amount Cap.
Alphabet Inc. - Class C Capital Stock P 11/06/2026 11/30/2026 $1,001 - $15,000
(GOOG) [ST]
F S : New
SP Amazon.com, Inc. - Common Stock S (partial) 11/06/2026 11/30/2026 $100,001 -
(AMZN) [ST] $250,000
F S : New
DC Anthropic, PBC - Class A Common P 11/27/2026 11/30/2026 $1,001 - $15,000
Stock (ANT) [ST]"""
        a, b, c = congress.parse_ptr(t)
        self.assertEqual((a["ticker"], a["side"], a["low"], a["high"], a["owner"]), ("GOOG", "buy", 1001, 15000, "self"))
        self.assertEqual((b["ticker"], b["side"], b["low"], b["high"], b["owner"], b["traded"]), ("AMZN", "sell", 100001, 250000, "spouse", "2026-11-06"))
        self.assertIsNone(c["ticker"])                      # a private company, not a listed stock


    def test_a_trade_that_continues_on_the_next_page(self):
        t = """SP Accenture plc Class A Ordinary Shares P 02/19/2026 02/28/2026 $1,001 - $15,000
Filing ID #20035402
ID Owner Asset Transaction Date Notification Amount Cap.
Type Date Gains >
$200?
(ACN) [ST]
F S : New
* For the complete list of asset type abbreviations"""
        a, = congress.parse_ptr(t)
        self.assertEqual((a["ticker"], a["asset"]), ("ACN", "Accenture plc Class A Ordinary Shares (ACN)"))

    def test_an_amended_report_does_not_count_twice(self):
        r = dict(pid="a", traded="2026-11-01", ticker="X", asset="X Inc", side="buy", low=1001, high=15000, owner="self")
        d = pd.DataFrame([dict(r, doc="1", filed="2026-11-10"), dict(r, doc="1", filed="2026-11-10"), dict(r, doc="2", filed="2026-11-20"), dict(r, doc="2", filed="2026-11-20", traded="2026-11-02")])
        self.assertEqual(list(congress.once(d).index), [0, 1, 3])


class Prices(unittest.TestCase):
    def answer(self, closes, end, last=None):
        t = [int(pd.Timestamp(f"2026-12-{21 + i} 14:30").timestamp()) for i in range(len(closes))]
        end = int(pd.Timestamp(end).timestamp())
        return json.dumps(dict(chart=dict(result=[dict(meta=dict(gmtoffset=-18000, currentTradingPeriod=dict(regular=dict(end=end)), regularMarketPrice=last, regularMarketTime=end), timestamp=t,
            indicators=dict(quote=[dict(close=closes, volume=[10] * len(closes))], adjclose=[dict(adjclose=closes)]))])))

    def test_an_unfinished_day_is_left_out(self):
        body, at = self.answer([10, 11, 12], "2026-12-23 21:00"), lambda h: int(pd.Timestamp(f"2026-12-23 {h}").timestamp())
        self.assertEqual(len(prices.read(body, at("17:00"))[0]), 2)
        self.assertEqual(len(prices.read(body, at("22:00"))[0]), 3)

    def test_a_close_that_is_not_in_the_table_yet(self):
        s, _ = prices.read(self.answer([10, 11, None], "2026-12-23 21:00", 12.5), int(pd.Timestamp("2026-12-24 00:10").timestamp()))
        self.assertEqual(s.close.iloc[-1], 12.5)

    def test_a_jump_drops_only_what_came_before(self):
        s, _ = prices.read(self.answer([1, 1, 50, 51], "2026-12-24 21:00"), int(pd.Timestamp("2026-12-25").timestamp()))
        self.assertEqual(list(s.close), [50, 51])
        self.assertIsNone(prices.read(b"{}", 0))

    def test_when_to_ask_again(self):
        day, today = pd.Timestamp("2026-12-23"), dt.date(2026, 12, 24)
        x = lambda last, got: dict(start=prices.START, got=got, adj=pd.Series([1.0], index=[pd.Timestamp(last)]))
        self.assertFalse(prices.due("A", x("2026-12-23", "2026-12-23"), day, {}, today))
        self.assertTrue(prices.due("A", x("2026-12-22", "2026-12-23"), day, {}, today))           # the close was missing last time
        self.assertFalse(prices.due("A", x("2026-01-05", "2026-12-22"), day, {"A": "2026-12-22"}, today))
        self.assertFalse(prices.due("A", None, day, {"A": "2026-12-22"}, today))
        self.assertTrue(prices.due("A", None, day, {}, today))


class Copying(unittest.TestCase):
    def setUp(self):
        d = pd.bdate_range(end=pd.Timestamp.now().normalize(), periods=6)
        self.d, self.m = d, build.Market(pd.DataFrame({"SPY": [100, 100, 100, 100, 100, 110.], "AAA": [10, 10, 20, 20, 40, 40.], "BBB": [np.nan, 5, 5, 5, 5, 5]}, index=d))

    def test_buys_the_day_after_filing(self):
        s = self.m.since("AAA", self.d[0].date().isoformat())       # bought at 10 on day 1, now 40
        self.assertAlmostEqual(s[0], 3)
        self.assertAlmostEqual(s[1], .1)

    def test_sells_when_they_disclose_selling(self):
        r = self.m.copy([("AAA", str(self.d[0].date())), ("BBB", str(self.d[0].date()))], [("AAA", str(self.d[2].date()))])
        self.assertAlmostEqual(r[2], .5)                             # half doubled, half flat
        self.assertAlmostEqual(r[4], 0)                              # AAA was sold on day 3, before its second doubling

    def test_a_filled_gap_is_not_a_close(self):
        m = build.Market(pd.DataFrame({"SPY": [100, 100, 100, 110.], "AAA": [10, 10, np.nan, np.nan]}, index=self.d[:4]))
        self.assertIsNone(m.since("AAA", str(self.d[0].date())))         # only the purchase day itself has a price

    def test_nothing_before_first_price(self):
        self.assertIsNone(self.m.since("ZZZ", "2020-01-01"))


FORM4 = """<XML><ownershipDocument><issuer><issuerCik>1</issuerCik><issuerName>Acme</issuerName><issuerTradingSymbol>ACME</issuerTradingSymbol></issuer>
<reportingOwner><reportingOwnerId><rptOwnerCik>42</rptOwnerCik><rptOwnerName>DOE JANE Q</rptOwnerName></reportingOwnerId><reportingOwnerRelationship><isDirector>1</isDirector><isOfficer>true</isOfficer><officerTitle>CEO</officerTitle></reportingOwnerRelationship></reportingOwner>
<aff10b5One>0</aff10b5One><nonDerivativeTable>%s</nonDerivativeTable></ownershipDocument></XML>"""
TRADE = """<nonDerivativeTransaction><transactionDate><value>2026-12-0%d</value></transactionDate><transactionCoding><transactionCode>%s</transactionCode></transactionCoding><transactionAmounts><transactionShares><value>%d</value></transactionShares>
<transactionPricePerShare><value>%d</value></transactionPricePerShare></transactionAmounts><postTransactionAmounts><sharesOwnedFollowingTransaction><value>900</value></sharesOwnedFollowingTransaction></postTransactionAmounts></nonDerivativeTransaction>"""


class Insiders(unittest.TestCase):
    def test_only_open_market_trades_are_kept_and_added_up(self):
        rows = sec.insider_rows(FORM4 % (TRADE % (1, "P", 100, 10) + TRADE % (2, "P", 100, 20) + TRADE % (3, "A", 5000, 0)), "a", "2026-12-04", "u")
        self.assertEqual(len(rows), 1)
        r = rows[0]
        self.assertEqual((r["side"], r["shares"], r["price"], r["value"], r["traded"], r["who"], r["role"]), ("buy", 200, 15, 3000, "2026-12-02", "JANE Q DOE", "CEO, Director"))


    def test_symbols(self):
        self.assertEqual([sec.symbol(s) for s in ("N/A", "(n.a.)", "NONE", None, "NYSE: TRN", "BRK.B", "HEI, HEI.A")], [None, None, None, None, "TRN", "BRK-B", "HEI"])

    def test_impossible_numbers(self):
        days = pd.bdate_range("2026-01-01", "2026-12-23")
        d = pd.DataFrame([dict(filed="2026-03-03", traded="2026-03-02", ticker=t, price=p, value=v) for t, p, v in (("A", 11, 1e5), ("A", 5000, 1e8), ("S", 100, 1e5), ("A", 10, 5e9), ("Z", 9e9, 1.0))])
        x = sec.doubtful(d, pd.DataFrame({"A": 10.0, "S": 10.0}, index=days), {"S": [("2026-06-01", 10.0)]}, {"A": 1e5})
        self.assertEqual(list(x.value.isna()), [False, True, False, True, False])     # S split ten for one after the trade; Z has no price to compare


class Administration(unittest.TestCase):
    def test_company_names(self):
        names = {"KHC": "KRAFT HEINZ CO", "ADP": "AUTOMATIC DATA PROCESSING IN", "GOOG": "ALPHABET INC", "GOOGL": "ALPHABET INC", "AAA": "TWIN CORP", "BBB": "TWIN INC"}
        find = extras.matcher(names, dict.fromkeys(names, 50))
        got = [executive.company(n, find) for n in ("KRAFT HEINZ CO COM", "AUTOMATIC DATA PROCESSIN", "ALPHABET INC CL C", "ALPHABET INC", "TWIN CORP", "KRAFT FOODS")]
        self.assertEqual(got, ["KHC", "ADP", "GOOG", "GOOGL", None, None])

    def test_one_holder_for_each_cabinet_post(self):
        p = {k: dict(serving=True, title=t, since=d) for k, t, d in (("a", "Secretary of Labor", "2025-03-10"), ("b", "Secretary of Labor", "2026-03-12"), ("c", "Member, Board of Governors", "2020-01-01"), ("d", "Member, Board of Governors", "2025-01-01"))}
        executive.one_each(p)
        self.assertEqual([x["serving"] for x in p.values()], [False, True, True, True])

    def test_repeated_trades_become_one_line(self):
        r = dict(filed="2026-12-01", traded="2026-11-01", ticker="KHC", side="buy", code="common_stock", low=1001, high=15000)
        x = build.together([r, dict(r, traded="2026-11-05"), dict(r, side="sell", high=None)])
        self.assertEqual([(i["side"], i["low"], i["high"], i["n"], i["traded"]) for i in x], [("buy", 2002, 30000, 2, "2026-11-05"), ("sell", 1001, 1001, 1, "2026-11-01")])


class Names(unittest.TestCase):
    def test_company_match_needs_one_answer(self):
        f = extras.matcher({"LMT": "Lockheed Martin Corporation", "AAA": "Apex Holdings", "BBB": "Apex Inc."})
        self.assertEqual(f("LOCKHEED MARTIN CORP"), "LMT")
        self.assertIsNone(f("APEX LLC"))
        self.assertEqual([extras.owner(n, f) for n in ("ELECTRIC BOAT CORPORATION", "THE BOEING COMPANY", "LOCKHEED MARTIN CORP", "APEX LLC")], ["GD", "BA", "LMT", None])


class Signals(unittest.TestCase):
    def table(self, rows):
        return pd.DataFrame([dict(who=w, grp="gov", t=t, side=s, filed=f, traded=f, amt=1000.0, low=1001, act="") for w, t, s, f in rows]).sort_values("filed").reset_index(drop=True)

    def test_three_people_close_together_and_only_once(self):
        E = self.table([("a", "X", "buy", "2026-01-01"), ("b", "X", "buy", "2026-01-20"), ("b", "X", "buy", "2026-01-25"), ("c", "X", "buy", "2026-02-10"), ("d", "X", "buy", "2026-02-12"), ("a", "Y", "buy", "2026-01-01"), ("b", "Y", "buy", "2026-03-01"), ("c", "Y", "buy", "2026-05-01")])
        self.assertEqual([(t, s, d) for t, s, d, _ in signals.clusters(E, 3)], [("X", "buy", "2026-02-10")])

    def test_a_stock_everyone_always_buys_is_not_unusual(self):
        days = pd.date_range("2024-01-01", "2026-06-01", freq="20D").strftime("%Y-%m-%d")
        E = self.table([(w, "X", "buy", d) for d in days for w in "abcd"])
        late = [d for _, _, d, _ in signals.clusters(E, 3) if d > "2025-01-01"]
        self.assertEqual(late, [])

    def test_a_record_never_uses_the_future(self):
        d = pd.bdate_range("2024-01-01", periods=400)
        up = np.where(np.arange(400) < 200, 10.0, 20.0)                      # doubles on day 200
        m = build.Market(pd.DataFrame({"SPY": np.full(400, 100.0), "X": up}, index=d))
        E = self.table([("a", "X", "buy", str(d[i].date())) for i in (100, 210, 230, 390)])
        signals.records(E, signals.Paths(m))
        self.assertEqual(list(E.n), [0, 0, 0, 0])                             # one to three filings are too few for a record; bought on day 101, finished on day 227
        self.assertEqual(list(E.rec[:2]), [0, 0])                             # nothing had finished yet
        self.assertAlmostEqual(E.rec[2], 1 / 6)                               # doubled, from a single filing

    def test_report_card_sees_a_real_edge_and_no_edge(self):
        rng = np.random.default_rng(1)
        d, n = pd.bdate_range("2017-01-02", periods=2000), 60
        spy, r = rng.normal(.0004, .01, 2000), rng.normal(0, .01, (2000, n))
        P = signals.Paths(build.Market(pd.DataFrame(100 * np.cumprod(1 + r + spy[:, None] + np.where(np.arange(n) < 30, .001, 0), 0), index=d, columns=[f"S{i}" for i in range(n)]).assign(SPY=100 * np.cumprod(1 + spy))))
        when = [str(d[i].date()) for i in range(50, 1700, 55)][:30]
        good, none = signals.test(P, [f"S{i}" for i in range(30)], when), signals.test(P, [f"S{i}" for i in range(30, 60)], when)
        self.assertEqual(signals.verdict(good | dict(side="buy"), 10), "good")
        self.assertNotEqual(signals.verdict(none | dict(side="buy"), 10), "good")
        self.assertAlmostEqual(good["m6"], 14, delta=5)

    def test_contract_must_be_the_largest_in_a_year_and_come_after_the_purchase(self):
        E = self.table([("c-a", "X", "buy", "2026-03-01"), ("c-b", "X", "buy", "2026-03-20")])
        a = [("X", "2026-02-01", 5e7, "NASA", "2026-02-08"), ("X", "2026-03-10", 9e7, "NASA", "2026-03-17"), ("X", "2026-04-01", 6e7, "NASA", "2026-04-08")]
        x = signals.before_contract(E, a)
        self.assertEqual(list(zip(x.who, x.award, x.known)), [("c-a", "2026-03-10", "2026-03-17")])

    def test_trades_from_years_ago_are_left_out(self):
        d = pd.DataFrame([dict(pid="a", ticker="X", side="buy", filed="2026-12-22", traded=t, low=1001, high=15000, code="ST", url="") for t in ("2020-04-16", "2026-11-30")])
        keep, signals.fund_moves = signals.fund_moves, lambda f: pd.DataFrame(columns=["m", "t", "w", "pw", "act", "filed"])
        try:
            E = signals.events(d, {"a": {}}, None, None)
        finally:
            signals.fund_moves = keep
        self.assertEqual(list(E.traded), ["2026-11-30"])

    def test_a_missing_name_does_not_stop_the_run(self):
        self.assertEqual((sec.flip("DOE JANE Q"), sec.flip(float("nan")), sec.flip(None)), ("JANE Q DOE", "Unknown", "Unknown"))

    def test_email(self):
        a = dict(id="1", kind="heavy", t="X", side="buy", date="2026-12-20", title="3 strong performers bought within 45 days", who=[dict(id="c-a", n="Ann @Lee", rec=2.5)], more=2, s=5, why="")
        title, text = notify.message([a], [dict(key="heavy", m6=5.4, verdict="maybe")], {"X": "Acme"}, "https://x/")
        self.assertEqual(title, "1 trade alert: X")
        self.assertIn("5.4 points ahead", text)
        self.assertNotIn("@", text)


if __name__ == "__main__":
    unittest.main()
