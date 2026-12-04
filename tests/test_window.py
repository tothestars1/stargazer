"""Runs the window tests (tests/ui_window.py) on a hidden X display, so nothing shows on screen."""
import os
import shutil
import subprocess
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@unittest.skipUnless(shutil.which("xvfb-run"), "xvfb-run is not installed")
class WindowTests(unittest.TestCase):
    def test_window(self):
        # No session bus, no file-system helpers, no accessibility bus: the test window stays
        # completely apart from the desktop session.
        env = dict(os.environ, GDK_BACKEND="x11", GSK_RENDERER="cairo", NO_AT_BRIDGE="1", GTK_A11Y="none",
                   GIO_USE_VFS="local", DBUS_SESSION_BUS_ADDRESS="disabled:")
        for name in ("WAYLAND_DISPLAY", "DISPLAY"):
            env.pop(name, None)
        command = ["xvfb-run", "-a", "-s", "-screen 0 1600x1100x24", sys.executable, "-W", "ignore::DeprecationWarning",
                   "-m", "unittest", "-v", "tests.ui_window"]
        result = subprocess.run(command, cwd=ROOT, env=env, capture_output=True, text=True, timeout=300)
        if result.returncode != 0:
            self.fail(result.stdout[-3000:] + result.stderr[-8000:])
