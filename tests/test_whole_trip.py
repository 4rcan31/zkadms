"""A clock and a server that owns the data, talking for real over HTTP: straight, and through something in between that
only passes requests on. The server and the clock are the same in both: what changes is the address in the clock.
"""
import sys
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path[:0] = [str(Path(__file__).parents[1] / "src"), str(Path(__file__).parent)]

import zkadms as z  # noqa: E402
from clock import Clock  # noqa: E402

FINGERPRINT = "TUlJQ1hRSUJBQUtCZ1FE=="


class Owner:
    """The system the punches belong to. It decides which clocks are welcome and keeps everything."""

    def __init__(self):
        self.approved, self.waiting = set(), set()
        self.punches, self.orders, self.ended, self.templates = {}, {}, {}, []
        self.broken = False
        self.settings = z.Settings(time_zone=-6)

    def order(self, serial, text):
        number = len(self.orders) + 1
        self.orders[number] = (serial, text)
        return number

    def answer(self, method, path, query, body):
        try:
            said = z.read(method, path, query, body)
        except z.NotUnderstood:
            return z.refused(404)
        if said.serial not in self.approved:
            self.waiting.add(said.serial)
            return z.refused(403)
        if self.broken:
            return z.refused()
        match said:
            case z.Hello():
                return z.settings(said.serial, self.settings)
            case z.Punches():
                for punch in said.items:
                    self.punches[said.serial, punch.person, punch.at] = punch
                return z.accepted(len(said.items))
            case z.Changes():
                self.templates += said.templates
            case z.Poll():
                return z.commands((number, text) for number, (serial, text) in self.orders.items()
                                  if serial == said.serial and number not in self.ended)
            case z.Results():
                self.ended.update((result.id, result.code) for result in said.items)
        return z.accepted()


def serve(answer):
    class Handler(BaseHTTPRequestHandler):
        def do(self):
            body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            status, text = answer(self.command, self.path, self.headers, body)
            self.send_response(status)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", str(len(text)))
            self.end_headers()
            self.wfile.write(text)

        do_GET = do_POST = do

        def log_message(self, *_):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_port}"


