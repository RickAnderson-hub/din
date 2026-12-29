# SPDX-FileCopyrightText: 2026 Nave Kuhar
# SPDX-License-Identifier: GPL-3.0-or-later

"""While Din starts: if it hangs, it ends itself. It would keep Din's name on the bus unseen,
and no other Din could open, also not one from another package. Being slow isn't hanging: the
time starts again with every step of the start, and whenever the main loop gets to run. It's
only watched until its window shows, when there's nothing yet that could be lost.

Python can't run while a library hangs, so faulthandler does it, from a thread without
Python. It first writes where each thread hangs, for a bug report."""

from __future__ import annotations

import faulthandler
import os

STUCK_S = 60  # without any sign of life. The longest wait for another program is 25

_watching = False
_nowhere = None  # kept open: faulthandler writes to its number


def watch() -> None:
    global _watching
    _watching = True
    alive()


def alive() -> None:
    """A sign of life: the time starts again."""
    global _nowhere
    if not _watching:
        return
    try:
        faulthandler.dump_traceback_later(STUCK_S, exit=True)
    except (RuntimeError, ValueError, OSError):  # there's no stderr
        _nowhere = _nowhere or open(os.devnull, "w")
        faulthandler.dump_traceback_later(STUCK_S, exit=True, file=_nowhere)


def stop() -> None:
    global _watching
    if _watching:
        _watching = False
        faulthandler.cancel_dump_traceback_later()
