# SPDX-FileCopyrightText: 2026 Nave Kuhar
# SPDX-License-Identifier: GPL-3.0-or-later

"""Din updates itself, only when the person presses Download and Install: the file comes
from Din's own release on GitHub and is checked against the release's checksums. A new
AppImage then takes the old one's place. The RPM and the deb belong to the system, so a
small program of the package installs them as the administrator (data/update.in), after the
system's password window. It believes nothing Din says, and checks the file itself."""

from __future__ import annotations

import hashlib
import os
import shutil
import tempfile
from collections.abc import Callable
from contextlib import suppress
from pathlib import Path
from threading import Thread

from gi.repository import Gio, GLib

from . import APPIMAGE, desktop, online
from .i18n import _
from .model import updates
from .model.updates import Update

installed = ""  # the version this Din has put in place, to be used once it's restarted
_now: Updating | None = None
LOOK_MS = 200  # between looks at how much there is
NOT_ALLOWED = (126, 127)  # pkexec's answers: the password window was closed, or it isn't allowed


def quitting() -> None:
    """A download that Din is quit in the middle of leaves nothing behind."""
    if _now:
        _now.drop()


def possible(update: Update) -> bool:
    """Can this Din install the update by itself?"""
    return bool(desktop.can_update_itself() and update.url and update.size and update.sums)


class Updating:
    """One try. on_step gets the stage ("download", "check" or "install") and how much of
    the file is there (0 to 1); done gets what went wrong in plain words, or None."""

    def __init__(
        self, update: Update, on_step: Callable[[str, float], None], done: Callable[[str | None], None]
    ):
        self._update, self._on_step, self._done = update, on_step, done
        self._cancellable = Gio.Cancellable()
        self._folder: Path | None = None
        self._sum = ""
        self._timer = 0
        self.stage = "download"

    @property
    def _file(self) -> Path:
        return self._folder / self._update.file

    def start(self) -> None:
        global _now
        _now = self
        self._on_step(self.stage, 0)
        online.get(self._update.sums, self._sums_came, self._cancellable)

    def stop(self) -> bool:
        """Leave everything as it was. False once it's being installed."""
        if self.stage == "install":
            return False
        self.drop()
        return True

    def drop(self) -> None:
        self._cancellable.cancel()
        self._end(None, tell=False)

    # -- the steps, one after the other ---------------------------------------------------

    def _sums_came(self, answer: bytes | None) -> None:
        if self._cancellable.is_cancelled():
            return
        if answer is None:
            self._end(_("GitHub didn’t send the update. Check your connection and try again."))
            return
        self._sum = updates.checksum(answer.decode(errors="replace"), self._update.file) or ""
        if not self._sum:  # then nothing is downloaded
            self._end(_("The release has no checksum for this file, so Din can’t check it."))
            return
        try:
            # An AppImage takes the old one's place, so it has to be on the same disk.
            where = Path(APPIMAGE).parent if APPIMAGE else Path(GLib.get_user_cache_dir())
            where.mkdir(parents=True, exist_ok=True)
            for old in where.glob(".din-update-*"):  # of a Din that was stopped by force
                shutil.rmtree(old, ignore_errors=True)
            self._folder = Path(tempfile.mkdtemp(prefix=".din-update-", dir=where))
        except OSError as e:
            self._end(e.strerror)
            return
        self._timer = GLib.timeout_add(LOOK_MS, self._look)
        online.download(self._update.url, self._file, self._downloaded, self._cancellable)

    def _look(self) -> bool:
        with suppress(OSError):  # it isn't there yet
            size = self._file.stat().st_size
            if size > self._update.size:
                self._cancellable.cancel()
                self._end(_("The file is bigger than the release says."))
                return GLib.SOURCE_REMOVE
            self._on_step("download", size / self._update.size)
        return GLib.SOURCE_CONTINUE

    def _downloaded(self, error: str | None) -> None:
        if self._cancellable.is_cancelled():
            return
        if error:
            print(f"Din: the update didn't come: {error}")
            self._end(_("GitHub didn’t send the update. Check your connection and try again."))
            return
        self._step("check")
        self._in_thread(self._sum_of_file, self._checked)

    def _sum_of_file(self) -> str:
        with self._file.open("rb") as f:
            return hashlib.file_digest(f, "sha256").hexdigest()

    def _checked(self, result: str | None, error: str | None) -> None:
        if self._cancellable.is_cancelled():
            return
        if result != self._sum:
            self._end(error or _("The file isn’t the one that was released, so Din didn’t install it."))
            return
        self._step("install")
        if APPIMAGE:
            self._in_thread(self._take_place, lambda _result, error: self._end(error))
            return
        try:
            program = Gio.Subprocess.new(
                ["pkexec", desktop.UPDATER, str(self._file), self._update.version],
                Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_MERGE,
            )
        except GLib.Error as e:
            self._end(e.message)
            return
        program.communicate_utf8_async(None, None, self._installed)

    def _take_place(self) -> None:
        old = Path(APPIMAGE)
        self._file.chmod(old.stat().st_mode & 0o777)
        with self._file.open("rb") as f:
            os.fsync(f.fileno())
        # This Din goes on with the old file, which stays on the disk until it quits.
        self._file.replace(old)

    def _installed(self, program: Gio.Subprocess, result: Gio.AsyncResult) -> None:
        try:
            _ok, said, _err = program.communicate_utf8_finish(result)
        except GLib.Error as e:
            said = e.message
        code = program.get_exit_status() if program.get_if_exited() else -1
        if code == 0 and desktop.version_on_disk() == self._update.version:
            self._end(None)
        elif code in NOT_ALLOWED:
            self._end(_("The password wasn’t given, so nothing was changed."))
        else:
            print(f"Din: the update wasn't installed ({code}): {said}")
            last = [line.strip() for line in (said or "").splitlines() if line.strip()][-1:]
            self._end(" ".join([_("Your system didn’t install it."), *last]))

    # -- their parts ----------------------------------------------------------------------

    def _step(self, stage: str) -> None:
        self._stop_timer()
        self.stage = stage
        self._on_step(stage, 1)

    def _stop_timer(self) -> None:
        if self._timer:
            GLib.source_remove(self._timer)
            self._timer = 0

    def _in_thread(
        self, work: Callable[[], str | None], then: Callable[[str | None, str | None], None]
    ) -> None:
        def run() -> None:
            result = error = None
            try:
                result = work()
            except OSError as e:
                error = e.strerror or str(e)
            GLib.idle_add(lambda: then(result, error) and False)

        Thread(target=run, daemon=True).start()

    def _end(self, error: str | None, tell: bool = True) -> None:
        if self.stage == "done":
            return
        self.stage = "done"
        self._stop_timer()
        if self._folder:
            shutil.rmtree(self._folder, ignore_errors=True)
        global _now, installed
        _now = None
        if tell and not error:
            installed = self._update.version
        if tell:
            self._done(error)
