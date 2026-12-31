"""What a clock expects to hear back."""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from .commands import CommandError


@dataclass(frozen=True)
class Reply:
    """An HTTP answer: put `status` and `body` in whatever serves your requests, with type `text/plain`."""

    body: str
    status: int = 200


SENT = "9999"  # the stamp that says there is nothing to send again


@dataclass(frozen=True)
class Settings:
    """How a clock should behave. It asks when it starts and after losing the server."""

    punch_stamp: str = "0"  # "0" asks for all the punches it remembers, and `SENT` only for the new ones
    change_stamp: str = "0"  # the same, for `Changes`; see `check`
    poll_seconds: int = 10  # how often it asks whether there is something to do
    retry_seconds: int = 30  # how long it waits after a failure before trying again
    time_zone: int | None = None  # hours from UTC; None leaves the one it has


def settings(serial: str, chosen: Settings = Settings()) -> Reply:
    """The answer to `Hello`."""
    lines = [
        f"GET OPTION FROM: {serial}",
        # The first clocks read `Stamp` and `OpStamp`; the ones after them, a stamp named after its table.
        f"Stamp={_clean(chosen.punch_stamp)}",
        f"OpStamp={_clean(chosen.change_stamp)}",
        f"ATTLOGStamp={_clean(chosen.punch_stamp)}",
        f"OPERLOGStamp={_clean(chosen.change_stamp)}",
        f"ErrorDelay={chosen.retry_seconds}",
        f"Delay={chosen.poll_seconds}",
        "TransTimes=00:00;14:05",
        "TransInterval=1",
        "TransFlag=TransData AttLog\tOpLog\tEnrollUser\tChgUser\tEnrollFP\tChgFP\tFACE",
        "Realtime=1",
        "Encrypt=None",
    ]
    if chosen.time_zone is not None:
        lines.append(f"TimeZone={chosen.time_zone}")
    return Reply("\n".join(lines) + "\n")


def accepted(count: int | None = None) -> Reply:
    """It is safe: the clock will not send it again."""
    return Reply("OK" if count is None else f"OK: {count}")


def refused(status: int = 503) -> Reply:
    """It is not safe, or this clock is not welcome. The clock keeps what it has and tries again later."""
    if status < 400:
        raise ValueError("a clock takes any status under 400 for a yes")
    return Reply("FAIL", status)


def commands(pending: Iterable[tuple[int, str]]) -> Reply:
    """The answer to `Poll`: what to do, each with a number of yours that comes back in `Results`."""
    lines = []
    for number, text in pending:
        if number < 1:
            raise CommandError("the number of a command starts at 1")
        lines.append(f"C:{number}:{_clean(text)}\n")
    return Reply("".join(lines) or "OK")


def _clean(text: str) -> str:
    if "\n" in text or "\r" in text:
        raise CommandError("a line break would start another line of the answer")
    return text
