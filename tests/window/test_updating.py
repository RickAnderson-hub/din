# SPDX-FileCopyrightText: 2026 Nave Kuhar
# SPDX-License-Identifier: GPL-3.0-or-later

"""Check for Updates, Download and Install: with a release on this computer."""

import hashlib
import http.server
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

import din.application  # noqa: F401  (loads the UI files)
from din import desktop, updating
from din.model import updates
from din.widgets.updates import UpdatesDialog

from gi.repository import Gtk  # isort: skip

NEW = b"#!/bin/sh\necho a newer Din\n" * 40_000
NAME = "din-9.0.0-x86_64.AppImage"


@pytest.fixture
def release(tmp_path, monkeypatch):
    """GitHub's part, and an AppImage to update."""
    has = SimpleNamespace(
        file=NEW, sum=hashlib.sha256(NEW).hexdigest(), wait=threading.Event(), size=len(NEW)
    )
    has.wait.set()

    class GitHub(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            body = f"{has.sum}  {NAME}\n".encode() if self.path.endswith("SHA256SUMS") else has.file
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if body is has.file:
                self.wfile.write(body[:1000])
                self.wfile.flush()
                has.wait.wait(10)
                body = body[1000:]
            try:
                self.wfile.write(body)
            except OSError:
                pass  # stopped

        def log_message(self, *_args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), GitHub)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    has.old = tmp_path / "my apps" / "Din.AppImage"
    has.old.parent.mkdir()
    has.old.write_bytes(b"the old Din")
    has.old.chmod(0o755)
    for module in (desktop, updating):
        monkeypatch.setattr(module, "APPIMAGE", str(has.old))
    monkeypatch.setattr(updating, "installed", "")
    monkeypatch.setattr(updates, "REPO", f"http://127.0.0.1:{server.server_port}/")

    def answer():
        return updates.read_release(
            {
                "tag_name": "v9.0.0",
                "body": "- Faster",
                "assets": [{"name": NAME, "size": len(NEW)}, {"name": "SHA256SUMS", "size": 90}],
            },
            "2.1.1",
            desktop.installed_as(),
        )

    has.answer = answer
    yield has
    has.wait.set()
    server.shutdown()
    server.server_close()


@pytest.fixture
def dialog(din, release):
    din.app.config["check-updates"] = False
    dialog = UpdatesDialog(din.app.config)
    dialog.present(din.window)
    dialog.found(release.answer())
    din.settle()
    return dialog


def press(din, dialog, label: str) -> None:
    din.find(dialog, Gtk.Button, lambda b: b.get_label() == label).emit("clicked")


def says(din, dialog, text: str) -> None:
    din.wait(lambda: din.find(dialog, Gtk.Label, lambda w: text in w.get_text()), 4)


def left_over(release) -> list[Path]:
    return [p for p in release.old.parent.iterdir() if p != release.old]


def test_the_new_appimage_takes_the_old_ones_place(din, dialog, release, monkeypatch):
    restarted = []
    monkeypatch.setattr(din.app, "restart", lambda: restarted.append(True), raising=False)
    press(din, dialog, "Download and _Install")
    din.wait(lambda: updating.installed)
    says(din, dialog, "Din 9.0.0 Is Installed")
    assert release.old.read_bytes() == NEW and release.old.stat().st_mode & 0o777 == 0o755
    assert left_over(release) == []
    dialog.found(release.answer())  # looked again before restarting
    says(din, dialog, "Din 9.0.0 Is Installed")
    assert dialog.get_can_close()


@pytest.mark.parametrize("what", ["sum", "none", "bigger"])
def test_a_wrong_file_is_not_installed(din, dialog, release, what):
    if what == "sum":
        release.file = NEW[:-1] + b"!"
    elif what == "none":
        release.sum = "nonsense"
    else:
        release.file = NEW + b"more"
    press(din, dialog, "Download and _Install")
    din.wait(lambda: dialog.updating is None)
    says(din, dialog, "Couldn’t Update Din")
    assert release.old.read_bytes() == b"the old Din" and left_over(release) == []
    assert updating.installed == "" and dialog.get_can_close()


def test_it_can_be_stopped(din, dialog, release):
    release.wait.clear()
    press(din, dialog, "Download and _Install")
    din.wait(lambda: any(p.is_dir() and list(p.iterdir()) for p in left_over(release)))
    assert not dialog.get_can_close()
    press(din, dialog, "_Cancel")
    release.wait.set()
    din.settle()
    assert din.window.get_visible_dialog() is None
    assert release.old.read_bytes() == b"the old Din" and left_over(release) == []


def test_quitting_in_the_middle_leaves_nothing(din, dialog, release):
    (release.old.parent / ".din-update-old").mkdir()  # of a Din that was stopped by force
    release.wait.clear()
    press(din, dialog, "Download and _Install")
    din.wait(lambda: any(p.is_dir() and list(p.iterdir()) for p in left_over(release)))
    assert len(left_over(release)) == 1
    updating.quitting()
    release.wait.set()
    din.settle()
    assert left_over(release) == [] and release.old.read_bytes() == b"the old Din"
    updating.quitting()  # nothing to do
    dialog.force_close()


@pytest.mark.parametrize(
    "answer, result", [("exit 126", "The password wasn’t given"), ("exit 4", "Your system"), ("", "")]
)
def test_a_package_is_installed_by_the_system(din, dialog, release, monkeypatch, tmp_path, answer, result):
    asked = tmp_path / "asked"
    (tmp_path / "bin").mkdir()
    pkexec = tmp_path / "bin" / "pkexec"
    pkexec.write_text(f'#!/bin/sh\necho "$1" "$3" >"{asked}"; [ -s "$2" ] || exit 9\n{answer}\n')
    pkexec.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path / 'bin'}:/usr/bin:/bin")
    monkeypatch.setattr(updating, "APPIMAGE", "")
    monkeypatch.setattr(updating.GLib, "get_user_cache_dir", lambda: str(tmp_path / "cache"))
    monkeypatch.setattr(desktop, "version_on_disk", lambda: "9.0.0")
    press(din, dialog, "Download and _Install")
    din.wait(lambda: updating.installed or dialog.updating is None)
    assert asked.read_text().split() == [desktop.UPDATER, "9.0.0"]
    if result:
        says(din, dialog, result)
    assert bool(updating.installed) == (not result) and not list((tmp_path / "cache").iterdir())
