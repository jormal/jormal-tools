"""Unit and fake-Gmail tests for the migrator."""

import io
import tempfile
import unittest
from email.message import EmailMessage
from email.utils import parsedate_to_datetime
from pathlib import Path

from gmail_eml_migrator import migrator

migrator.sleep = lambda s: None
DATE = "Tue, 05 May 2020 10:00:00 +0900"
STAMP = int(parsedate_to_datetime(DATE).timestamp()) * 1000


def eml(mid="<a1@x.com>", body="hello", date=DATE, attach=None, cte=None):
    m = EmailMessage()
    m["From"] = "a@x.com"
    m["To"] = "b@y.com"
    m["Subject"] = "제목"
    if date:
        # placeholder: EmailMessage blanks unparseable dates, so bytes are patched below
        m["Date"] = DATE
    if mid:
        m["Message-ID"] = mid
    m.set_content(body, cte=cte) if cte else m.set_content(body)
    if attach:
        m.add_attachment(
            attach, maintype="application", subtype="pdf", filename="f.pdf"
        )
    raw = bytes(m)
    return (
        raw.replace(b"Date: " + DATE.encode(), b"Date: " + date.encode(), 1)
        if date
        else raw
    )


class FakeGmail:
    """In-memory Gmail: dateHeader inserts, Message-ID search, history."""

    def __init__(self):
        self.msgs, self.history, self.writes, self.n = {}, [], [], 0
        self.fail_insert = []  # queue of 'after' (commit then lose response) / 'before'
        self.drop_labels = set()  # labels the server silently ignores on insert
        self.auto_sent = (
            set()
        )  # Message-IDs Gmail labels SENT by itself (From == account)
        self.unindexed = set()  # ids not yet visible to date-bounded search (index lag)

    def put(self, raw, labels, internal, shown=None):
        """shown: date Gmail displays/searches by (IMAP uploads: upload day)."""
        self.n += 1
        i = f"g{self.n}"
        self.msgs[i] = dict(
            id=i,
            raw=raw,
            labels=set(labels),
            internal=internal,
            shown=internal if shown is None else shown,
        )
        self.history.append(i)
        return i

    def account(self):
        return "me@example.com"

    def history_id(self):
        return len(self.history)

    def user_labels(self):
        return {"Label_1"}

    def added_since(self, h):
        return self.history[int(h) :]

    def search(self, mid, near=None):
        return [
            i
            for i, x in self.msgs.items()
            if migrator.fingerprint(x["raw"])["mid"] == mid
            and (
                near is None
                or (abs(x["shown"] - near) < 2 * 86400000 and i not in self.unindexed)
            )
        ]

    def get(self, i):
        x = self.msgs.get(i)
        return dict(x, labels=set(x["labels"])) if x else None

    def shift_shown(self, i, ms):
        self.msgs[i]["shown"] = ms

    def insert(self, raw, labels):
        self.writes.append(("insert", sorted(labels)))
        mode = self.fail_insert.pop(0) if self.fail_insert else None
        if mode == "before":
            raise migrator.UncertainWriteError("timeout")
        extra = (
            {"SENT"} if migrator.fingerprint(raw)["mid"] in self.auto_sent else set()
        )
        i = self.put(
            raw,
            (set(labels) - self.drop_labels) | extra,
            migrator.fingerprint(raw)["stamp"],
        )
        if mode == "after":
            raise migrator.UncertainWriteError("response lost")
        return i

    def modify(self, i, add, remove):
        self.writes.append(("modify", i, sorted(add), sorted(remove)))
        self.msgs[i]["labels"] = (self.msgs[i]["labels"] | add) - remove

    def trash(self, i):
        self.writes.append(("trash", i))
        self.msgs[i]["labels"] = (self.msgs[i]["labels"] | {"TRASH"}) - {"INBOX"}


