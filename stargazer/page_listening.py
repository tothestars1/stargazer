"""The Listening tab: ports where an app waits for others to connect, and who can reach them."""
from __future__ import annotations

from gi.repository import Gtk, Pango

from .groupcells import add_toggle, app_toggle_cell, conn_of, mark_row, update_app_toggle
from .groups import AppGroup, arrange, row_key
from .widgets import Column, KeyedModel, Row, Segmented, Table, card, footer, label, search_entry, set_classes, set_tip


def _port_cell() -> Gtk.Label:
    return label("", css=["num"])


def _text_cell() -> Gtk.Label:
    return label("", ellipsize=Pango.EllipsizeMode.END)


def _dim_cell() -> Gtk.Label:
    return label("", css=["soft"], ellipsize=Pango.EllipsizeMode.END)


def _who_cell() -> Gtk.Box:
    box = Gtk.Box(valign=Gtk.Align.CENTER)
    box.chip = label("", css=["chip", "wide"], xalign=0.5)
    box.append(box.chip)
    return box


def _update_text(widget: Gtk.Label, text: str) -> None:
    widget.set_label(text)
    set_tip(widget, text if len(text) > 18 else None)


def _joined(row, value) -> str:
    """One port's value, or for an app's row each different value once, in port order."""
    port = conn_of(row)
    if port is not None:
        return value(port)
    seen = list(dict.fromkeys(value(one) for one in row.conns))
    known = [text for text in seen if text != "—"]          # "—": a port nobody knows the use of
    return ", ".join(known or seen)


def _protocols(row) -> str:
    port = conn_of(row)
    if port is not None:
        return port.protos
    names = {name for one in row.conns for name in one.protos.split(" + ")}
    return " + ".join(name for name in ("TCP", "UDP") if name in names) or ", ".join(sorted(names))


def _update_port(widget: Gtk.Label, row) -> None:
    port = conn_of(row)
    widget.set_label(str(port.port) if port is not None else f"{row.count} ports")


def _net_ports(row) -> int:
    port = conn_of(row)
    if port is not None:
        return int(port.scope == "net")
    return sum(1 for one in row.conns if one.scope == "net")


def _update_who(box, row) -> None:
    net = _net_ports(row)
    box.chip.set_label("Your network" if net else "Only this PC")
    set_classes(box.chip, {"lan": bool(net), "pc": not net})
    if isinstance(row, AppGroup):
        if not net:
            tip = "Only apps on this PC can connect to its ports"
        elif net == row.count:
            tip = "Other devices on your network can try to connect to all its ports"
        else:
            tip = f"Other devices on your network can try to connect to {net} of its {row.count} ports"
    else:
        tip = "Other devices on your network can try to connect" if net else "Only apps on this PC can connect"
    set_tip(box, tip)


def _order(row):
    return (row.scope != "net", row.port)


def _app_order(group: AppGroup):
    return (not any(one.scope == "net" for one in group.conns), group.app.system, group.app.name.lower())


