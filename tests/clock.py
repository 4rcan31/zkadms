"""A clock made of code, to try a server without a real one. It does what the protocol's document says a clock does:
it calls first, keeps each punch until it hears OK, asks for work, does it and says how it went.

    python tests/clock.py http://127.0.0.1:8099 --serial DEMO1 --punch 1001
"""
from __future__ import annotations

import argparse
import re
import urllib.error
import urllib.request
from datetime import datetime


class Clock:
    def __init__(self, server: str, serial: str):
        self.server, self.serial = server.rstrip("/"), serial
        self.settings: dict[str, str] = {}
        self.unsent: list[str] = []
        self.sent: list[str] = []
        self.people: dict[str, dict[str, str]] = {}
        self.fingerprints: dict[tuple[str, str], str] = {}
        self.faces: dict[tuple[str, str], str] = {}
        self.finger = ""
        self.done: list[str] = []

    def call(self, path: str, query: str = "", body: str | None = None) -> tuple[int, str]:
        address = f"{self.server}/iclock/{path}?SN={self.serial}{'&' + query if query else ''}"
        request = urllib.request.Request(address, data=None if body is None else body.encode(),
                                         headers={"Content-Type": "text/plain"})
        try:
            with urllib.request.urlopen(request, timeout=5) as answer:
                return answer.status, answer.read().decode()
        except urllib.error.HTTPError as error:
            return error.code, error.read().decode()
        except OSError:
            return 0, ""

    def hello(self) -> bool:
        status, text = self.call("cdata", "options=all&pushver=2.4.1&language=83")
        if status != 200 or not text.startswith(f"GET OPTION FROM: {self.serial}"):
            return False
        self.settings = dict(line.split("=", 1) for line in text.splitlines()[1:] if "=" in line)
        return True

    def punch(self, person: str, at: datetime, verified: int = 1) -> None:
        self.unsent.append(f"{person}\t{at:%Y-%m-%d %H:%M:%S}\t255\t{verified}\t0\t0\t0")

    def send(self) -> bool:
        """Send what is waiting. Without an OK it is still waiting."""
        if not self.unsent:
            return True
        status, text = self.call("cdata", "table=ATTLOG&Stamp=9999", "\r\n".join(self.unsent) + "\r\n")
        if status == 200 and text.startswith("OK"):
            self.sent += self.unsent
            self.unsent.clear()
            return True
        return False

    def enroll(self, person: str, name: str, fingerprint: str) -> tuple[int, str]:
        return self.call("cdata", "table=OPERLOG&OpStamp=9999",
                         f"USER PIN={person}\tName={name}\tPri=0\tPasswd=\tCard=\tGrp=1\tTZ=0\r\n"
                         f"FP PIN={person}\tFID=6\tSize={len(fingerprint)}\tValid=1\tTMP={fingerprint}\r\n")

    def show(self, person: str) -> None:
        """Send the fingerprints it has of a person."""
        rows = [f"FP PIN={pin}\tFID={finger}\tSize={len(data)}\tValid=1\tTMP={data}\r\n"
                for (pin, finger), data in self.fingerprints.items() if pin == person]
        if rows:
            self.call("cdata", "table=OPERLOG&OpStamp=9999", "".join(rows))

    def everybody(self) -> None:
        """Send everybody it has, with their fingerprints and faces."""
        rows = [f"USER PIN={pin}\tName={one.get('Name', '')}\tPri=0\r\n" for pin, one in self.people.items()]
        for kind, own in (("FP", self.fingerprints), ("FACE", self.faces)):
            rows += [f"{kind} PIN={pin}\tFID={part}\tSIZE={len(data)}\tVALID=1\tTMP={data}\r\n" for (pin, part), data in own.items()]
        if rows:
            self.call("cdata", "table=OPERLOG&Stamp=9999", "".join(rows))

    def check(self) -> None:
        """Say hello again, and send what the answer says it has to."""
        if self.hello():
            if self.settings["OPERLOGStamp"] == "0":
                self.everybody()
            if self.settings["ATTLOGStamp"] == "0":
                self.unsent, self.sent = self.sent + self.unsent, []
            self.send()

    def ask(self) -> int:
        """Ask for work, do it and report. Returns how many commands there were."""
        status, text = self.call("getrequest")
        found = re.findall(r"^C:(\d+):(.*)$", text, re.MULTILINE) if status == 200 else []
        results = []
        for number, command in found:
            self.done.append(command)
            results.append(f"ID={number}&Return={self._do(command)}&CMD={command.split(' ')[0]}\n")
        if results:
            self.call("devicecmd", "", "".join(results))
        return len(found)

    def _do(self, command: str) -> int:
        if command == "CHECK":
            self.check()
            return 0
        for prefix in ("DATA UPDATE USERINFO ", "DATA DELETE USERINFO ", "DATA UPDATE FINGERTMP ", "DATA UPDATE FACE ",
                       "DATA QUERY FINGERTMP ", "ENROLL_FP "):
            if command.startswith(prefix):
                values = dict(part.split("=", 1) for part in command[len(prefix):].split("\t"))
                if prefix.startswith("DATA QUERY"):
                    self.show(values["PIN"])
                elif prefix.startswith("ENROLL"):
                    # Somebody has to be there: `finger` is what the clock would read of them.
                    if values["PIN"] not in self.people or not self.finger:
                        return -1
                    self.fingerprints[values["PIN"], values["FID"]] = self.finger
                    self.show(values["PIN"])
                elif "FINGERTMP" in prefix or "FACE" in prefix:
                    if values["PIN"] not in self.people:
                        return -1
                    own = self.faces if "FACE" in prefix else self.fingerprints
                    own[values["PIN"], values["FID"]] = values["TMP"]
                elif "UPDATE" in prefix:
                    self.people[values["PIN"]] = values
                else:
                    self.people.pop(values["PIN"], None)
                    self.fingerprints = {k: v for k, v in self.fingerprints.items() if k[0] != values["PIN"]}
                    self.faces = {k: v for k, v in self.faces.items() if k[0] != values["PIN"]}
                return 0
        return 0 if command == "INFO" else -1002


if __name__ == "__main__":
    options = argparse.ArgumentParser(description="a clock made of code")
    options.add_argument("server")
    options.add_argument("--serial", default="DEMO1")
    options.add_argument("--punch", metavar="PERSON", action="append", default=[])
    chosen = options.parse_args()
    clock = Clock(chosen.server, chosen.serial)
    print("hello:", "answered" if clock.hello() else "refused")
    for one in chosen.punch:
        clock.punch(one, datetime.now())
    print("punches:", "safe" if clock.send() else f"{len(clock.unsent)} still in the clock")
    print("commands done:", clock.ask())
