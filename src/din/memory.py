# SPDX-FileCopyrightText: 2026 Nave Kuhar
# SPDX-License-Identifier: GPL-3.0-or-later

"""Gives memory Din is done with back to the system.

The C library keeps freed memory for later. Opening the window and moving through
the views free a lot (the graphics driver's most of all), so once Din is left alone
for a moment, it's handed back.
"""

import ctypes

from gi.repository import GLib

IDLE_SECONDS = 10  # after the last change on screen


class Trimmer:
    def __init__(self, seconds: int = IDLE_SECONDS):
        self._seconds = seconds
        self._timer = 0
        try:
            self._trim = ctypes.CDLL(None).malloc_trim
        except (AttributeError, OSError, TypeError):  # only glibc has it
            self._trim = None

    def soon(self) -> None:
        """Hand memory back once nothing asked for this for a while."""
        if self._trim is None:
            return
        if self._timer:
            GLib.source_remove(self._timer)
        self._timer = GLib.timeout_add_seconds(self._seconds, self._now, priority=GLib.PRIORITY_LOW)

    def _now(self) -> bool:
        self._timer = 0
        self._trim(0)
        return GLib.SOURCE_REMOVE
