# SPDX-FileCopyrightText: 2026 Nave Kuhar
# SPDX-License-Identifier: GPL-3.0-or-later

"""Small web requests (place search, opening hours, weather) and Din's own updates, made
in the background on the main loop. Nothing is sent unless the user turned the online
features on in Preferences (they are off until then), or asks for it."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from urllib.parse import urlencode

import gi

gi.require_version("Soup", "3.0")
from gi.repository import Gio, GLib, Soup

from . import APPIMAGE, VERSION
from .model.certificates import trusted_certificates

# The services ask apps to name themselves.
USER_AGENT = f"Din/{VERSION} (GNOME calendar app)"
TIMEOUT_S = 15
MAX_ANSWER = 4_000_000  # bytes; real answers are far smaller
CHUNK = 65536

_session: Soup.Session | None = None


def session() -> Soup.Session:
    global _session
    if _session is None:
        _session = Soup.Session(user_agent=USER_AGENT, timeout=TIMEOUT_S)
        if APPIMAGE:  # its library would look where Ubuntu keeps them
            trusted = trusted_certificates()
            if isinstance(trusted, str):
                _session.props.tls_database = Gio.TlsFileDatabase.new(trusted)
    return _session


def get_json(url: str, params: dict, done: Callable[[object | None], None], cancellable=None) -> None:
    """Fetch url?params and call done with the decoded JSON, or None if it failed."""

    def got(answer: bytes | None) -> None:
        try:
            done(json.loads(answer or b""))
        except (ValueError, RecursionError):
            done(None)

    get(f"{url}?{urlencode(params)}", got, cancellable)


def get(url: str, done: Callable[[bytes | None], None], cancellable=None) -> None:
    """Fetch url and call done with what it holds, or None if it failed."""
    message = Soup.Message.new("GET", url)
    chunks: list[bytes] = []

    def failed(e: GLib.Error) -> None:
        if not e.matches(Gio.io_error_quark(), Gio.IOErrorEnum.CANCELLED):  # not on purpose
            print(f"Din: {url} failed: {e.message}")
        done(None)

    def sent(sess, result):
        try:
            stream = sess.send_finish(result)
        except GLib.Error as e:
            failed(e)
            return
        if message.get_status() != 200:
            print(f"Din: {url} answered {message.get_status()}")
            stream.close_async(GLib.PRIORITY_DEFAULT, None, None)
            done(None)
            return
        stream.read_bytes_async(CHUNK, GLib.PRIORITY_DEFAULT, cancellable, read)

    def read(stream, result):
        try:
            chunk = stream.read_bytes_finish(result).get_data()
        except GLib.Error as e:
            failed(e)
            return
        if chunk:
            chunks.append(chunk)
            if sum(map(len, chunks)) <= MAX_ANSWER:
                stream.read_bytes_async(CHUNK, GLib.PRIORITY_DEFAULT, cancellable, read)
                return
            print(f"Din: {url} sent too much")
            chunks.clear()
        stream.close_async(GLib.PRIORITY_DEFAULT, None, None)
        done(b"".join(chunks) or None)

    session().send_async(message, GLib.PRIORITY_DEFAULT, cancellable, sent)


def download(url: str, path: Path, done: Callable[[str | None], None], cancellable=None) -> None:
    """Save url as path (a new file); done gets what went wrong, or None. The file grows
    as it comes in."""
    message = Soup.Message.new("GET", url)
    flags = Gio.OutputStreamSpliceFlags.CLOSE_SOURCE | Gio.OutputStreamSpliceFlags.CLOSE_TARGET

    def sent(sess, result):
        try:
            stream = sess.send_finish(result)
            if message.get_status() != 200:
                stream.close_async(GLib.PRIORITY_DEFAULT, None, None)
                done(f"{url} answered {message.get_status()}")
                return
            out = Gio.File.new_for_path(str(path)).create(Gio.FileCreateFlags.PRIVATE, None)
        except GLib.Error as e:
            done(e.message)
            return
        out.splice_async(stream, flags, GLib.PRIORITY_DEFAULT, cancellable, saved)

    def saved(out, result):
        try:
            out.splice_finish(result)
        except GLib.Error as e:
            done(e.message)
            return
        done(None)

    session().send_async(message, GLib.PRIORITY_DEFAULT, cancellable, sent)
