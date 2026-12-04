"""Rows by app, for every tab: one row per app, its connections (or ports) under it when opened.

An app with a single one shows just that: nothing to open.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass
class AppGroup:
    """An app with two or more connections (in table order)."""
    app: object                     # AppName
    conns: list
    open: bool = False
    where: tuple = ()               # in Recent: which stretch of the day the app's row stands for

    @property
    def key(self) -> tuple:
        return ("app",) + self.where + (self.app.name,)

    @property
    def count(self) -> int:
        return len(self.conns)

    @property
    def rx_rate(self) -> float | None:
        return self.total(lambda c: c.rx_rate)

    @property
    def tx_rate(self) -> float | None:
        return self.total(lambda c: c.tx_rate)

    def total(self, value) -> float | None:
        """The sum of the values that are known (bytes, speeds); None when none is (UDP only)."""
        return _total(value(c) for c in self.conns)

    @property
    def oldest(self):
        return min(self.conns, key=lambda c: c.first_seen)

    @property
    def first_seen(self) -> float:
        return self.oldest.first_seen

    @property
    def servers(self) -> int:
        return len({c.peer_ip for c in self.conns})

    def same(self, value):
        """The one value all connections share (for example their country), else None."""
        values = {value(c) for c in self.conns}
        return values.pop() if len(values) == 1 else None

    def distinct(self, value) -> int:
        return len({value(c) for c in self.conns})


@dataclass
class Child:
    """A connection shown under its opened app."""
    conn: object


def _total(values) -> float | None:
    known = [v for v in values if v is not None]
    return sum(known) if known else None


def arrange(conns, opened: set[tuple], open_all: bool, conn_key, group_key, desc: bool,
            app_of=lambda c: c.app, name_of=lambda c: c.app.name, where: tuple = ()) -> list:
    """The flat list of rows: apps in order, each opened app followed by its connections.

    opened holds the keys of the opened apps' rows. conn_key orders connections inside an app
    (already including the direction); group_key(group) gives an app's place, desc reverses it.
    """
    by_app: dict[str, list] = {}
    for conn in conns:
        by_app.setdefault(name_of(conn), []).append(conn)
    groups = []
    for members in by_app.values():
        members.sort(key=conn_key)
        group = AppGroup(app_of(members[0]), members, where=where)
        group.open = open_all or group.key in opened
        groups.append(group)
    groups.sort(key=lambda g: (g.app.system, g.app.name.lower()))
    groups.sort(key=group_key, reverse=desc)
    rows: list = []
    for group in groups:
        if group.count == 1:
            rows.append(group.conns[0])
            continue
        rows.append(group)
        if group.open:
            rows.extend(Child(conn) for conn in group.conns)
    return rows


def keys_by(item_key):
    """The list key of each row, with item_key(connection) naming a single connection."""
    def key(row) -> tuple:
        if isinstance(row, AppGroup):
            return row.key
        if isinstance(row, Child):
            return ("child",) + item_key(row.conn)
        return ("conn",) + item_key(row)
    return key


row_key = keys_by(lambda c: tuple(c.key))
