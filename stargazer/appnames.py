"""Turn a process into the app a person recognizes: its app-menu name and icon.

`ss` gives the kernel's process name (at most 15 characters), which often isn't what people
know. Chromium-based apps call their main thread "CrBrowserMain", and Windows programs under
Wine/Proton show up as "Hearthstone.exe" or as Wine's preloader. So we look at the program
file and command line in /proc (readable for your own processes) and match them against the
installed .desktop entries, the same list the app grid uses.

Only the derived name is kept. Full command lines are never stored or shown: Wine programs
can carry session tokens in them.
"""
from __future__ import annotations

import os
import re
import shlex
from dataclasses import dataclass

WINE_PROGRAMS = frozenset({"wine", "wine64", "wine-preloader", "wine64-preloader", "wineserver"})
WINDOWS_TOP_FOLDERS = frozenset({"program files", "program files (x86)", "programdata"})
# Names that say nothing about the app; never used as match keys.
PLAIN_FOLDERS = frozenset({"bin", "lib", "lib64", "libexec", "usr", "share", "local", "opt", "files",
                           "app", "snap", "current", "versions", "x86_64", "steamrt64", "ubuntu12_64",
                           "ubuntu12_32", "home", "root", "tmp"})
# Folders whose next folder is named after the app installed there. The ones starting with
# "/." can sit in any home folder; the others only count at the start of the path.
APP_ROOTS = ("/var/lib/flatpak/app/", "/.local/share/flatpak/app/", "/.var/app/", "/.local/share/",
             "/.steam/", "/Applications/", "/snap/", "/opt/", "/usr/lib/", "/usr/lib64/", "/usr/share/",
             "/usr/local/lib/", "/usr/local/share/")
INTERPRETERS = frozenset({"python", "python3", "node", "nodejs", "perl", "ruby", "java", "bash", "sh", "dash"})
SCRIPT_SUFFIXES = (".py", ".js", ".mjs", ".cjs", ".pl", ".rb", ".jar", ".sh")
SAFE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+-]{0,39}")
WINDOWS_ABSOLUTE = re.compile(r"^[A-Za-z]:[\\/]")
# Programs that start other programs: a menu entry running `python3 app.py` says nothing
# about which app every other python3 process is.
LAUNCHERS = frozenset({"sh", "bash", "dash", "zsh", "python", "python3", "perl", "ruby", "node", "java",
                       "mono", "flatpak", "snap", "gtk-launch", "xdg-open", "gio", "sudo", "pkexec", "proton"})
CACHE_LIMIT = 4000


@dataclass(frozen=True)
class AppName:
    name: str
    desktop_id: str | None = None   # the .desktop entry it matched, for the icon
    system: bool = False            # no app visible: root's or another user's process


SYSTEM = AppName("system", None, True)
WINE = AppName("Wine")


def desktop_app_info():
    """GLib's class for .desktop entries: GioUnix.DesktopAppInfo, or Gio's older name for it."""
    import gi
    try:
        gi.require_version("GioUnix", "2.0")
        from gi.repository import GioUnix
        return GioUnix.DesktopAppInfo
    except (ValueError, ImportError, AttributeError):
        from gi.repository import Gio
        return Gio.DesktopAppInfo


def _command_keys(commandline: str) -> set[str]:
    """Program names an app-menu entry starts, from its Exec line."""
    try:
        argv = shlex.split(commandline)
    except ValueError:
        argv = commandline.split()
    argv = [a for a in argv if not a.startswith("%")]
    while argv and (os.path.basename(argv[0]) == "env" or ("=" in argv[0] and not argv[0].startswith("/"))):
        argv = argv[1:]                         # env VAR=value program ...
    if not argv:
        return set()
    program = os.path.basename(argv[0])
    if program in WINE_PROGRAMS:                # wine 'C:/Program Files/App/app.exe' -> App
        name = windows_program(argv[1]) if len(argv) > 1 else None
        return {name} if name else set()
    keys = set() if program in LAUNCHERS else {program}
    if program == "flatpak":
        for arg in argv[1:]:
            if arg.startswith("--command="):
                keys.add(os.path.basename(arg.split("=", 1)[1]))
        app_ids = [a for a in argv[1:] if not a.startswith("-") and a != "run"]
        if app_ids:
            keys.add(app_ids[0].rsplit(".", 1)[-1])
    return keys


