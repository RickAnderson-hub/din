# SPDX-FileCopyrightText: 2026 Nave Kuhar
# SPDX-License-Identifier: GPL-3.0-or-later

"""Find a Time: when an event could be, so that you and its guests are free."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from .freetimes import STEP, Span
from .workhours import Hours


@dataclass(frozen=True)
class Choice:
    start: datetime
    end: datetime
    busy: tuple[str, ...]  # who isn't free then


def choices(
    busy: Mapping[str, Iterable[Span]],
    days: Iterable[tuple[date, Hours]],
    length: timedelta,
    now: datetime,
) -> list[Choice]:
    """Every time from now on that an event this long fits in the hours of the days, on the
    hour and the half hour, with who is busy then. busy: each one's taken times."""
    taken = {who: sorted(spans) for who, spans in busy.items()}
    out = []
    for day, (opens, closes) in days:
        midnight = datetime.combine(day, time())
        start = midnight + -(-timedelta(minutes=opens) // STEP) * STEP
        while start + length <= midnight + timedelta(minutes=closes):
            end = start + length
            if start >= now:
                # One without a length still needs its moment free.
                until = max(end, start + timedelta(minutes=1))
                who = [w for w, spans in taken.items() if any(a < until and b > start for a, b in spans)]
                out.append(Choice(start, end, tuple(who)))
            start += STEP
    return out


def best(found: Iterable[Choice], you: str, most: int = 5) -> list[Choice]:
    """If no time suits everyone: those that suit the most people, and you before others."""
    return sorted(found, key=lambda c: (len(c.busy), you in c.busy, c.start))[:most]
