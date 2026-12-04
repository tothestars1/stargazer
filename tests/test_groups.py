import unittest
from types import SimpleNamespace as NS

from stargazer.appnames import AppName
from stargazer.groups import AppGroup, Child, arrange, row_key


def conn(app, port, rate, seen=100.0, ip="203.0.113.10", direction="out"):
    return NS(key=("tcp", port), app=AppName(app), peer_ip=ip, port=port, proto="tcp", rx_rate=rate, tx_rate=None,
              first_seen=seen, direction=direction)


def by_rate(c):
    return -(c.rx_rate or -1)


class GroupTests(unittest.TestCase):
    def setUp(self):
        self.conns = [conn("CurseForge", 1, 10.0, ip="198.51.100.1"), conn("CurseForge", 2, None),
                      conn("CurseForge", 3, 500.0, seen=50.0), conn("Steam", 4, 4000.0), conn("Spotify", 5, 300.0)]

    def test_closed_apps_sorted_by_total_speed(self):
        rows = arrange(self.conns, set(), False, by_rate, lambda g: g.rx_rate or -1, desc=True)
        self.assertEqual([type(r).__name__ for r in rows], ["SimpleNamespace", "AppGroup", "SimpleNamespace"])     # one connection: no app row
        group = rows[1]
        self.assertEqual((group.count, group.rx_rate, group.tx_rate, group.servers, group.first_seen),
                         (3, 510.0, None, 2, 50.0))
        self.assertEqual([r.app.name for r in rows], ["Steam", "CurseForge", "Spotify"])

    def test_opened_app_lists_its_connections_in_order(self):
        rows = arrange(self.conns, {("app", "CurseForge")}, False, by_rate, lambda g: g.rx_rate or -1, desc=True)
        children = [r for r in rows if isinstance(r, Child)]
        self.assertEqual([c.conn.port for c in children], [3, 1, 2])
        self.assertEqual(rows.index(children[0]), 2)
        self.assertTrue(rows[1].open)
        everything = arrange(self.conns, set(), True, by_rate, lambda g: g.rx_rate or -1, desc=True)
        self.assertEqual(len(everything), 6)

    def test_keys_and_shared_values(self):
        group = AppGroup(AppName("CurseForge"), self.conns[:3])
        self.assertEqual(group.same(lambda c: c.direction), "out")
        self.assertIsNone(group.same(lambda c: c.port))
        self.assertEqual(group.distinct(lambda c: c.peer_ip), 2)
        keys = {row_key(group), row_key(Child(self.conns[0])), row_key(self.conns[0])}
        self.assertEqual(len(keys), 3)


if __name__ == "__main__":
    unittest.main()
