"""Whether the EnergyHub has fallen into measurement mode.

Some EnergyHubs now and then stop by themselves: the portal's operating
state (Driftläge) then reads Mätläge (measurement) instead of Körläge
(running), the hub only measures, and the battery and the solar stand
still until the owner starts the system again in the Ferroamp portal or
app. Seen on a live system (2026-12-04, four hours): the cloud's
``systemState`` read IDLE the whole time and RUNNING again within ten
minutes of the start, while the hub's own ExtAPI state read 0. A
configuration whose system mode is Measurement is the same thing. The
cloud API has no safe way to start the system from here, so the driver
tells: a problem sensor while it lasts and, where the owner turned it on,
a Repairs issue once it has lasted the grace time, standing until the
system is seen running.

Pure: the coordinator feeds it the reading on every poll and acts on the
answer.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass

MEASUREMENT = "measurement"
#: The cloud's aggregate system state while the system is stopped.
STOPPED_STATE = "idle"
#: How long the system must read stopped before the issue is raised: a
#: system that passes through it (a restart, an update) is not stuck in it.
GRACE = dt.timedelta(minutes=5)


def stopped_reading(mode: str | None, state: str | None) -> bool | None:
    """Whether the system stands in measurement mode, from the configuration's
    system mode and the cloud's aggregate system state: True when either
    says so, False when one of them reads and neither does, None without
    either (no word on it)."""
    if mode == MEASUREMENT or state == STOPPED_STATE:
        return True
    if mode is None and state is None:
        return None
    return False


@dataclass
class MeasurementWatch:
    since: dt.datetime | None = None

    def observe(self, stopped: bool | None, now: dt.datetime) -> bool | None:
        """The reading now (stopped_reading). True: the issue should stand;
        False: it should go; None: no word on it, so whatever stands stays
        as it is."""
        if stopped is None:
            return None
        if not stopped:
            self.since = None
            return False
        if self.since is None:
            self.since = now
        return now - self.since >= GRACE

    @property
    def active(self) -> bool:
        return self.since is not None
