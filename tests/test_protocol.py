"""Each request a clock makes, and each answer. The lines come from the protocol's document and from other servers."""
import sys
import unittest
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "src"))

import zkadms as z  # noqa: E402


def said(method, path, query, body=""):
    return z.read(method, path, {"SN": "CLOCK1", **query}, body.encode())


class Reading(unittest.TestCase):
    def test_hello(self):
        self.assertEqual(said("GET", "/iclock/cdata", {"options": "all", "pushver": "2.4.1"}), z.Hello("CLOCK1", "2.4.1"))

    def test_paths_of_other_firmwares(self):
        for path in ("/iclock/cdata.aspx", "/ICLOCK/cdata", "/clocks/iclock/cdata/"):
            self.assertIsInstance(said("GET", path, {"options": "all"}), z.Hello, path)

    def test_not_a_clock(self):
        for path, query in (("/login", {"SN": "A"}), ("/iclock/cdata", {}), ("/iclock/cdata", {"SN": "a b"}),
                            ("/iclock/cdata", {"SN": "x" * 65}), ("/iclock/cdata", {"SN": "A\nC:1:REBOOT"})):
            with self.assertRaises(z.NotUnderstood):
                z.read("GET", path, query)

    def test_punches(self):
        got = said("POST", "/iclock/cdata", {"table": "ATTLOG", "Stamp": "9"},
                   "982\t2008-02-25 12:08:21\t1\t0\r\n00983\t2008-02-25 18:01:09\t255\t15\t7\t0\t0\r\n")
        self.assertEqual(got.stamp, "9")
        self.assertEqual(got.items, (z.Punch("982", datetime(2008, 2, 25, 12, 8, 21), 1, 0),
                                     z.Punch("00983", datetime(2008, 2, 25, 18, 1, 9), 255, 15, "7")))
        self.assertEqual(got.unread, ())

    def test_what_cannot_be_read_is_handed_over(self):
        got = said("POST", "/iclock/cdata", {"table": "ATTLOG"}, "7\tlater\t0\t1\n\t2026-01-01 08:00:00\n8\n")
        self.assertEqual((got.items, len(got.unread)), ((), 3))

    def test_first_clocks_do_not_name_the_table(self):
        self.assertIsInstance(said("POST", "/iclock/cdata", {"Stamp": "1"}, "1\t2026-01-01 08:00:00"), z.Punches)
        self.assertIsInstance(said("POST", "/iclock/cdata", {"OpStamp": "1"}, "USER PIN=1"), z.Changes)

    def test_people_and_fingerprints(self):
        got = said("POST", "/iclock/cdata", {"table": "OPERLOG", "OpStamp": "3"},
                   "OPLOG 4\t0\t2026-01-01 08:00:00\t0\t0\t0\t0\r\n"
                   "USER PIN=982\tName=Ana María\tPri=14\tPasswd=9822\tCard=[09E4812202]\tGrp=1\tTZ=\r\n"
                   "FP PIN=982\tFID=6\tSize=8\tValid=1\tTMP=QUJDRA==\r\n"
                   "NEW THING=1\r\n")
        self.assertEqual(got.users, (z.User("982", "Ana María", 14, "[09E4812202]", "1", "9822"),))
        self.assertEqual(got.templates, (z.Template("FP", "982", 6, 1, "QUJDRA=="),))
        self.assertEqual((len(got.log), got.unread), (1, ("NEW THING=1",)))

    def test_secrets_stay_out_of_the_logs(self):
        shown = repr(said("POST", "/iclock/cdata", {"table": "OPERLOG"},
                          "USER PIN=1\tPasswd=9822\nFP PIN=1\tFID=1\tTMP=QUJD\nFP PIN=1\tTMP=REVG\n"))
        for secret in ("9822", "QUJD", "REVG"):
            self.assertNotIn(secret, shown)

    def test_people_it_was_asked_for(self):
        got = said("POST", "/iclock/cdata", {"table": "USERINFO"}, "PIN=1\tName=Ana\tPrivilege=0\tCard=\tPassword=\n")
        self.assertEqual(got.users, (z.User("1", "Ana", 0),))

    def test_what_it_was_asked_for_can_come_to_another_path(self):
        for mark in (" ", "\t"):
            got = said("POST", "/iclock/querydata", {"type": "fingertmp", "cmdid": "4"},
                       f"USER{mark}PIN=1\tName=Ana\nFP{mark}PIN=1\tFID=6\tSize=8\tValid=1\tTMP=QUJDRA==\n")
            self.assertEqual((got.users, got.templates, got.unread),
                             ((z.User("1", "Ana"),), (z.Template("FP", "1", 6, 1, "QUJDRA=="),), ()))
        self.assertEqual(said("POST", "/iclock/querydata", {"type": "options"}, "~ZKFPVersion=10").values,
                         {"ZKFPVersion": "10"})

    def test_about_itself(self):
        self.assertEqual(said("POST", "/iclock/registry", {}, "~DeviceName=X1,UserCount=30").values,
                         {"DeviceName": "X1", "UserCount": "30"})
        self.assertEqual(said("POST", "/iclock/cdata", {"table": "options"}, "FWVersion=2\nFPCount=4").values,
                         {"FWVersion": "2", "FPCount": "4"})

    def test_results(self):
        got = said("POST", "/iclock/devicecmd", {}, "ID=1&Return=0&CMD=DATA\nID=2&Return=-1002&CMD=DATA\n")
        self.assertEqual([(r.id, r.code, r.ok) for r in got.items], [(1, 0, True), (2, -1002, False)])

    def test_a_result_over_several_lines(self):
        got = said("POST", "/iclock/devicecmd", {}, "ID=32\nReturn=0\nCMD=Shell\nContent=a=1&b\nReturn=9\n")
        self.assertEqual(got.items, (z.Result(32, 0, "Shell", "a=1&b\nReturn=9"),))

    def test_what_a_clock_says_about_itself(self):
        got = said("POST", "/iclock/devicecmd", {},
                   "ID=3&Return=0&CMD=INFO\n~DeviceName=X1\nFWVersion=Ver 8 & more\nUserCount=5\nID=4&Return=0&CMD=DATA\n")
        self.assertEqual([r.id for r in got.items], [3, 4])
        self.assertEqual(got.items[0].values, {"DeviceName": "X1", "FWVersion": "Ver 8 & more", "UserCount": "5"})
        got = said("GET", "/iclock/getrequest", {"INFO": "Ver 6.39 Apr 28 2008,2,1,0,192.168.1.201"})
        self.assertEqual(got.info, {"FWVersion": "Ver 6.39 Apr 28 2008", "UserCount": "2", "FPCount": "1",
                                    "TransactionCount": "0", "IPAddress": "192.168.1.201"})

    def test_the_rest(self):
        self.assertEqual(said("GET", "/iclock/getrequest", {}), z.Poll("CLOCK1"))
        self.assertEqual(said("GET", "/iclock/ping", {}), z.Ping("CLOCK1"))
        self.assertEqual(said("POST", "/iclock/cdata", {"table": "ATTPHOTO"}, "x").what, "ATTPHOTO")


