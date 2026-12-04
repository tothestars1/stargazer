"""Building blocks the three tabs share: labels, app icons, drawn glyphs, the speed graph,
segmented buttons, the app filter chip, and the table (a header row over a scrolling list)."""
from __future__ import annotations

import difflib
import os
import zlib

import cairo
from gi.repository import Gdk, Gio, GObject, Graphene, Gtk, Pango

from . import fmt
from .appnames import desktop_app_info

SKETCH_FONT_PX = 13.0       # the sketch's row text; its column widths assume this size
TABLE_EM = 0.9              # row text compared to the normal text size (style.css .sg-row)
SPACING = 12                # between columns
GLYPH_COLORS = 5
SYSTEM_TIP = "Runs as root, so Stargazer can’t see its name"
UDP_SPEED_TIP = "UDP: Linux doesn’t count speed per UDP connection without root"
UDP_BYTES_TIP = "UDP: Linux doesn’t count bytes per UDP connection without root"
EARLY_TIP = "It was already open when Stargazer started"


def text_scale() -> float:
    """How much bigger the table text is here than in the sketch, from the font and the
    GNOME text scale. Column widths grow by the same amount, so nothing gets cut off."""
    settings = Gtk.Settings.get_default()
    font = Pango.FontDescription.from_string((settings.props.gtk_font_name if settings else None) or "Sans 11")
    size = font.get_size() / Pango.SCALE or 11.0
    if not font.get_size_is_absolute():
        dpi = settings.props.gtk_xft_dpi if settings else -1
        size *= (dpi / 1024 if dpi and dpi > 0 else 96.0) / 72.0
    return max(1.0, size * TABLE_EM / SKETCH_FONT_PX)


def label(text: str = "", css=(), xalign: float = 0.0, ellipsize=None, tooltip: str | None = None) -> Gtk.Label:
    """A plain-text label (never markup, so app and host names show as they are). Labels
    that may be cut get a tiny natural width, so they never push a table column wider."""
    widget = Gtk.Label(label=text, xalign=xalign, css_classes=list(css))
    if ellipsize is not None:
        widget.set_ellipsize(ellipsize)
        widget.set_max_width_chars(1)
    if tooltip:
        widget.set_tooltip_text(tooltip)
    return widget


def set_classes(widget: Gtk.Widget, wanted: dict[str, bool]) -> None:
    for name, on in wanted.items():
        if on != widget.has_css_class(name):
            (widget.add_css_class if on else widget.remove_css_class)(name)


def set_tip(widget: Gtk.Widget, text: str | None) -> None:
    if widget.get_tooltip_text() != text:
        widget.set_tooltip_text(text)


# App icons

_icons: dict[str, Gio.Icon | None] = {}


def _icon_exists(icon: Gio.Icon) -> bool:
    if isinstance(icon, Gio.FileIcon):
        path = icon.get_file().get_path()
        return bool(path) and os.path.exists(path)
    display = Gdk.Display.get_default()
    return display is None or Gtk.IconTheme.get_for_display(display).has_gicon(icon)


def icon_for(desktop_id: str | None) -> Gio.Icon | None:
    """The icon of an app-menu entry, if it has one that really exists."""
    if not desktop_id:
        return None
    if desktop_id not in _icons:
        icon = None
        try:
            info = desktop_app_info().new(desktop_id)
        except TypeError:
            info = None
        if info is not None:
            icon = info.get_icon()
            if icon is not None and not _icon_exists(icon):
                icon = None
        _icons[desktop_id] = icon
    return _icons[desktop_id]


class AppBadge(Gtk.Box):
    """The app's own icon, or its first letter on a colored square (like the sketch)."""

    def __init__(self):
        super().__init__(valign=Gtk.Align.CENTER)
        self.image = Gtk.Image(pixel_size=24, visible=False)
        self.glyph = Gtk.Label(css_classes=["glyph"], xalign=0.5, visible=False)
        self.append(self.image)
        self.append(self.glyph)
        self._color = None
        self._shown = None

    def set_app(self, app) -> None:
        key = (app.name, app.desktop_id, app.system)
        if key == self._shown:
            return
        self._shown = key
        icon = icon_for(app.desktop_id)
        self.image.set_visible(icon is not None)
        self.glyph.set_visible(icon is None)
        if icon is not None:
            self.image.set_from_gicon(icon)
            return
        self.glyph.set_label(next((ch for ch in app.name if ch.isalnum()), "?").upper())
        color = "g-system" if app.system else f"g{zlib.crc32(app.name.encode()) % GLYPH_COLORS}"
        if color != self._color:
            if self._color:
                self.glyph.remove_css_class(self._color)
            self.glyph.add_css_class(color)
            self._color = color


