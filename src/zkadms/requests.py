"""What a clock says: one HTTP request in, one of the classes below out."""
from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime

_SERIAL = re.compile(r"[A-Za-z0-9_-]{1,64}")
_PATH = re.compile(r"/iclock/([a-z]+)(?:\.aspx)?/?$", re.IGNORECASE)
_KIND = re.compile(r"([A-Z]+)[ \t]+(?=\S)")  # the word in front of a line of `Changes`
_TIME = "%Y-%m-%d %H:%M:%S"


class NotUnderstood(ValueError):
    """The request is not one a clock makes: another path, or no valid serial number."""


@dataclass(frozen=True)
class Hello:
    """The clock started, or lost the server, and asks how to behave. Answer with `settings`."""

    serial: str
    push_version: str = ""


@dataclass(frozen=True)
class Punch:
    """Somebody identified themselves at the clock.

    A clock sends a punch again until it gets its OK, so the same one can arrive twice. The serial number, `person`
    and `at` together tell whether it is the same.
    """

    person: str
    at: datetime  # the time the clock shows, with no time zone: the clock does not say which one it is
    status: int | None  # 0 in, 1 out, 2 break out, 3 break in, 4 overtime in, 5 overtime out, 255 not set
    verified: int | None  # 0 password, 1 fingerprint, 4 card, 15 face, 25 palm; it varies with the firmware
    work_code: str = ""


@dataclass(frozen=True)
class Punches:
    """Answer with `accepted` only once they are safe: the clock forgets that it has to send them."""

    serial: str
    stamp: str
    items: tuple[Punch, ...]
    unread: tuple[str, ...] = ()  # lines that could not be read, as they came: they are never dropped in silence


@dataclass(frozen=True)
class User:
    person: str
    name: str = ""
    privilege: int | None = None  # 0 normal, 14 administrator
    card: str = ""
    group: str = ""
    password: str = field(default="", repr=False)


@dataclass(frozen=True)
class Template:
    """A fingerprint or a face, as the clock encodes it. It is personal data: `repr` leaves it out."""

    kind: str  # "FP" or "FACE"
    person: str
    number: int
    valid: int
    data: str = field(repr=False)


@dataclass(frozen=True)
class Changes:
    """People enrolled or changed at the clock itself, or the ones it was asked for."""

    serial: str
    stamp: str
    users: tuple[User, ...] = ()
    templates: tuple[Template, ...] = ()
    log: tuple[str, ...] = ()  # what was done at the clock's menu, as it came
    unread: tuple[str, ...] = field(default=(), repr=False)


@dataclass(frozen=True)
class Info:
    """What the clock says about itself: model, firmware, how many people it holds."""

    serial: str
    values: Mapping[str, str]


@dataclass(frozen=True)
class Poll:
    """The clock asks whether there is something for it to do. Answer with `commands`.

    When something changed in it, it also says how it is, with the names `Info` uses: FWVersion, UserCount, FPCount,
    TransactionCount and IPAddress.
    """

    serial: str
    info: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class Result:
    id: int
    code: int | None  # 0 is success; negative is an error
    command: str = ""
    content: str = field(default="", repr=False)

    @property
    def ok(self) -> bool:
        return self.code == 0

    @property
    def values(self) -> dict[str, str]:
        """`content` as names and values: how a clock answers `ask_info`."""
        return _pairs(self.content, "\n")


@dataclass(frozen=True)
class Results:
    """How the commands it was given ended."""

    serial: str
    items: tuple[Result, ...]
    unread: tuple[str, ...] = ()


@dataclass(frozen=True)
class Ping:
    serial: str


@dataclass(frozen=True)
class Unknown:
    """Something a clock sends and this library does not read: photos, for example."""

    serial: str
    what: str
    body: bytes = field(repr=False)


Request = Hello | Punches | Changes | Info | Poll | Results | Ping | Unknown


def read(method: str, path: str, query: Mapping[str, str], body: bytes = b"", *, encoding: str = "utf-8") -> Request:
    """Read one request of a clock. `query` holds the parameters of the address, already decoded."""
    found = _PATH.search(path)
    if not found:
        raise NotUnderstood("not a path of this protocol")
    serial = query.get("SN", "")
    if not _SERIAL.fullmatch(serial):
        raise NotUnderstood("no valid serial number")
    where = found[1].lower()
    posting = method.upper() == "POST"
    if where == "getrequest":
        return Poll(serial, _brief(query.get("INFO", "")))
    if where == "ping":
        return Ping(serial)
    if where == "cdata" and not posting:
        return Hello(serial, query.get("pushver", "")) if "options" in query else Ping(serial)
    text = body.decode(encoding, errors="replace")
    if where == "devicecmd":
        return _results(serial, text)
    if where == "registry":
        return Info(serial, _pairs(text, ","))
    if where == "querydata":  # where some clocks answer what they were asked for
        if "OPTIONS" in (query.get("type", "").upper(), query.get("tablename", "").upper()):
            return Info(serial, _pairs(text.replace("\n", ","), ","))
        return _changes(serial, "", text)
    if where != "cdata":
        return Unknown(serial, where, body)
    table = _table(query)
    if table == "ATTLOG":
        return _punches(serial, query.get("Stamp", ""), text)
    if table in ("OPERLOG", "USERINFO"):
        return _changes(serial, query.get("OpStamp") or query.get("Stamp", ""), text)
    if table in ("", "OPTIONS", "INFO"):
        return Info(serial, _pairs(text.replace("\n", ","), ","))
    return Unknown(serial, table, body)


