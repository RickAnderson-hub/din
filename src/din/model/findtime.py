# SPDX-FileCopyrightText: 2026 Nave Kuhar
# SPDX-License-Identifier: GPL-3.0-or-later

"""Find a Time: when an event could be, so that you and its guests are free."""

from __future__ import annotations

from bisect import bisect_left
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from .freetimes import STEP, Span
from .workhours import Hours


def _together(spans: Iterable[Span]) -> tuple[list[datetime], list[datetime]]:
    """When the taken times begin and end, those that touch as one."""
    starts, ends = [], []
    for start, end in sorted(spans):
        if ends and start <= ends[-1]:
            ends[-1] = max(ends[-1], end)
        else:
            starts.append(start)
            ends.append(end)
    return starts, ends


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
    taken = {who: _together(spans) for who, spans in busy.items()}
    out = []
    for day, (opens, closes) in days:
        midnight = datetime.combine(day, time())
        start = midnight + -(-timedelta(minutes=opens) // STEP) * STEP
        while start + length <= midnight + timedelta(minutes=closes):
            end = start + length
            if start >= now:
                # One without a length still needs its moment free.
                until = max(end, start + timedelta(minutes=1))
                # Of those that begin before it's over, the last also ends last.
                who = [w for w, (a, b) in taken.items() if (n := bisect_left(a, until)) and b[n - 1] > start]
                out.append(Choice(start, end, tuple(who)))
            start += STEP
    return out


def best(found: Iterable[Choice], you: str, most: int = 5) -> list[Choice]:
    """If no time suits everyone: those that suit the most people, and you before others."""
    return sorted(found, key=lambda c: (len(c.busy), you in c.busy, c.start))[:most]
