# SPDX-FileCopyrightText: 2026 Nave Kuhar
# SPDX-License-Identifier: GPL-3.0-or-later

"""Freed memory is handed back once, when Din is left alone."""

from time import monotonic, sleep

from din.memory import Trimmer

from gi.repository import GLib  # isort: skip


def test_memory_is_handed_back_once_nothing_changes_anymore():
    trimmer, trims = Trimmer(seconds=1), []
    trimmer._trim = trims.append
    for _change in range(5):
        trimmer.soon()
    assert not trims
    stop = monotonic() + 3.5
    while monotonic() < stop:
        GLib.MainContext.default().iteration(False)
        sleep(0.01)
    assert trims == [0]


def test_a_system_without_it_is_fine():
    trimmer = Trimmer()
    trimmer._trim = None
    trimmer.soon()
    assert not trimmer._timer
