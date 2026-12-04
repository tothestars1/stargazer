"""Stargazer's window: header with tabs and the Recording switch, and the three tabs."""
from __future__ import annotations

import logging
import os
import sqlite3
import threading
import time

from gi.repository import Adw, Gdk, Gio, GLib, Gtk

from . import APP_ID, __version__, geo
from .history import Entry
from .page_active import ActivePage
from .page_listening import ListeningPage
from .page_recent import RecentPage
from .widgets import Glyph, label, set_classes, text_scale

log = logging.getLogger(__name__)
HERE = os.path.dirname(os.path.abspath(__file__))
TABS = (("active", "Active", "<Control>1"), ("recent", "Recent", "<Control>2"), ("listening", "Listening", "<Control>3"))
TOUCH_EVERY = 60            # seconds between "still running" marks in the history
PRUNE_EVERY = 3600


def entry_from(row) -> Entry:
    """A closed connection, as the history keeps it."""
    return Entry(app=row.app.name, desktop_id=row.app.desktop_id, system=row.app.system, proto=row.proto,
                 direction=row.direction, scope=row.scope, peer_ip=row.peer_ip, port=row.port,
                 host=row.host, country=row.country, opened=row.first_seen, early=row.early, closed=row.closed,
                 rx=row.rx, tx=row.tx)