def keys_for(desktop_id: str, commandline: str, wm_class: str, name: str = "") -> list[tuple[int, str]]:
    """Lowercase names that point to this app-menu entry, each with a rank: 0 for the entry's
    own id, 1 for its window class, 2 for the program its command starts, 3 for its display
    name. A lower rank wins, so steam.desktop owns "steam" even though every Steam game's
    shortcut runs `steam ...`."""
    keys = []
    stem = desktop_id[:-8] if desktop_id.endswith(".desktop") else desktop_id
    if stem:
        keys += [(0, stem), (0, stem.rsplit(".", 1)[-1]), (0, stem.split("_", 1)[-1])]
    if wm_class:
        keys.append((1, wm_class))
    if "://" not in commandline:        # a shortcut that opens a link (steam://...) isn't the program
        keys += [(2, key) for key in _command_keys(commandline)]
    if name:
        keys.append((3, name))
    return [(rank, k.lower()) for rank, k in keys if k and k.lower() not in PLAIN_FOLDERS]


class DesktopIndex:
    """Lookup from lowercase program names to (app name, desktop id)."""

    def __init__(self, entries):
        """entries: (desktop_id, name, commandline, wm_class, shown) for each .desktop file.
        Hidden entries (URL handlers, helpers) are skipped: their names aren't app names."""
        best: dict[str, tuple[int, str, str]] = {}
        for desktop_id, name, commandline, wm_class, shown in sorted(entries, key=lambda e: e[0]):
            if not name or not shown:
                continue
            for rank, key in keys_for(desktop_id, commandline or "", wm_class or "", name):
                if key not in best or rank < best[key][0]:
                    best[key] = (rank, name, desktop_id)
        self.by_key = {key: (name, desktop_id) for key, (_, name, desktop_id) in best.items()}

    @classmethod
    def from_system(cls) -> "DesktopIndex":
        from gi.repository import Gio
        desktop_class = desktop_app_info()
        entries = []
        for info in Gio.AppInfo.get_all():
            if isinstance(info, desktop_class):
                entries.append((info.get_id() or "", info.get_name() or "", info.get_commandline() or "",
                                info.get_startup_wm_class() or "", info.should_show()))
        return cls(entries)

    def match(self, name: str):
        return self.by_key.get(name.lower()) if name else None


def windows_program(argv0: str) -> str | None:
    """'C:\\Program Files (x86)\\Hearthstone\\Hearthstone.exe' -> 'Hearthstone';
    'C:/ProgramData/Battle.net/Agent/Agent.9886/Agent.exe' -> 'Battle.net';
    '.../steamapps/common/Some Game/game.exe' -> 'Some Game'."""
    parts = [p for p in argv0.replace("\\", "/").split("/") if p]
    if not parts:
        return None
    lower = [p.lower() for p in parts]
    for i, part in enumerate(lower[:-1]):
        if part in WINDOWS_TOP_FOLDERS and i + 1 < len(parts) - 1:
            return parts[i + 1]
        if part == "common" and i > 0 and lower[i - 1] == "steamapps" and i + 1 < len(parts) - 1:
            return parts[i + 1]
    exe = parts[-1]
    return exe[:-4] if exe.lower().endswith(".exe") else exe


def app_folder(exe: str) -> str | None:
    """'/snap/curseforge/49/opt/.../Curse.Agent.Host' -> 'curseforge';
    '~/.local/share/Steam/ubuntu12_64/steamwebhelper' -> 'Steam'."""
    for root in APP_ROOTS:
        i = exe.find(root)
        if i < 0 or (i > 0 and not root.startswith("/.") and root != "/Applications/"):
            continue
        rest = exe[i + len(root):]
        if "/" in rest:                         # a folder, not the program file itself
            return rest.split("/", 1)[0] or None
    return None


