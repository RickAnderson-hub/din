# SPDX-FileCopyrightText: 2026 Nave Kuhar
# SPDX-License-Identifier: GPL-3.0-or-later

"""When a Din that's already open doesn't answer: it keeps Din's name on the bus, so a new
one would wait for half a minute and then end with a message only a terminal shows. This
asks whether to end it. If it answers after all, the question goes away by itself."""

from __future__ import annotations

import sys
from threading import Thread

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk  # noqa: F401  (Gtk finds the screen)

from . import APP_ID, handover
from .i18n import _

LOOK_MS = 1000  # between looks whether it answers


class _Question(Adw.Application):
    """Not unique: Din's name is taken, that's what this is about."""

    def __init__(self):
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.NON_UNIQUE)
        self.outcome = "cancelled"
        self._over = False

    def do_activate(self) -> None:
        self.hold()
        can = handover.can_end()
        body = _("Din is already open, but it doesn’t answer.") + "\n\n"
        if can:
            body += _("If you close it, changes from its last moments may be lost.")
        else:
            body += _("Log out and back in to close it, then open Din again.")
        self._alert = alert = Adw.AlertDialog(heading=_("Din Isn’t Responding"), body=body)
        alert.add_response("cancel", _("_Cancel") if can else _("_Close"))
        if can:
            alert.add_response("end", _("Close and _Reopen"))
            alert.set_response_appearance("end", Adw.ResponseAppearance.DESTRUCTIVE)
        alert.set_close_response("cancel")
        alert.connect("response", self._answered)
        alert.present(None)
        self._look()

    def _finish(self, outcome: str) -> None:
        if not self._over:
            self._over = True
            self.outcome = outcome
            self._alert.force_close()
            self.release()
            self.quit()

    def _answered(self, _alert, response: str) -> None:
        if self._over:
            return
        if response != "end":
            self._finish("cancelled")
            return
        ended = handover.end()
        if not ended:
            print("Din: the open one couldn’t be closed", file=sys.stderr)
        self._finish("ended" if ended else "cancelled")

    def _look(self) -> None:
        """Does it answer by now, or is it gone?"""

        def run() -> None:
            still = handover.frozen(LOOK_MS)
            GLib.idle_add(tell, still)

        def tell(still: bool) -> bool:
            if self._over:
                return GLib.SOURCE_REMOVE
            if not still:
                self._finish("answered")
            else:
                GLib.timeout_add(LOOK_MS, lambda: self._look() and False)
            return GLib.SOURCE_REMOVE

        Thread(target=run, name="din-frozen", daemon=True).start()


def make_way() -> str:
    """Ask what to do: "ended" (it's gone), "answered" (it does now) or "cancelled"."""
    if Gdk.Display.get_default() is None:
        print("Din: one that’s open doesn’t answer", file=sys.stderr)
        return "cancelled"
    question = _Question()
    question.run([])
    return question.outcome
