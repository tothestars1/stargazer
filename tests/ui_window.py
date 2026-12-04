"""Window tests. They open a real window, so they run on a hidden display:

    xvfb-run -a -s "-screen 0 1600x1100x24" env GDK_BACKEND=x11 GSK_RENDERER=cairo GTK_A11Y=none \\
        GIO_USE_VFS=local DBUS_SESSION_BUS_ADDRESS=disabled: python3 -m unittest tests.ui_window

tests/test_window.py does that for the normal test run. Set STARGAZER_SHOTS=/some/folder to also
save screenshots. Every address here is a made-up example address.
"""
import os
import sys
import tempfile
import time
import unittest
import warnings
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
TMP = tempfile.mkdtemp(prefix="stargazer-ui-")
for name in ("XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME"):
    os.environ[name] = os.path.join(TMP, name.lower())
warnings.filterwarnings("ignore", category=DeprecationWarning, module="gi.events")  # PyGObject on Python 3.14

import gi  # noqa: E402

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, Graphene, Gtk  # noqa: E402

from stargazer import fmt, geo, services  # noqa: E402
from stargazer import app as app_mod  # noqa: E402
from stargazer.appnames import SYSTEM, AppName  # noqa: E402
from stargazer.groups import AppGroup, Child  # noqa: E402
from stargazer.history import History  # noqa: E402
from stargazer.monitor import ConnRow, ListenRow, Snapshot  # noqa: E402
from stargazer.netspeed import Speed  # noqa: E402
from stargazer.settings import Settings  # noqa: E402
from stargazer.timeline import DayRow, GapRow  # noqa: E402
from stargazer.window import StargazerWindow  # noqa: E402

SHOTS = os.environ.get("STARGAZER_SHOTS")


def pump(ms=120):
    end = time.monotonic() + ms / 1000
    context = GLib.MainContext.default()
    while time.monotonic() < end:
        while context.pending():
            context.iteration(False)
        time.sleep(0.005)


def shot(widget, name):
    if not SHOTS:
        return
    pump(400)
    width, height = widget.get_width(), widget.get_height()
    snapshot = Gtk.Snapshot()
    Gtk.WidgetPaintable.new(widget).snapshot(snapshot, width, height)
    texture = widget.get_native().get_renderer().render_texture(
        snapshot.to_node(), Graphene.Rect().init(0, 0, width, height))
    texture.save_to_png(str(Path(SHOTS) / f"{name}.png"))


def conn(local_port, app, peer, port, proto="tcp", direction="out", scope="internet", host=None, country=None,
         rx=0.0, tx=0.0, age=60, early=False, desktop_id=None, pending=False, closed=None):
    now = time.time()
    udp = proto == "udp"
    return ConnRow(key=(proto, "192.168.1.20", local_port, peer, port),
                   app=SYSTEM if app == "system" else AppName(app, desktop_id),
                   proto=proto, state="ESTAB", direction=direction, scope=scope, peer_ip=peer, port=port,
                   service=services.service_name(proto, port), host=host, host_pending=pending, country=country,
                   first_seen=now - age, early=early, rx=None if udp else 2_000_000, tx=None if udp else 90_000,
                   rx_rate=None if udp else rx, tx_rate=None if udp else tx, closed=closed)


