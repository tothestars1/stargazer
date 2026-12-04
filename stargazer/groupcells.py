"""Cells for rows by app (groups.py), shared by the three tabs: an app's row sums up its
connections; under an opened app, each connection shows as usual without the app again."""
from __future__ import annotations

from gi.repository import Gtk

from .groups import AppGroup, Child
from .widgets import app_cell, set_classes, set_tip, update_app, update_country


def conn_of(row):
    """The connection a row shows (None for an app's row)."""
    if isinstance(row, AppGroup):
        return None
    return row.conn if isinstance(row, Child) else row


def add_toggle(row: Gtk.Widget, toggle) -> None:
    """Clicking a row (one of the table's) calls toggle with what it shows."""
    click = Gtk.GestureClick(button=1)
    click.connect("released", lambda *_a: row.item is not None and toggle(row.item.data))
    row.add_controller(click)


def mark_row(row: Gtk.Widget, data) -> None:
    set_classes(row, {"group": isinstance(data, AppGroup), "child": isinstance(data, Child)})


def app_toggle_cell(on_click) -> Gtk.Box:
    """An app's arrow (open/closed), icon and name; under an opened app, an empty cell.
    Clicking the name of an app without a row of its own calls on_click (show only that app)."""
    box = Gtk.Box(spacing=6, valign=Gtk.Align.CENTER)
    box.arrow = Gtk.Image(icon_name="pan-end-symbolic", pixel_size=12, css_classes=["group-arrow"])
    box.inner = app_cell(on_click)
    box.inner.set_hexpand(True)
    box.append(box.arrow)
    box.append(box.inner)
    return box


def update_app_toggle(box, row, app_of=lambda c: c.app, noun: str = "connections") -> None:
    group = isinstance(row, AppGroup)
    box.arrow.set_opacity(1 if group else 0)
    box.inner.clickable = not group             # an app's row opens instead (the row's own click)
    box.inner.set_visible(not isinstance(row, Child))
    if group:
        box.arrow.set_from_icon_name("pan-down-symbolic" if row.open else "pan-end-symbolic")
        update_app(box.inner, row.app)
        set_tip(box, f"Click to {'hide' if row.open else 'show'} its {row.count} {noun}")
    else:
        if not isinstance(row, Child):
            update_app(box.inner, app_of(row))
        set_tip(box, None)


def update_group_remote(box, row, show) -> None:
    """show(box, conn) fills the cell for one connection."""
    conn = conn_of(row)
    if conn is not None:
        show(box, conn)
        return
    box.top.set_label(f"{row.count} connections")
    box.sub.set_label("1 server" if row.servers == 1 else f"{row.servers} servers")
    set_tip(box.top, None)


def update_group_country(box, row, names) -> None:
    conn = conn_of(row)
    if conn is None:
        place = row.same(lambda c: (c.scope, c.country))
        if place is None:
            n = row.distinct(lambda c: (c.scope, c.country))
            box.chip.set_label(str(n))
            set_classes(box.chip, {"lan": False, "pc": False})
            box.name.set_label("places" if any(c.scope != "internet" for c in row.conns) else "countries")
            set_tip(box.name, None)
            return
        conn = row.conns[0]
    update_country(box, conn.scope, conn.country, names)


def update_group_port(box, row, show) -> None:
    """show(box, conn) fills the cell for one connection."""
    conn = conn_of(row)
    if conn is None:
        if row.same(lambda c: (c.port, c.proto)) is None:
            box.port.set_label(str(row.distinct(lambda c: (c.port, c.proto))))
            box.service.set_label("ports")
            return
        conn = row.conns[0]
    show(box, conn)
