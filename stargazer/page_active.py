"""The Active tab: every open connection, updated every second."""
from __future__ import annotations

import functools

from gi.repository import Gtk, Pango

from . import fmt
from .groupcells import (add_toggle, app_toggle_cell, conn_of, mark_row, update_app_toggle, update_group_country,
                         update_group_port, update_group_remote)
from .groups import AppGroup, Child, arrange, row_key
from .widgets import (EARLY_TIP, AppChip, Column, Glyph, KeyedModel, Row, Segmented, Sparkline, Table, ToggleRow,
                      amount_cell, card, country_cell, footer, label, port_cell, search_entry, set_classes, set_tip,
                      two_lines, update_port, update_rate, update_remote)
from .rowmenu import RowMenu

MINT = (0x61 / 255, 1.0, 0xCA / 255)
PURPLE = (0xA2 / 255, 0x77 / 255, 1.0)
SCOPE_ORDER = {"internet": 0, "lan": 1, "pc": 2}


def direction_cell() -> Gtk.Box:
    box = Gtk.Box(spacing=6, valign=Gtk.Align.CENTER, css_classes=["dir-out"])
    box.glyph = Glyph("out", 14)
    box.text = label("Out")
    box.append(box.glyph)
    box.append(box.text)
    return box


def update_direction(box, row) -> None:
    if isinstance(row, AppGroup):
        if row.same(lambda c: c.direction) is None:
            box.glyph.set_visible(False)
            box.text.set_label("Both")
            set_classes(box, {"dir-out": False, "dir-in": False})
            set_tip(box, "Some connected out, some connected to this PC")
            return
        row = row.conns[0]
    elif isinstance(row, Child):
        row = row.conn
    box.glyph.set_visible(True)
    out = row.direction == "out"
    box.glyph.set_kind("out" if out else "in")
    box.text.set_label("Out" if out else "In")
    set_classes(box, {"dir-out": out, "dir-in": not out})
    set_tip(box, "This PC connected out" if out else "Something connected to this PC")


def rate_key(rate):
    return -1.0 if rate is None else rate


# Where an app's row goes for each column; other columns use its first connection.
GROUP_SORT = {"app": lambda g: g.app.name.lower(), "down": lambda g: rate_key(g.rx_rate),
              "up": lambda g: rate_key(g.tx_rate), "since": lambda g: g.first_seen}


def _show_remote(box, conn) -> None:
    update_remote(box, conn.host, conn.peer_ip, conn.host_pending)


def _show_port(box, conn) -> None:
    update_port(box, conn.port, conn.service, conn.proto)


def connection_text(row, names) -> str:
    """Everything the search box looks through."""
    place = {"lan": "your network lan", "pc": "this pc localhost"}.get(row.scope, "")
    return " ".join((row.app.name, row.host or "", row.peer_ip, row.country or "",
                     names.get(row.country or "", ""), place, str(row.port), row.service,
                     row.proto, "incoming" if row.direction == "in" else "outgoing")).lower()


