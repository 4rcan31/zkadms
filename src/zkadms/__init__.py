"""The protocol ZKTeco attendance clocks speak to a server (ADMS, also called PUSH), and nothing else.

A clock always calls first, over HTTP. `read` turns one of its requests into what it says; the functions of `replies`
write the answer it expects. No sockets, no storage, no threads and no opinion on which clocks are welcome: that
belongs to the program that uses this.
"""
from .commands import (
    CommandError,
    ask_fingerprints,
    ask_info,
    ask_punches,
    check,
    delete_user,
    enroll_fingerprint,
    set_face,
    set_fingerprint,
    set_user,
)
from .replies import SENT, Reply, Settings, accepted, commands, refused, settings
from .requests import (
    Changes,
    Hello,
    Info,
    NotUnderstood,
    Ping,
    Poll,
    Punch,
    Punches,
    Result,
    Results,
    Template,
    Unknown,
    User,
    read,
)

__all__ = [
    "Changes",
    "CommandError",
    "Hello",
    "Info",
    "NotUnderstood",
    "Ping",
    "Poll",
    "Punch",
    "Punches",
    "Reply",
    "Result",
    "Results",
    "SENT",
    "Settings",
    "Template",
    "Unknown",
    "User",
    "accepted",
    "ask_fingerprints",
    "ask_info",
    "ask_punches",
    "check",
    "commands",
    "delete_user",
    "enroll_fingerprint",
    "read",
    "refused",
    "set_face",
    "set_fingerprint",
    "set_user",
    "settings",
]