class Fingerprint(unittest.TestCase):
    def test_encoding_and_line_endings_do_not_change_identity(self):
        a = eml(body="한글 본문\n" * 20, cte="base64")
        b = eml(body="한글 본문\n" * 20, cte="quoted-printable")
        self.assertEqual(migrator.fingerprint(a)["sig"], migrator.fingerprint(b)["sig"])
        self.assertEqual(
            migrator.fingerprint(a)["sig"],
            migrator.fingerprint(a.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))[
                "sig"
            ],
        )

    def test_content_and_attachment_differences_change_identity(self):
        base = migrator.fingerprint(eml(attach=b"1"))["sig"]
        self.assertNotEqual(base, migrator.fingerprint(eml(attach=b"2"))["sig"])
        self.assertNotEqual(
            base, migrator.fingerprint(eml(body="other", attach=b"1"))["sig"]
        )

    def test_problems(self):
        self.assertEqual(
            migrator.fingerprint(eml(date="05-05-2020 10:00:00 +0900 (GMT)"))[
                "problem"
            ],
            "REVIEW_BAD_DATE",
        )
        self.assertEqual(
            migrator.fingerprint(eml(date=None))["problem"], "REVIEW_BAD_DATE"
        )
        self.assertEqual(
            migrator.fingerprint(eml(date="Tue, 05 May 2020 10:00:00 -0000"))[
                "problem"
            ],
            "REVIEW_BAD_DATE",
        )
        self.assertEqual(
            migrator.fingerprint(eml(mid=None))["problem"], "REVIEW_BAD_MESSAGE_ID"
        )
        fp = migrator.fingerprint(eml())
        self.assertIsNone(fp["problem"])
        self.assertEqual(fp["stamp"], STAMP)


def with_received(raw, received):
    return b"Received: from mx by mx.google.com; " + received.encode() + b"\r\n" + raw


# Real-data shape: wall clock is KST but labelled -0800; Received is 17:06:09 UTC.
KST_BAD = with_received(
    eml("<k@example.ac.kr>", date="05-05-2020 02:06:06 -0800 (GMT)"),
    "Mon, 4 May 2020 10:06:09 -0700",
)
KST_STAMP = (
    int(parsedate_to_datetime("Tue, 05 May 2020 02:06:06 +0900").timestamp()) * 1000
)


class DateFix(unittest.TestCase):
    def test_kst_mislabelled_is_fixed_from_received(self):
        fp = migrator.fingerprint(KST_BAD)
        self.assertEqual(
            (fp["problem"], fp["stamp"], fp["date_fixed"]), (None, KST_STAMP, True)
        )
        up = migrator.upload_bytes(KST_BAD)
        self.assertIn(b"Date: Tue, 05 May 2020 02:06:06 +0900", up)
        self.assertIn(b"X-Original-Date: 05-05-2020 02:06:06 -0800 (GMT)", up)
        self.assertEqual(
            up.split(b"\n\n", 1)[1], KST_BAD.split(b"\n\n", 1)[1]
        )  # body byte-identical
        self.assertEqual(
            migrator.fingerprint(up)["sig"], fp["sig"]
        )  # stored copy == local identity
        self.assertFalse(migrator.fingerprint(up)["date_fixed"])

    def test_unknown_zone_minus_0000(self):
        raw = with_received(
            eml(date="Sat, 01 Apr 2023 12:35:43 -0000"),
            "Sat, 1 Apr 2023 12:35:50 +0000",
        )
        fp = migrator.fingerprint(raw)
        self.assertEqual(
            fp["stamp"],
            int(parsedate_to_datetime("Sat, 01 Apr 2023 12:35:43 +0000").timestamp())
            * 1000,
        )

    def test_not_fixed_without_received_or_when_no_offset_fits(self):
        self.assertEqual(
            migrator.fingerprint(eml(date="05-05-2020 02:06:06 -0800 (GMT)"))[
                "problem"
            ],
            "REVIEW_BAD_DATE",
        )
        far = with_received(
            eml(date="05-05-2020 02:06:06 -0800 (GMT)"),
            "Mon, 4 May 2020 10:13:30 -0700",
        )  # 7.5 min off
        self.assertEqual(migrator.fingerprint(far)["problem"], "REVIEW_BAD_DATE")

    def test_valid_date_never_rewritten(self):
        raw = with_received(
            eml(), "Mon, 4 May 2020 10:06:09 -0700"
        )  # Received disagrees, Date is valid
        self.assertIsNone(migrator.fix_date(raw))
        self.assertEqual(migrator.upload_bytes(raw), raw)

    def test_gmail_copy_with_original_bytes_matches_and_is_repaired(self):
        msg = migrator.fingerprint(KST_BAD)
        hit = dict(
            id="g1", labels={"INBOX"}, internal=123, raw=KST_BAD
        )  # e.g. uploaded earlier as-is
        self.assertEqual(
            migrator.make_plan(msg, "received", [hit], set()).action, "REPAIR"
        )


