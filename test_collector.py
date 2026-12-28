import tempfile, unittest
import collector as c

SRC = {"name": "T", "type": "news", "institution": "T", "country": "", "currency": "", "hint": "", "url": "https://x.test/feed"}
RSS = b"""<rss><channel><item><title>UK inflation rises as oil prices jump</title>
<link>https://x.test/a?utm_source=rss</link><pubDate>Mon, 28 Dec 2026 09:00:00 GMT</pubDate>
<description>&lt;p&gt;Bank of England watching.&lt;/p&gt;</description></item>
<item><title>Bad link</title><link>javascript:alert(1)</link></item></channel></rss>"""
ATOM = b"""<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>Canada GDP growth</title>
<link rel="alternate" href="https://x.test/b"/><updated>2026-12-27T08:30:00-05:00</updated></entry></feed>"""
RDF = b"""<r:RDF xmlns:r="http://www.w3.org/1999/02/22-rdf-syntax-ns#" xmlns="http://purl.org/rss/1.0/" xmlns:dc="http://purl.org/dc/elements/1.1/">
<item><title>Statement on Monetary Policy</title><link>https://x.test/c</link><dc:date>2026-12-18T12:00:00+09:00</dc:date></item></r:RDF>"""

def parse(data): return c.parse_feed(data, SRC, "2026-12-28T10:00:00+00:00")

class T(unittest.TestCase):
    def test_rss(self):
        items = parse(RSS)
        self.assertEqual(len(items), 1)
        i = items[0]
        self.assertEqual(i["url"], "https://x.test/a")
        self.assertIn("Inflation", i["pillars"])
        self.assertIn("GBP", i["currencies"])
        self.assertIn("Energy", i["industries"])
        self.assertEqual(i["summary"], "Bank of England watching.")
    def test_atom_and_rdf(self):
        self.assertEqual(parse(ATOM)[0]["published"], "2026-12-27T13:30:00+00:00")
        self.assertEqual(parse(RDF)[0]["pillars"], ["Policy"])
    def test_whole_words(self):
        self.assertEqual(c.find(c.PILLARS["Geopolitics"], "Software award"), [])
    def test_archive_dedupes(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(c.archive(parse(RSS), d), 1)
            self.assertEqual(c.archive(parse(RSS), d), 0)

if __name__ == "__main__":
    unittest.main()