# Drawn glyphs: the tab icons from the sketch and the direction arrows

class Glyph(Gtk.DrawingArea):
    def __init__(self, kind: str, size: int = 16):
        super().__init__(content_width=size, content_height=size, valign=Gtk.Align.CENTER)
        self.kind = kind
        self.set_draw_func(self._draw)

    def set_kind(self, kind: str) -> None:
        if kind != self.kind:
            self.kind = kind
            self.queue_draw()

    def _draw(self, _area, cr, width, height):
        color = self.get_color()
        cr.set_source_rgba(color.red, color.green, color.blue, color.alpha)
        scale = min(width, height) / 16.0
        cr.scale(scale, scale)
        cr.set_line_width(1.5)
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.set_line_join(cairo.LINE_JOIN_ROUND)
        rad = 3.14159265 / 180
        if self.kind == "active":           # a pulse line
            cr.move_to(1.5, 8)
            for x, y in ((4.5, 8), (6.5, 3), (9.5, 13), (11.5, 8), (14.5, 8)):
                cr.line_to(x, y)
        elif self.kind == "recent":         # a clock
            cr.arc(8, 8, 6, 0, 360 * rad)
            cr.move_to(8, 5)
            cr.line_to(8, 8)
            cr.line_to(10, 9.5)
        elif self.kind == "listening":      # a dot sending waves both ways
            cr.arc(8, 8, 1.4, 0, 360 * rad)
            cr.fill()
            for r in (4, 7):
                cr.new_sub_path()
                cr.arc(8, 8, r, 135 * rad, 225 * rad)
                cr.new_sub_path()
                cr.arc(8, 8, r, -45 * rad, 45 * rad)
        elif self.kind == "out":            # an arrow leaving, up and right
            cr.move_to(4.5, 11.5)
            cr.line_to(11.5, 4.5)
            cr.move_to(6, 4.5)
            cr.line_to(11.5, 4.5)
            cr.line_to(11.5, 10)
        elif self.kind == "in":             # an arrow arriving, down and left
            cr.move_to(11.5, 4.5)
            cr.line_to(4.5, 11.5)
            cr.move_to(4.5, 6)
            cr.line_to(4.5, 11.5)
            cr.line_to(10, 11.5)
        cr.stroke()


class Sparkline(Gtk.DrawingArea):
    """The last minute of whole-PC speed as a small filled line, newest at the right."""

    FLOOR = 10_000          # bytes/s: below this the graph stays low, so quiet looks quiet

    def __init__(self, rgb: tuple[float, float, float], slots: int = 60):
        super().__init__(content_height=34, hexpand=True)
        self.rgb = rgb
        self.slots = slots
        self.values: list[float] = []
        self.set_draw_func(self._draw)

    def set_values(self, values) -> None:
        self.values = list(values)[-self.slots:]
        self.queue_draw()

    def _draw(self, _area, cr, width, height):
        r, g, b = self.rgb
        values = self.values
        top = max([self.FLOOR, *values])
        step = width / max(1, self.slots - 1)
        start = width - step * (len(values) - 1)

        def y(v):
            return height - 1.5 - (v / top) * (height - 4)

        if len(values) < 2:
            cr.set_source_rgba(r, g, b, 0.35)
            cr.rectangle(0, height - 2, width, 1)
            cr.fill()
            return
        cr.move_to(start, height)
        for i, v in enumerate(values):
            cr.line_to(start + i * step, y(v))
        cr.line_to(width, height)
        cr.close_path()
        cr.set_source_rgba(r, g, b, 0.14)
        cr.fill()
        cr.set_line_width(1.5)
        cr.set_line_join(cairo.LINE_JOIN_ROUND)
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        for i, v in enumerate(values):
            (cr.move_to if i == 0 else cr.line_to)(start + i * step, y(v))
        cr.set_source_rgba(r, g, b, 1.0)
        cr.stroke()


# Toolbar pieces

