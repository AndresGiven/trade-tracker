"""Checks on made-up data with known answers."""
import datetime as dt, sys, unittest
from pathlib import Path
import numpy as np, pandas as pd
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tracker import build, congress, executive, extras, sec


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


class Administration(unittest.TestCase):
    def test_company_names(self):
        names = {"KHC": "KRAFT HEINZ CO", "ADP": "AUTOMATIC DATA PROCESSING IN", "GOOG": "ALPHABET INC", "GOOGL": "ALPHABET INC", "AAA": "TWIN CORP", "BBB": "TWIN INC"}
        find = extras.matcher(names, dict.fromkeys(names, 50))
        got = [executive.company(n, find) for n in ("KRAFT HEINZ CO COM", "AUTOMATIC DATA PROCESSIN", "ALPHABET INC CL C", "ALPHABET INC", "TWIN CORP", "KRAFT FOODS")]
        self.assertEqual(got, ["KHC", "ADP", "GOOG", "GOOGL", None, None])

    def test_repeated_trades_become_one_line(self):
        r = dict(filed="2026-12-01", traded="2026-11-01", ticker="KHC", side="buy", code="common_stock", low=1001, high=15000)
        x = build.together([r, dict(r, traded="2026-11-05"), dict(r, side="sell", high=None)])
        self.assertEqual([(i["side"], i["low"], i["high"], i["n"], i["traded"]) for i in x], [("buy", 2002, 30000, 2, "2026-11-05"), ("sell", 1001, 1001, 1, "2026-11-01")])


class Trimming(unittest.TestCase):
    def test_old_files_go_and_finished_quarters_replace_months(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            keep, sec.STATE = sec.STATE, Path(d)
            try:
                for f in ("insiders/2025q1.csv.gz", "insiders/2026q3.csv.gz", "insiders/2026-09.csv.gz", "insiders/2026-10.csv.gz", "stakes/2025-06.csv.gz", "stakes/2026-06.csv.gz"):
                    p = Path(d) / f
                    p.parent.mkdir(exist_ok=True)
                    p.touch()
                sec.trim(dt.date(2026, 12, 23))
                left = sorted(p.name for p in Path(d).rglob("*.gz"))
            finally:
                sec.STATE = keep
        self.assertEqual(left, ["2026-06.csv.gz", "2026-10.csv.gz", "2026q3.csv.gz"])


class Names(unittest.TestCase):
    def test_company_match_needs_one_answer(self):
        f = extras.matcher({"LMT": "Lockheed Martin Corporation", "AAA": "Apex Holdings", "BBB": "Apex Inc."})
        self.assertEqual(f("LOCKHEED MARTIN CORP"), "LMT")
        self.assertIsNone(f("APEX LLC"))


if __name__ == "__main__":
    unittest.main()