class Answering(unittest.TestCase):
    def test_settings(self):
        body = z.settings("CLOCK1", z.Settings(punch_stamp="77", time_zone=-6)).body
        self.assertTrue(body.startswith("GET OPTION FROM: CLOCK1\n"))
        for line in ("Stamp=77", "ATTLOGStamp=77", "Realtime=1", "Delay=10", "TimeZone=-6"):
            self.assertIn(f"\n{line}\n", body)

    def test_yes_and_no(self):
        self.assertEqual((z.accepted().body, z.accepted(3).body, z.refused().status), ("OK", "OK: 3", 503))
        with self.assertRaises(ValueError):
            z.refused(200)

    def test_commands(self):
        self.assertEqual(z.commands([]).body, "OK")
        self.assertEqual(z.commands([(7, z.set_user("1", "Ana")), (8, z.check())]).body,
                         "C:7:DATA UPDATE USERINFO PIN=1\tName=Ana\tPri=0\tCard=\nC:8:CHECK\n")

    def test_a_finger(self):
        self.assertEqual(z.enroll_fingerprint("1", 6), "ENROLL_FP PIN=1\tFID=6\tRETRY=3\tOVERWRITE=1")
        self.assertEqual(z.ask_fingerprints("1"), "DATA QUERY FINGERTMP PIN=1")
        with self.assertRaises(z.CommandError):
            z.enroll_fingerprint("1", 10)

    def test_a_face(self):
        self.assertEqual(z.set_face("1", 11, "QUJD"), "DATA UPDATE FACE PIN=1\tFID=11\tSize=4\tValid=1\tTMP=QUJD")

    def test_a_name_cannot_carry_another_command(self):
        for name in ("Ana\nC:9:REBOOT", "Ana\tPri=14"):
            with self.assertRaises(z.CommandError):
                z.set_user("1", name)
        with self.assertRaises(z.CommandError):
            z.commands([(1, "INFO\nC:2:REBOOT")])


if __name__ == "__main__":
    unittest.main()