class Segmented(Gtk.Box):
    """A row of buttons where exactly one is on, like All / Outgoing / Incoming."""

    def __init__(self, options, on_change):
        super().__init__(css_classes=["segmented"], spacing=2, valign=Gtk.Align.CENTER)
        self.on_change = None
        self.buttons: dict[str, Gtk.ToggleButton] = {}
        self.value = options[0][0]
        first = None
        for key, text in options:
            button = Gtk.ToggleButton(label=text)
            if first is None:
                first = button
                button.set_active(True)
            else:
                button.set_group(first)
            button.connect("toggled", self._toggled, key)
            self.append(button)
            self.buttons[key] = button
        self.on_change = on_change

    def _toggled(self, button, key):
        if button.get_active() and key != self.value:
            self.value = key
            if self.on_change:
                self.on_change(key)

    def set_value(self, key: str) -> None:
        self.buttons[key].set_active(True)


class ToggleRow(Gtk.Box):
    """A short text and a switch: "Hide local & LAN"."""

    def __init__(self, text: str, on_change):
        super().__init__(spacing=10, valign=Gtk.Align.CENTER)
        self.append(label(text, css=["toggle-label"]))
        self.switch = Gtk.Switch(valign=Gtk.Align.CENTER)
        self.switch.update_property([Gtk.AccessibleProperty.LABEL], [text])
        self.append(self.switch)
        self._on_change = on_change
        self.switch.connect("notify::active", lambda s, _p: self._on_change(s.get_active()))

    def get_active(self) -> bool:
        return self.switch.get_active()

    def set_active(self, on: bool) -> None:
        if self.switch.get_active() != on:
            self.switch.set_active(on)


class AppChip(Gtk.Button):
    """ "Only Firefox ✕": shows the app filter; clicking it shows every app again."""

    def __init__(self, on_clear):
        super().__init__(css_classes=["app-chip"], visible=False, valign=Gtk.Align.CENTER,
                         tooltip_text="Show every app again")
        box = Gtk.Box(spacing=6)
        self.text = label("")
        box.append(self.text)
        box.append(Gtk.Image(icon_name="window-close-symbolic", pixel_size=12))
        self.set_child(box)
        self.connect("clicked", lambda _b: on_clear())

    def show_app(self, name: str | None) -> None:
        self.set_visible(bool(name))
        if name:
            self.text.set_label(f"Only {name}")


def search_entry(placeholder: str, on_change) -> Gtk.SearchEntry:
    entry = Gtk.SearchEntry(placeholder_text=placeholder, hexpand=True, css_classes=["sg-search"],
                            valign=Gtk.Align.CENTER)
    entry.update_property([Gtk.AccessibleProperty.LABEL], ["Search"])
    entry.connect("search-changed", lambda e: on_change(e.get_text().strip().lower()))
    return entry


def card(*children, spacing: int = 8, expand: bool = True) -> Gtk.Box:
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=spacing, css_classes=["section-card"],
                  hexpand=expand, valign=Gtk.Align.FILL)
    for child in children:
        box.append(child)
    return box


# Shared cells

def country_cell() -> Gtk.Box:
    box = Gtk.Box(spacing=8, valign=Gtk.Align.CENTER)
    box.chip = label("", css=["chip"], xalign=0.5)
    box.chip.set_valign(Gtk.Align.CENTER)
    box.name = label("", css=["soft"], ellipsize=Pango.EllipsizeMode.END)
    box.name.set_hexpand(True)
    box.append(box.chip)
    box.append(box.name)
    return box


def update_country(box, scope: str, code: str | None, names: dict[str, str]) -> None:
    if scope == "lan":
        chip, name = "LAN", "Your network"
    elif scope == "pc":
        chip, name = "PC", "This PC"
    elif code:
        chip, name = code, names.get(code, code)
    else:
        chip, name = "—", "Unknown"
    box.chip.set_label(chip)
    set_classes(box.chip, {"lan": scope == "lan", "pc": scope == "pc"})
    box.name.set_label(name)
    set_tip(box.name, name if len(name) > 14 else None)


def app_cell(on_click) -> Gtk.Box:
    """Icon and name; clicking it shows only that app's connections."""
    box = Gtk.Box(spacing=10, valign=Gtk.Align.CENTER)
    box.badge = AppBadge()
    box.name = label("", css=["app-name"], ellipsize=Pango.EllipsizeMode.END)
    box.name.set_hexpand(True)
    box.append(box.badge)
    box.append(box.name)
    box.app = None
    if on_click is not None:
        box.set_cursor(Gdk.Cursor.new_from_name("pointer"))
        click = Gtk.GestureClick(button=1)
        click.connect("released", lambda g, n, x, y: box.app is not None and getattr(box, "clickable", True)
                      and on_click(box.app.name))
        box.add_controller(click)
    return box


