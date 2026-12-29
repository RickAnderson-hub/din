# SPDX-FileCopyrightText: 2026 Nave Kuhar
# SPDX-License-Identifier: GPL-3.0-or-later

"""The drop that flows from one chosen row or toggle to the next."""

import pytest

gi = pytest.importorskip("gi")
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")

from din.widgets.ink import BACK, FRONT, Step, drop_shape, left, springs

ROW = (12.0, 200.0, 212.0, 236.0)
TOGGLE = (300.0, 3.0, 380.0, 33.0)


def shapes(rest, by):
    """The drop in each millisecond of a second, on its way from `by` pixels away."""
    step = Step(by, springs(by), 0.0)
    for ms in range(1000):
        at = tuple(rest[i] + step.at(i, ms / 1000) for i in range(4))
        yield at, drop_shape(at, rest)


@pytest.mark.parametrize("rest, axis", [(ROW, 1), (TOGGLE, 0)])
@pytest.mark.parametrize("away", [-280.0, -40.0, 40.0, 360.0])
def test_it_stretches_and_never_goes_past_the_end(rest, axis, away):
    by = (0.0, away, 0.0, away) if axis else (away, 0.0, away, 0.0)
    length, across = rest[axis + 2] - rest[axis], rest[3 - axis] - rest[1 - axis]
    longest = 0.0
    for at, shape in shapes(rest, by):
        assert (at[axis] - rest[axis]) * away >= 0 and (at[axis + 2] - rest[axis + 2]) * away >= 0
        long, wide = shape[axis + 2] - shape[axis], shape[3 - axis] - shape[1 - axis]
        assert long >= length - 1e-9
        assert across * 0.72 - 1e-9 <= wide <= across + 1e-9
        longest = max(longest, long)
    assert longest > length + abs(away) * 0.1
    assert shape == pytest.approx(rest, abs=0.2)


def test_the_edge_in_front_is_the_quick_one():
    assert springs((0.0, -50.0, 0.0, -50.0))[1::2] == (BACK, FRONT)  # down: the bottom leads
    assert springs((0.0, 50.0, 0.0, 50.0))[1::2] == (FRONT, BACK)  # up: the top
    assert springs((-50.0, 0.0, -50.0, 0.0))[0::2] == (BACK, FRONT)  # right
    assert springs((50.0, 0.0, 50.0, 0.0))[0::2] == (FRONT, BACK)  # left


def test_it_ends():
    assert left(FRONT, -1) == left(FRONT, 0) == 1 and left(FRONT, 0.1) < left(BACK, 0.1) < 1
    near = Step((0.0, 0.1, 0.0, 0.1), (BACK,) * 4, 5.0)
    assert not near.is_over(5.05) and near.is_over(5.11)
    far = Step((0.0, 1e9, 0.0, 1e9), (BACK,) * 4, 5.0)
    assert not far.is_over(5.9) and far.is_over(6.0)
