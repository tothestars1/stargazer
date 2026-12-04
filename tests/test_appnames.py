import os
import tempfile
import unittest

from stargazer.appnames import SYSTEM, WINE, DesktopIndex, Namer, keys_for, windows_program

ENTRIES = [
    # (desktop id, name, Exec, StartupWMClass, shown in the app grid)
    ("firefox_firefox.desktop", "Firefox", "/snap/bin/firefox %u", "firefox_firefox", True),
    ("steam.desktop", "Steam", "/usr/bin/steam %U", "", True),
    ("Some Game.desktop", "Some Game", "steam steam://rungameid/123", "", True),
    ("com.discordapp.Discord.desktop", "Discord", "flatpak run --branch=stable --command=discord com.discordapp.Discord", "", True),
    ("helper-url-handler.desktop", "Some URL Handler", "/home/u/.local/bin/claude --handle-uri %u", "", False),
    ("battlenet.desktop", "Battle.net", "env WINEPREFIX=/x wine 'C:/Program Files (x86)/Battle.net/Battle.net Launcher.exe'", "battle.net.exe", True),
    ("curseforge_curseforge.desktop", "CurseForge", "/snap/bin/curseforge %U", "", True),
    ("net.nokyan.Resources.desktop", "Resources", "resources", "", True),
    ("local.cueless.Cueless.desktop", "Cueless", "/home/u/.local/bin/cueless", "", True),
]


class IndexTests(unittest.TestCase):
    def setUp(self):
        self.index = DesktopIndex(ENTRIES)

    def test_keys(self):
        keys = {}
        for rank, key in keys_for("firefox_firefox.desktop", "/snap/bin/firefox %u", "firefox_firefox", "Firefox"):
            keys[key] = min(rank, keys.get(key, 9))
        self.assertEqual(keys["firefox"], 0)
        self.assertIn("firefox_firefox", keys)
        self.assertNotIn("bin", keys)
        wine = {k for _, k in keys_for("x.desktop", "env WINEPREFIX=/p wine 'C:/Program Files/Tool/t.exe'", "")}
        self.assertEqual(wine, {"x", "tool"})
        self.assertEqual({k for _, k in keys_for("y.desktop", "python3 /opt/y/main.py", "")}, {"y"})

    def test_matches(self):
        self.assertEqual(self.index.match("firefox"), ("Firefox", "firefox_firefox.desktop"))
        self.assertEqual(self.index.match("STEAM"), ("Steam", "steam.desktop"))   # not "Some Game"
        self.assertEqual(self.index.match("discord")[0], "Discord")
        self.assertEqual(self.index.match("battle.net.exe")[0], "Battle.net")
        self.assertEqual(self.index.match("Battle.net")[0], "Battle.net")
        self.assertIsNone(self.index.match("wine"))
        self.assertIsNone(self.index.match("claude"))                 # hidden entries don't count
        self.assertIsNone(self.index.match(""))

    def test_windows_program(self):
        self.assertEqual(windows_program("C:\\Program Files (x86)\\Hearthstone\\Hearthstone.exe"), "Hearthstone")
        self.assertEqual(windows_program("C:/ProgramData/Battle.net/Agent/Agent.9886/Agent.exe"), "Battle.net")
        self.assertEqual(windows_program("Z:\\home\\u\\.steam\\steamapps\\common\\Some Game\\bin\\game.exe"), "Some Game")
        self.assertEqual(windows_program("C:\\Games\\thing.exe"), "thing")
        self.assertIsNone(windows_program(""))


class NamerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        self.namer = Namer(DesktopIndex(ENTRIES), proc_root=self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def proc(self, pid, exe, argv0="", comm="x", start=1000, args=(), cwd=None):
        folder = os.path.join(self.root, str(pid))
        os.makedirs(folder)
        os.symlink(exe, os.path.join(folder, "exe"))
        if cwd:
            os.symlink(cwd, os.path.join(folder, "cwd"))
        with open(os.path.join(folder, "cmdline"), "wb") as f:
            f.write(b"\0".join(a.encode() for a in (argv0, *args, "--token=secret")) + b"\0")
        fields = ["S"] + ["0"] * 18 + [str(start)] + ["0"] * 5
        with open(os.path.join(folder, "stat"), "w") as f:
            f.write(f"{pid} ({comm}) " + " ".join(fields))

    def test_no_pid_is_system(self):
        self.assertIs(self.namer.name_for(None, None), SYSTEM)

    def test_plain_program(self):
        self.proc(10, "/snap/firefox/123/usr/lib/firefox/firefox")
        name = self.namer.name_for(10, "firefox")
        self.assertEqual((name.name, name.desktop_id), ("Firefox", "firefox_firefox.desktop"))

    def test_chromium_thread_name_under_wine(self):
        self.proc(11, "/opt/proton/files/bin/wine64-preloader",
                  argv0="C:\\Program Files (x86)\\Battle.net\\Battle.net.exe")
        self.assertEqual(self.namer.name_for(11, "CrBrowserMain").name, "Battle.net")

    def test_windows_program_without_menu_entry(self):
        self.proc(12, "/opt/proton/files/bin/wine64-preloader",
                  argv0="C:\\Program Files (x86)\\World of Warcraft\\_retail_\\WoW.exe")
        name = self.namer.name_for(12, "WoW.exe")
        self.assertEqual((name.name, name.desktop_id), ("World of Warcraft", None))

    def test_wineserver(self):
        self.proc(13, "/opt/proton/files/bin/wineserver")
        self.assertIs(self.namer.name_for(13, "wineserver"), WINE)

    def test_helper_named_after_its_app(self):
        self.proc(14, "/usr/bin/steam-runtime-launch-client")
        self.assertEqual(self.namer.name_for(14, "steam-runtime-l").name, "Steam")

    def test_helper_inside_app_folder(self):
        self.proc(15, "/home/u/.local/share/Steam/ubuntu12_64/steamwebhelper")
        self.assertEqual(self.namer.name_for(15, "steamwebhelper").name, "Steam")

    def test_app_folder_beats_generic_folder_names(self):
        self.proc(19, "/snap/curseforge/49/opt/CurseForge/resources/app.asar.unpacked/plugins/curse/linux/Curse.Agent.Host")
        self.assertEqual(self.namer.name_for(19, "Curse.Agent.Hos").name, "CurseForge")

    def test_windows_program_started_with_a_relative_path(self):
        self.proc(20, "/opt/proton/files/lib/wine/i386-unix/wine64-preloader", argv0="./Utils/VoiceProxy.exe",
                  cwd="/home/u/pfx/drive_c/Program Files (x86)/World of Warcraft/_retail_")
        self.assertEqual(self.namer.name_for(20, "VoiceProxy.e").name, "World of Warcraft")

    def test_interpreter_shows_its_script(self):
        self.proc(21, "/usr/bin/python3.14", argv0="python3", args=("/usr/bin/wsdd", "--shortlog"))
        self.assertEqual(self.namer.name_for(21, "python3").name, "wsdd")
        self.proc(22, "/usr/bin/python3.14", argv0="/usr/bin/python3", args=("-I", "/home/u/apps/cueless/bin/cueless"))
        self.assertEqual(self.namer.name_for(22, "python3").name, "Cueless")
        self.proc(23, "/usr/bin/python3.14", argv0="python3", args=("-c", "print(1)"))
        self.assertEqual(self.namer.name_for(23, "python3").name, "python3")

    def test_unknown_keeps_process_name(self):
        self.proc(16, "/home/u/.local/share/claude/versions/2.1.336")
        self.assertEqual(self.namer.name_for(16, "claude"), type(SYSTEM)("claude"))

    def test_gone_process_keeps_process_name(self):
        self.assertEqual(self.namer.name_for(99, "curl").name, "curl")

    def test_cached_until_pid_is_reused(self):
        self.proc(17, "/snap/firefox/1/firefox")
        self.assertEqual(self.namer.name_for(17, "firefox").name, "Firefox")
        os.unlink(os.path.join(self.root, "17", "exe"))
        os.symlink("/usr/bin/steam", os.path.join(self.root, "17", "exe"))
        self.assertEqual(self.namer.name_for(17, "firefox").name, "Firefox")   # same start time: cached
        with open(os.path.join(self.root, "17", "stat"), "w") as f:
            f.write("17 (steam) S " + " ".join(["0"] * 18 + ["2000"] + ["0"] * 5))
        self.assertEqual(self.namer.name_for(17, "steam").name, "Steam")

    def test_command_line_is_not_kept(self):
        self.proc(18, "/opt/proton/files/bin/wine64-preloader", argv0="C:\\Program Files\\App\\app.exe")
        name = self.namer.name_for(18, "app.exe")
        self.assertNotIn("secret", repr(name))
        self.assertNotIn("secret", repr(self.namer.cache))