def update_app(box, app) -> None:
    box.app = app
    box.badge.set_app(app)
    box.name.set_label(app.name)
    set_classes(box.name, {"system": app.system})
    set_tip(box, SYSTEM_TIP if app.system else (app.name if len(app.name) > 16 else None))


def two_lines(xalign: float = 0.0, ellipsize=Pango.EllipsizeMode.END) -> Gtk.Box:
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0, valign=Gtk.Align.CENTER)
    box.top = label("", css=["num"], xalign=xalign, ellipsize=ellipsize)
    box.sub = label("", css=["sub", "num"], xalign=xalign, ellipsize=Pango.EllipsizeMode.END)
    box.append(box.top)
    box.append(box.sub)
    return box


def update_remote(box, host: str | None, ip: str, pending: bool = False) -> None:
    if host:
        box.top.set_label(host)
        box.sub.set_label(ip)
        set_tip(box.top, host)
    else:
        box.top.set_label(ip)
        box.sub.set_label("Looking up name…" if pending else "No hostname")
        set_tip(box.top, ip if ":" in ip else None)


def port_cell() -> Gtk.Box:
    box = Gtk.Box(spacing=8, valign=Gtk.Align.CENTER)
    box.port = label("", css=["num"])
    box.service = label("", css=["dim"], ellipsize=Pango.EllipsizeMode.END)
    box.service.set_hexpand(True)
    box.append(box.port)
    box.append(box.service)
    return box


def update_port(box, port: int, service: str, proto: str) -> None:
    box.port.set_label(str(port) if port else "—")
    text = service
    if proto == "udp":
        text = f"{service} · UDP" if service else "UDP"
    box.service.set_label(text)


def amount_cell() -> Gtk.Label:
    return label("", css=["num"], xalign=1.0, ellipsize=Pango.EllipsizeMode.END)


def update_rate(widget: Gtk.Label, rate: float | None) -> None:
    widget.set_label(fmt.rate(rate))
    set_classes(widget, {"quiet": rate is None or rate < 1000})
    set_tip(widget, UDP_SPEED_TIP if rate is None else None)


def update_size(widget: Gtk.Label, size: int | None) -> None:
    widget.set_label(fmt.size(size))
    set_classes(widget, {"quiet": size is None})
    set_tip(widget, UDP_BYTES_TIP if size is None else None)


# The table

class Column:
    def __init__(self, key: str, title: str, width: int, make, update, sort=None, expand: bool = False,
                 end: bool = False, desc_first: bool = False):
        self.key, self.title, self.width = key, title, width
        self.make, self.update, self.sort = make, update, sort
        self.expand, self.end, self.desc_first = expand, end, desc_first


class Row(Gtk.Box):
    """One table row: a cell per column, each exactly as wide as its column."""

    def __init__(self, columns, widths):
        super().__init__(css_classes=["sg-row"], spacing=SPACING)
        self.cells = []
        for column, width in zip(columns, widths):
            child = column.make()
            child.set_size_request(width, -1)
            child.set_hexpand(column.expand)
            self.append(child)
            self.cells.append((column, child))
        self.item = None

    def show(self, data) -> None:
        for column, child in self.cells:
            column.update(child, data)


class Item(GObject.Object):
    """A list entry holding one Python row (a connection, a listening port, ...)."""

    def __init__(self, data):
        super().__init__()
        self.data = data


