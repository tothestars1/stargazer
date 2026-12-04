"""The Recent tab: connections that closed, kept 5 days, with notes where the record has gaps."""
from __future__ import annotations

import logging
import sqlite3
import time

from gi.repository import Gtk, Pango

from . import fmt, services, timeline
from .appnames import AppName
from .groupcells import (add_toggle, app_toggle_cell, conn_of, mark_row, update_app_toggle, update_group_country,
                         update_group_port, update_group_remote)
from .groups import AppGroup, arrange, keys_by
from .history import KEEP, Entry
from .rowmenu import RowMenu
from .timeline import DayRow, GapRow
from .widgets import (EARLY_TIP, AppChip, Column, Glyph, KeyedModel, Row, Segmented, Table, ToggleRow, amount_cell,
                      country_cell, footer, label, port_cell, search_entry, set_tip, two_lines, update_port,
                      update_remote, update_size)

log = logging.getLogger(__name__)
LOAD_LIMIT = 50_000
SPAN_TIP = "From when the first one opened to when the last one closed"
_entry_key = keys_by(lambda e: ("entry", e.id if e.id is not None else id(e)))


def recent_key(row) -> tuple:
    if isinstance(row, DayRow):
        return ("day", row.day)
    if isinstance(row, GapRow):
        return ("gap", row.kind, row.start)
    return _entry_key(row)


class RecentRow(Gtk.Stack):
    """A connection row, a day header or a gap note, whichever the list needs here."""

    def __init__(self, columns, widths):
        super().__init__(vhomogeneous=False, transition_type=Gtk.StackTransitionType.NONE)
        self.conn = Row(columns, widths)
        self.day = Gtk.Box(css_classes=["day-row"], spacing=10)
        self.day_label = label("", css=["day-label"])
        self.day_count = label("", css=["day-count", "num"])
        for widget in (self.day_label, self.day_count):
            widget.set_valign(Gtk.Align.CENTER)
            self.day.append(widget)
        self.gap = Gtk.Box(css_classes=["gap-row"], spacing=8)
        self.gap_glyph = Glyph("recent", 14)
        self.gap_label = label("", ellipsize=Pango.EllipsizeMode.END)
        self.gap_label.set_valign(Gtk.Align.CENTER)
        self.gap_label.set_hexpand(True)
        self.gap.append(self.gap_glyph)
        self.gap.append(self.gap_label)
        self.add_named(self.conn, "conn")
        self.add_named(self.day, "day")
        self.add_named(self.gap, "gap")
        self.item = None


def _app(entry: Entry) -> AppName:
    return AppName(entry.app, entry.desktop_id, entry.system)


def _open_cell() -> Gtk.Label:
    return label("", css=["num"], ellipsize=Pango.EllipsizeMode.END)


def _update_open(widget: Gtk.Label, row) -> None:
    entry = conn_of(row)
    if entry is None:                   # an app's row: from its first opening to its last closing
        first = min(row.conns, key=lambda e: e.opened)
        widget.set_label(f"{fmt.clock(first.opened)} – {fmt.clock(max(e.closed for e in row.conns))}")
        set_tip(widget, (EARLY_TIP + ". " if first.early else "") + SPAN_TIP)
        return
    widget.set_label(timeline.open_text(entry))
    set_tip(widget, EARLY_TIP if entry.early else None)


def _update_duration(widget: Gtk.Label, row) -> None:
    entry = conn_of(row)
    if entry is None:
        first = min(row.conns, key=lambda e: e.opened)
        text = fmt.duration(max(e.closed for e in row.conns) - first.opened)
        widget.set_label(text + "+" if first.early else text)
        set_tip(widget, SPAN_TIP)
        return
    widget.set_label(timeline.duration_text(entry))
    set_tip(widget, EARLY_TIP if entry.early else None)


def _show_remote(box, entry: Entry) -> None:
    update_remote(box, entry.host, entry.peer_ip)


def _show_port(box, entry: Entry) -> None:
    update_port(box, entry.port, services.service_name(entry.proto, entry.port), entry.proto)