class PlanTests(unittest.TestCase):
    raw = eml()
    msg = dict(migrator.fingerprint(raw))  # noqa: RUF012  read-only fixture

    def hit(self, i, labels, internal=STAMP, raw=None):
        return dict(id=i, labels=set(labels), internal=internal, raw=raw or self.raw)

    def plan(self, box, hits):
        return migrator.make_plan(self.msg, box, hits, {"Label_1"})

    def test_new_is_inserted_read(self):
        p = self.plan("received", [])
        self.assertEqual((p.action, p.labels), ("NEW", {"INBOX"}))

    def test_existing(self):
        self.assertEqual(
            self.plan("received", [self.hit("g1", {"INBOX"})]).action, "EXISTING"
        )

    def test_wrong_date_repairs_and_carries_labels(self):
        p = self.plan(
            "received",
            [
                self.hit(
                    "g1",
                    {"INBOX", "UNREAD", "STARRED", "Label_1", "CATEGORY_UPDATES"},
                    internal=1,
                )
            ],
        )
        self.assertEqual(p.action, "REPAIR")
        self.assertEqual(
            p.labels, {"INBOX", "UNREAD", "STARRED", "Label_1", "CATEGORY_UPDATES"}
        )
        self.assertEqual(p.old, ["g1"])

    def test_sent_mail_in_inbox_is_reinserted_as_sent(self):
        p = self.plan("sent", [self.hit("g1", {"INBOX"})])
        self.assertEqual((p.action, p.labels), ("REPAIR", {"SENT"}))

    def test_archived_received_gets_inbox_label(self):
        p = self.plan("received", [self.hit("g1", set())])
        self.assertEqual((p.action, p.keep, p.labels), ("FIX_LABELS", "g1", {"INBOX"}))

    def test_received_tolerates_gmail_added_sent(self):
        self.assertEqual(
            self.plan("received", [self.hit("g1", {"INBOX", "SENT"})]).action,
            "EXISTING",
        )
        p = self.plan("received", [self.hit("g1", {"SENT"})])  # in Gmail only as SENT
        self.assertEqual((p.action, p.labels), ("FIX_LABELS", {"INBOX"}))

    def test_gmail_shown_date_must_match_unless_we_inserted_it(self):
        h = self.hit("g1", {"INBOX"})
        h["dated"] = False  # API date right, Gmail shows upload day
        self.assertEqual(
            migrator.make_plan(self.msg, "received", [h], set()).action, "REPAIR"
        )
        self.assertEqual(
            migrator.make_plan(self.msg, "received", [h], set(), trusted={"g1"}).action,
            "EXISTING",
        )

    def test_duplicates_keep_one_and_mark_rest_old(self):
        p = self.plan(
            "received",
            [self.hit("g1", {"INBOX"}), self.hit("g2", {"INBOX"}, internal=5)],
        )
        self.assertEqual((p.action, p.keep, p.old), ("EXISTING", "g1", ["g2"]))

    def test_reviews(self):
        self.assertEqual(
            self.plan(
                "received", [self.hit("g1", {"INBOX"}, raw=eml(body="x"))]
            ).action,
            "REVIEW_GMAIL_CONFLICT",
        )
        self.assertEqual(
            self.plan("received", [self.hit("g1", {"SPAM"})]).action, "REVIEW_PROTECTED"
        )
        self.assertEqual(
            self.plan("received", [self.hit("g1", {"TRASH"})]).action, "REVIEW_TRASHED"
        )
        self.assertEqual(
            self.plan("received", [self.hit("g1", {"CHAT"})]).action,
            "REVIEW_UNSUPPORTED_LABELS",
        )


