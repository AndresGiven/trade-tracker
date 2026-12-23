import datetime as dt, unittest
import numpy as np, pandas as pd
from tracker import posts
from tracker.build import Market
from tracker.companies import companies, tone, topics

ITEM = """<rss xmlns:truth="https://truthsocial.com/ns" xmlns:archive="https://www.trumpstruth.org/rss-extensions" xmlns:media="http://search.yahoo.com/mrss/"><channel><item>
<title>x</title><link>https://www.trumpstruth.org/statuses/42</link><description><![CDATA[<p>So true!</p><p><a href="https://x/a.jpg">View image</a></p><p>Quoted <a href="https://x">Jane Doe</a></p><blockquote><p>Boeing &amp; jobs</p></blockquote><p>Removed from Truth Social. Removal detected 2026-10-14T07:21:47+00:00.</p>]]></description>
<pubDate>Wed, 14 Oct 2026 05:57:22 +0000</pubDate><truth:originalId>99</truth:originalId><archive:postType>quote</archive:postType><archive:removed>true</archive:removed><archive:removalDetectedAt>2026-10-14T07:21:47+00:00</archive:removalDetectedAt><media:content url="https://x/a.jpg" medium="image"/></item></channel></rss>"""


class Posts(unittest.TestCase):
    def test_names(self):
        for text, want in (("Thank you to Boeing and NVIDIA!", {"BA", "NVDA"}), ("INTEL is a great Company", {"INTC"}), ("the 51 Intel Agents and a Company", set()), ("I am a Target of the DOJ", set()), ("Target stock has tanked", {"TGT"}),
                           ("Doug Ford put tariffs on cars", set()), ("Ford and General Motors UP BIG on Tariffs", {"F", "GM"}), ("The Ford's Theatre Lie about a plant", set()), ("a Rotten Apple", set()), ("Tim Cook of Apple", {"AAPL"}), ("Steve Hilton for Governor", set()),
                           ("a book, number one on Amazon!", set()), ("Palantir Technologies (PLTR)", {"PLTR"}), ("(NYSE: XYZ) today", {"XYZ"}), ("the CEO (CEO) said", set()), ("https://boeing.com/Boeing", set()), ("the T.S.M.C. Groundbreaking", {"TSM"}), ("RUSSIA AMD UKRAINE WILL MAKE A DEAL", set())):
            self.assertEqual(set(companies(text, {"XYZ", "PLTR", "CEO"})), want, text)

    def test_tone_and_topics(self):
        f = lambda s, t: tone(s, companies(s)[t])
        self.assertEqual(f("Congratulations to the GREAT Boeing Company", "BA"), 1)
        self.assertEqual(f("The CEO of INTEL is highly CONFLICTED and must resign", "INTC"), -1)
        self.assertEqual(f("I met with the head of Boeing", "BA"), 0)
        self.assertEqual(topics("TARIFFS on China"), ["Tariffs and trade", "China"])

    def test_feed(self):
        r, = posts.read_feed(ITEM)
        self.assertEqual((r["id"], r["at"], r["kind"], r["text"], r["whose"], r["quoted"], r["page"], r["removed"]), ("99", "2026-10-14T05:57:22Z", "quote", "So true!", "Jane Doe", "Boeing & jobs", "42", "2026-10-14T07:21:47+00:00"))

    def test_nothing_is_lost(self):
        now = dt.datetime(2026, 12, 23, tzinfo=dt.timezone.utc)
        r = posts.read_feed(ITEM)
        kept = posts.merge([], r, [dict(id="99", at=r[0]["at"], likes=5, replies=1, reposts=2)], now)
        self.assertEqual(kept[0]["likes"], 5)
        again = posts.merge(kept, [dict(r[0], text="changed", removed=None)], [], now)
        self.assertEqual((again[0]["text"], again[0]["removed"][:4]), ("So true!", "2026"))
        self.assertEqual(len(posts.merge(kept, [], [], now)), 1)                 # gone from both sources, still kept

    def test_moves_start_before_the_post(self):
        days = pd.bdate_range("2026-01-05", periods=30)
        m = Market(pd.DataFrame(dict(SPY=np.full(30, 100.0), A=100.0 + np.arange(30)), index=days))
        self.assertAlmostEqual(posts.moves(m, "A", "2026-01-06", "09:00")[0], 1)            # Monday's close to Tuesday's
        self.assertAlmostEqual(posts.moves(m, "A", "2026-01-06", "17:00")[0], 100 / 101)    # after the close: Tuesday's to Wednesday's
        self.assertAlmostEqual(posts.moves(m, "A", "2026-01-10", "12:00")[0], 100 * (105 / 104 - 1))    # Saturday: Friday's to Monday's
        self.assertIsNone(posts.moves(m, "A", str(days[-1].date()), "17:00")[0])


if __name__ == "__main__":
    unittest.main()
