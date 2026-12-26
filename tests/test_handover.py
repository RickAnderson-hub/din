# SPDX-FileCopyrightText: 2026 Nave Kuhar
# SPDX-License-Identifier: GPL-3.0-or-later

"""`din --quick-add` while Din is open: asks the open one, without loading GTK."""

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

import din

# The Din that's open: says what it's asked, and with which token.
OPEN = """
import sys
from gi.repository import Gio, GLib
from din import APP_ID

class App(Gio.Application):
    times = 0

    def do_before_emit(self, data):
        self.token = data.unpack().get("activation-token")
    def do_activate(self):
        self.hold()
        print("open", flush=True)
        if "old" in sys.argv and self.times:
            self.quit()
        self.times += 1

app = App(application_id=APP_ID)
action = Gio.SimpleAction.new("quick-add", None)
action.connect("activate", lambda *_a: (print("asked with", app.token, flush=True), app.quit()))
if "old" not in sys.argv:
    app.add_action(action)
GLib.timeout_add_seconds(20, app.quit)
app.run([])
"""

ASK = f"""
import os, subprocess, sys
import din, din.handover
print("nobody", din.handover.quick_add())
other = subprocess.Popen([sys.executable, "-c", {OPEN!r}], stdout=subprocess.PIPE, text=True)
assert other.stdout.readline() == "open\\n"
os.environ["XDG_ACTIVATION_TOKEN"] = "front"
sys.argv = ["din", "--quick-add"]
print("main", din.main())
print(other.communicate(timeout=20)[0].split())
old = subprocess.Popen([sys.executable, "-c", {OPEN!r}, "old"], stdout=subprocess.PIPE, text=True)
assert old.stdout.readline() == "open\\n"
print("old", din.handover.quick_add(), old.communicate(timeout=20)[0].split())
print("toolkit", [m for m in sys.modules if m.split(".")[-1] in ("Gtk", "Gdk", "Adw", "application")])
"""


@pytest.mark.skipif(not shutil.which("dbus-run-session"), reason="needs dbus-run-session")
def test_the_open_din_is_asked_without_loading_gtk(tmp_path):
    result = subprocess.run(
        ["dbus-run-session", "--", sys.executable, "-c", ASK],
        capture_output=True,
        text=True,
        timeout=60,
        env={
            "PATH": "/usr/bin:/bin",
            "PYTHONPATH": str(Path(din.__file__).parents[1]),
            "XDG_RUNTIME_DIR": str(tmp_path),
            "HOME": str(tmp_path),
        },
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == [
        "nobody False",
        "main 0",
        "['asked', 'with', 'front']",
        "old True ['open']",  # from before an update: its window
        "toolkit []",
    ]


@pytest.mark.skipif(not shutil.which("dbus-run-session"), reason="needs dbus-run-session")
def test_without_a_screen_it_ends(tmp_path):
    """Half started, it would keep Din's name, and every later start would go to it."""
    result = subprocess.run(
        ["dbus-run-session", "--", sys.executable, "-m", "din"],
        capture_output=True,
        text=True,
        timeout=60,
        env={
            "PATH": "/usr/bin:/bin",
            "PYTHONPATH": str(Path(din.__file__).parents[1]),
            "XDG_RUNTIME_DIR": str(tmp_path),
            "HOME": str(tmp_path),
            "GSETTINGS_BACKEND": "memory",
        },
    )
    assert result.returncode == 1
    assert "no screen" in result.stderr and "Traceback" not in result.stderr


# A Din that's open, from before an update or not: it quits when it's asked to.
RUNNING = """
import sys
from gi.repository import Gio, GLib
from din import APP_ID

app = Gio.Application(application_id=APP_ID)
app.connect("activate", lambda _a: (app.hold(), print("open", flush=True)))
leave = Gio.SimpleAction.new("quit", None)
leave.connect("activate", lambda *_a: GLib.timeout_add(300, app.quit))  # still saving
app.add_action(leave)
if sys.argv[1]:
    app.add_action(Gio.SimpleAction.new_stateful("version", None, GLib.Variant("s", sys.argv[1])))
GLib.timeout_add_seconds(20, app.quit)
app.run([])
"""

REPLACE = f"""
import subprocess, sys
import din, din.handover
din.handover.VERSION = "2.10.0"
din.handover.replace_older()  # none is open
for version in ("", "2.9.1", "2.10.0", "2.11.0"):
    other = subprocess.Popen([sys.executable, "-c", {RUNNING!r}, version], stdout=subprocess.PIPE, text=True)
    assert other.stdout.readline() == "open\\n"
    din.handover.replace_older()
    try:
        other.wait(timeout=0.5)
        print(version or "old", "made way")
    except subprocess.TimeoutExpired:
        print(version, "stays")
        other.kill()
        other.wait()
"""


@pytest.mark.skipif(not shutil.which("dbus-run-session"), reason="needs dbus-run-session")
def test_an_older_din_makes_way(tmp_path):
    result = subprocess.run(
        ["dbus-run-session", "--", sys.executable, "-c", REPLACE],
        capture_output=True,
        text=True,
        timeout=60,
        env={
            "PATH": "/usr/bin:/bin",
            "PYTHONPATH": str(Path(din.__file__).parents[1]),
            "XDG_RUNTIME_DIR": str(tmp_path),
            "HOME": str(tmp_path),
        },
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == ["old made way", "2.9.1 made way", "2.10.0 stays", "2.11.0 stays"]
