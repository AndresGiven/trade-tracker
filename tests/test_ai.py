import json, tempfile, unittest
from pathlib import Path
from unittest import mock
from tracker import ai

DAY = "2026-12-01"
PCOLS = "id k n sub on last cnt vol late com gap1 gap3 gap5 n1 avg1 win1 star tr act13d".split()
SCOLS = "t sec n p d5 m1 m3 y1 hi cb cs eb es en fh fn fx fv th tn ta tc tx ib iv isv ceo sc src".split()


def compact(cols, rows):
    return dict(cols=cols, rows=[[r.get(c) for c in cols] for r in rows])


class Files(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        out = Path(self.dir.name)
        p = mock.patch.object(ai, "OUT", out)
        p.start()
        self.addCleanup(p.stop)
        zero = {c: 0 for c in SCOLS}
        put = lambda name, d: ((out / name).parent.mkdir(exist_ok=True), (out / name).write_text(json.dumps(d)))
        trade = [DAY, "2026-11-01", "NVDA", "NVIDIA", "buy", 1001, 15000, "self", "https://x.test/1", "P"]
        put("people.json", compact(PCOLS, [dict(id="c-P1", k="congress", n="Zoë O'Neil", sub="D, Ohio, House", on=True, last=DAY, cnt=1, vol=8000, late=0, com=["Agriculture"])]))
        put("stocks.json", compact(SCOLS, [zero | dict(t="NVDA", n="NVIDIA Corp", sec="Tech", cb=2, hi=None, p=100.0), zero | dict(t="F", n="Ford", sec=None, hi=None)]))
        put("meta.json", dict(shards=1, built=DAY, priced=DAY, quarter=DAY, counts={}, stocks=2, sources=[]))
        put("signals.json", dict(alerts=[dict(kind="heavy", date=DAY, t="NVDA", side="buy", title="3 bought", why="", who=[dict(id="c-P1", n="Zoë O'Neil")], url="javascript:alert(1)")], names=dict(NVDA="NVIDIA Corp"),
                                card=[dict(key="heavy", name="Together", about="", side="buy", n=40, m6=-1.234, verdict="bad")]))
        put("feed.json", [[DAY, "2026-11-01", "c-P1", "Zoë O'Neil", "congress", "NVDA", "NVIDIA", "buy", 1001, 15000, "https://x.test/1", "D"]])
        put("people/0.json", {"c-P1": dict(top=[], curve=None, score={"1": [10, 4]}, scans=[], trades=[trade] * 90, total=90)})
        put("stocks/0.json", {"NVDA": dict(px=None, alerts=[[DAY, "heavy", "buy", "3 bought", "", [["c-P1", "Zoë O'Neil"]]]]), "F": dict(px=None)})
        ai.build()

    def read(self, name):
        return json.loads((ai.OUT / "ai" / name).read_text())

    def test_person(self):
        p = self.read(f"people/{ai.spot('c-P1')}.json")["c-P1"]
        self.assertEqual((p["trades_on_file"], len(p["trades"]["rows"]), p["copy_vs_sp500"]), (90, 60, {"1_year": 6}))
        self.assertEqual(len(p["trades"]["columns"]), len(p["trades"]["rows"][0]))

    def test_alerts_carry_their_result(self):
        self.assertIn("Didn't beat", self.read("alerts.json")["kinds"]["heavy_buy"]["verdict"])
        s = self.read(f"stocks/{ai.spot('NVDA')}.json")["NVDA"]
        self.assertIn("Didn't beat", s["alerts"][0]["how_this_kind_of_alert_has_done"]["verdict"])
        self.assertIsNone(self.read("alerts.json")["rows"][0][-1])          # only https links

    def test_names(self):
        self.assertEqual(self.read("names/on.json")[0][0], "c-P1")
        self.assertEqual(self.read("names/f_.json")[0][0], "F")

    def test_same_rules_as_the_lookup_program(self):
        """mcp/test/server.test.js checks the same values."""
        self.assertEqual(ai.zlib.crc32(b"123456789"), 0xCBF43926)
        self.assertEqual(ai.words("José O'Neil, L.P."), ["jose", "oneil", "l", "p"])

    def test_every_table_lines_up(self):
        for f in (ai.OUT / "ai").rglob("*.json"):
            def look(x):
                if isinstance(x, dict):
                    if "columns" in x:
                        self.assertTrue(all(len(r) == len(x["columns"]) for r in x["rows"]), f)
                    for v in x.values():
                        look(v)
                elif isinstance(x, list):
                    for v in x:
                        look(v)
            look(json.loads(f.read_text()))


if __name__ == "__main__":
    unittest.main()