class EndToEnd(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = Path(self.tmp.name) / "target"
        self.files = {
            "received/A/1.eml": eml("<r1@x>"),
            "received/B/1.eml": eml("<r1@x>"),  # byte-identical copy in another folder
            "received/A/2.eml": eml("<r2@x>", body="two"),
            "received/A/bad.eml": eml("<r3@x>", date="05-05-2020 10:00:00 +0900 (GMT)"),
            "received/A/c1.eml": eml(
                "<c@x>", body="v1"
            ),  # same Message-ID, different content
            "received/A/c2.eml": eml("<c@x>", body="v2"),
            "received/A/both.eml": eml("<s1@x>", body="sent"),
            "sent/S/both.eml": eml("<s1@x>", body="sent"),
            "sent/S/s2.eml": eml("<s2@x>", body="sent2"),
            "received/A/kst.eml": KST_BAD,
        }
        for k, v in self.files.items():
            (t / k).parent.mkdir(parents=True, exist_ok=True)
            (t / k).write_bytes(v)
        self.target = t
        self.db = migrator.open_db(Path(self.tmp.name) / "state" / "m.db")
        self.g = FakeGmail()

    def tearDown(self):
        self.db.close()
        self.tmp.cleanup()

    def run_box(self, box, **kw):
        migrator.scan(self.db, self.target)
        return migrator.migrate(
            self.db, self.g, box, report=io.StringIO(), out=lambda s: None, **kw
        )

    def test_scan_groups_and_is_incremental(self):
        self.assertEqual(migrator.scan(self.db, self.target)["parsed"], 10)
        self.assertEqual(migrator.scan(self.db, self.target)["parsed"], 0)
        msgs = {m["mid"] + m["box"]: m for m in migrator.load_messages(self.db)}
        self.assertEqual(len(msgs["<r1@x>received"]["paths"]), 2)
        self.assertEqual(msgs["<s1@x>both"]["problem"], None)
        self.assertEqual(msgs["<r3@x>received"]["problem"], "REVIEW_BAD_DATE")
        self.assertEqual(
            sum(
                1
                for m in migrator.load_messages(self.db)
                if m["problem"] == "REVIEW_LOCAL_CONFLICT"
            ),
            2,
        )

    def test_dry_run_writes_nothing(self):
        s = self.run_box("received")
        self.assertEqual(self.g.writes, [])
        self.assertEqual(s["NEW"], 3)
        self.assertEqual(s["REVIEW_BAD_DATE"], 1)
        self.assertEqual(s["REVIEW_LOCAL_CONFLICT"], 2)
        self.assertEqual(s["REVIEW_BOTH_MAILBOXES"], 1)

    def test_apply_inserts_once_with_correct_date_and_is_idempotent(self):
        s = self.run_box("received", apply=True)
        self.assertEqual(s["NEW"], 3)
        self.assertEqual(len(self.g.msgs), 3)
        for x in self.g.msgs.values():
            self.assertEqual(x["labels"], {"INBOX"})
            want = (
                KST_STAMP if b"X-Original-Date" in x["raw"] else STAMP
            )  # fixed copy carries the repaired date
            self.assertEqual(x["internal"], want)
        s = self.run_box("received", apply=True)
        self.assertEqual(len(self.g.msgs), 3)
        self.assertEqual(s["SKIP_DONE"], 3)

    def test_limit(self):
        self.run_box("received", apply=True, limit=1)
        self.assertEqual(len(self.g.msgs), 1)

    def test_originals_untouched(self):
        self.run_box("received", apply=True)
        for k, v in self.files.items():
            self.assertEqual((self.target / k).read_bytes(), v)

    def test_both_to_sent(self):
        s = self.run_box("sent", apply=True, both_to_sent=True)
        self.assertEqual(s["NEW"], 2)
        self.assertTrue(all(x["labels"] == {"SENT"} for x in self.g.msgs.values()))
        self.assertEqual(
            self.run_box("received", both_to_sent=True)["REVIEW_BOTH_MAILBOXES"], 0
        )

    def test_repair_keeps_old_without_trash_flag_then_cleans(self):
        old = self.g.put(
            eml("<r2@x>", body="two"), {"INBOX", "UNREAD", "Label_1"}, internal=1
        )  # Thunderbird upload
        s = self.run_box("received", apply=True)
        self.assertEqual(s["REPAIR_OLD_RETAINED"], 1)
        self.assertNotIn("TRASH", self.g.msgs[old]["labels"])
        new = next(
            i
            for i, x in self.g.msgs.items()
            if i != old and migrator.fingerprint(x["raw"])["mid"] == "<r2@x>"
        )
        self.assertEqual(self.g.msgs[new]["labels"], {"INBOX", "UNREAD", "Label_1"})
        self.assertEqual(self.g.msgs[new]["internal"], STAMP)
        s = self.run_box("received", apply=True, trash_old=True)
        self.assertEqual(s["EXISTING_CLEANED"], 1)
        self.assertIn("TRASH", self.g.msgs[old]["labels"])
        self.assertEqual(
            sum(1 for w in self.g.writes if w[0] == "insert"), 3
        )  # r1 + r2 + kst, no re-insert

    def test_sent_in_inbox_moved_to_sent(self):
        old = self.g.put(eml("<s2@x>", body="sent2"), {"INBOX"}, internal=STAMP)
        self.run_box("sent", apply=True, trash_old=True)
        new = next(i for i in self.g.msgs if i != old)
        self.assertEqual(self.g.msgs[new]["labels"], {"SENT"})
        self.assertIn("TRASH", self.g.msgs[old]["labels"])

    def test_lost_insert_response_does_not_duplicate(self):
        self.g.fail_insert = ["after"]
        self.run_box("received", apply=True, limit=1)
        self.assertEqual(len(self.g.msgs), 1)
        self.assertEqual(
            migrator.journal(
                self.db, next(iter(self.db.execute("SELECT sig FROM journal")))[0]
            )["state"],
            "DONE",
        )

    def test_insert_not_committed_is_retried(self):
        self.g.fail_insert = ["before"]
        self.run_box("received", apply=True, limit=1)
        self.assertEqual(len(self.g.msgs), 1)

    def test_crash_mid_insert_is_recovered_next_run(self):
        migrator.scan(self.db, self.target)
        m = next(x for x in migrator.load_messages(self.db) if x["mid"] == "<r2@x>")
        migrator.set_journal(self.db, m["sig"], state="INSERTING", history_id="0")
        self.g.put(
            eml("<r2@x>", body="two"), {"INBOX"}, STAMP
        )  # the insert did land before the crash
        self.run_box("received", apply=True)
        self.assertEqual(
            sum(
                1
                for x in self.g.msgs.values()
                if migrator.fingerprint(x["raw"])["mid"] == "<r2@x>"
            ),
            1,
        )

    def test_failed_verification_leaves_old_mail_and_stops(self):
        old = self.g.put(eml("<s2@x>", body="sent2"), {"INBOX"}, internal=1)
        self.g.drop_labels = {"SENT"}
        s = self.run_box("sent", apply=True, trash_old=True)
        self.assertEqual(s["ERROR"], 1)
        self.assertNotIn("TRASH", self.g.msgs[old]["labels"])
        self.assertFalse(any(w[0] == "trash" for w in self.g.writes))

    def test_received_insert_auto_labelled_sent_passes(self):
        self.g.auto_sent = {"<r2@x>"}
        s = self.run_box("received", apply=True)
        self.assertEqual(s["ERROR"], 0)
        x = next(
            x
            for x in self.g.msgs.values()
            if migrator.fingerprint(x["raw"])["mid"] == "<r2@x>"
        )
        self.assertEqual(x["labels"], {"INBOX", "SENT"})
        self.assertEqual(self.run_box("received", apply=True)["SKIP_DONE"], 3)

    UPLOAD_DAY = 1764547200000  # 2025-12-01, the IMAP upload day Gmail shows

    def test_thunderbird_copy_with_wrong_shown_date_is_repaired(self):
        old = self.g.put(
            eml("<r2@x>", body="two"), {"INBOX"}, internal=STAMP, shown=self.UPLOAD_DAY
        )
        s = self.run_box("received", apply=True, trash_old=True)
        self.assertEqual(s["REPAIR_CLEANED"], 1)
        self.assertIn("TRASH", self.g.msgs[old]["labels"])

    def test_recheck_fixes_copies_accepted_before_and_never_reinserts_ours(self):
        old = self.g.put(
            eml("<r2@x>", body="two"), {"INBOX"}, internal=STAMP
        )  # looked fine at first
        self.run_box("received", apply=True)
        self.g.shift_shown(old, self.UPLOAD_DAY)  # ... but Gmail shows Dec 1
        self.assertEqual(
            self.run_box("received", apply=True)["SKIP_DONE"], 3
        )  # without --recheck: skipped
        self.g.unindexed = set(
            self.g.msgs
        )  # worst case: our own copies not searchable by date yet
        s = self.run_box("received", apply=True, recheck=True)
        self.assertEqual(s["REPAIR_OLD_RETAINED"], 1)
        self.assertEqual(
            s["SKIP_DONE"], 2
        )  # r1, kst were inserted by us: trusted, not re-decided
        s = self.run_box("received", apply=True, recheck=True, trash_old=True)
        self.assertEqual(
            s["EXISTING_CLEANED"], 1
        )  # new copy trusted despite index lag -> no 2nd insert
        self.assertIn("TRASH", self.g.msgs[old]["labels"])
        self.assertEqual(sum(1 for w in self.g.writes if w[0] == "insert"), 3)

    def test_unrelated_mail_never_touched(self):
        other = self.g.put(
            eml("<zzz@x>", body="unrelated"), {"INBOX", "UNREAD"}, internal=1
        )
        self.run_box("received", apply=True, trash_old=True)
        self.assertFalse(any(other in w for w in self.g.writes))


class WriteErrorClassification(unittest.TestCase):
    """Gmail._call: resend 429, 5xx/network are uncertain, other 4xx propagate."""

    class Req:
        def __init__(self, errors):
            self.errors, self.calls = list(errors), 0

        def execute(self, num_retries):
            self.calls += 1
            if self.errors:
                raise self.errors.pop(0)
            return {"id": "ok"}

    def setUp(self):
        import httplib2
        from googleapiclient.errors import HttpError

        self.err = lambda s: HttpError(httplib2.Response({"status": s}), b"")
        self.g = migrator.Gmail.__new__(migrator.Gmail)
        self.g.rate, self.g.t = 1e9, 0

    def test_429_is_resent(self):
        r = self.Req([self.err(429)])
        self.assertEqual(self.g._call("insert", r, True), {"id": "ok"})
        self.assertEqual(r.calls, 2)

    def test_5xx_and_network_are_uncertain(self):
        for e in (self.err(503), TimeoutError()):
            with self.assertRaises(migrator.UncertainWriteError):
                self.g._call("insert", self.Req([e]), True)

    def test_400_propagates(self):
        from googleapiclient.errors import HttpError

        with self.assertRaises(HttpError):
            self.g._call("insert", self.Req([self.err(400)]), True)


if __name__ == "__main__":
    unittest.main()
