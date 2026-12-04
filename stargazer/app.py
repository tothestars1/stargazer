"""Stargazer: see which apps on this PC connect where, live. Closing the window quits.

Starting it again (from the app grid, or `stargazer`) brings the open window forward.
"""
from __future__ import annotations

import logging
import os
import signal
import sqlite3
import sys
import threading
import time

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk  # noqa: E402

from . import APP_ID, __version__, geo  # noqa: E402
from . import settings as settings_mod  # noqa: E402
from .appnames import DesktopIndex, Namer  # noqa: E402
from .history import History  # noqa: E402
from .hostnames import Resolver  # noqa: E402
from .monitor import Monitor  # noqa: E402

log = logging.getLogger("stargazer")
HERE = os.path.dirname(os.path.abspath(__file__))


def on_signal(sig: int, handler) -> None:
    """Run handler on the main loop when the process gets a signal (Ctrl+C, logout, kill)."""
    try:
        gi.require_version("GLibUnix", "2.0")
        from gi.repository import GLibUnix
        GLibUnix.signal_add(GLib.PRIORITY_HIGH, sig, handler)
    except (ValueError, ImportError, AttributeError):
        GLib.unix_signal_add(GLib.PRIORITY_HIGH, sig, handler)


def load_style() -> None:
    """The Aura colors and Stargazer's own styles, and its icons for the window and About."""
    display = Gdk.Display.get_default()
    if display is None:
        return
    css = Gtk.CssProvider()
    css.load_from_path(os.path.join(HERE, "style.css"))
    Gtk.StyleContext.add_provider_for_display(display, css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
    Gtk.IconTheme.get_for_display(display).add_search_path(os.path.join(HERE, "icons"))


def open_history(path: str) -> History:
    """The history file; a damaged one is put aside (kept as .broken) and a new one started."""
    try:
        history = History(path)
        history.db.execute("SELECT COUNT(*) FROM closed").fetchone()
        return history
    except sqlite3.DatabaseError as e:
        log.warning("history file damaged (%s); starting a new one", e)
        os.replace(path, path + ".broken")
        return History(path)


class Core:
    """Everything behind the window: the reader thread, the history file, names and countries."""

    def __init__(self, post):
        self.data_dir = settings_mod.data_dir()
        self.cache_dir = settings_mod.cache_dir()
        self.history = open_history(os.path.join(self.data_dir, "history.db"))
        self.names = geo.country_names()
        self.resolver = Resolver()
        self.monitor = Monitor(post=post, namer=Namer(DesktopIndex.from_system()), resolver=self.resolver)
        self.started = time.time()

    def start(self) -> None:
        self.history.start_session(self.started)
        self.history.prune(self.started)
        threading.Thread(target=self._load_geo, name="stargazer-geo", daemon=True).start()
        self.monitor.start()

    def _load_geo(self) -> None:
        try:
            self.monitor.geo = geo.load(self.data_dir, self.cache_dir)
        except Exception:               # noqa: BLE001 - countries stay empty; the rest works
            log.exception("could not load the country data")

    def stop(self) -> None:
        self.monitor.stop()
        self.resolver.close()
        try:
            self.history.end_session(time.time())
            self.history.close()
        except sqlite3.Error as e:
            log.warning("history: %s", e)


class StargazerApp(Adw.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.DEFAULT_FLAGS)
        self.window = None
        self.core = None

    def do_startup(self):
        Adw.Application.do_startup(self)
        Adw.StyleManager.get_default().set_color_scheme(Adw.ColorScheme.FORCE_DARK)
        load_style()
        Gtk.Window.set_default_icon_name(APP_ID)
        quit_action = Gio.SimpleAction.new("quit", None)
        quit_action.connect("activate", lambda *_a: self.quit_app())
        self.add_action(quit_action)
        for action, accels in (("app.quit", ["<Control>q"]), ("window.close", ["<Control>w"]),
                               ("win.tab-active", ["<Control>1"]), ("win.tab-recent", ["<Control>2"]),
                               ("win.tab-listening", ["<Control>3"]), ("win.search", ["<Control>f"]),
                               ("win.toggle-recording", ["<Control>r"]), ("win.shortcuts", ["<Control>question"])):
            self.set_accels_for_action(action, accels)
        for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
            on_signal(sig, self._on_signal)
        log.info("Stargazer %s starting", __version__)

    def do_activate(self):
        if self.window is None:
            from .window import StargazerWindow
            self.core = Core(post=self._post)
            self.window = StargazerWindow(self, self.core, settings_mod.Settings())
            self.window.connect("close-request", self._closed)
            self.core.start()
        self.window.present()

    def _closed(self, _window) -> bool:
        self.window = None
        return False

    def quit_app(self) -> None:
        if self.window is not None:
            self.window.close()         # saves settings and ends the run in the history
        self.quit()

    def _on_signal(self) -> bool:
        self.quit_app()
        return GLib.SOURCE_REMOVE

    def _post(self, snapshot) -> None:
        """Called by the reader thread: hand the snapshot to the window's thread."""
        GLib.idle_add(self._deliver, snapshot)

    def _deliver(self, snapshot) -> bool:
        if self.window is not None:
            try:
                self.window.on_snapshot(snapshot)
            except Exception:           # noqa: BLE001 - keep the app running; details in the log
                log.exception("showing the snapshot failed")
        return GLib.SOURCE_REMOVE


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s: %(message)s", datefmt="%H:%M:%S")
    return StargazerApp().run(argv if argv is not None else sys.argv)
