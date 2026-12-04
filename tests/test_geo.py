import datetime
import gzip
import io
import os
import tempfile
import unittest
import urllib.error

from stargazer import geo

CSV = """\
0.0.0.0,0.255.255.255,ZZ
1.0.0.0,1.0.0.255,AU
198.51.100.0,198.51.100.255,DE
203.0.113.0,203.0.113.127,FR
203.0.113.128,203.0.113.255,"NL"
2001:db8::,2001:db8:0:ffff:ffff:ffff:ffff:ffff,SE
2001:db8:1::,2001:db8:1:ffff:ffff:ffff:ffff:ffff,US
"""


def gz(text: str) -> bytes:
    buffer = io.BytesIO()
    with gzip.GzipFile(fileobj=buffer, mode="wb") as f:
        f.write(text.encode())
    return buffer.getvalue()


class IndexTests(unittest.TestCase):
    def setUp(self):
        self.index = geo.build(CSV.splitlines())

    def test_lookups(self):
        self.assertEqual(self.index.lookup("1.0.0.1"), "AU")
        self.assertEqual(self.index.lookup("198.51.100.7"), "DE")
        self.assertEqual(self.index.lookup("203.0.113.10"), "FR")
        self.assertEqual(self.index.lookup("203.0.113.200"), "NL")
        self.assertEqual(self.index.lookup("2001:db8::20"), "SE")
        self.assertEqual(self.index.lookup("2001:db8:1::5"), "US")

    def test_unknown(self):
        self.assertIsNone(self.index.lookup("0.1.2.3"))           # ZZ in the file
        self.assertIsNone(self.index.lookup("150.0.0.1"))         # a gap between ranges
        self.assertIsNone(self.index.lookup("250.0.0.1"))         # after the last range
        self.assertIsNone(self.index.lookup("::1"))               # before the first IPv6 range
        self.assertIsNone(self.index.lookup("nonsense"))

    def test_cache_round_trip_and_staleness(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = os.path.join(tmp, "src.csv.gz")
            with open(source, "wb") as f:
                f.write(gz(CSV))
            cache = os.path.join(tmp, "cache", "geo.idx")
            geo.save_index(self.index, cache, os.stat(source))
            loaded = geo.load_index(cache, os.stat(source))
            self.assertEqual(loaded.lookup("203.0.113.10"), "FR")
            os.utime(source, ns=(1, 1))
            self.assertIsNone(geo.load_index(cache, os.stat(source)))
            with open(cache, "r+b") as f:
                f.truncate(40)
            self.assertIsNone(geo.load_index(cache, os.stat(source)))

    def test_load_builds_and_reuses_cache(self):
        with tempfile.TemporaryDirectory() as tmp:
            data, cache = os.path.join(tmp, "data"), os.path.join(tmp, "cache")
            os.makedirs(os.path.join(data, "geo"))
            path = os.path.join(data, "geo", geo.FILE_NAME)
            with open(path, "wb") as f:
                f.write(gz(CSV))
            with open(path + ".month", "w") as f:
                f.write("2026-11\n")
            self.assertEqual(geo.load(data, cache).lookup("198.51.100.1"), "DE")
            self.assertTrue(os.listdir(cache))
            self.assertEqual(geo.load(data, cache).lookup("198.51.100.1"), "DE")
            self.assertEqual(geo.month_of(data), "November 2026")

    def test_bundled_file(self):
        self.assertTrue(os.path.isfile(geo.BUNDLED))
        self.assertEqual(geo.source_path("/nonexistent"), geo.BUNDLED)
        self.assertEqual(geo.month_of("/nonexistent"), "November 2026")

    def test_country_names(self):
        names = geo.country_names()
        self.assertEqual(names.get("DE"), "Germany")
        self.assertEqual(geo.country_names("/nonexistent"), {})


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class DownloadTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        good_lines = "".join(f"1.{i // 256}.{i % 256}.0,1.{i // 256}.{i % 256}.255,AU\n" for i in range(geo.MIN_RANGES + 10))
        self.good = gz(good_lines)

    def tearDown(self):
        self.tmp.cleanup()

    def test_falls_back_to_last_month(self):
        urls = []

        def opener(request, timeout):
            urls.append(request.full_url)
            if "2026-12" in request.full_url:
                raise urllib.error.HTTPError(request.full_url, 404, "Not Found", {}, None)
            return FakeResponse(self.good)

        month = geo.download_latest(self.tmp.name, today=datetime.date(2026, 12, 2), opener=opener)
        self.assertEqual(month, "November 2026")
        self.assertEqual(urls, ["https://download.db-ip.com/free/dbip-country-lite-2026-12.csv.gz",
                                "https://download.db-ip.com/free/dbip-country-lite-2026-11.csv.gz"])
        self.assertEqual(geo.month_of(self.tmp.name), "November 2026")
        self.assertEqual(geo.source_path(self.tmp.name), os.path.join(self.tmp.name, "geo", geo.FILE_NAME))

    def test_rejects_a_bad_download_and_keeps_the_old_file(self):
        def opener(request, timeout):
            return FakeResponse(gz("<html>busy</html>\n" * 10))

        with self.assertRaises(geo.UpdateError):
            geo.download_latest(self.tmp.name, today=datetime.date(2026, 12, 20), opener=opener)
        self.assertEqual(geo.source_path(self.tmp.name), geo.BUNDLED)

    def test_offline(self):
        def opener(request, timeout):
            raise urllib.error.URLError("no network")

        with self.assertRaisesRegex(geo.UpdateError, "Couldn't reach"):
            geo.download_latest(self.tmp.name, opener=opener)
