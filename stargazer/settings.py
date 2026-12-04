"""Stargazer's few settings, kept as JSON in ~/.config/stargazer/settings.json."""
from __future__ import annotations

import copy
import json
import logging
import os

log = logging.getLogger(__name__)

TABS = ("active", "recent", "listening")
DEFAULTS = {
    "version": 1,
    "width": 0,             # 0: not saved yet; the window picks a size that fits the text scale
    "height": 0,
    "maximized": False,
    "tab": "active",
    "hide_local": False,
}


def _base(variable: str, fallback: str) -> str:
    return os.environ.get(variable) or os.path.join(os.path.expanduser("~"), fallback)


def config_dir() -> str:
    return os.path.join(_base("XDG_CONFIG_HOME", ".config"), "stargazer")


def data_dir() -> str:
    return os.path.join(_base("XDG_DATA_HOME", ".local/share"), "stargazer")


def cache_dir() -> str:
    return os.path.join(_base("XDG_CACHE_HOME", ".cache"), "stargazer")


def _clean(raw) -> dict:
    data = copy.deepcopy(DEFAULTS)
    if not isinstance(raw, dict):
        return data
    for key in ("width", "height"):
        value = raw.get(key)
        if isinstance(value, int) and not isinstance(value, bool) and (value == 0 or 400 <= value <= 10000):
            data[key] = value
    for key in ("maximized", "hide_local"):
        if isinstance(raw.get(key), bool):
            data[key] = raw[key]
    if raw.get("tab") in TABS:
        data["tab"] = raw["tab"]
    return data


class Settings:
    def __init__(self, path: str | None = None):
        self.path = path or os.path.join(config_dir(), "settings.json")
        self.data = self._load()

    def _load(self) -> dict:
        try:
            with open(self.path, encoding="utf-8") as f:
                return _clean(json.load(f))
        except FileNotFoundError:
            return copy.deepcopy(DEFAULTS)
        except (OSError, ValueError) as e:
            log.warning("settings unreadable (%s); starting from defaults", e)
            return copy.deepcopy(DEFAULTS)

    def save(self) -> None:
        try:
            os.makedirs(os.path.dirname(self.path), mode=0o700, exist_ok=True)
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.data, f, indent=2)
                f.write("\n")
            os.replace(tmp, self.path)
        except OSError as e:
            log.warning("could not save settings: %s", e)

    def __getitem__(self, key):
        return self.data[key]

    def __setitem__(self, key, value):
        self.data[key] = value