class ListeningPage(Gtk.Box):
    def __init__(self, window, scale: float):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.window = window
        self.search = ""
        self.scope = "all"
        self.items: dict[tuple, object] = {}     # every listening port (ListenRow) by key
        self.opened: set[tuple] = set()          # the opened apps' rows (their keys)
        self.shown_count = 0
        self.have_data = False

        about = card(label("Ports where an app waits for others to connect", css=["card-big"]),
                     self._note("Most only listen on this PC. A peach row means other devices on your network "
                                "can try to connect to it."), spacing=4)
        self.net_count = label("0", css=["card-value", "peach"], xalign=0.0)
        self.pc_count = label("0", css=["card-value", "mint"], xalign=0.0)
        counts = Gtk.Box(spacing=24, valign=Gtk.Align.CENTER)
        for number, text in ((self.net_count, "open to your network"), (self.pc_count, "only this PC")):
            pair = Gtk.Box(spacing=8)
            number.set_valign(Gtk.Align.BASELINE_CENTER)
            words = label(text, css=["card-note"])
            words.set_valign(Gtk.Align.BASELINE_CENTER)
            pair.append(number)
            pair.append(words)
            counts.append(pair)
        count_card = card(counts, expand=False)
        top = Gtk.Box(spacing=12, margin_start=20, margin_end=20, margin_top=18)
        top.append(about)
        top.append(count_card)
        self.append(top)

        self.entry = search_entry("Search app, port or what it’s for", self._search_changed)
        self.entry.set_key_capture_widget(self)
        self.scopes = Segmented([("all", "All"), ("net", "Your network"), ("pc", "Only this PC")], self._scope_changed)
        bar = Gtk.Box(spacing=10, margin_start=20, margin_end=20, margin_top=16, margin_bottom=16)
        bar.append(self.entry)
        bar.append(self.scopes)
        self.append(bar)

        columns = [
            Column("app", "App", 170, lambda: app_toggle_cell(None),
                   lambda w, r: update_app_toggle(w, r, noun="ports")),
            Column("port", "Port", 84, _port_cell, _update_port),
            Column("proto", "Protocol", 92, _dim_cell, lambda w, r: w.set_label(_protocols(r))),
            Column("what", "What it’s for", 240, _text_cell, lambda w, r: _update_text(w, _joined(r, lambda p: p.purpose)),
                   expand=True),
            Column("addr", "Address", 140, _dim_cell, lambda w, r: _update_text(w, _joined(r, lambda p: p.addrs))),
            Column("who", "Who can connect", 170, _who_cell, _update_who),
        ]
        self.model = KeyedModel(row_key)
        self.table = Table(columns, scale, self.model, make_row=self._make_row, bind=self._bind,
                           placeholder="Reading ports…")
        self.table.list.connect("activate", self._activated)
        self.table.set_margin_start(20)
        self.table.set_margin_end(20)
        self.append(self.table)

        self.append(footer(label("Updated every second · “system” = runs as root, so its name stays hidden "
                                 "without root"),
                           label("Stargazer doesn’t check whether your firewall lets them in")))

    @staticmethod
    def _note(text: str) -> Gtk.Label:
        note = label(text, css=["card-note"])
        note.set_wrap(True)
        return note

    def _make_row(self) -> Row:
        row = Row(self.table.columns, self.table.widths)
        add_toggle(row, self._toggle)
        return row

    def _bind(self, row, data) -> None:
        row.show(data)
        mark_row(row, data)
        set_classes(row, {"net": _net_ports(data) > 0})

    def _activated(self, _view, position: int) -> None:
        item = self.model.get_item(position)
        if item is not None:
            self._toggle(item.data)

    def _toggle(self, data) -> None:
        if not isinstance(data, AppGroup) or self.search:
            return
        self.opened.symmetric_difference_update({data.key})
        self._rebuild()

    def _matches(self, row) -> bool:
        if self.scope != "all" and row.scope != self.scope:
            return False
        if self.search:
            who = "your network" if row.scope == "net" else "only this pc"
            text = " ".join((row.app.name, str(row.port), row.protos, row.purpose, row.addrs, who)).lower()
            return self.search in text
        return True

    def _search_changed(self, text: str) -> None:
        self.search = text
        self._refilter()

    def _scope_changed(self, key: str) -> None:
        self.scope = key
        self._refilter()

    def _refilter(self) -> None:
        self._rebuild()

    def update(self, rows) -> None:
        self.have_data = True
        self.items = {row.key: row for row in rows}
        self._rebuild()
        net = sum(1 for row in self.items.values() if row.scope == "net")
        self.net_count.set_label(str(net))
        self.pc_count.set_label(str(len(self.items) - net))

    def _rebuild(self) -> None:
        shown = [row for row in self.items.values() if self._matches(row)]
        self.shown_count = len(shown)
        # While searching every app shows its ports.
        self.model.set_rows(arrange(shown, self.opened, bool(self.search), _order, _app_order, False))
        self.table.refresh()
        self._update_placeholder()

    def _update_placeholder(self) -> None:
        if not self.have_data:
            self.table.set_placeholder("Reading ports…")
        elif self.shown_count == 0:
            self.table.set_placeholder("No listening ports match." if self.items else "No app is listening right now.")
        else:
            self.table.set_placeholder(None)

    @property
    def count(self) -> int:
        return len(self.items)
