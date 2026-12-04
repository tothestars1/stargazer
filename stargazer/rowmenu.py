"""The right-click menu on a connection row: copy its address or hostname, or show only its app."""
from __future__ import annotations

from gi.repository import Gio, Gtk

from .widgets import popup_menu


class RowMenu:
    def __init__(self, page: Gtk.Widget, toast, only_app=None):
        self.page = page
        self.toast = toast
        self.only_app = only_app
        self.target = None
        self.is_open = False
        menu = Gio.Menu()
        menu.append("Copy IP Address", "row.copy-ip")
        menu.append("Copy Hostname", "row.copy-host")
        if only_app is not None:
            menu.append("Show Only This App", "row.only-app")
        self.popover = Gtk.PopoverMenu.new_from_model(menu)
        self.popover.set_has_arrow(False)
        self.popover.set_halign(Gtk.Align.START)
        self.popover.set_parent(page)
        self.popover.connect("closed", self._closed)
        page.connect("destroy", lambda _w: self.popover.unparent())
        group = Gio.SimpleActionGroup()
        self.actions = {}
        for name, handler in (("copy-ip", self._copy_ip), ("copy-host", self._copy_host),
                              ("only-app", self._only_app)):
            action = Gio.SimpleAction.new(name, None)
            action.connect("activate", handler)
            group.add_action(action)
            self.actions[name] = action
        page.insert_action_group("row", group)

    def open(self, row: Gtk.Widget, x: float, y: float, ip: str | None, host: str | None, app: str) -> None:
        """ip is None for an app's row (Active, grouped): only "Show Only This App" applies."""
        self.target = (ip, host, app)
        self.actions["copy-ip"].set_enabled(bool(ip))
        self.actions["copy-host"].set_enabled(bool(host) and host != "localhost")
        self.is_open = True
        popup_menu(self.popover, self.page, row, x, y)

    def _closed(self, _popover) -> None:
        self.is_open = False

    def _copy(self, text: str) -> None:
        self.page.get_clipboard().set(text)
        self.toast(f"Copied {text}")

    def _copy_ip(self, *_args) -> None:
        if self.target:
            self._copy(self.target[0])

    def _copy_host(self, *_args) -> None:
        if self.target and self.target[1]:
            self._copy(self.target[1])

    def _only_app(self, *_args) -> None:
        if self.target and self.only_app is not None:
            self.only_app(self.target[2])
