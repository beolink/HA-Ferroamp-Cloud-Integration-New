"""The measurement mode watch (watch.py)."""

from __future__ import annotations

import datetime as dt

from custom_components.ferroamp_cloud_control.watch import (
    GRACE,
    MeasurementWatch,
    stopped_reading,
)

T0 = dt.datetime(2026, 12, 5, 12, 0, tzinfo=dt.UTC)


def test_the_reading_is_the_system_state_or_the_system_mode():
    """Idle in the cloud's system state (as on the live system that stood in
    Mätläge for four hours), or a configuration in measurement mode; a
    running system in any operating mode is not; nothing read is no word."""
    assert stopped_reading(None, "idle") is True
    assert stopped_reading("self_consumption", "idle") is True
    assert stopped_reading("measurement", "running") is True
    assert stopped_reading("measurement", None) is True
    assert stopped_reading("self_consumption", "running") is False
    assert stopped_reading("peak_shaving", None) is False
    assert stopped_reading(None, "degraded") is False
    assert stopped_reading(None, None) is None


def test_the_issue_stands_only_after_the_grace_time():
    watch = MeasurementWatch()
    assert watch.observe(True, T0) is False
    assert watch.active and watch.since == T0
    assert watch.observe(True, T0 + GRACE - dt.timedelta(seconds=1)) is False
    assert watch.observe(True, T0 + GRACE) is True
    assert watch.since == T0


def test_running_again_clears_it_and_the_grace_starts_over():
    watch = MeasurementWatch()
    watch.observe(True, T0)
    assert watch.observe(False, T0 + GRACE) is False
    assert not watch.active
    later = T0 + 2 * GRACE
    assert watch.observe(True, later) is False
    assert watch.since == later


def test_no_word_leaves_everything_as_it_was():
    watch = MeasurementWatch()
    assert watch.observe(None, T0) is None
    assert not watch.active
    watch.observe(True, T0)
    assert watch.observe(None, T0 + 2 * GRACE) is None
    assert watch.since == T0
    assert watch.observe(True, T0 + 2 * GRACE) is True