def _table(query: Mapping[str, str]) -> str:
    # The first clocks did not name the table: the stamp they sent said which one it was.
    if "table" in query:
        return query["table"].upper()
    return "OPERLOG" if "OpStamp" in query else "ATTLOG" if "Stamp" in query else ""


def _lines(text: str) -> list[str]:
    return [line for line in (raw.rstrip("\r") for raw in text.split("\n")) if line.strip()]


def _number(text: str | None) -> int | None:
    try:
        return int(text)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None


def _pairs(text: str, separator: str) -> dict[str, str]:
    out = {}
    for part in text.split(separator):
        key, equals, value = part.partition("=")
        if equals:
            out[key.strip().lstrip("~")] = value.strip()
    return out


def _brief(text: str) -> dict[str, str]:
    names = ("FWVersion", "UserCount", "FPCount", "TransactionCount", "IPAddress")
    return {name: value.strip() for name, value in zip(names, text.split(",")) if value.strip()}


def _punches(serial: str, stamp: str, text: str) -> Punches:
    items, unread = [], []
    for line in _lines(text):
        fields = [part.strip() for part in line.split("\t")]
        try:
            person, at = fields[0], datetime.strptime(fields[1], _TIME)
            if not person:
                raise ValueError
        except (IndexError, ValueError):
            unread.append(line)
            continue
        fields += [""] * (5 - len(fields))
        items.append(Punch(person, at, _number(fields[2]), _number(fields[3]), fields[4]))
    return Punches(serial, stamp, tuple(items), tuple(unread))


def _changes(serial: str, stamp: str, text: str) -> Changes:
    users, templates, log, unread = [], [], [], []
    for line in _lines(text):
        starts = _KIND.match(line)
        # The people it was asked for can come without the word in front.
        kind, rest = (starts[1], line[starts.end():]) if starts else ("USER", line)
        values = _pairs(rest, "\t")
        person = values.get("PIN", "")
        if kind == "OPLOG":
            log.append(rest)
        elif kind == "USER" and person:
            privilege = _number(values.get("Pri", values.get("Privilege")))
            password = values.get("Passwd", values.get("Password", ""))
            users.append(User(person, values.get("Name", ""), privilege, values.get("Card", ""),
                              values.get("Grp", ""), password))
        elif kind in ("FP", "FACE") and person and values.get("TMP") and _number(values.get("FID")) is not None:
            valid = _number(values.get("Valid"))
            templates.append(Template(kind, person, int(values["FID"]), 1 if valid is None else valid, values["TMP"]))
        else:
            unread.append(line)
    return Changes(serial, stamp, tuple(users), tuple(templates), tuple(log), tuple(unread))


def _results(serial: str, text: str) -> Results:
    # One result per line, `ID=1&Return=0&CMD=DATA`, or a single one spread over several lines whose last part goes on
    # to the end: after `Content=`, or with no word in front when it is what the clock says about itself.
    items: list[Result] = []
    unread: list[str] = []
    current: dict[str, str] | None = None
    content: list[str] | None = None

    def close() -> None:
        if current is not None:
            items.append(Result(int(current["ID"]), _number(current.get("RETURN")), current.get("CMD", ""),
                                "\n".join(content or [])))

    for line in _lines(text):
        starts = re.match(r"ID=(\d+)(?:&|$)", line, re.IGNORECASE)
        if starts:
            close()
            current, content = {}, None
        elif current is None:
            unread.append(line)
            continue
        elif content is not None:
            content.append(line)
            continue
        elif line.partition("=")[0].strip().upper() not in ("SN", "RETURN", "CMD", "CONTENT"):
            content = [line]
            continue
        head, found, tail = re.split(r"((?:^|&)content=)", line, maxsplit=1, flags=re.IGNORECASE) \
            if re.search(r"(?:^|&)content=", line, re.IGNORECASE) else (line, "", "")
        for part in head.split("&"):
            key, equals, value = part.partition("=")
            if equals:
                current[key.strip().upper()] = value.strip()
        if found:
            content = [tail]
    close()
    return Results(serial, tuple(items), tuple(unread))