ROWS = [
    conn(50001, "Steam", "203.0.113.10", 443, host="cache8-ams1.content.example.net", country="DE",
         rx=4_100_000, tx=38_000, age=120, desktop_id="steam.desktop"),
    conn(50002, "Firefox", "198.51.100.7", 443, proto="udp", host="edge-17.cdn.example.org", country="US",
         age=240, desktop_id="firefox_firefox.desktop"),
    conn(50003, "Spotify", "2001:db8:1::5", 443, country="SE", rx=41_000, tx=1_000, age=10440,
         desktop_id="spotify_spotify.desktop"),
    conn(68, "system", "192.168.1.1", 67, proto="udp", scope="lan", host="your router", age=3000),
    conn(5679, "n8n", "127.0.0.1", 5679, direction="in", scope="pc", host="localhost", rx=205, tx=90, age=3600),
    conn(50006, "Discord", "203.0.113.30", 443, country="CA", rx=209, tx=40, age=30, pending=True,
         desktop_id="discord_discord.desktop"),
    conn(50007, "World of Warcraft", "203.0.113.40", 3724, host="eu.game.example.com", country="FR",
         rx=6_000, tx=2_000, age=2100, early=True),
]
LISTENING = [
    ListenRow(("Spotify", 57621, "net"), AppName("Spotify", "spotify_spotify.desktop"), 57621, "TCP + UDP",
              "all (0.0.0.0)", "net", services.purpose("udp", 57621)),
    ListenRow(("Steam", 27036, "net"), AppName("Steam", "steam.desktop"), 27036, "TCP + UDP", "all (0.0.0.0)",
              "net", services.purpose("tcp", 27036)),
    ListenRow(("system", 5353, "net"), SYSTEM, 5353, "UDP", "all (0.0.0.0)", "net", services.purpose("udp", 5353)),
    ListenRow(("Discord", 6463, "pc"), AppName("Discord", "discord_discord.desktop"), 6463, "TCP", "127.0.0.1",
              "pc", services.purpose("tcp", 6463)),
    ListenRow(("n8n", 5678, "pc"), AppName("n8n"), 5678, "TCP", "127.0.0.1", "pc", services.purpose("tcp", 5678)),
    ListenRow(("system", 53, "pc"), SYSTEM, 53, "TCP + UDP", "127.0.0.53, 127.0.0.54", "pc", services.purpose("udp", 53)),
    ListenRow(("system", 631, "pc"), SYSTEM, 631, "TCP", "127.0.0.1, ::1", "pc", services.purpose("tcp", 631)),
]


def speed():
    history = [(800_000 + (i % 7) * 400_000 + (i % 13) * 150_000, 20_000 + (i % 5) * 9_000) for i in range(60)]
    return Speed(rx_rate=4_200_000, tx_rate=46_000, rx_total=2_100_000_000, tx_total=84_000_000, history=history)


def snapshot(rows=None, closed=(), listening=None, error=None):
    return Snapshot(when=time.time(), active=list(ROWS if rows is None else rows), closed=list(closed),
                    listening=LISTENING if listening is None else listening, speed=speed(), error=error)


class FakeMonitor:
    geo = None


class FakeCore:
    def __init__(self):
        self.data_dir = os.path.join(TMP, "data")
        self.cache_dir = os.path.join(TMP, "cache")
        self.history = History(os.path.join(self.data_dir, "history.db"))
        self.names = geo.country_names()
        self.monitor = FakeMonitor()
        self.started = time.time() - 4 * 3600
        self.stopped = False
        self.history.start_session(self.started)

    def stop(self):
        self.stopped = True
        self.history.end_session(time.time())
        self.history.close()


def bound_rows(page):
    return [row for row in page.table.bound if row.item is not None]


def find_row(page, app_name):
    for row in bound_rows(page):
        data = row.item.data
        if not hasattr(data, "app"):            # a day header or a gap note in Recent
            continue
        name = data.app if isinstance(data.app, str) else data.app.name
        if name == app_name:
            return row
    raise AssertionError(f"no row on screen for {app_name}")


def gesture(widget, button):
    controllers = widget.observe_controllers()
    for i in range(controllers.get_n_items()):
        controller = controllers.get_item(i)
        if isinstance(controller, Gtk.GestureClick) and controller.get_button() == button:
            return controller
    raise AssertionError("no click gesture")


def sorted_apps(page):
    """The apps in the Active list, top to bottom (connections under an opened app skipped)."""
    rows = [page.model.get_item(i).data for i in range(page.model.get_n_items())]
    return [row.app.name for row in rows if not isinstance(row, Child)]


class WindowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        settings = Gtk.Settings.get_default()
        settings.set_property("gtk-font-name", "Ubuntu Sans 11")
        settings.set_property("gtk-xft-dpi", int(96 * 1.16 * 1024))      # a 1.16 text scale
        cls.app = app_mod.StargazerApp()
        cls.app.set_flags(cls.app.get_flags() | Gio.ApplicationFlags.NON_UNIQUE)
        cls.app.register(None)
        cls.core = FakeCore()
        cls.win = StargazerWindow(cls.app, cls.core, Settings())
        cls.win.present()
        pump(300)
        cls.win.on_snapshot(snapshot())
        pump(300)

    @classmethod
    def tearDownClass(cls):
        if not cls.win.closing:
            cls.win.close()
        pump(100)

    def setUp(self):
        self.win.show_tab("active")
        pump(50)

    def test_01_active_rows_badges_and_cards(self):
        page = self.win.active
        self.assertEqual(len(page.items), 7)
        self.assertEqual(self.win.tab_buttons["active"].badge.get_label(), "7")
        self.assertEqual(self.win.tab_buttons["listening"].badge.get_label(), "7")
        self.assertFalse(self.win.tab_buttons["recent"].badge.get_visible())
        self.assertTrue(page.shown_text.get_label().startswith("Showing 7 of 7 · Updated every second"))
        self.assertEqual(page.count_text.get_label(), "7 connections · 7 apps")
        self.assertIn("2.1 GB down, 84 MB up", page.since_text.get_label())
        self.assertEqual(page.down_value.get_label(), "4.2 MB/s")
        self.assertEqual(sorted_apps(page)[0], "Steam")            # sorted by Down, fastest first
        spotify = find_row(page, "Spotify")
        remote = spotify.cells[2][1]
        self.assertEqual((remote.top.get_label(), remote.sub.get_label()), ("2001:db8:1::5", "No hostname"))
        discord = find_row(page, "Discord")
        self.assertEqual(discord.cells[2][1].sub.get_label(), "Looking up name…")
        firefox = find_row(page, "Firefox")
        self.assertEqual(firefox.cells[5][1].get_label(), "—")
        self.assertIn("UDP", firefox.cells[5][1].get_tooltip_text())
        self.assertEqual(firefox.cells[4][1].service.get_label(), "QUIC · UDP")
        wow = find_row(page, "World of Warcraft")
        self.assertTrue(wow.cells[7][1].sub.get_label().endswith("+"))
        system = find_row(page, "system")
        self.assertEqual(system.cells[3][1].chip.get_label(), "LAN")
        self.assertIn("root", system.cells[0][1].inner.get_tooltip_text())
        self.assertIsNone(page.table.placeholder.get_visible() and page.table.placeholder.get_label() or None)
        shot(self.win, "1-active")

    def test_02_search(self):
        page = self.win.active
        for text, expected in (("spotify", 1), ("germany", 1), ("your network", 1), ("443", 4), ("zzz", 0)):
            page.entry.set_text(text)
            pump(400)
            self.assertEqual(page.shown_count, expected, text)
        self.assertEqual(page.table.placeholder.get_label(), "No connections match.")
        self.assertTrue(page.table.placeholder.get_visible())
        page.entry.set_text("")
        pump(400)
        self.assertEqual(page.shown_count, 7)
        self.assertFalse(page.table.placeholder.get_visible())

    def test_03_direction_and_hide_local(self):
        page = self.win.active
        page.directions.buttons["in"].emit("clicked")
        pump()
        self.assertEqual(sorted_apps(page), ["n8n"])
        page.directions.buttons["all"].emit("clicked")
        page.local.switch.set_active(True)
        pump()
        self.assertEqual(page.shown_count, 5)
        self.assertTrue(self.win.recent.local.get_active())          # the same switch on Recent
        self.assertTrue(self.win.settings["hide_local"])
        self.win.recent.local.switch.set_active(False)
        pump()
        self.assertEqual(page.shown_count, 7)
        self.assertFalse(page.local.get_active())

    def test_04_click_an_app(self):
        page = self.win.active
        app_box = find_row(page, "Steam").cells[0][1].inner
        gesture(app_box, 1).emit("released", 1, 5.0, 5.0)
        pump()
        self.assertEqual(page.shown_count, 1)
        self.assertTrue(page.chip.get_visible())
        self.assertEqual(page.chip.text.get_label(), "Only Steam")
        shot(self.win, "2-active-only-steam")
        page.chip.emit("clicked")
        pump()
        self.assertEqual(page.shown_count, 7)
        self.assertFalse(page.chip.get_visible())

    def test_05_sorting(self):
        page = self.win.active
        page.table.sort_buttons["app"].emit("clicked")
        pump()
        self.assertEqual(sorted_apps(page)[:2], ["Discord", "Firefox"])
        page.table.sort_buttons["app"].emit("clicked")
        pump()
        self.assertEqual(sorted_apps(page)[0], "World of Warcraft")
        page.table.sort_buttons["since"].emit("clicked")             # newest first
        pump()
        self.assertEqual(sorted_apps(page)[0], "Discord")
        page.table.sort_buttons["down"].emit("clicked")
        pump()
        self.assertEqual(sorted_apps(page)[0], "Steam")
        self.assertTrue(page.table.sort_buttons["down"].has_css_class("sorted"))

    def test_06_closed_connections_go_to_recent(self):
        gone = ROWS[1]
        closed = conn(50002, "Firefox", "198.51.100.7", 443, proto="udp", host="edge-17.cdn.example.org",
                      country="US", age=240, desktop_id="firefox_firefox.desktop", closed=time.time())
        self.win.on_snapshot(snapshot(rows=[r for r in ROWS if r is not gone], closed=[closed]))
        pump()
        self.assertEqual(len(self.win.active.items), 6)
        self.assertEqual(self.win.tab_buttons["active"].badge.get_label(), "6")
        self.assertEqual(len(self.core.history.load(0)), 1)
        self.win.show_tab("recent")
        pump(200)
        rows = self.win.recent.model.rows
        self.assertIsInstance(rows[0], DayRow)
        self.assertEqual((rows[0].label, rows[0].count_text), ("Today", "1 connection"))
        self.assertEqual(rows[1].app, "Firefox")
        # Another one closes while Recent is on screen: it goes on top, the count follows.
        closed2 = conn(50006, "Discord", "203.0.113.30", 443, country="CA", desktop_id="discord_discord.desktop",
                       closed=time.time() + 1)
        self.win.on_snapshot(snapshot(rows=[r for r in ROWS if r is not gone and r.app.name != "Discord"],
                                      closed=[closed2]))
        pump(200)
        rows = self.win.recent.model.rows
        self.assertEqual(rows[0].count_text, "2 connections")
        self.assertEqual([r.app for r in rows[1:3]], ["Discord", "Firefox"])
        row = find_row(self.win.recent, "Firefox")
        self.assertEqual(row.get_visible_child_name(), "conn")
        self.assertEqual(row.conn.cells[6][1].get_label(), "—")         # UDP: no byte counts
        shot(self.win, "3-recent")
        # Searching filters what's already read, the live one included, without reading the file.
        page = self.win.recent
        loads = []
        real_load = page.history.load
        page.history.load = lambda *a, **kw: loads.append(a) or real_load(*a, **kw)
        try:
            page.entry.set_text("canada")
            pump(400)                                   # the search box waits a moment after typing
            self.assertEqual([r.app for r in page.model.rows[1:]], ["Discord"])
            page.entry.set_text("")
            pump(400)
            self.assertEqual(len(page.model.rows), 3)
            self.assertEqual(loads, [])
        finally:
            page.history.load = real_load

    def test_07_pause_and_resume(self):
        win = self.win
        win.rec_button.emit("clicked")
        pump()
        self.assertFalse(win.recording)
        self.assertEqual(win.rec_label.get_label(), "Paused")
        self.assertEqual(win.active.rec_note.get_label(), "Paused: nothing new goes into Recent")
        before = len(self.core.history.load(0))
        closed = conn(50003, "Spotify", "2001:db8:1::5", 443, country="SE", closed=time.time())
        win.on_snapshot(snapshot(closed=[closed]))
        pump()
        self.assertEqual(len(self.core.history.load(0)), before)     # nothing recorded while paused
        win.show_tab("recent")
        pump(200)
        gaps = [r for r in win.recent.model.rows if isinstance(r, GapRow)]
        self.assertTrue(gaps and gaps[0].text.startswith("Recording paused · since "), gaps)
        shot(win, "4-recent-paused")
        win.activate_action("win.toggle-recording", None)
        pump()
        self.assertTrue(win.recording)
        self.assertEqual(win.rec_label.get_label(), "Recording")
        gaps = [r for r in win.recent.model.rows if isinstance(r, GapRow)]
        self.assertRegex(gaps[0].text, r"^Recording paused · \d\d:\d\d( – \d\d:\d\d)?$")   # ended: no "since"

    def test_08_recent_filters(self):
        win = self.win
        win.show_tab("recent")
        pump(200)
        page = win.recent
        page.entry.set_text("discord")
        pump(400)
        apps = [r.app for r in page.model.rows if not isinstance(r, (DayRow, GapRow))]
        self.assertEqual(apps, ["Discord"])
        page.entry.set_text("nothing like this")
        pump(400)
        self.assertEqual(page.model.rows, [])
        self.assertEqual(page.table.placeholder.get_label(), "Nothing in Recent matches.")
        page.entry.set_text("")
        pump(400)
        gesture(find_row(page, "Firefox").conn.cells[0][1].inner, 1).emit("released", 1, 4.0, 4.0)
        pump()
        self.assertEqual([r.app for r in page.model.rows if not isinstance(r, (DayRow, GapRow))], ["Firefox"])
        page.chip.emit("clicked")
        page.ranges.buttons["hour"].emit("clicked")
        pump()
        self.assertEqual(len([r for r in page.model.rows if not isinstance(r, (DayRow, GapRow))]), 2)
        page.ranges.buttons["today"].emit("clicked")
        pump()

    def test_09_listening(self):
        win = self.win
        win.show_tab("listening")
        pump(200)
        page = win.listening
        self.assertEqual((page.net_count.get_label(), page.pc_count.get_label()), ("3", "4"))
        rows = [page.model.get_item(i).data for i in range(page.model.get_n_items())]
        self.assertEqual([r.app.name for r in rows], ["Spotify", "Steam", "system", "Discord", "n8n"])
        self.assertEqual(rows[0].scope, "net")
        self.assertTrue(find_row(page, "Spotify").has_css_class("net"))
        self.assertFalse(find_row(page, "Discord").has_css_class("net"))
        system = find_row(page, "system")                         # three ports, one open to the network
        self.assertIsInstance(system.item.data, AppGroup)
        self.assertTrue(system.has_css_class("net"))
        self.assertEqual(system.cells[1][1].get_label(), "3 ports")
        self.assertEqual(system.cells[2][1].get_label(), "TCP + UDP")
        self.assertIn("1 of its 3 ports", system.cells[5][1].get_tooltip_text())
        gesture(system, 1).emit("released", 1, 300.0, 10.0)
        pump()
        self.assertEqual(page.model.get_n_items(), 8)
        children = [page.model.get_item(i).data.conn.port for i in range(3, 6)]
        self.assertEqual(children, [5353, 53, 631])                # open to the network first
        shot(win, "5-listening-opened")
        gesture(find_row(page, "system"), 1).emit("released", 1, 300.0, 10.0)
        pump()
        self.assertEqual(page.model.get_n_items(), 5)
        page.scopes.buttons["pc"].emit("clicked")
        pump()
        self.assertEqual(page.shown_count, 4)
        page.scopes.buttons["all"].emit("clicked")
        page.entry.set_text("spotify")
        pump(400)
        self.assertEqual(page.shown_count, 1)
        page.entry.set_text("")
        pump(400)
        shot(win, "5-listening")

    def test_10_right_click_menu_and_copy(self):
        page = self.win.active
        row = find_row(page, "Steam")
        gesture(row, 3).emit("pressed", 1, 40.0, 20.0)
        pump(200)
        self.assertTrue(page.menu.popover.get_visible())
        self.assertTrue(page.menu.actions["copy-host"].get_enabled())
        shot(self.win, "6-menu")
        page.activate_action("row.copy-ip", None)
        pump(100)
        got = []
        self.win.get_clipboard().read_text_async(None, lambda cb, res: got.append(cb.read_text_finish(res)))
        pump(300)
        self.assertEqual(got, ["203.0.113.10"])
        before = len(page.items)
        self.win.on_snapshot(snapshot(rows=[r for r in ROWS if r.app.name != "Steam"]))
        pump()
        self.assertEqual(len(page.items), before)      # still while the menu is open
        page.menu.popover.popdown()
        pump()
        self.win.on_snapshot(snapshot(rows=[r for r in ROWS if r.app.name != "Steam"]))
        pump()
        self.assertEqual(len(page.items), before - 1)
        self.win.on_snapshot(snapshot())
        pump()
        spotify = find_row(page, "Spotify")
        page._open_menu(spotify, spotify.item.data, 10, 10)
        self.assertFalse(page.menu.actions["copy-host"].get_enabled())   # no hostname to copy
        page.activate_action("row.only-app", None)
        pump()
        self.assertEqual(page.chip.text.get_label(), "Only Spotify")
        page.menu.popover.popdown()
        page.chip.emit("clicked")
        pump()

    def test_11_actions_dialogs_and_tabs(self):
        win = self.win
        win.activate_action("win.tab-listening", None)
        pump()
        self.assertEqual(win.stack.get_visible_child_name(), "listening")
        self.assertTrue(win.tab_buttons["listening"].get_active())
        win.tab_buttons["recent"].set_active(True)
        pump()
        self.assertEqual(win.stack.get_visible_child_name(), "recent")
        win.activate_action("win.tab-active", None)
        win.activate_action("win.search", None)
        pump()
        self.assertTrue(win.active.entry.get_focus_child() is not None or win.active.entry.has_focus())
        self.assertEqual(self.app.get_accels_for_action("win.toggle-recording"), ["<Control>r"])
        win.activate_action("win.shortcuts", None)
        pump(300)
        self.assertIsInstance(win.get_visible_dialog(), Adw.ShortcutsDialog)
        shot(win, "7-shortcuts")
        win.get_visible_dialog().close()
        pump(300)
        win.activate_action("win.about", None)
        pump(300)
        about = win.get_visible_dialog()
        self.assertIsInstance(about, Adw.AboutDialog)
        self.assertEqual(about.get_application_name(), "Stargazer")
        about.close()
        pump(300)

    def test_12_update_country_database(self):
        sentinel = object()
        with mock.patch("stargazer.window.geo.download_latest", return_value="December 2026"), \
                mock.patch("stargazer.window.geo.load", return_value=sentinel):
            self.win.activate_action("win.update-geo", None)
            deadline = time.monotonic() + 3
            while self.core.monitor.geo is not sentinel and time.monotonic() < deadline:
                pump(50)
        self.assertIs(self.core.monitor.geo, sentinel)
        self.core.monitor.geo = None
        with mock.patch("stargazer.window.geo.download_latest", side_effect=geo.UpdateError("Offline.")):
            self.win.activate_action("win.update-geo", None)
            deadline = time.monotonic() + 3
            while self.win._geo_busy and time.monotonic() < deadline:
                pump(50)
        self.assertFalse(self.win._geo_busy)
        self.assertIsNone(self.core.monitor.geo)

    def test_13_clear_history(self):
        win = self.win
        win.show_tab("recent")
        win.activate_action("win.clear-history", None)
        pump(300)
        dialog = win.get_visible_dialog()
        self.assertIsInstance(dialog, Adw.AlertDialog)
        shot(win, "8-clear-dialog")
        dialog.emit("response", "clear")
        dialog.close()
        pump(300)
        self.assertEqual(self.core.history.load(0), [])
        self.assertEqual(win.recent.model.rows, [])

    def test_14_error_from_ss(self):
        page = self.win.active
        before = len(page.items)
        self.win.on_snapshot(snapshot(error="The ss command is missing."))
        pump()
        self.assertIn("Can’t read connections", page.shown_text.get_label())
        self.assertTrue(page.shown_text.has_css_class("problem"))
        self.assertEqual(len(page.items), before)            # the last good list stays
        self.win.on_snapshot(snapshot())
        pump()
        self.assertFalse(page.shown_text.has_css_class("problem"))

    def test_15_narrow_window_scrolls_sideways(self):
        win = self.win
        win.set_default_size(900, 700)
        pump(500)
        page = win.active
        adjustment = page.table.scroller.get_hadjustment()
        self.assertGreater(adjustment.get_upper(), adjustment.get_page_size())
        shot(win, "9-narrow")
        win.set_default_size(1392, 968)
        pump(500)

    def test_16_app_rows_open_and_close(self):
        page = self.win.active
        extra = [conn(50011, "Steam", "203.0.113.11", 443, country="DE", rx=1_000, age=30, desktop_id="steam.desktop"),
                 conn(50012, "Steam", "203.0.113.11", 27017, proto="udp", country="NL", age=20,
                      desktop_id="steam.desktop")]
        self.win.on_snapshot(snapshot(rows=ROWS + extra))
        pump()
        self.assertEqual(len(page.items), 9)
        self.assertEqual(page.count_text.get_label(), "9 connections · 7 apps")
        self.assertEqual(sorted_apps(page)[0], "Steam")
        row = find_row(page, "Steam")
        self.assertIsInstance(row.item.data, AppGroup)
        self.assertEqual((row.cells[2][1].top.get_label(), row.cells[2][1].sub.get_label()),
                         ("3 connections", "2 servers"))
        self.assertEqual((row.cells[3][1].chip.get_label(), row.cells[3][1].name.get_label()), ("2", "countries"))
        self.assertEqual(row.cells[5][1].get_label(), "4.1 MB/s")                    # the app's total
        self.assertEqual(page.model.get_n_items(), 7)                                 # closed: one row per app
        gesture(row, 1).emit("released", 1, 300.0, 20.0)
        pump()
        self.assertEqual(page.model.get_n_items(), 10)
        children = [page.model.get_item(i).data for i in range(1, 4)]
        self.assertTrue(all(isinstance(c, Child) for c in children))
        self.assertEqual(children[0].conn.rx_rate, 4_100_000)                        # fastest first
        child_rows = [r for r in bound_rows(page) if isinstance(r.item.data, Child)]
        self.assertTrue(child_rows and not any(r.cells[0][1].inner.get_visible() for r in child_rows))
        shot(self.win, "10-app-opened")
        steam = find_row(page, "Steam")
        page._open_menu(steam, steam.item.data, 10, 10)
        self.assertFalse(page.menu.actions["copy-ip"].get_enabled())
        page.menu.popover.popdown()
        pump()
        gesture(find_row(page, "Steam"), 1).emit("released", 1, 300.0, 20.0)
        pump()
        self.assertEqual(page.model.get_n_items(), 7)
        page.entry.set_text("27017")                                                 # searching opens apps
        pump(400)
        rows = [page.model.get_item(i).data for i in range(page.model.get_n_items())]
        self.assertEqual(len(rows), 1)                                                # one match: shown plain
        page.entry.set_text("steam")
        pump(400)
        self.assertEqual(page.model.get_n_items(), 4)
        page.entry.set_text("")
        pump(400)
        self.win.on_snapshot(snapshot())
        pump()
        self.assertEqual(page.model.get_n_items(), 7)

    def test_17_new_fastest_row_keeps_view_at_top(self):
        page = self.win.active
        many = ROWS + [conn(51000 + i, f"App {i:02}", f"203.0.113.{100 + i}", 443, rx=100 + i) for i in range(25)]
        self.win.on_snapshot(snapshot(rows=many))
        pump(200)
        adj = page.table.list.get_vadjustment()
        self.assertGreater(adj.get_upper(), adj.get_page_size())
        fastest = conn(52000, "Zoom", "203.0.113.250", 443, rx=9_000_000)
        self.win.on_snapshot(snapshot(rows=many + [fastest]))
        pump(200)
        self.assertEqual(adj.get_value(), 0)
        self.assertEqual(sorted_apps(page)[0], "Zoom")
        adj.set_value(200)                                     # scrolled down: what's on screen stays
        pump(100)
        faster = conn(52001, "Yak", "203.0.113.251", 443, rx=9_500_000)
        self.win.on_snapshot(snapshot(rows=many + [fastest, faster]))
        pump(200)
        self.assertGreater(adj.get_value(), 0)
        self.win.on_snapshot(snapshot())
        pump(200)

    def test_18_recent_rows_by_app(self):
        win = self.win
        win.show_tab("recent")
        pump(200)
        page = win.recent
        now = time.time()
        burst = [conn(53000 + i, "CurseForge", f"203.0.113.{60 + i % 3}", 443, country="NL" if i % 2 else "US",
                      closed=now - 2 + i * 0.1) for i in range(5)]
        win.on_snapshot(snapshot(closed=burst))
        pump(200)
        group = find_row(page, "CurseForge")
        self.assertIsInstance(group.item.data, AppGroup)
        self.assertIs(page.model.rows[1], group.item.data)           # the newest app, under Today
        cells = group.conn.cells
        self.assertEqual((cells[1][1].top.get_label(), cells[1][1].sub.get_label()), ("5 connections", "3 servers"))
        self.assertEqual((cells[2][1].chip.get_label(), cells[2][1].name.get_label()), ("2", "countries"))
        self.assertEqual(cells[6][1].get_label(), fmt.size(5 * 2_000_000))         # what all five received
        before = page.model.get_n_items()
        gesture(group, 1).emit("released", 1, 300.0, 10.0)
        pump()
        self.assertEqual(page.model.get_n_items(), before + 5)
        children = [page.model.get_item(i).data for i in range(2, 7)]
        self.assertTrue(all(isinstance(c, Child) for c in children))
        self.assertEqual(children[0].conn.closed, max(e.closed for e in (c.conn for c in children)))  # newest first
        shot(win, "11-recent-app-opened")
        # A pause splits the day: CurseForge after it is a row of its own, above the note.
        win.activate_action("win.toggle-recording", None)
        win.activate_action("win.toggle-recording", None)
        pump()
        pump(50)
        later = [conn(53100 + i, "CurseForge", "203.0.113.70", 443, closed=time.time() + 5 + i) for i in range(2)]
        win.on_snapshot(snapshot(closed=later))
        pump(200)
        rows = page.model.rows
        groups = [r for r in rows if isinstance(r, AppGroup) and r.app.name == "CurseForge"]
        self.assertEqual([g.count for g in groups], [2, 5])
        self.assertFalse(groups[0].open)                              # the one opened earlier stays opened
        self.assertTrue(groups[1].open)
        self.assertTrue(any(isinstance(r, GapRow) for r in rows[rows.index(groups[0]):rows.index(groups[1])]))
        page.entry.set_text("curseforge")                            # searching opens every app
        pump(400)
        self.assertEqual(len([r for r in page.model.rows if isinstance(r, Child)]), 7)
        page.entry.set_text("")
        pump(400)

    def test_99_close_saves_settings(self):
        win = self.win
        win.show_tab("listening")
        win.close()
        pump(200)
        self.assertTrue(self.core.stopped)
        saved = Settings()
        self.assertEqual(saved["tab"], "listening")
        self.assertGreater(saved["width"], 0)


if __name__ == "__main__":
    unittest.main()