def script_name(args: list[str]) -> str | None:
    """The script an interpreter runs: ['/usr/bin/wsdd', ...] -> 'wsdd'; ['-m', 'http.server'] -> 'http'.
    Options are skipped and never kept."""
    i = 0
    while i < len(args):
        arg = args[i]
        if arg == "-m" and i + 1 < len(args):
            name = args[i + 1].split(".", 1)[0]
            return name if SAFE_NAME.fullmatch(name) else None
        if arg in ("-c", "-e", "--eval"):
            return None
        if arg.startswith("-"):
            i += 1
            continue
        name = os.path.basename(arg)
        for suffix in SCRIPT_SUFFIXES:
            if name.endswith(suffix):
                name = name[:-len(suffix)]
                break
        return name if SAFE_NAME.fullmatch(name) else None
    return None


class Namer:
    def __init__(self, index: DesktopIndex, proc_root: str = "/proc"):
        self.index = index
        self.proc_root = proc_root
        self.cache: dict[tuple, AppName] = {}

    def name_for(self, pid: int | None, comm: str | None) -> AppName:
        if pid is None:
            return SYSTEM
        key = (pid, self._start_time(pid), comm)     # a reused pid gets a new start time
        hit = self.cache.get(key)
        if hit is None:
            if len(self.cache) > CACHE_LIMIT:
                self.cache.clear()
            hit = self.cache[key] = self._resolve(pid, comm or "")
        return hit

    def _path(self, pid: int, name: str) -> str:
        return os.path.join(self.proc_root, str(pid), name)

    def _start_time(self, pid: int) -> int:
        try:
            with open(self._path(pid, "stat"), encoding="ascii", errors="replace") as f:
                return int(f.read().rsplit(")", 1)[1].split()[19])
        except (OSError, IndexError, ValueError):
            return 0

    def _args(self, pid: int, count: int) -> list[str]:
        """The first few command-line words. Only used to find a program or script name."""
        try:
            with open(self._path(pid, "cmdline"), "rb") as f:
                words = f.read(4096).split(b"\0")[:count]
        except OSError:
            return []
        return [w.decode("utf-8", "replace") for w in words]

    def _match_or(self, name: str) -> AppName:
        match = self.index.match(name)
        return AppName(match[0], match[1]) if match else AppName(name)

    def _resolve(self, pid: int, comm: str) -> AppName:
        try:
            exe = os.readlink(self._path(pid, "exe"))
        except OSError:
            exe = ""
        if exe.endswith(" (deleted)"):      # the program was updated while running
            exe = exe[:-10]
        base = os.path.basename(exe)
        if base == "wineserver" or comm == "wineserver":
            # Wine's helper holds sockets for all its Windows programs; which one is unknown.
            return WINE
        if base in WINE_PROGRAMS or comm.lower().endswith(".exe"):
            args = self._args(pid, 1)
            path = args[0] if args else ""
            if path and not WINDOWS_ABSOLUTE.match(path) and not path.startswith("/"):
                try:                        # started as ./Utils/Helper.exe: relative to its folder
                    path = os.readlink(self._path(pid, "cwd")) + "/" + path
                except OSError:
                    pass
            program = windows_program(path)
            if program:
                return self._match_or(program)
        if base in INTERPRETERS or comm in INTERPRETERS or re.fullmatch(r"python3\.\d+", base):
            script = script_name(self._args(pid, 8)[1:])
            if script:
                return self._match_or(script)
        for candidate in (base, comm):
            match = self.index.match(candidate)
            if match:
                return AppName(match[0], match[1])
        # A helper named after its app: steam-runtime-launch-client, firefox-bin.
        for candidate in (base, comm):
            prefix = candidate.replace("_", "-").split("-", 1)[0]
            if len(prefix) >= 3 and prefix != candidate:
                match = self.index.match(prefix)
                if match:
                    return AppName(match[0], match[1])
        # A helper inside an app's own folder, like ~/.local/share/Steam/.../steamwebhelper.
        folder = app_folder(exe)
        if folder:
            match = self.index.match(folder)
            if match:
                return AppName(match[0], match[1])
        return AppName(comm or base or f"process {pid}")
