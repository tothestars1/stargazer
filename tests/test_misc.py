import datetime
import json
import os
import tempfile
import threading
import time
import unittest

from stargazer import fmt, settings
from stargazer.hostnames import Resolver, clean
from stargazer.netspeed import NetSpeed, parse_dev

from .fixtures import PROC_DEV


class FormatTests(unittest.TestCase):
    def test_rate(self):
        self.assertEqual(fmt.rate(None), "—")
        self.assertEqual(fmt.rate(0), "0 B/s")
        self.assertEqual(fmt.rate(999), "999 B/s")
        self.assertEqual(fmt.rate(1500), "1.5 KB/s")
        self.assertEqual(fmt.rate(38_000), "38 KB/s")
        self.assertEqual(fmt.rate(4_100_000), "4.1 MB/s")
        self.assertEqual(fmt.rate(-5), "0 B/s")

    def test_size(self):
        self.assertEqual(fmt.size(None), "—")
        self.assertEqual(fmt.size(90), "90 B")
        self.assertEqual(fmt.size(640_000), "640 KB")
        self.assertEqual(fmt.size(2_100_000_000), "2.1 GB")

    def test_duration(self):
        self.assertEqual(fmt.duration(0.4), "0 s")
        self.assertEqual(fmt.duration(40), "40 s")
        self.assertEqual(fmt.duration(300), "5 min")
        self.assertEqual(fmt.duration(3600), "1 h")
        self.assertEqual(fmt.duration(4500), "1 h 15 min")
        self.assertEqual(fmt.duration(2 * 86400 + 3 * 3600), "2 d 3 h")
        self.assertEqual(fmt.ago(3), "just now")

    def test_days(self):
        today = datetime.date(2026, 12, 4)
        self.assertEqual(fmt.day_label(today, today), "Today")
        self.assertEqual(fmt.day_label(datetime.date(2026, 12, 3), today), "Yesterday")
        self.assertEqual(fmt.day_label(datetime.date(2026, 12, 2), today), "Wednesday 2 December")

    def test_span(self):
        start = datetime.datetime(2026, 12, 3, 23, 50).timestamp()
        end = datetime.datetime(2026, 12, 4, 0, 10).timestamp()
        self.assertEqual(fmt.span(end - 300, end, end), "00:05 – 00:10")
        self.assertEqual(fmt.span(start, end, end), "Thu 23:50 – 00:10")


class HostnameTests(unittest.TestCase):
    def test_clean(self):
        self.assertEqual(clean("example.org.", "203.0.113.1"), "example.org")
        self.assertIsNone(clean("203.0.113.1", "203.0.113.1"))
        self.assertIsNone(clean("", "203.0.113.1"))
        self.assertEqual(clean("bad\nname\x1b[31m", "x"), "badname[31m")
        self.assertEqual(clean("_gateway", "192.168.1.1"), "your router")

    def wait_for(self, resolver, ip):
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            name = resolver.get(ip)
            if name or not resolver.is_pending(ip):
                return name
            time.sleep(0.01)
        self.fail("lookup never finished")

    def test_background_lookup(self):
        gate = threading.Event()
        calls = []

        def lookup(ip):
            calls.append(ip)
            gate.wait(2)
            if ip == "203.0.113.9":
                raise OSError("no name")
            return ("host.example.", [], [ip])

        r = Resolver(lookup=lookup)
        try:
            self.assertIsNone(r.get("203.0.113.5"))
            self.assertTrue(r.is_pending("203.0.113.5"))
            self.assertIsNone(r.get("203.0.113.5"))                 # no second lookup while pending
            gate.set()
            self.assertEqual(self.wait_for(r, "203.0.113.5"), "host.example")
            self.assertIsNone(self.wait_for(r, "203.0.113.9"))
            self.assertIsNone(r.get("203.0.113.9"))                 # remembered as nameless
            self.assertEqual(calls.count("203.0.113.5"), 1)
            self.assertEqual(calls.count("203.0.113.9"), 1)
            self.assertEqual(r.get("127.0.0.1"), "localhost")
            self.assertIsNone(r.get("224.0.0.251"))
            self.assertIsNone(r.get("bogus"))
        finally:
            r.close()


class NetSpeedTests(unittest.TestCase):
    def test_parse(self):
        counters = parse_dev(PROC_DEV)
        self.assertEqual(counters["wlan0"], (3000000, 400000))
        self.assertEqual(set(counters), {"lo", "enp1s0", "wlan0", "docker0"})

    def test_only_hardware_counts(self):
        with tempfile.TemporaryDirectory() as tmp:
            dev = os.path.join(tmp, "dev")
            sys_net = os.path.join(tmp, "net")
            for name in ("enp1s0", "wlan0"):
                os.makedirs(os.path.join(sys_net, name, "device"))
            os.makedirs(os.path.join(sys_net, "docker0"))
            with open(dev, "w") as f:
                f.write(PROC_DEV)
            speed = NetSpeed(dev, sys_net)
            first = speed.sample(10.0)
            self.assertEqual((first.rx_rate, first.rx_total), (0.0, 0))
            with open(dev, "w") as f:
                f.write(PROC_DEV.replace("3000000", "3200000").replace("1000000", "1100000")
                        .replace("5000000", "9000000").replace("400000 ", "410000 "))
            second = speed.sample(12.0)
            self.assertEqual(second.rx_rate, 150000.0)      # (100k + 200k) / 2 s; loopback ignored
            self.assertEqual(second.tx_rate, 5000.0)
            self.assertEqual((second.rx_total, second.tx_total), (300000, 10000))
            self.assertEqual(len(second.history), 2)


class SettingsTests(unittest.TestCase):
    def test_defaults_clean_and_save(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "sub", "settings.json")
            s = settings.Settings(path)
            self.assertEqual(s["tab"], "active")
            s["tab"] = "listening"
            s["width"] = 1300
            s.save()
            self.assertEqual(settings.Settings(path)["tab"], "listening")
            with open(path, "w") as f:
                json.dump({"tab": "nope", "width": True, "height": 5, "hide_local": "yes"}, f)
            s = settings.Settings(path)
            self.assertEqual((s["tab"], s["width"], s["height"], s["hide_local"]), ("active", 0, 0, False))
            with open(path, "w") as f:
                f.write("{broken")
            self.assertEqual(settings.Settings(path)["tab"], "active")