class StargazerWindow(Adw.ApplicationWindow):
    def __init__(self, application, core, settings):
        super().__init__(application=application, title="Stargazer")
        self.core = core
        self.settings = settings
        self.recording = True
        self.closing = False
        self.latest = None
        self._geo_busy = False
        self._db_warned = False
        scale = text_scale()
        self._apply_size(scale)

        # Header: name, tabs in the middle, Recording and the menu on the right.
        brand = Gtk.Box(spacing=10, margin_start=6)
        brand.append(Gtk.Image(gicon=Gio.FileIcon.new(Gio.File.new_for_path(os.path.join(HERE, "icons", "header.svg"))),
                               pixel_size=22))
        brand.append(label("Stargazer", css=["brand"]))
        self.tab_buttons: dict[str, Gtk.ToggleButton] = {}
        tabs = Gtk.Box(spacing=4)
        first = None
        for key, title, accel in TABS:
            button = Gtk.ToggleButton(css_classes=["sg-tab"], tooltip_text=f"{title} ({accel.replace('<Control>', 'Ctrl+')})")
            box = Gtk.Box(spacing=8)
            box.append(Glyph(key))
            box.append(Gtk.Label(label=title))
            badge = Gtk.Label(css_classes=["sg-badge"], visible=False, xalign=0.5, valign=Gtk.Align.CENTER)
            box.append(badge)
            button.set_child(box)
            button.badge = badge
            if first is None:
                first = button
            else:
                button.set_group(first)
            button.connect("toggled", self._tab_toggled, key)
            tabs.append(button)
            self.tab_buttons[key] = button

        self.rec_dot = Gtk.Box(css_classes=["dot", "mint"], valign=Gtk.Align.CENTER)
        self.rec_label = Gtk.Label(label="Recording")
        pill = Gtk.Box(spacing=8)
        pill.append(self.rec_dot)
        pill.append(self.rec_label)
        self.rec_button = Gtk.Button(child=pill, css_classes=["status-pill"], valign=Gtk.Align.CENTER,
                                     tooltip_text="Record closed connections into Recent (Ctrl+R)")
        self.rec_button.connect("clicked", lambda _b: self.set_recording(not self.recording))

        menu = Gio.Menu()
        section = Gio.Menu()
        section.append("Update Country Database", "win.update-geo")
        section.append("Clear History…", "win.clear-history")
        menu.append_section(None, section)
        section = Gio.Menu()
        section.append("Keyboard Shortcuts", "win.shortcuts")
        section.append("About Stargazer", "win.about")
        menu.append_section(None, section)
        menu_button = Gtk.MenuButton(icon_name="open-menu-symbolic", menu_model=menu, primary=True,
                                     tooltip_text="Main menu", valign=Gtk.Align.CENTER)

        header = Adw.HeaderBar()
        header.pack_start(brand)
        header.set_title_widget(tabs)
        header.pack_end(menu_button)
        header.pack_end(self.rec_button)

        # The tabs.
        self.active = ActivePage(self, scale, core.names)
        self.active.started = core.started
        self.recent = RecentPage(self, scale, core.names, core.history)
        self.listening = ListeningPage(self, scale)
        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE, transition_duration=120)
        self.stack.add_named(self.active, "active")
        self.stack.add_named(self.recent, "recent")
        self.stack.add_named(self.listening, "listening")
        self.toasts = Adw.ToastOverlay(child=self.stack)
        view = Adw.ToolbarView(content=self.toasts)
        view.add_top_bar(header)
        self.set_content(view)

        for name, handler in (("tab-active", lambda *a: self.show_tab("active")),
                              ("tab-recent", lambda *a: self.show_tab("recent")),
                              ("tab-listening", lambda *a: self.show_tab("listening")),
                              ("search", self._focus_search),
                              ("toggle-recording", lambda *a: self.set_recording(not self.recording)),
                              ("clear-history", self._ask_clear),
                              ("update-geo", self.update_geo),
                              ("shortcuts", self.show_shortcuts),
                              ("about", self.show_about)):
            action = Gio.SimpleAction.new(name, None)
            action.connect("activate", handler)
            self.add_action(action)

        hide = bool(settings["hide_local"])
        self.active.set_hide_local(hide)
        self.recent.set_hide_local(hide)
        self.show_tab(settings["tab"])
        self.tab_buttons[settings["tab"]].set_active(True)
        self.connect("close-request", self._on_close)
        self.connect("notify::suspended", self._on_suspended)
        # Start with nothing focused: the search box would otherwise open with its purple ring.
        # Typing still searches (each tab's search box listens to the keyboard).
        self.connect("map", lambda _w: GLib.idle_add(self._unfocus))
        self._timers = [GLib.timeout_add_seconds(TOUCH_EVERY, self._touch),
                        GLib.timeout_add_seconds(PRUNE_EVERY, self._prune)]

    def _unfocus(self) -> bool:
        self.set_focus(None)
        return GLib.SOURCE_REMOVE

    def _apply_size(self, scale: float) -> None:
        width, height = self.settings["width"], self.settings["height"]
        if not width or not height:          # first start: the sketch's size, grown with the text
            width, height = round(1180 * scale), round(820 * scale)
            monitors = Gdk.Display.get_default().get_monitors() if Gdk.Display.get_default() else None
            if monitors is not None and monitors.get_n_items():
                area = monitors.get_item(0).get_geometry()
                width, height = min(width, area.width - 120), min(height, area.height - 140)
        self.set_default_size(max(720, width), max(520, height))
        if self.settings["maximized"]:
            self.maximize()

    # Tabs

    def _tab_toggled(self, button, key) -> None:
        if button.get_active():
            self.show_tab(key)

    def show_tab(self, key: str) -> None:
        if self.stack.get_visible_child_name() != key:
            self.stack.set_visible_child_name(key)
        if not self.tab_buttons[key].get_active():
            self.tab_buttons[key].set_active(True)
        self.recent.shown(key == "recent")
        self.settings["tab"] = key

    def current_page(self):
        return self.stack.get_visible_child()

    def _focus_search(self, *_args) -> None:
        self.current_page().entry.grab_focus()

    # Recording

    def set_recording(self, on: bool) -> None:
        if on == self.recording:
            return
        self.recording = on
        now = time.time()
        try:
            (self.core.history.resume if on else self.core.history.pause)(now)
        except sqlite3.Error as e:
            self._history_problem(e)
        self.rec_label.set_label("Recording" if on else "Paused")
        set_classes(self.rec_dot, {"mint": on})
        self.active.set_recording(on)
        self.recent.reload()

    def set_hide_local(self, on: bool) -> None:
        if self.settings["hide_local"] == on and self.active.hide_local == on and self.recent.hide_local == on:
            return
        self.settings["hide_local"] = on
        self.active.set_hide_local(on)
        self.recent.set_hide_local(on)

    # Data from the reader

    def on_snapshot(self, snap) -> None:
        if self.closing:
            return
        if snap.closed and self.recording:
            entries = [entry_from(row) for row in snap.closed]
            try:
                self.core.history.add(entries)
            except sqlite3.Error as e:
                self._history_problem(e)
            else:
                self.recent.add_live(entries)
        self.latest = snap
        if not self.is_suspended():
            self._show(snap)

    def _show(self, snap) -> None:
        self.active.update(snap)
        if snap.listening is not None:
            self.listening.update(snap.listening)
        self._badge("active", len(self.active.items) if self.active.have_data else None)
        self._badge("listening", self.listening.count if self.listening.have_data else None)

    def _badge(self, key: str, count: int | None) -> None:
        badge = self.tab_buttons[key].badge
        badge.set_visible(count is not None)
        if count is not None:
            badge.set_label(str(count))

    def _on_suspended(self, *_args) -> None:
        """Minimized or hidden: the window stops drawing; catch up when it's back."""
        if not self.is_suspended() and self.latest is not None:
            self._show(self.latest)

    def _history_problem(self, error: Exception) -> None:
        log.warning("history: %s", error)
        if not self._db_warned:
            self._db_warned = True
            self.toast("Couldn’t save to Recent. The history file may be damaged.")

    def _touch(self) -> bool:
        if self.closing:
            return GLib.SOURCE_REMOVE
        try:
            self.core.history.touch(time.time())
        except sqlite3.Error as e:
            self._history_problem(e)
        return GLib.SOURCE_CONTINUE

    def _prune(self) -> bool:
        if self.closing:
            return GLib.SOURCE_REMOVE
        try:
            self.core.history.prune(time.time())
        except sqlite3.Error as e:
            self._history_problem(e)
        return GLib.SOURCE_CONTINUE

    # Menu actions

    def toast(self, text: str) -> None:
        self.toasts.add_toast(Adw.Toast(title=GLib.markup_escape_text(text), timeout=3))

    def _ask_clear(self, *_args) -> None:
        dialog = Adw.AlertDialog(heading="Clear history?",
                                 body="This removes every closed connection from Recent. "
                                      "Open connections stay in Active.")
        dialog.add_response("cancel", "Cancel")
        dialog.add_response("clear", "Clear History")
        dialog.set_response_appearance("clear", Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.set_default_response("cancel")
        dialog.set_close_response("cancel")
        dialog.connect("response", self._clear_answer)
        dialog.present(self)
        self.clear_dialog = dialog

    def _clear_answer(self, _dialog, response: str) -> None:
        self.clear_dialog = None
        if response != "clear":
            return
        try:
            self.core.history.clear(time.time())
        except sqlite3.Error as e:
            self._history_problem(e)
            return
        self.recent.reload()
        self.toast("History cleared")

    def update_geo(self, *_args) -> None:
        if self._geo_busy:
            self.toast("Already downloading the country database…")
            return
        self._geo_busy = True
        self.toast("Downloading the newest country database from db-ip.com…")
        data_dir, cache_dir = self.core.data_dir, self.core.cache_dir

        def work():
            try:
                month = geo.download_latest(data_dir)
                result = (month, geo.load(data_dir, cache_dir), None)
            except geo.UpdateError as e:
                result = (None, None, str(e))
            except Exception as e:       # noqa: BLE001 - shown to the user, details in the log
                log.exception("country database update failed")
                result = (None, None, f"Something went wrong ({e.__class__.__name__}).")
            GLib.idle_add(self._geo_done, *result)

        threading.Thread(target=work, name="stargazer-geo", daemon=True).start()

    def _geo_done(self, month, index, error) -> bool:
        self._geo_busy = False
        if error:
            self.toast(f"Couldn’t update the country database. {error}")
        else:
            self.core.monitor.geo = index
            self.toast(f"Country database updated: {month}")
        return GLib.SOURCE_REMOVE

    def show_shortcuts(self, *_args) -> None:
        dialog = Adw.ShortcutsDialog()
        for title, items in (("Tabs", [("Active", "<Control>1"), ("Recent", "<Control>2"), ("Listening", "<Control>3")]),
                             ("Stargazer", [("Search", "<Control>f"), ("Pause or resume recording", "<Control>r"),
                                            ("Main menu", "F10"), ("Keyboard shortcuts", "<Control>question"),
                                            ("Close", "<Control>w"), ("Quit", "<Control>q")])):
            section = Adw.ShortcutsSection(title=title)
            for name, accel in items:
                section.add(Adw.ShortcutsItem(title=name, accelerator=accel))
            dialog.add(section)
        dialog.present(self)

    def show_about(self, *_args) -> None:
        try:
            month = geo.month_of(self.core.data_dir)
        except OSError:
            month = "unknown"
        about = Adw.AboutDialog(application_name="Stargazer", application_icon=APP_ID, version=__version__,
                                comments="See which apps on this PC connect where, live. No root needed.",
                                website="https://github.com/tothestars1/stargazer", license_type=Gtk.License.MIT_X11)
        about.add_link("Country data by DB-IP", "https://db-ip.com")
        about.add_legal_section("Country data", None, Gtk.License.CUSTOM,
                                "IP to country data by DB-IP.com (https://db-ip.com), licensed under Creative "
                                f"Commons Attribution 4.0 International (CC BY 4.0). In use: {month}.")
        about.present(self)

    # Closing

    def _on_close(self, *_args) -> bool:
        if self.closing:
            return False
        self.closing = True
        for timer in self._timers:
            GLib.source_remove(timer)
        self._timers = []
        if not self.is_maximized():
            width, height = self.get_default_size()
            if width > 0 and height > 0:
                self.settings["width"], self.settings["height"] = width, height
        self.settings["maximized"] = self.is_maximized()
        self.settings.save()
        self.core.stop()
        return False
