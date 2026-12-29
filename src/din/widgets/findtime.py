# SPDX-FileCopyrightText: 2026 Nave Kuhar
# SPDX-License-Identifier: GPL-3.0-or-later

"""Find a Time: a page of the event editor with the times that suit you and your guests."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime, time, timedelta
from functools import partial

from gi.repository import Adw, Gio, Gtk

from ..i18n import N_, _
from ..model.dates import date_format, fmt_day
from ..model.findtime import Choice, best, choices
from ..model.freetimes import Span, next_days
from ..model.workhours import USUAL, Hours, workdays
from .dialogs import note
from .draw import fmt_time, fmt_time_range

DAYS = 5  # shown at once
YOU = ""  # among the people, whose names are email addresses

Busy = dict[str, list[Span]]
# (from, until, done): done gets when each guest is busy, by address in small letters, or
# None and what went wrong. Returns what stops it.
Ask = Callable[[datetime, datetime, Callable[[Busy | None, str], None]], Gio.Cancellable | None]


class FindTimePage(Adw.NavigationPage):
    def __init__(
        self,
        first: date,
        length: timedelta,
        guests: dict[str, str],
        week: list[Hours | None],
        yours: Callable[[datetime, datetime], list[Span]],
        ask: Ask,
        on_pick: Callable[[datetime], None],
        notes: list[str],
    ):
        """first: the day to begin looking. guests: their names, by address in small letters.
        week: the working hours. yours: when you are busy. on_pick: with the new start.
        notes: what else the person should know."""
        super().__init__(title=_("Find a Time"), tag="find-time")
        self._length, self._guests, self._week = length, guests, week
        self._yours, self._ask, self._on_pick, self._notes = yours, ask, on_pick, notes
        self._asking: Gio.Cancellable | None = None
        self._shown: list[Gtk.Widget] = []

        self._range = Adw.ActionRow(css_classes=["heading"])
        self._back = self._arrow("go-previous-symbolic", _("Earlier Days"), -1)
        self._range.add_suffix(self._back)
        self._range.add_suffix(self._arrow("go-next-symbolic", _("Later Days"), 1))
        top = Adw.PreferencesGroup()
        top.add(self._range)

        self._box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=20, css_classes=["form"])
        self._box.append(top)
        view = Adw.ToolbarView(
            content=Gtk.ScrolledWindow(child=self._box, hscrollbar_policy=Gtk.PolicyType.NEVER)
        )
        view.add_top_bar(Adw.HeaderBar(show_end_title_buttons=False))
        self.set_child(view)
        self.connect("hidden", lambda _p: self._stop())

        self._days = next_days(max(first, date.today()) - timedelta(days=1), DAYS, workdays(week))
        self._look()

    def _arrow(self, icon: str, tooltip: str, step: int) -> Gtk.Button:
        button = Gtk.Button(
            icon_name=icon, tooltip_text=tooltip, valign=Gtk.Align.CENTER, css_classes=["flat"]
        )
        button.connect("clicked", lambda _b: self._turn(step))
        return button

    def _turn(self, step: int) -> None:
        wanted = workdays(self._week)
        if step > 0:
            self._days = next_days(self._days[-1], DAYS, wanted)
        else:
            days, day = [], self._days[0]
            while len(days) < DAYS:
                day -= timedelta(days=1)
                if day.weekday() in wanted:
                    days.insert(0, day)
            if days[0] < date.today():
                days = next_days(date.today() - timedelta(days=1), DAYS, wanted)
            self._days = days
        self._look()

    # -- asking -------------------------------------------------------------------------

    def _stop(self) -> None:
        if self._asking:
            self._asking.cancel()
        self._asking = None

    def _look(self) -> None:
        """Ask about the days, and show what suits everyone."""
        self._stop()
        short = date_format(N_("%b %-d"))
        self._range.set_title(f"{self._days[0].strftime(short)} – {self._days[-1].strftime(short)}")
        self._back.set_sensitive(self._days[0] > next_days(date.today() - timedelta(days=1), 1)[0])
        start = datetime.combine(self._days[0], time())
        end = datetime.combine(self._days[-1], time()) + timedelta(days=1)
        waiting = Adw.Spinner(height_request=48, margin_top=24)
        waiting.update_property([Gtk.AccessibleProperty.LABEL], [_("Looking for times")])
        self._show([waiting])
        self._asking = self._ask(start, end, partial(self._came, start, end))

    def _came(self, start: datetime, end: datetime, busy: Busy | None, problem: str) -> None:
        self._asking = None
        if busy is None:
            again = Gtk.Button(
                label=_("_Try Again"), use_underline=True, halign=Gtk.Align.CENTER, css_classes=["pill"]
            )
            again.connect("clicked", lambda _b: self._look())
            failed = Adw.StatusPage(
                icon_name="network-offline-symbolic",
                title=_("Couldn’t Ask Your Guests’ Calendars"),
                description=problem,
                child=again,
                css_classes=["compact"],
            )
            self._show([failed])
            return
        known = {who: busy[who] for who in self._guests if who in busy}
        hours = [(day, self._week[day.weekday()] or USUAL) for day in self._days]
        found = choices({YOU: self._yours(start, end), **known}, hours, self._length, datetime.now())
        parts: list[Gtk.Widget] = []
        if unknown := [name for who, name in self._guests.items() if who not in known]:
            parts.append(
                note(
                    _("Din couldn’t find out when these guests are free: {names}").format(
                        names=", ".join(unknown)
                    ),
                    "dialog-warning-symbolic",
                )
            )
        suits = [c for c in found if not c.busy]
        if suits:
            parts += [
                self._day(day, [c for c in suits if c.start.date() == day], not unknown) for day in self._days
            ]
        elif found:
            parts.append(self._best(best(found, YOU)))
        else:
            parts.append(
                Adw.StatusPage(
                    icon_name="x-office-calendar-symbolic",
                    title=_("No Times on These Days"),
                    description=_("The event has to fit in your working hours. Look at later days."),
                    css_classes=["compact"],
                )
            )
        self._show([*parts, *(note(text) for text in self._notes)])

    # -- what's shown -------------------------------------------------------------------

    def _show(self, widgets: list[Gtk.Widget]) -> None:
        for widget in self._shown:
            self._box.remove(widget)
        for widget in widgets:
            self._box.append(widget)
        self._shown = widgets

    def _day(self, day: date, times: list[Choice], everyone: bool) -> Adw.PreferencesGroup:
        """The day's times that suit everyone, as buttons."""
        group = Adw.PreferencesGroup(title=fmt_day(day))
        if not times:
            group.set_description(
                _("No time suits everyone") if everyone else _("No time suits those Din knows about")
            )
            return group
        box = Adw.WrapBox(child_spacing=8, line_spacing=8, css_classes=["times-card"])
        for choice in times:
            text = fmt_time_range(choice.start, choice.end)
            button = Gtk.Button(label=fmt_time(choice.start), tooltip_text=text)
            button.update_property([Gtk.AccessibleProperty.LABEL], [text])
            button.connect("clicked", lambda _b, start=choice.start: self._on_pick(start))
            box.append(button)
        group.add(box)
        return group

    def _best(self, times: list[Choice]) -> Adw.PreferencesGroup:
        group = Adw.PreferencesGroup(
            title=_("No Time Suits Everyone"), description=_("These suit the most people")
        )
        names = {YOU: _("You"), **self._guests}
        for choice in times:
            row = Adw.ActionRow(use_markup=False, activatable=True)
            row.set_title(
                _("{day}, {times}").format(
                    day=choice.start.strftime(date_format(N_("%a, %b %-d"))),
                    times=fmt_time_range(choice.start, choice.end),
                )
            )
            # Once it's there: before, it would be read as markup, and anyone can choose a name.
            row.set_subtitle(_("Busy: {names}").format(names=", ".join(names[who] for who in choice.busy)))
            row.connect("activated", lambda _r, start=choice.start: self._on_pick(start))
            group.add(row)
        return group