class KeyedModel(GObject.Object, Gio.ListModel):
    """A list whose rows are replaced as a whole (each second, or when an app opens), but told
    to the list view as the few rows that really moved, came or went, so the view keeps its
    place. List items are made only for rows the view asks for (those on screen)."""

    DIFF_LIMIT = 3000       # more changed rows than this: replaced in one go instead of compared

    def __init__(self, key):
        super().__init__()
        self.key = key
        self.rows: list = []
        self.keys: list = []
        self._made: dict = {}       # row key -> Item, for the rows the view asked for

    def do_get_item_type(self):
        return Item.__gtype__

    def do_get_n_items(self):
        return len(self.rows)

    def do_get_item(self, position):
        if not 0 <= position < len(self.rows):
            return None
        key = self.keys[position]
        item = self._made.get(key)
        if item is None:
            item = self._made[key] = Item(self.rows[position])
        return item

    def set_rows(self, rows: list) -> None:
        rows = list(rows)
        keys = [self.key(row) for row in rows]
        old_rows, old_keys = self.rows, self.keys
        wanted = set(keys)
        self._made = {key: item for key, item in self._made.items() if key in wanted}
        for key, row in zip(keys, rows):
            item = self._made.get(key)
            if item is not None:
                item.data = row
        if keys == old_keys:
            self.rows = rows
            return
        # Only the middle changed (rows on top of the same tail, or under the same head)?
        start, end_old, end_new = 0, len(old_keys), len(keys)
        while start < min(end_old, end_new) and old_keys[start] == keys[start]:
            start += 1
        while end_old > start and end_new > start and old_keys[end_old - 1] == keys[end_new - 1]:
            end_old -= 1
            end_new -= 1
        if max(end_old - start, end_new - start) > self.DIFF_LIMIT:
            changes = [("replace", start, end_old, start, end_new)]
        else:
            matcher = difflib.SequenceMatcher(None, old_keys[start:end_old], keys[start:end_new], autojunk=False)
            changes = [(tag, i1 + start, i2 + start, j1 + start, j2 + start)
                       for tag, i1, i2, j1, j2 in matcher.get_opcodes()]
        # Told from the end, so earlier positions stay put; between two of them the list is a
        # mix of old and new (rows that didn't change already show their new data).
        current_rows, current_keys = list(old_rows), list(old_keys)
        current_rows[:start] = rows[:start]
        if end_new < len(rows):
            current_rows[end_old:] = rows[end_new:]
        for tag, i1, i2, j1, j2 in changes:
            if tag == "equal":
                current_rows[i1:i2] = rows[j1:j2]
        self.rows, self.keys = current_rows, current_keys
        for tag, i1, i2, j1, j2 in reversed(changes):
            if tag != "equal":
                current_rows[i1:i2] = rows[j1:j2]
                current_keys[i1:i2] = keys[j1:j2]
                self.items_changed(i1, i2 - i1, j2 - j1)
        self.rows, self.keys = rows, keys