class Straight(unittest.TestCase):
    def setUp(self):
        self.owner = Owner()
        self.seen = []

        def answer(method, target, headers, body):
            self.seen.append(headers.get("Authorization"))
            path, _, query = target.partition("?")
            reply = self.owner.answer(method, path, dict(urllib.parse.parse_qsl(query)), body)
            return reply.status, reply.body.encode()

        self.server, self.address = serve(answer)
        self.clock = Clock(self.entrance(), "CLOCK1")

    def entrance(self):
        return self.address

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()

    def test_a_new_clock_waits_for_somebody_to_approve_it(self):
        self.clock.punch("1001", datetime(2026, 12, 23, 8, 0))
        self.assertFalse(self.clock.hello())
        self.assertFalse(self.clock.send())
        self.assertEqual((self.owner.waiting, self.owner.punches), ({"CLOCK1"}, {}))
        self.owner.approved.add("CLOCK1")
        self.assertTrue(self.clock.hello())
        self.assertTrue(self.clock.send())
        self.assertEqual((len(self.owner.punches), self.clock.unsent), (1, []))

    def test_a_clock_taken_off_the_list_is_refused_at_once(self):
        self.owner.approved.add("CLOCK1")
        self.assertTrue(self.clock.hello())
        self.owner.approved.clear()
        self.clock.punch("1001", datetime(2026, 12, 23, 8, 0))
        self.assertFalse(self.clock.send())
        self.assertEqual(self.owner.punches, {})

    def test_nothing_is_lost_while_the_owner_is_down(self):
        self.owner.approved.add("CLOCK1")
        self.owner.broken = True
        for minute in range(3):
            self.clock.punch("1001", datetime(2026, 12, 23, 8, minute))
            self.assertFalse(self.clock.send())
        self.assertEqual(len(self.clock.unsent), 3)
        self.owner.broken = False
        self.assertTrue(self.clock.send())
        self.assertEqual(len(self.owner.punches), 3)

    def test_the_same_punch_twice_is_one(self):
        self.owner.approved.add("CLOCK1")
        for _ in range(2):  # the OK of the first one got lost
            self.clock.punch("1001", datetime(2026, 12, 23, 8, 0))
            self.assertTrue(self.clock.send())
        self.assertEqual(len(self.owner.punches), 1)

    def test_a_person_enrolled_in_one_clock_reaches_another(self):
        other = Clock(self.entrance(), "CLOCK2")
        self.owner.approved.update(("CLOCK1", "CLOCK2"))
        self.assertEqual(self.clock.enroll("1001", "Ana", FINGERPRINT)[0], 200)
        [template] = self.owner.templates
        orders = [self.owner.order("CLOCK2", z.set_user("1001", "Ana")),
                  self.owner.order("CLOCK2", z.set_fingerprint(template.person, template.number, template.data))]
        self.assertEqual(self.clock.ask(), 0)
        self.assertEqual(other.ask(), 2)
        self.assertEqual(self.owner.ended, dict.fromkeys(orders, 0))
        self.assertEqual(other.fingerprints, {("1001", "6"): FINGERPRINT})
        self.assertEqual(other.ask(), 0)

    def test_it_sends_again_only_what_it_was_asked_for(self):
        self.owner.approved.add("CLOCK1")
        self.clock.punch("1001", datetime(2026, 12, 23, 8, 0))
        self.assertTrue(self.clock.send())
        self.clock.people["1001"] = {"Name": "Ana"}
        self.clock.fingerprints["1001", "6"] = FINGERPRINT
        self.clock.faces.update({("1001", str(part)): f"FACE{part}" for part in range(12)})
        self.owner.punches.clear()
        self.owner.settings = z.Settings(punch_stamp=z.SENT)
        self.owner.order("CLOCK1", z.check())
        self.assertEqual(self.clock.ask(), 1)
        self.assertEqual(([t.kind for t in self.owner.templates], self.owner.punches), (["FP"] + ["FACE"] * 12, {}))
        self.owner.templates.clear()
        self.owner.settings = z.Settings(change_stamp=z.SENT)
        self.owner.order("CLOCK1", z.check())
        self.assertEqual(self.clock.ask(), 1)
        self.assertEqual((self.owner.templates, len(self.owner.punches)), ([], 1))

    def test_a_face_reaches_another_clock(self):
        other = Clock(self.entrance(), "CLOCK2")
        self.owner.approved.update(("CLOCK1", "CLOCK2"))
        self.clock.people["1001"] = {"Name": "Ana"}
        self.clock.faces.update({("1001", str(part)): f"FACE{part}" for part in range(12)})
        self.owner.order("CLOCK1", z.check())
        self.clock.ask()
        self.owner.order("CLOCK2", z.set_user("1001", "Ana"))
        for template in self.owner.templates:
            self.owner.order("CLOCK2", z.set_face(template.person, template.number, template.data))
        self.assertEqual(other.ask(), 13)
        self.assertEqual(other.faces, self.clock.faces)

    def test_a_person_added_from_far_away_puts_the_finger_at_the_clock(self):
        self.owner.approved.add("CLOCK1")
        orders = [self.owner.order("CLOCK1", z.set_user("1001", "Ana")),
                  self.owner.order("CLOCK1", z.enroll_fingerprint("1001", 6))]
        self.clock.finger = FINGERPRINT
        self.assertEqual(self.clock.ask(), 2)
        self.assertEqual(self.owner.ended, dict.fromkeys(orders, 0))
        self.assertEqual([(t.person, t.number, t.data) for t in self.owner.templates], [("1001", 6, FINGERPRINT)])


class ThroughAPasser(Straight):
    """Something on the clocks' network that knows nothing about clocks. It adds who it is and passes the rest on."""

    def entrance(self):
        def answer(method, target, headers, body):
            request = urllib.request.Request(self.address + target, data=body if method == "POST" else None,
                                             method=method, headers={"Authorization": "Bearer the-club"})
            try:
                with urllib.request.urlopen(request, timeout=5) as got:
                    return got.status, got.read()
            except urllib.error.HTTPError as error:
                return error.code, error.read()

        if not hasattr(self, "passer"):
            self.passer, self.door = serve(answer)
        return self.door

    def tearDown(self):
        self.passer.shutdown()
        self.passer.server_close()
        super().tearDown()
        self.assertEqual(set(self.seen), {"Bearer the-club"})


if __name__ == "__main__":
    unittest.main()
