# SPDX-FileCopyrightText: 2026 Nave Kuhar
# SPDX-License-Identifier: GPL-3.0-or-later

"""Tasks due and the morning summary, and the switches for each kind of notification."""

from collections import defaultdict
from datetime import date, datetime, timedelta

import pytest

from din import reminders
from din.model.models import Event, Occurrence, Task
from din.widgets.draw import set_time_format

DAY = datetime(2026, 11, 25)


@pytest.fixture(autouse=True)
def twelve_hours():
    set_time_format("12h")
    yield
    set_time_format("system")


class Backend:
    def __init__(self, events=(), tasks=()):
        self.events, self._tasks = list(events), list(tasks)
        self.calendars, self.task_lists = {}, {}

    def connect(self, *_args):
        pass

    def tasks(self):
        return self._tasks

    def calendar(self, _uid):
        return None

    def occurrences(self, start, end):
        return [Occurrence(e, e.start, e.end) for e in self.events if e.start < end and e.end > start]


class Desktop:
    active = evolution = False


def service(monkeypatch, backend, **settings):
    monkeypatch.setattr(reminders, "DesktopReminders", Desktop)
    monkeypatch.setattr(reminders.GLib, "timeout_add_seconds", lambda *_a: 0)
    config = defaultdict(lambda: None) | {
        "event-reminders": True,
        "leave-reminders": True,
        "task-reminders": True,
        "missed-reminders": True,
        "morning-summary": True,
    }
    config.update(settings)
    return reminders.ReminderService(None, backend, config)


def notices(s, start=DAY, end=DAY + timedelta(days=1)):
    return [(n.kind, n.at, n.title, n.body) for n in s._notices(start, end)]


def test_tasks_at_their_time_or_at_nine(monkeypatch):
    tasks = [
        Task("Flights", DAY.replace(hour=17), list="l", uid="1"),
        Task("Slides", DAY.date(), list="l", uid="2"),
        Task("Done", DAY.date(), done=True, list="l", uid="3"),
        Task("Someday", list="l", uid="4"),
    ]
    s = service(monkeypatch, Backend(tasks=tasks), **{"morning-summary": False})
    found = notices(s)
    assert [(kind, at.hour, title) for kind, at, title, _b in found] == [
        ("task", 17, "Flights"),
        ("task", 9, "Slides"),
    ]
    assert found[0][3].startswith("Task due today at 5") and found[1][3] == "Task due today"
    tasks[0].reminder, tasks[1].reminder = 1440, 15 * 60  # the day before: at the same time, at 9
    [early, nine] = notices(s, DAY - timedelta(days=1), DAY)
    assert (early[1].hour, nine[1].hour) == (17, 9) and nine[3] == "Task due tomorrow"
    s.config["task-reminders"] = False
    assert notices(s) == []


def test_morning_summary(monkeypatch):
    events = [
        Event(f"Event {h}", DAY.replace(hour=h), DAY.replace(hour=h, minute=30), calendar="c", uid=str(h))
        for h in range(9, 16)
    ]
    s = service(monkeypatch, Backend(events, [Task("Slides", DAY.date(), list="l", uid="2")]))
    [(_k, at, title, body)] = [n for n in notices(s, end=DAY + timedelta(days=5)) if n[0] == "summary"]
    assert (at.hour, title) == (8, "7 events today, 1 task due")
    lines = body.split("\n")
    assert lines[0].endswith("· Event 9") and len(lines) == 6 and lines[-1] == "and 3 more"
    assert notices(s, start=DAY.replace(hour=8, minute=1)) == [n for n in notices(s) if n[0] == "task"]


@pytest.mark.parametrize("on", [True, False])
def test_the_switch_for_events_leaves_time_to_leave(monkeypatch, on):
    event = Event("Lunch", DAY.replace(hour=12), DAY.replace(hour=13), calendar="c", uid="l", reminders=[10])
    event.travel_minutes = 30
    s = service(monkeypatch, Backend([event]), **{"event-reminders": on})
    assert [d.leave for d in s._due(DAY, DAY + timedelta(days=1))] == ([True, False] if on else [True])


def test_missed_ones(monkeypatch):
    now = datetime.now()
    soon = now + timedelta(minutes=5)
    event = Event("Missed", soon, soon + timedelta(hours=1), calendar="c", uid="m", reminders=[30])
    for show in (True, False):
        s = service(monkeypatch, Backend([event]), **{"missed-reminders": show, "morning-summary": False})
        sent = []
        monkeypatch.setattr(s, "_send", lambda item, sent=sent: sent.append(item["title"]))
        s._last_check = now - timedelta(hours=1)
        s.check()
        assert sent == (["Missed"] if show else [])


def test_a_tasks_notification_names_it(monkeypatch):
    task = Task("Slides", date(2026, 11, 25), list="l", uid="2")
    s = service(monkeypatch, Backend(tasks=[task]), **{"morning-summary": False})
    [notice] = s._notices(DAY, DAY + timedelta(days=1))
    item = notice.item(DAY)
    assert item["task"] == "l\x1f2" and item["id"] == "task-l\x1f2" and item["day"] == "2026-11-25"


class Loading:
    """A calendar that may still be loading."""

    def __init__(self, loaded=False, error=None):
        self.loaded, self.error = loaded, error


def test_nothing_is_checked_before_the_calendars_are_read(monkeypatch):
    """Or a reminder missed since the last time would be gone: the check moves on from it."""
    checks, idle = [], []
    monkeypatch.setattr(reminders.GLib, "idle_add", idle.append)
    backend = Backend()
    s = service(monkeypatch, backend)
    monkeypatch.setattr(s, "check", lambda: checks.append(1))
    s._on_calendars()
    s._tick()
    assert not s._ready and not idle and not checks  # there are none yet
    backend.calendars = {"a": Loading(loaded=True), "b": Loading()}
    backend.task_lists = {"t": Loading()}
    s._on_calendars()
    backend.calendars["b"].loaded = True
    s._on_calendars()
    assert not s._ready and not idle  # the tasks aren't
    backend.task_lists["t"].error = "offline"  # it won't: don't wait for it
    s._on_calendars()
    s._on_calendars()
    assert s._ready and len(idle) == 1
    idle[0]()
    s._tick()
    assert len(checks) == 2


def test_a_snoozed_reminder_comes_back_once(monkeypatch):
    now = datetime.now()
    due = {"title": "Lunch", "at": (now - timedelta(minutes=1)).isoformat()}
    later = {"title": "Dinner", "at": (now + timedelta(hours=1)).isoformat()}
    s = service(monkeypatch, Backend(), snoozed=[due, later])
    sent = []
    monkeypatch.setattr(s, "_send", lambda item: sent.append(item["title"]))
    s.check()
    s.check()
    assert sent == ["Lunch"] and s.config["snoozed"] == [later]


def test_when_ready_waits_for_the_calendars_but_not_forever(monkeypatch):
    looks, then = [], []
    backend = Backend()
    backend.busy = False
    s = service(monkeypatch, backend)
    monkeypatch.setattr(reminders.GLib, "timeout_add_seconds", lambda _s, look: looks.append(look))
    s.when_ready(lambda: then.append(1))
    look = looks[0]
    assert look() and look() and not then
    s._ready, backend.busy = True, True  # read, but still writing
    assert look() and not then
    backend.busy = False
    assert not look() and then == [1]

    s._ready = False
    s.when_ready(lambda: then.append(2))
    waited = 1
    while looks[1]():
        waited += 1
    assert waited == reminders.READY_S and then == [1, 2]
