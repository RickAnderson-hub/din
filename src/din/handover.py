# SPDX-FileCopyrightText: 2026 Nave Kuhar
# SPDX-License-Identifier: GPL-3.0-or-later

"""Starting Din while it's already open: the open one is asked over D-Bus, before this one
loads GTK and the rest of the app, which takes much longer than asking. An open one from
before an update makes way; otherwise it would only show its own window again."""

from __future__ import annotations

import os
import sys
import time

from gi.repository import Gio, GLib

from . import APP_ID, VERSION

ANSWER_MS = 3000
LEAVE_S = 10  # for an older Din to save everything and quit


def _call(interface: str, method: str, args: GLib.Variant | None) -> GLib.Variant:
    path = "/" + APP_ID.replace(".", "/")
    flags = Gio.DBusCallFlags.NO_AUTO_START
    bus = Gio.bus_get_sync(Gio.BusType.SESSION)
    return bus.call_sync(APP_ID, path, interface, method, args, None, flags, ANSWER_MS, None)


def _number(version: str) -> tuple[int, ...]:
    return tuple(int(part) if part.isdigit() else 0 for part in version.split("."))


def replace_older() -> None:
    """If the Din that's open is older than this one, ask it to quit, and wait until it has."""
    actions = "org.gtk.Actions"
    try:
        if "version" in _call(actions, "List", None).unpack()[0]:  # since 2.1.1
            _enabled, _type, state = _call(actions, "Describe", GLib.Variant("(s)", ("version",))).unpack()[0]
            if _number(state[0]) >= _number(VERSION):
                return
        args = GLib.Variant("(sava{sv})", ("quit", [], {}))
        _call("org.freedesktop.Application", "ActivateAction", args)
        until = time.monotonic() + LEAVE_S
        while time.monotonic() < until:
            _call("org.freedesktop.DBus.Peer", "Ping", None)
            time.sleep(0.05)
    except GLib.Error:
        pass  # none is open, or it has quit


def quick_add() -> bool:
    """Ask the Din that's open to show quick add. False if none is open."""
    # As GTK sends it: lets the window that opens come to the front.
    token = os.environ.get("XDG_ACTIVATION_TOKEN") or os.environ.get("DESKTOP_STARTUP_ID")
    names = ("activation-token", "desktop-startup-id") if token else ()
    data = {name: GLib.Variant("s", token) for name in names}
    known = True
    try:
        args = GLib.Variant("(sava{sv})", ("quick-add", [], data))
        _call("org.freedesktop.Application", "ActivateAction", args)
    except GLib.Error as e:
        if e.matches(Gio.io_error_quark(), Gio.IOErrorEnum.TIMED_OUT):
            return True  # too busy to answer yet: it shows the window when it can
        known = not e.matches(Gio.dbus_error_quark(), Gio.DBusError.INVALID_ARGS)
        if known:
            return False
    try:
        # Open since before an update, it doesn't know quick add. (Older GLibs don't say so.)
        if not known or "quick-add" not in _call("org.gtk.Actions", "List", None).unpack()[0]:
            print("Din was updated: quit it and open it again to use quick add.", file=sys.stderr)
            _call("org.freedesktop.Application", "Activate", GLib.Variant("(a{sv})", (data,)))
    except GLib.Error:
        pass  # it's quitting, or busy with the window
    return True
