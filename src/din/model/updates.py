# SPDX-FileCopyrightText: 2026 Nave Kuhar
# SPDX-License-Identifier: GPL-3.0-or-later

"""Reading GitHub's answer about the newest Din: whether it's newer than this one, what's
new in it and which file to download. Nothing here connects, downloads or installs
(updating.py does): the answer comes from outside, so only what looks right is used."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date

REPO = "https://github.com/taara-apps/din/"
RELEASES_PAGE = REPO + "releases"
LATEST = "https://api.github.com/repos/taara-apps/din/releases/latest"
DAY = 24 * 60 * 60
FEW = 5  # new things shown before "Full Release Notes"
MAX_NOTES = 20_000  # characters looked at
MAX_LINE = 300
SUMS = "SHA256SUMS"
FILES = {  # what a release has for each way Din is installed (desktop.installed_as)
    "flatpak": "din-{}.flatpak",
    "rpm": "taara-din-{}-x86_64.rpm",
    "deb": "taara-din-{}-x86_64.deb",
    "appimage": "din-{}-x86_64.AppImage",
}


@dataclass
class Update:
    version: str
    newer: bool  # than the one running
    page: str = RELEASES_PAGE
    released: date | None = None
    new: list[str] = field(default_factory=list)  # the first few new things
    file: str | None = None  # the one to download, if the release has it
    size: int | None = None  # of file, in bytes
    url: str | None = None  # of file
    sums: str | None = None  # the address of the release's checksums, if it has them


def parse_version(text: object) -> tuple[int, ...] | None:
    """ "1.2.0" or "v1.2.0" as numbers; None if it isn't a plain version."""
    if not isinstance(text, str) or not re.fullmatch(r"v?[0-9]{1,6}(\.[0-9]{1,6}){0,3}", text):
        return None
    parts = [int(p) for p in text.removeprefix("v").split(".")]
    return tuple(parts + [0] * (4 - len(parts)))


def highlights(notes: object) -> list[str]:
    """The first few new things in a release's notes, without the Markdown marks: its
    list items, or its first two lines if it has none."""
    if not isinstance(notes, str):
        return []
    items, lines = [], []
    for raw in notes[:MAX_NOTES].splitlines():
        line = "".join(c for c in raw if c.isprintable()).strip()
        if not line or line.startswith("#"):
            continue
        item = re.match(r"[-*•] +(.+)", line)
        text = (item[1] if item else line).replace("**", "").replace("`", "")[:MAX_LINE]
        (items if item else lines).append(text)
    return items[:FEW] or lines[:2]


def checksum(sums: str, name: str) -> str | None:
    """The SHA-256 a release's checksums give for a file."""
    found = re.findall(rf"^([0-9a-f]{{64}}) [ *]{re.escape(name)}$", sums, re.MULTILINE)
    return found[0] if len(found) == 1 else None


def read_release(answer: object, current: str, kind: str = "flatpak") -> Update | None:
    """The latest release, as GitHub describes it; None if that can't be understood.
    kind: which of its files is wanted, a key of FILES."""
    if not isinstance(answer, dict):
        return None
    latest, now = parse_version(answer.get("tag_name")), parse_version(current)
    if latest is None or now is None:
        return None
    version = answer["tag_name"].removeprefix("v")
    update = Update(version, latest > now, new=highlights(answer.get("body")))
    page = answer.get("html_url")
    if isinstance(page, str) and re.fullmatch(re.escape(REPO) + r"[\w./-]+", page) and ".." not in page:
        update.page = page
    published = answer.get("published_at")
    if isinstance(published, str):
        try:
            update.released = date.fromisoformat(published[:10])
        except ValueError:
            pass
    wanted = FILES[kind].format(version) if kind in FILES else None
    assets = answer.get("assets")
    # Not the addresses in the answer: these can only be Din's own.
    folder = f"{REPO}releases/download/{answer['tag_name']}/"
    for asset in assets if isinstance(assets, list) else []:
        if not isinstance(asset, dict):
            continue
        if wanted and asset.get("name") == wanted:
            update.file, update.url = wanted, folder + wanted
            size = asset.get("size")
            if type(size) is int and 0 < size < 1 << 40:
                update.size = size
        elif asset.get("name") == SUMS:
            update.sums = folder + SUMS
    return update


def due(now: float, last: float) -> bool:
    """Is it time for the daily check? (A clock set back doesn't put it off forever.)"""
    return last > now or now - last >= DAY