class Table(Gtk.Box):
    """A rounded frame with a header row over a scrolling list. Wider than the window, it
    scrolls sideways with the header; rows scroll under the header."""

    def __init__(self, columns, scale: float, model: Gio.ListModel, make_row=None, bind=None,
                 placeholder: str = "", sort_column: str | None = None, sort_desc: bool = False,
                 on_sort=None, on_menu=None):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, css_classes=["sg-table"], vexpand=True)
        self.set_overflow(Gtk.Overflow.HIDDEN)
        self.columns = columns
        self.widths = [round(c.width * scale) for c in columns]
        self.make_row = make_row or (lambda: Row(self.columns, self.widths))
        self.bind = bind or (lambda row, data: row.show(data))
        self.on_sort = on_sort
        self.on_menu = on_menu
        self.sort_column = next((c for c in columns if c.key == sort_column), None)
        self.sort_desc = sort_desc
        self.bound: set = set()

        self.header = Gtk.Box(css_classes=["sg-header"], spacing=SPACING)
        self.sort_buttons = {}
        for column, width in zip(columns, self.widths):
            if column.sort is not None and on_sort is not None:
                widget = self._sort_button(column)
            else:
                widget = label(column.title, xalign=1.0 if column.end else 0.0)
                widget.set_valign(Gtk.Align.CENTER)
            widget.set_size_request(width, -1)
            widget.set_hexpand(column.expand)
            self.header.append(widget)

        factory = Gtk.SignalListItemFactory()
        factory.connect("setup", self._setup)
        factory.connect("bind", self._bind)
        factory.connect("unbind", self._unbind)
        self.model = model
        self.list = Gtk.ListView(model=Gtk.NoSelection(model=model), factory=factory, css_classes=["sg-list"])
        self.list.update_property([Gtk.AccessibleProperty.LABEL], ["Table"])
        inner = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True, child=self.list)
        self.placeholder = label(placeholder, css=["placeholder"], xalign=0.5)
        self.placeholder.set_valign(Gtk.Align.START)
        self.placeholder.set_can_target(False)
        overlay = Gtk.Overlay(child=inner, vexpand=True)
        overlay.add_overlay(self.placeholder)
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        body.append(self.header)
        body.append(overlay)
        self.scroller = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.AUTOMATIC,
                                           vscrollbar_policy=Gtk.PolicyType.EXTERNAL, vexpand=True, child=body)
        self.append(self.scroller)
        self._show_sort()

    def _sort_button(self, column):
        button = Gtk.Button(css_classes=["sg-sort"], valign=Gtk.Align.CENTER)
        box = Gtk.Box(spacing=4, halign=Gtk.Align.END if column.end else Gtk.Align.START)
        text = Gtk.Label(label=column.title)
        arrow = Gtk.Image(icon_name="pan-down-symbolic", pixel_size=12, opacity=0)
        for widget in ((arrow, text) if column.end else (text, arrow)):
            box.append(widget)
        button.set_child(box)
        button.arrow = arrow
        button.set_tooltip_text(f"Sort by {column.title.lower()}")
        button.connect("clicked", lambda _b: self.sort_by(column.key))
        self.sort_buttons[column.key] = button
        return button

    def sort_by(self, key: str, desc: bool | None = None) -> None:
        column = next(c for c in self.columns if c.key == key)
        if desc is None:
            desc = (not self.sort_desc) if column is self.sort_column else column.desc_first
        self.sort_column, self.sort_desc = column, desc
        self._show_sort()
        if self.on_sort:
            self.on_sort()

    def _show_sort(self) -> None:
        for key, button in self.sort_buttons.items():
            on = self.sort_column is not None and key == self.sort_column.key
            button.arrow.set_opacity(1 if on else 0)
            button.arrow.set_from_icon_name("pan-down-symbolic" if self.sort_desc else "pan-up-symbolic")
            set_classes(button, {"sorted": on})

    def compare(self, a, b) -> int:
        """For a Gtk.CustomSorter: the chosen column and direction, ties by app then key."""
        column = self.sort_column
        ka, kb = (column.sort(a), column.sort(b)) if column else (0, 0)
        if ka == kb:
            ka, kb = _tiebreak(a), _tiebreak(b)
        elif self.sort_desc:
            ka, kb = kb, ka
        return -1 if ka < kb else (1 if ka > kb else 0)

    def _setup(self, _factory, list_item):
        row = self.make_row()
        if self.on_menu is not None:
            click = Gtk.GestureClick(button=3)
            click.connect("pressed", lambda g, n, x, y: row.item is not None and self.on_menu(row, row.item.data, x, y))
            row.add_controller(click)
            press = Gtk.GestureLongPress(touch_only=True)
            press.connect("pressed", lambda g, x, y: row.item is not None and self.on_menu(row, row.item.data, x, y))
            row.add_controller(press)
        list_item.set_child(row)

    def _bind(self, _factory, list_item):
        row = list_item.get_child()
        row.item = list_item.get_item()
        self.bind(row, row.item.data)
        self.bound.add(row)

    def _unbind(self, _factory, list_item):
        row = list_item.get_child()
        self.bound.discard(row)
        row.item = None

    def refresh(self) -> None:
        """Show the rows' current data (their items were updated in place)."""
        for row in list(self.bound):
            if row.item is not None:
                self.bind(row, row.item.data)

    def set_placeholder(self, text: str | None) -> None:
        self.placeholder.set_visible(bool(text))
        if text:
            self.placeholder.set_label(text)


def _tiebreak(data):
    app = getattr(data, "app", None)
    return ((app.name.lower() if app is not None else ""), str(getattr(data, "key", "")))


def popup_menu(popover: Gtk.PopoverMenu, page: Gtk.Widget, row: Gtk.Widget, x: float, y: float) -> None:
    """Open a right-click menu at the pointer, attached to the page (rows get recycled)."""
    ok, point = row.compute_point(page, Graphene.Point().init(x, y))
    rect = Gdk.Rectangle()
    rect.x, rect.y = (int(point.x), int(point.y)) if ok else (0, 0)
    rect.width = rect.height = 1
    popover.set_pointing_to(rect)
    popover.popup()


def footer(left: Gtk.Widget, right: Gtk.Widget) -> Gtk.Box:
    box = Gtk.Box(spacing=16, css_classes=["footer"], margin_start=20, margin_end=20, margin_top=12, margin_bottom=16)
    left.set_hexpand(True)
    box.append(left)
    box.append(right)
    return box
