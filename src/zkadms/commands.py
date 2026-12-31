"""The text of the commands used most. Any other goes to `replies.commands` as text."""
from __future__ import annotations

from datetime import datetime


class CommandError(ValueError):
    """The command would not reach the clock as it was meant."""


def _fields(**values: object) -> str:
    out = []
    for key, value in values.items():
        text = str(value)
        if any(mark in text for mark in "\t\r\n"):
            raise CommandError(f"{key} has a tab or a line break, which would add another field")
        out.append(f"{key}={text}")
    return "\t".join(out)


def _person(person: str) -> str:
    if not person.strip():
        raise CommandError("a person needs a number")
    return person


def set_user(person: str, name: str = "", *, privilege: int = 0, card: str = "") -> str:
    """Add a person, or change the one the clock has with that number."""
    return "DATA UPDATE USERINFO " + _fields(PIN=_person(person), Name=name, Pri=privilege, Card=card)


def delete_user(person: str) -> str:
    return "DATA DELETE USERINFO " + _fields(PIN=_person(person))


def set_fingerprint(person: str, number: int, data: str, *, valid: int = 1) -> str:
    """Put in a clock the fingerprint another one sent. Both have to use the same version of the algorithm."""
    return "DATA UPDATE FINGERTMP " + _fields(PIN=_person(person), FID=number, Size=len(data), Valid=valid, TMP=data)


def set_face(person: str, number: int, data: str, *, valid: int = 1) -> str:
    """Put in a clock one part of the face another one sent. A face has several, each with its number: send them all."""
    return "DATA UPDATE FACE " + _fields(PIN=_person(person), FID=number, Size=len(data), Valid=valid, TMP=data)


def ask_fingerprints(person: str) -> str:
    """Ask for the fingerprints the clock has of a person: they arrive as `Changes`."""
    return "DATA QUERY FINGERTMP " + _fields(PIN=_person(person))


def enroll_fingerprint(person: str, number: int, *, tries: int = 3, overwrite: bool = True) -> str:
    """Make the clock ask the person, who has to be in it and standing there, for a finger.

    `number` is the finger, 0 to 9, as the clock counts them. What it read arrives as `Changes`.
    """
    if not 0 <= number <= 9:
        raise CommandError("a finger is a number from 0 to 9")
    return "ENROLL_FP " + _fields(PIN=_person(person), FID=number, RETRY=tries, OVERWRITE=int(overwrite))


def ask_punches(start: datetime, end: datetime) -> str:
    """Ask again for the punches between two times of the clock: they arrive as `Punches`."""
    return "DATA QUERY ATTLOG " + _fields(StartTime=f"{start:%Y-%m-%d %H:%M:%S}", EndTime=f"{end:%Y-%m-%d %H:%M:%S}")


def ask_info() -> str:
    return "INFO"


def check() -> str:
    """Ask the clock to read its settings again, and to send what they say it has to.

    It says `Hello` before anything else. With "0" in `change_stamp` it sends everybody it has, with their fingerprints
    and faces; with "0" in `punch_stamp`, every punch it remembers. With `SENT` it does not send them again.
    """
    return "CHECK"