def _amount(row, value):
    entry = conn_of(row)
    return row.total(value) if entry is None else value(entry)


def _last_closed(group: AppGroup) -> float:
    return group.conns[0].closed        # its connections are newest first


class RecentPage(Gtk.Box):
    def __init__(self, window, scale: float, names: dict[str, str], history):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.window = window
        self.names = names
        self.history = history
        self.search = ""
        self.range = "today"
        self.hide_local = False
        self.app_filter: str | None = None
        self.visible_now = False
        self.stale = True
        self.loaded: tuple[list[Entry], list] = ([], [])     # what reload() read: entries (newest first), gaps
        self.opened: set[tuple] = set()                     # the opened apps' rows (their keys)

        self.entry = search_entry("Search app, host, IP, country or port", self._search_changed)
        self.entry.set_key_capture_widget(self)
        self.ranges = Segmented([("hour", "Last hour"), ("today", "Today"), ("all", "5 days")], self._range_changed)
        self.ranges.set_value(self.range)
        self.local = ToggleRow("Hide local & LAN", lambda on: self.window.set_hide_local(on))
        self.chip = AppChip(lambda: self.set_app_filter(None))
        bar = Gtk.Box(spacing=10, margin_start=20, margin_end=20, margin_top=18, margin_bottom=16)
        for widget in (self.entry, self.ranges, self.local, self.chip):
            bar.append(widget)
        self.append(bar)

        columns = [
            Column("app", "App", 170, lambda: app_toggle_cell(self.set_app_filter),
                   lambda w, r: update_app_toggle(w, r, app_of=_app)),
            Column("remote", "Remote", 230, lambda: two_lines(ellipsize=Pango.EllipsizeMode.START),
                   lambda w, r: update_group_remote(w, r, _show_remote), expand=True),
            Column("country", "Country", 135, country_cell, lambda w, r: update_group_country(w, r, self.names)),
            Column("port", "Port", 120, port_cell, lambda w, r: update_group_port(w, r, _show_port)),
            Column("open", "Open", 100, _open_cell, _update_open),
            Column("long", "How long", 84, _open_cell, _update_duration),
            Column("down", "Down", 70, amount_cell, lambda w, r: update_size(w, _amount(r, lambda e: e.rx)), end=True),
            Column("up", "Up", 66, amount_cell, lambda w, r: update_size(w, _amount(r, lambda e: e.tx)), end=True),
        ]
        self.columns = columns
        self.widths = [round(c.width * scale) for c in columns]
        self.model = KeyedModel(recent_key)
        self.table = Table(columns, scale, self.model, make_row=self._make_row, bind=self._bind, placeholder="",
                           on_menu=self._open_menu)
        self.table.list.connect("activate", self._activated)
        self.table.set_margin_start(20)
        self.table.set_margin_end(20)
        self.append(self.table)
        self.menu = RowMenu(self, window.toast, only_app=self.set_app_filter)

        note = label("Closed connections, kept 5 days · Recorded only while Stargazer is open and Recording is on · "
                     "Click an app to see its connections")
        note.set_wrap(True)
        clear = Gtk.Button(label="Clear history…", css_classes=["footer-button"], action_name="win.clear-history",
                           valign=Gtk.Align.CENTER)
        self.append(footer(note, clear))

    def _make_row(self) -> RecentRow:
        row = RecentRow(self.columns, self.widths)
        add_toggle(row, self._toggle)
        return row

    def _bind(self, row: RecentRow, data) -> None:
        if isinstance(data, DayRow):
            row.set_visible_child_name("day")
            row.day_label.set_label(data.label)
            row.day_count.set_label(data.count_text)
        elif isinstance(data, GapRow):
            row.set_visible_child_name("gap")
            row.gap_label.set_label(data.text)
            set_tip(row.gap_label, data.text)
        else:
            row.set_visible_child_name("conn")
            row.conn.show(data)
            mark_row(row.conn, data)

    def _open_menu(self, row, data, x, y) -> None:
        if isinstance(data, AppGroup):
            self.menu.open(row, x, y, ip=None, host=None, app=data.app.name)
        elif not isinstance(data, (DayRow, GapRow)):
            entry = conn_of(data)
            self.menu.open(row, x, y, ip=entry.peer_ip, host=entry.host, app=entry.app)

    # Apps and their connections

    def _activated(self, _view, position: int) -> None:
        item = self.model.get_item(position)
        if item is not None:
            self._toggle(item.data)

    def _toggle(self, data) -> None:
        if not isinstance(data, AppGroup) or self._open_all():
            return
        self.opened.symmetric_difference_update({data.key})
        self._show()

    def _open_all(self) -> bool:
        """While searching or showing one app, every app shows its connections."""
        return bool(self.search) or self.app_filter is not None

    def _arrange(self, entries: list[Entry], where: tuple) -> list:
        return arrange(entries, self.opened, self._open_all(), lambda e: -e.closed, _last_closed, True,
                       app_of=_app, name_of=lambda e: e.app, where=where)

    # Filters

    def _search_changed(self, text: str) -> None:
        self.search = text
        self._refilter()

    def _range_changed(self, key: str) -> None:
        self.range = key
        self.reload()

    def set_hide_local(self, on: bool) -> None:
        self.hide_local = on
        self.local.set_active(on)
        self._refilter()

    def set_app_filter(self, name: str | None) -> None:
        self.app_filter = name
        self.chip.show_app(name)
        self._refilter()

    def _wanted(self, entry: Entry, since: float) -> bool:
        return entry.closed >= since and timeline.matches(entry, self.search, self.hide_local, self.app_filter,
                                                          self.names)

    # Data

    def shown(self, visible: bool) -> None:
        """The window tells the page when its tab comes into view, so it loads only then."""
        self.visible_now = visible
        if visible and self.stale:
            self.reload()

    def reload(self) -> None:
        """Read Recent from the history file: when the tab is shown, the range changes, recording
        is paused or resumed, or the history is cleared."""
        if not self.visible_now:
            self.stale = True
            return
        self.stale = False
        now = time.time()
        since = timeline.range_start(self.range, now, KEEP)
        try:
            self.loaded = (self.history.load(since, LOAD_LIMIT), self.history.markers(since, now))
        except sqlite3.Error as e:
            log.warning("could not read the history: %s", e)
            self.loaded = ([], [])
        self._show()

    def _refilter(self) -> None:
        """Search, Hide local & LAN and the app filter only filter what's already read."""
        if self.visible_now and not self.stale:
            self._show()
        else:
            self.reload()

    def _show(self) -> None:
        entries, markers = self.loaded
        now = time.time()
        since = timeline.range_start(self.range, now, KEEP)
        in_range = [e for e in entries if e.closed >= since]
        shown = [e for e in in_range if self._wanted(e, since)]
        if not shown:
            self.model.set_rows([])
            if in_range:
                self.table.set_placeholder("Nothing in Recent matches.")
            elif self.range == "all":
                self.table.set_placeholder("Nothing in Recent yet. Connections show up here when they close.")
            else:
                self.table.set_placeholder("Nothing closed in this time yet. Try 5 days.")
            return
        self.table.set_placeholder(None)
        rows = timeline.build(shown, markers, now, group=self._arrange)
        # Rows added on top would push the view down; at the top, stay at the top.
        at_top = self.table.list.get_vadjustment().get_value() < 1
        self.model.set_rows(rows)
        if at_top:
            self.table.list.scroll_to(0, Gtk.ListScrollFlags.NONE, None)
        self.table.refresh()

    def add_live(self, entries: list[Entry]) -> None:
        """Connections that just closed (already saved): put them on top without reading the file."""
        if not self.visible_now or self.stale:
            self.stale = True
            return
        self.loaded[0][0:0] = sorted(entries, key=lambda e: e.closed, reverse=True)
        since = timeline.range_start(self.range, time.time(), KEEP)
        if any(self._wanted(e, since) for e in entries):
            self._show()