class ActivePage(Gtk.Box):
    def __init__(self, window, scale: float, names: dict[str, str]):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.window = window
        self.names = names
        self.search = ""
        self.direction = "all"
        self.hide_local = False
        self.app_filter: str | None = None
        self.items: dict[tuple, object] = {}      # every open connection (ConnRow) by key
        self.opened: set[tuple] = set()          # the opened apps' rows (their keys)
        self.shown_count = 0
        self.now = 0.0
        self.started = 0.0
        self.error: str | None = None
        self.have_data = False
        self.speed = None

        # The cards: whole-PC speed with a minute of history, and counts.
        self.down_value = label("—", css=["card-value", "mint"], xalign=1.0)
        self.up_value = label("—", css=["card-value", "purple"], xalign=1.0)
        self.down_graph = Sparkline(MINT)
        self.up_graph = Sparkline(PURPLE)
        self.count_text = label("Reading connections…", css=["card-big"])
        self.since_text = label("", css=["card-note"])
        self.since_text.set_wrap(True)
        stats = Gtk.Box(spacing=12, homogeneous=True, margin_start=20, margin_end=20, margin_top=18)
        stats.append(card(self._title_row("Download, whole PC", self.down_value), self.down_graph))
        stats.append(card(self._title_row("Upload, whole PC", self.up_value), self.up_graph))
        right_now = card(label("Right now", css=["card-title"]), self.count_text, self.since_text, spacing=4)
        right_now.set_valign(Gtk.Align.FILL)
        stats.append(right_now)
        self.append(stats)

        # The toolbar.
        self.entry = search_entry("Search app, host, IP, country or port", self._search_changed)
        self.entry.set_key_capture_widget(self)
        self.directions = Segmented([("all", "All"), ("out", "Outgoing"), ("in", "Incoming")], self._direction_changed)
        self.local = ToggleRow("Hide local & LAN", lambda on: self.window.set_hide_local(on))
        self.chip = AppChip(lambda: self.set_app_filter(None))
        bar = Gtk.Box(spacing=10, margin_start=20, margin_end=20, margin_top=16, margin_bottom=16)
        for widget in (self.entry, self.directions, self.local, self.chip):
            bar.append(widget)
        self.append(bar)

        # The table.
        columns = [
            Column("app", "App", 170, lambda: app_toggle_cell(self.set_app_filter), update_app_toggle,
                   sort=lambda r: r.app.name.lower()),
            Column("dir", "Direction", 76, direction_cell, update_direction, sort=lambda r: r.direction),
            Column("remote", "Remote", 230, lambda: two_lines(ellipsize=Pango.EllipsizeMode.START),
                   lambda w, r: update_group_remote(w, r, _show_remote), sort=lambda r: (r.host or r.peer_ip).lower(), expand=True),
            Column("country", "Country", 135, country_cell, lambda w, r: update_group_country(w, r, self.names),
                   sort=lambda r: (SCOPE_ORDER[r.scope], self.names.get(r.country or "", r.country or "~"))),
            Column("port", "Port", 125, port_cell, lambda w, r: update_group_port(w, r, _show_port), sort=lambda r: r.port),
            Column("down", "Down", 84, amount_cell, lambda w, r: update_rate(w, (conn_of(r) or r).rx_rate),
                   sort=lambda r: rate_key(r.rx_rate), end=True, desc_first=True),
            Column("up", "Up", 76, amount_cell, lambda w, r: update_rate(w, (conn_of(r) or r).tx_rate),
                   sort=lambda r: rate_key(r.tx_rate), end=True, desc_first=True),
            Column("since", "Since", 96, two_lines, self._update_since, sort=lambda r: r.first_seen,
                   desc_first=True),
        ]
        self.model = KeyedModel(row_key)
        self.table = Table(columns, scale, self.model, make_row=self._make_row, bind=self._bind,
                           placeholder="Reading connections…", sort_column="down", sort_desc=True,
                           on_sort=self._resort, on_menu=self._open_menu)
        self.table.list.connect("activate", self._activated)
        self.table.set_margin_start(20)
        self.table.set_margin_end(20)
        self.append(self.table)
        self.menu = RowMenu(self, window.toast, only_app=self.set_app_filter)

        self.shown_text = label("", css=["num"])
        self.rec_note = label("Recording into Recent · kept 5 days")
        self.append(footer(self.shown_text, self.rec_note))

    @staticmethod
    def _title_row(title: str, value: Gtk.Label) -> Gtk.Box:
        row = Gtk.Box(spacing=8)
        name = label(title, css=["card-title"])
        name.set_valign(Gtk.Align.CENTER)
        value.set_hexpand(True)
        row.append(name)
        row.append(value)
        return row

    def _update_since(self, box, row) -> None:
        row = row.oldest if isinstance(row, AppGroup) else conn_of(row)
        box.top.set_label(fmt.clock(row.first_seen))
        age = max(0.0, self.now - row.first_seen)
        box.sub.set_label(fmt.duration(age) + "+" if row.early else fmt.ago(age))
        set_tip(box, EARLY_TIP if row.early else None)

    # Filters

    def _matches(self, row) -> bool:
        if self.direction != "all" and row.direction != self.direction:
            return False
        if self.hide_local and row.scope != "internet":
            return False
        if self.app_filter is not None and row.app.name != self.app_filter:
            return False
        return not self.search or self.search in connection_text(row, self.names)

    def _refilter(self) -> None:
        self._rebuild()

    def _search_changed(self, text: str) -> None:
        self.search = text
        self._refilter()

    def _direction_changed(self, key: str) -> None:
        self.direction = key
        self._refilter()

    def set_hide_local(self, on: bool) -> None:
        self.hide_local = on
        self.local.set_active(on)
        self._refilter()

    def set_app_filter(self, name: str | None) -> None:
        self.app_filter = name
        self.chip.show_app(name)
        self._refilter()

    def _resort(self) -> None:
        self._rebuild()

    # Apps and their connections

    def _make_row(self) -> Row:
        row = Row(self.table.columns, self.table.widths)
        add_toggle(row, self._toggle)
        return row

    def _bind(self, row, data) -> None:
        row.show(data)
        mark_row(row, data)

    def _activated(self, _view, position: int) -> None:
        item = self.model.get_item(position)
        if item is not None:
            self._toggle(item.data)

    def _toggle(self, data) -> None:
        if not isinstance(data, AppGroup) or self._open_all():
            return
        self.opened.symmetric_difference_update({data.key})
        self._rebuild()

    def _open_all(self) -> bool:
        """While searching or showing one app, every app shows its connections."""
        return bool(self.search) or self.app_filter is not None

    def _open_menu(self, row, data, x, y) -> None:
        if isinstance(data, AppGroup):
            self.menu.open(row, x, y, ip=None, host=None, app=data.app.name)
            return
        conn = conn_of(data)
        self.menu.open(row, x, y, ip=conn.peer_ip, host=conn.host, app=conn.app.name)

    def _rebuild(self) -> None:
        shown = [conn for conn in self.items.values() if self._matches(conn)]
        self.shown_count = len(shown)
        order = functools.cmp_to_key(self.table.compare)
        rows = arrange(shown, self.opened, self._open_all(), order, self._group_key, self.table.sort_desc)
        # Rows added above the first one would push the view down (the list keeps what's on
        # screen in place); at the top, stay at the top. Scrolled down, what you look at stays.
        at_top = self.table.list.get_vadjustment().get_value() < 1
        self.model.set_rows(rows)
        if at_top and rows:
            self.table.list.scroll_to(0, Gtk.ListScrollFlags.NONE, None)
        self.table.refresh()
        self._update_texts()

    def _group_key(self, group: AppGroup):
        column = self.table.sort_column
        by = GROUP_SORT.get(column.key) if column is not None else None
        if by is not None:
            return by(group)
        return column.sort(group.conns[0]) if column is not None else 0

    # Data

    def update(self, snap) -> None:
        self.now = snap.when
        self.error = snap.error
        if snap.error is None and self.menu.is_open:
            pass    # keep the rows still under an open row menu; the next second brings them up to date
        elif snap.error is None:
            self.have_data = True
            self.items = {row.key: row for row in snap.active}
            self._rebuild()
        speed = self.speed = snap.speed
        self.down_value.set_label(fmt.rate(speed.rx_rate))
        self.up_value.set_label(fmt.rate(speed.tx_rate))
        self.down_graph.set_values([h[0] for h in speed.history])
        self.up_graph.set_values([h[1] for h in speed.history])
        self._update_texts()

    def _update_texts(self) -> None:
        total = len(self.items)
        shown = self.shown_count
        apps = len({conn.app.name for conn in self.items.values()})
        if self.have_data:
            self.count_text.set_label(f"{total} connection{'' if total == 1 else 's'} · "
                                      f"{apps} app{'' if apps == 1 else 's'}")
        if self.speed is not None and self.started:
            self.since_text.set_label(f"Since you opened Stargazer at {fmt.clock(self.started)}: "
                                      f"{fmt.size(self.speed.rx_total)} down, {fmt.size(self.speed.tx_total)} up")
        if self.error:
            self.shown_text.set_label(f"Can’t read connections: {self.error}")
        else:
            self.shown_text.set_label(f"Showing {shown} of {total} · Updated every second · "
                                      "Click an app to see its connections")
        set_classes(self.shown_text, {"problem": bool(self.error)})
        if not self.have_data:
            self.table.set_placeholder("Reading connections…")
        elif total == 0:
            self.table.set_placeholder("No open connections right now.")
        elif shown == 0:
            self.table.set_placeholder("No connections match.")
        else:
            self.table.set_placeholder(None)

    def set_recording(self, on: bool) -> None:
        self.rec_note.set_label("Recording into Recent · kept 5 days" if on else "Paused: nothing new goes into Recent")
