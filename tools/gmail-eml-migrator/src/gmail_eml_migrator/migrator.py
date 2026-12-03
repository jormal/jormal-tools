"""Migrate local EML files into Gmail without duplicates. Default is a dry run.

Work directory layout (--workdir, required; keep it outside any repository):
  source/received/**/*.eml   mail for INBOX
  source/sent/**/*.eml       mail for SENT
  credentials.json           OAuth client (token.json is created on first login)
  state/migration.db         file index + write journal
  reports/*.csv              one report per run

  scan                                 index source/ (local only)
  stats                                local summary
  run --box received --limit 10        dry run (Gmail read-only)
  run --box sent --limit 10 --apply    writes (asks for confirmation)
  run --box sent --apply --trash-old   also trash verified old copies
  verify                               read-only check of the journal against Gmail
"""

import argparse
import contextlib
import csv
import fcntl
import hashlib
import io
import json
import os
import re
import sqlite3
import sys
import time
from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta, timezone
from email import policy
from email.parser import BytesParser
from email.utils import format_datetime, parsedate_to_datetime, parsedate_tz
from pathlib import Path

BOXES = {"received": "INBOX", "sent": "SENT"}
CARRY_SYSTEM = {"UNREAD", "STARRED", "IMPORTANT"}  # kept from old copies on re-insert
PROTECTED = {"SPAM", "DRAFT"}
SIG_HEADERS = (
    "From",
    "Sender",
    "To",
    "Cc",
    "Bcc",
    "Reply-To",
    "Subject",
    "Message-ID",
    "In-Reply-To",
)
MID_RE = re.compile(r"<[^<>\s]+@[^<>\s]+>")
DATE_TOLERANCE_MS = 1000
FP_VERSION = "2"  # bump when fingerprint() changes: forces a full re-scan
FIX_TOLERANCE = timedelta(minutes=5)
sleep = time.sleep  # tests replace this


# ---------------------------------------------------------------- local parsing


def _norm(v):
    return " ".join(str(v).split())


def fix_date(raw):
    """Repaired copy of raw for a Date header that has no usable time zone, else None.

    Keep the Date's wall-clock digits, choose the one UTC offset (15-min steps) that
    puts it within FIX_TOLERANCE of the newest Received timestamp, write that as Date
    and keep the old value in X-Original-Date. Ambiguous or no Received -> None
    (stays REVIEW).
    The original file is never modified; only the uploaded bytes.
    """
    try:
        h = BytesParser(policy=policy.compat32).parsebytes(raw, headersonly=True)
        old = h.get_all("Date") or []
        if len(old) != 1:
            return None
        old = str(old[0])
        try:
            if parsedate_to_datetime(old).tzinfo is not None:
                return None  # parseable with a zone: not ours to touch
        except Exception:
            pass
        received = None
        for r in h.get_all("Received") or []:
            try:
                received = parsedate_to_datetime(r.rsplit(";", 1)[1].strip())
            except Exception:
                continue
            if received.tzinfo:
                break
            received = None
        if received is None:
            return None
        walls = []
        m = re.fullmatch(
            r"\s*(\d{1,2})-(\d{1,2})-(\d{4}) (\d{1,2}):(\d{2}):(\d{2})\b.*", old
        )
        if m:
            a, b, y, hh, mm, ss = map(int, m.groups())
            for d, mo in {(a, b), (b, a)}:  # DD-MM or MM-DD: Received decides
                with contextlib.suppress(ValueError):
                    walls.append(datetime(y, mo, d, hh, mm, ss))
        else:
            t = parsedate_tz(old)
            if t:
                walls.append(datetime(*t[:6]))
        cands = []
        for w in walls:
            for q in range(-12 * 4, 14 * 4 + 1):
                tz = timezone(timedelta(minutes=15 * q))
                d = w.replace(tzinfo=tz)
                if abs(d - received) <= FIX_TOLERANCE:
                    cands.append(d)
        if len({c.timestamp() for c in cands}) != 1:
            return None
        new = format_datetime(cands[0])
        end = re.search(rb"\r?\n\r?\n", raw)
        head, body = (raw[: end.start()], raw[end.start() :]) if end else (raw, b"")
        nl = b"\r\n" if b"\r\n" in head else b"\n"
        pat = re.compile(rb"^Date:[^\r\n]*(?:\r?\n[ \t][^\r\n]*)*", re.I | re.M)
        if len(pat.findall(head)) != 1:
            return None
        head = pat.sub(
            lambda _: (
                b"Date: "
                + new.encode()
                + nl
                + b"X-Original-Date: "
                + old.encode("utf-8", "replace")
            ),
            head,
        )
        return head + body
    except Exception:
        return None


def fingerprint(raw):
    """Identity of a message as stored in Gmail (after fix_date). Never raises."""
    fixed = fix_date(raw)
    fp = _fingerprint(fixed or raw)
    fp["date_fixed"] = fixed is not None
    return fp


def upload_bytes(raw):
    return fix_date(raw) or raw


def _fingerprint(raw):
    """Content identity of one message. Never raises.

    sig covers key headers, the Date instant and every MIME leaf (type, filename,
    sha256 of the *decoded* payload), so transfer-encoding / CRLF / header-folding
    differences don't matter but any real content difference does.
    """
    try:
        m = BytesParser(policy=policy.default).parsebytes(raw)
        mid = _norm(m.get("Message-ID", ""))
        headers = [(k, [_norm(v) for v in m.get_all(k, [])]) for k in SIG_HEADERS]
        parts = []
        for p in m.walk():
            if p.is_multipart():
                parts.append(["multipart", p.get_content_type()])
                continue
            b = p.get_payload(decode=True) or b""
            if p.get_content_maintype() == "text" and not p.get_filename():
                b = b.replace(b"\r\n", b"\n").rstrip()
            parts.append(
                [p.get_content_type(), p.get_filename(), hashlib.sha256(b).hexdigest()]
            )
        date_raw = m.get("Date")
        date_raw = None if date_raw is None else str(date_raw)
    except Exception:
        return dict(
            mid="",
            stamp=None,
            sig="raw:" + hashlib.sha256(raw).hexdigest(),
            problem="REVIEW_PARSE_ERROR",
        )
    stamp, problem = None, None
    try:
        d = parsedate_to_datetime(date_raw) if date_raw else None
    except Exception:
        d = None
    if d is None or d.tzinfo is None or d.year < 1980 or d > datetime.now(UTC):
        problem = "REVIEW_BAD_DATE"  # never invent a date
    else:
        stamp = int(d.timestamp()) * 1000
    if not MID_RE.fullmatch(mid):
        problem = problem or "REVIEW_BAD_MESSAGE_ID"
    sig = hashlib.sha256(
        json.dumps(
            [headers, stamp if stamp is not None else date_raw, parts],
            ensure_ascii=False,
        ).encode()
    ).hexdigest()
    return dict(mid=mid, stamp=stamp, sig=sig, problem=problem)


# ---------------------------------------------------------------- state db


def open_db(path):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    db = sqlite3.connect(path)
    db.executescript("""
      CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT);
      CREATE TABLE IF NOT EXISTS files(
        path TEXT PRIMARY KEY, box TEXT, size INT, mtime_ns INT, mid TEXT,
        stamp INT, sig TEXT, problem TEXT, date_fixed INT DEFAULT 0);
      CREATE TABLE IF NOT EXISTS journal(
        sig TEXT PRIMARY KEY, state TEXT, gmail_id TEXT, history_id TEXT,
        action TEXT, detail TEXT, updated TEXT);""")
    if "date_fixed" not in {r[1] for r in db.execute("PRAGMA table_info(files)")}:
        db.execute("ALTER TABLE files ADD COLUMN date_fixed INT DEFAULT 0")
    if not db.execute(
        "SELECT name FROM sqlite_master WHERE name='inserted'"
    ).fetchone():
        # Gmail ids this tool inserted (dateHeader => right date even before search
        # indexes them). Backfill from older runs: NEW / REPAIR journal ids are ours.
        db.execute("CREATE TABLE inserted(gmail_id TEXT PRIMARY KEY)")
        db.execute(
            "INSERT OR IGNORE INTO inserted SELECT gmail_id FROM journal "
            "WHERE action IN ('NEW','REPAIR') AND gmail_id != ''"
        )
        db.commit()
    return db


def journal(db, sig):
    r = db.execute(
        "SELECT state, gmail_id, history_id FROM journal WHERE sig=?", (sig,)
    ).fetchone()
    return (
        dict(zip(("state", "gmail_id", "history_id"), r, strict=False))
        if r
        else dict(state="", gmail_id="", history_id="")
    )


def set_journal(db, sig, **kw):
    cur = journal(db, sig)
    cur.update(kw)
    db.execute(
        "INSERT OR REPLACE INTO journal VALUES(?,?,?,?,?,?,?)",
        (
            sig,
            cur["state"],
            cur["gmail_id"],
            cur["history_id"],
            kw.get("action", ""),
            kw.get("detail", ""),
            datetime.now(UTC).isoformat(),
        ),
    )
    db.commit()  # journal is the crash-safety record: commit every change


def scan(db, source):
    """Index source/{received,sent}/**/*.eml. Originals are only read.

    Unchanged files (same size and mtime) are not parsed again.
    """
    seen, parsed = set(), 0
    fresh = db.execute("SELECT v FROM meta WHERE k='fp_version'").fetchone() == (
        FP_VERSION,
    )
    for box in BOXES:
        for p in sorted((source / box).rglob("*")):
            if not p.is_file() or p.suffix.lower() != ".eml":
                continue
            key, st = str(p), p.stat()
            seen.add(key)
            if fresh and db.execute(
                "SELECT size, mtime_ns FROM files WHERE path=?", (key,)
            ).fetchone() == (st.st_size, st.st_mtime_ns):
                continue
            fp = fingerprint(p.read_bytes())
            db.execute(
                "INSERT OR REPLACE INTO files VALUES(?,?,?,?,?,?,?,?,?)",
                (
                    key,
                    box,
                    st.st_size,
                    st.st_mtime_ns,
                    fp["mid"],
                    fp["stamp"],
                    fp["sig"],
                    fp["problem"],
                    int(fp["date_fixed"]),
                ),
            )
            parsed += 1
            if parsed % 500 == 0:
                db.commit()
                print(f"  scanned {parsed} ...", flush=True)
    gone = [r[0] for r in db.execute("SELECT path FROM files") if r[0] not in seen]
    db.executemany("DELETE FROM files WHERE path=?", [(g,) for g in gone])
    db.execute("INSERT OR REPLACE INTO meta VALUES('fp_version', ?)", (FP_VERSION,))
    db.commit()
    return dict(files=len(seen), parsed=parsed, removed=len(gone))


def load_messages(db):
    """Group files by content signature -> one entry per unique message."""
    msgs = {}
    for sig, mid, stamp, problem, box, path, fixed in db.execute(
        "SELECT sig, mid, stamp, problem, box, path, date_fixed"
        " FROM files ORDER BY path"
    ):
        x = msgs.setdefault(
            sig,
            dict(
                sig=sig,
                mid=mid,
                stamp=stamp,
                problem=problem,
                boxes=set(),
                paths=[],
                date_fixed=bool(fixed),
            ),
        )
        x["boxes"].add(box)
        x["paths"].append(path)
    per_mid = Counter(x["mid"] for x in msgs.values() if x["mid"])
    for x in msgs.values():
        if not x["problem"] and per_mid[x["mid"]] > 1:
            x["problem"] = "REVIEW_LOCAL_CONFLICT"  # same Message-ID, different content
        x["box"] = "both" if len(x["boxes"]) > 1 else next(iter(x["boxes"]))
    return list(msgs.values())


# ---------------------------------------------------------------- gmail


class UncertainWriteError(Exception):
    """A write whose outcome is unknown: check Gmail before retrying."""


COST = dict(
    list=5,
    get=60,  # format=raw
    meta=20,  # format=metadata
    profile=1,
    labels=1,
    history=2,
    insert=25,
    modify=5,
    trash=20,
)  # quota units


class Gmail:
    """API client wrapper: quota pacing, read retries, write-outcome classification."""

    def __init__(
        self, service, units_per_sec=80
    ):  # per-user limit is 6000 units/min (100/s)
        self.u, self.rate, self.t = service.users(), units_per_sec, time.monotonic()

    def _call(self, kind, req, write=False):
        import httplib2
        from googleapiclient.errors import HttpError

        now = time.monotonic()
        self.t = max(self.t, now) + COST[kind] / self.rate
        if self.t - now > 1:
            sleep(self.t - now - 1)
        if not write:
            return req.execute(num_retries=6)  # client retries 429/5xx with backoff
        for attempt in range(5):
            try:
                return req.execute(num_retries=0)
            except HttpError as e:
                s = e.resp.status
                if s == 429 or (s == 403 and b"ateLimit" in (e.content or b"")):
                    sleep(5 * 2**attempt)  # rejected => not applied, safe to resend
                    continue
                if s >= 500:
                    raise UncertainWriteError(f"HTTP {s}") from e
                raise  # other 4xx: definitely not applied
            except (OSError, httplib2.HttpLib2Error) as e:
                raise UncertainWriteError(repr(e)) from e
        raise UncertainWriteError("rate limited repeatedly")

    def account(self):
        return self._call("profile", self.u.getProfile(userId="me"))["emailAddress"]

    def history_id(self):
        return self._call("profile", self.u.getProfile(userId="me"))["historyId"]

    def user_labels(self):
        return {
            x["id"]
            for x in self._call("labels", self.u.labels().list(userId="me"))["labels"]
            if x["type"] == "user"
        }

    def search(self, mid, near=None):
        """Ids with this Message-ID; with near (ms), only those dated within 2 days.

        Gmail's search/display date can differ from the API internalDate: IMAP uploads
        (e.g. Thunderbird) report the right internalDate but show/search as the upload
        day.
        """
        q = "rfc822msgid:" + mid.strip("<>")
        if near is not None:
            d = datetime.fromtimestamp(near / 1000, UTC)
            lo, hi = d - timedelta(days=2), d + timedelta(days=2)
            q += f" after:{lo:%Y/%m/%d} before:{hi:%Y/%m/%d}"
        out, page = [], None
        while True:
            r = self._call(
                "list",
                self.u.messages().list(
                    userId="me",
                    q=q,
                    includeSpamTrash=True,
                    maxResults=500,
                    pageToken=page,
                ),
            )
            out += [x["id"] for x in r.get("messages", [])]
            page = r.get("nextPageToken")
            if not page:
                return out

    def get(self, mid_):
        import base64

        from googleapiclient.errors import HttpError

        try:
            x = self._call(
                "get", self.u.messages().get(userId="me", id=mid_, format="raw")
            )
        except HttpError as e:
            if e.resp.status == 404:
                return None
            raise
        raw = base64.urlsafe_b64decode(x["raw"] + "=" * (-len(x["raw"]) % 4))
        return dict(
            id=x["id"],
            labels=set(x.get("labelIds", [])),
            internal=int(x["internalDate"]),
            raw=raw,
        )

    def insert(self, raw, labels):
        from googleapiclient.http import MediaIoBaseUpload

        media = MediaIoBaseUpload(
            io.BytesIO(raw), mimetype="message/rfc822", resumable=True
        )  # >5MB safe
        return self._call(
            "insert",
            self.u.messages().insert(
                userId="me",
                internalDateSource="dateHeader",
                body={"labelIds": sorted(labels)},
                media_body=media,
            ),
            True,
        )["id"]

    def modify(self, id_, add, remove):
        self._call(
            "modify",
            self.u.messages().modify(
                userId="me",
                id=id_,
                body={"addLabelIds": sorted(add), "removeLabelIds": sorted(remove)},
            ),
            True,
        )

    def trash(self, id_):
        self._call("trash", self.u.messages().trash(userId="me", id=id_), True)

    def added_since(self, history_id):
        """Message ids added since history_id, or None if that history expired."""
        from googleapiclient.errors import HttpError

        out, page = [], None
        try:
            while True:
                r = self._call(
                    "history",
                    self.u.history().list(
                        userId="me",
                        startHistoryId=history_id,
                        historyTypes="messageAdded",
                        pageToken=page,
                    ),
                )
                for h in r.get("history", []):
                    out += [a["message"]["id"] for a in h.get("messagesAdded", [])]
                page = r.get("nextPageToken")
                if not page:
                    return out
        except HttpError as e:
            if e.resp.status == 404:
                return None
            raise


# ---------------------------------------------------------------- decision (pure)


@dataclass
class Plan:
    action: str
    keep: str = ""
    old: list = field(default_factory=list)
    labels: set = field(default_factory=set)  # labels the kept message must end with
    detail: str = ""


def box_rules(box):
    """(label the kept copy needs, labels it must not have, labels Gmail may add).

    Gmail labels an inserted message SENT when From is the account (e.g. mail a service
    sent in the user's name). SENT can't be removed, so received mail
    tolerates it; it must still be in INBOX with the right date and content.
    """
    if box == "sent":
        return "SENT", {"INBOX"}, set()
    return "INBOX", set(), {"SENT"}


def make_plan(msg, box, hits, user_labels, prefer="", trusted=frozenset()):
    """Decide what to do for one local message given its Gmail Message-ID hits."""
    want, forbidden, tolerated = box_rules(box)
    same, trashed = [], []
    for h in hits:
        if fingerprint(h["raw"])["sig"] != msg["sig"]:
            return Plan(
                "REVIEW_GMAIL_CONFLICT",
                detail=f"same Message-ID, different content: {h['id']}",
            )
        if h["labels"] & PROTECTED:
            return Plan(
                "REVIEW_PROTECTED",
                detail=f"{h['id']} in {sorted(h['labels'] & PROTECTED)}",
            )
        (trashed if "TRASH" in h["labels"] else same).append(h)
    if not same:
        if trashed:
            return Plan(
                "REVIEW_TRASHED",
                detail="only copies are in Trash: "
                + " ".join(h["id"] for h in trashed),
            )
        return Plan("NEW", labels={want})  # new mail is inserted as read
    carry = set().union(*(h["labels"] for h in same))
    allowed = user_labels | CARRY_SYSTEM | set(BOXES.values())
    unsupported = {
        x for x in carry if x not in allowed and not x.startswith("CATEGORY_")
    }
    if unsupported:
        return Plan("REVIEW_UNSUPPORTED_LABELS", detail=str(sorted(unsupported)))
    labels = (carry - forbidden - tolerated) | {want}
    good = [
        h
        for h in same
        if abs(h["internal"] - msg["stamp"]) <= DATE_TOLERANCE_MS
        and (
            h["id"] in trusted or h.get("dated", True)
        )  # Gmail's shown date must match too
        and (box != "sent" or "SENT" in h["labels"])
    ]  # SENT can't be added later
    if not good:
        return Plan(
            "REPAIR",
            old=[h["id"] for h in same],
            labels=labels,
            detail="wrong date (API or Gmail display) or not SENT; re-insert",
        )
    keep = next((h for h in good if h["id"] == prefer), good[0])
    old = [h["id"] for h in same if h is not keep]
    fix = labels != keep["labels"] - tolerated
    return Plan(
        "FIX_LABELS" if fix else "EXISTING", keep=keep["id"], old=old, labels=labels
    )


# ---------------------------------------------------------------- execution


def find_inserted(g, history_id, sig):
    ids = g.added_since(history_id)
    if ids is None:
        raise UncertainWriteError(
            "history expired; cannot tell whether insert happened"
        )
    for i in dict.fromkeys(ids):
        h = g.get(i)
        if h and fingerprint(h["raw"])["sig"] == sig:
            return i
    return ""


def insert_once(g, db, msg, raw, labels):
    """Insert so a lost response never causes a second copy.

    Journal first; on an uncertain outcome check history before trying again.
    """
    hid = g.history_id()
    set_journal(db, msg["sig"], state="INSERTING", history_id=hid)
    for attempt in range(3):
        try:
            nid = g.insert(raw, labels)
            break
        except UncertainWriteError:
            sleep(10 * (attempt + 1))  # give history time to show a committed insert
            nid = find_inserted(g, hid, msg["sig"])
            if nid:
                break
        except Exception:
            set_journal(
                db, msg["sig"], state=""
            )  # definite rejection: nothing was inserted
            raise
    else:
        raise UncertainWriteError(
            "insert failed 3 times"
        )  # journal stays INSERTING -> recovered next run
    db.execute("INSERT OR IGNORE INTO inserted VALUES(?)", (nid,))
    set_journal(db, msg["sig"], state="INSERTED", gmail_id=nid)
    return nid


def execute(g, db, msg, box, p, raw, trash_old):
    _want, forbidden, tolerated = box_rules(box)
    if p.action in ("NEW", "REPAIR"):
        p.keep = insert_once(g, db, msg, raw, p.labels)
    h = g.get(p.keep)
    if h is None:
        raise RuntimeError(f"kept message {p.keep} not found")
    add, remove = p.labels - h["labels"], h["labels"] - p.labels - tolerated - {"SENT"}
    if "SENT" in add or "SENT" in remove:
        raise RuntimeError(
            f"SENT label not as expected on {p.keep}; old mail untouched"
        )
    if add or remove:
        g.modify(p.keep, add, remove)
        h = g.get(p.keep)
    if (
        fingerprint(h["raw"])["sig"] != msg["sig"]
        or abs(h["internal"] - msg["stamp"]) > DATE_TOLERANCE_MS
        or h["labels"] - tolerated != p.labels
    ):
        raise RuntimeError(
            f"verification failed for {p.keep} (labels {sorted(h['labels'])});"
            " old mail untouched"
        )
    set_journal(db, msg["sig"], state="VERIFIED", gmail_id=p.keep, action=p.action)
    if p.old and not trash_old:
        set_journal(
            db,
            msg["sig"],
            state="OLD_RETAINED",
            action=p.action,
            detail=" ".join(p.old),
        )
        return p.action + "_OLD_RETAINED"
    for i in p.old:
        f = g.get(i)
        if f is None or "TRASH" in f["labels"]:
            continue
        if (
            fingerprint(f["raw"])["sig"] != msg["sig"]
            or f["labels"] & PROTECTED
            or not (f["labels"] - forbidden - tolerated) <= h["labels"]
        ):
            raise RuntimeError(
                f"old copy {i} changed or has labels the kept copy lacks;"
                " cleanup stopped"
            )
        g.trash(i)
    set_journal(db, msg["sig"], state="DONE", gmail_id=p.keep, action=p.action)
    return p.action + ("_CLEANED" if p.old else "")


def migrate(
    db,
    g,
    box,
    *,
    apply=False,
    trash_old=False,
    limit=None,
    both_to_sent=False,
    recheck=False,
    report=None,
    out=print,
):
    user_labels = g.user_labels()
    trusted = {r[0] for r in db.execute("SELECT gmail_id FROM inserted")}
    picked = []
    for m in load_messages(db):
        if m["box"] == box or (
            m["box"] == "both" and (box == "sent" or not both_to_sent)
        ):
            picked.append(m)
    picked.sort(key=lambda m: m["paths"][0])
    stats, done = Counter(), 0
    w = csv.writer(report) if report else None
    if w and report.tell() == 0:
        w.writerow(
            [
                "mode",
                "box",
                "result",
                "message_id",
                "files",
                "path",
                "kept_id",
                "old_ids",
                "detail",
            ]
        )
    for n, m in enumerate(picked, 1):
        j = journal(db, m["sig"])
        result, p, detail = "", Plan(""), ""
        if recheck and j["state"] == "DONE" and j["gmail_id"] not in trusted:
            pass  # kept a copy we didn't insert: decide again (IMAP display-date issue)
        elif j["state"] == "DONE" or (j["state"] == "OLD_RETAINED" and not trash_old):
            stats["SKIP_" + j["state"]] += 1
            continue
        if m["problem"]:
            result = m["problem"]
        elif m["box"] == "both" and not both_to_sent:
            result = "REVIEW_BOTH_MAILBOXES"
        else:
            if limit and done >= limit:
                break
            done += 1
            try:
                if (
                    j["state"] == "INSERTING"
                ):  # previous run died mid-insert: find out what happened
                    nid = find_inserted(g, j["history_id"], m["sig"])
                    set_journal(
                        db,
                        m["sig"],
                        state="INSERTED" if nid else "",
                        gmail_id=nid or j["gmail_id"],
                    )
                    j = journal(db, m["sig"])
                ids = dict.fromkeys(
                    g.search(m["mid"]) + ([j["gmail_id"]] if j["gmail_id"] else [])
                )
                hits = [h for h in map(g.get, ids) if h]
                dated = set(g.search(m["mid"], near=m["stamp"])) if hits else set()
                for h in hits:
                    h["dated"] = h["id"] in dated
                p = make_plan(
                    m, box, hits, user_labels, prefer=j["gmail_id"], trusted=trusted
                )
                result, detail = (
                    p.action,
                    (p.detail + " DATE_FIXED_FROM_RECEIVED").strip()
                    if m["date_fixed"]
                    else p.detail,
                )
                if apply and not result.startswith("REVIEW"):
                    raw = upload_bytes(Path(m["paths"][0]).read_bytes())
                    if fingerprint(raw)["sig"] != m["sig"]:
                        raise RuntimeError(
                            "local file changed since scan; run scan again"
                        )
                    result = execute(g, db, m, box, p, raw, trash_old)
            except Exception as e:
                result, detail = "ERROR", f"{type(e).__name__}: {e}"
                set_journal(db, m["sig"], action="ERROR", detail=detail)
        stats[result] += 1
        if w:
            w.writerow(
                [
                    "APPLY" if apply else "DRY",
                    box,
                    result,
                    m["mid"],
                    len(m["paths"]),
                    m["paths"][0],
                    p.keep,
                    " ".join(p.old),
                    detail,
                ]
            )
            report.flush()
        out(f"[{n}/{len(picked)}] {result} {m['mid']} {detail}")
        if result == "ERROR" and apply:
            out("Stopped on error in apply mode; check the report before resuming.")
            break
    return stats


def verify(db, g, out=print):
    """Read-only check of every finished journal entry against Gmail.

    Each kept copy must exist with the right date (API and Gmail's shown date) and
    labels, and only the expected number of live copies may exist. Returns the
    number of problems.
    """
    msgs = {m["sig"]: m for m in load_messages(db)}
    ids, page = [], None
    while True:
        r = g._call(
            "list",
            g.u.messages().list(
                userId="me", maxResults=500, pageToken=page, includeSpamTrash=True
            ),
        )
        ids += [x["id"] for x in r.get("messages", [])]
        page = r.get("nextPageToken")
        if not page:
            break
    meta = {}
    for n, i in enumerate(ids, 1):
        x = g._call(
            "meta",
            g.u.messages().get(
                userId="me", id=i, format="metadata", metadataHeaders=["Message-ID"]
            ),
        )
        mid = next(
            (
                h["value"]
                for h in x["payload"].get("headers", [])
                if h["name"].lower() == "message-id"
            ),
            "",
        )
        meta[i] = dict(
            mid=_norm(mid),
            labels=set(x.get("labelIds", [])),
            internal=int(x["internalDate"]),
        )
        if n % 500 == 0:
            out(f"  fetched {n}/{len(ids)}")
    live = Counter(x["mid"] for x in meta.values() if "TRASH" not in x["labels"])
    res, bad = Counter(), 0
    for sig, state, gid, detail in db.execute(
        "SELECT sig, state, gmail_id, detail FROM journal"
    ):
        m = msgs.get(sig)
        if m is None or state not in ("DONE", "OLD_RETAINED"):
            res["SKIPPED_" + (state or "EMPTY")] += 1
            continue
        want, forbidden, _ = box_rules(
            "sent" if m["box"] in ("sent", "both") else "received"
        )
        x, p = meta.get(gid), []
        if x is None:
            p.append("missing")
        else:
            if abs(x["internal"] - m["stamp"]) > DATE_TOLERANCE_MS:
                p.append("date")
            if want not in x["labels"] or x["labels"] & forbidden:
                p.append(f"labels={sorted(x['labels'])}")
            if gid not in g.search(m["mid"], near=m["stamp"]):
                p.append("shown_date")
        expect = 1 + (len(detail.split()) if state == "OLD_RETAINED" else 0)
        if live[m["mid"]] != expect:
            p.append(f"copies={live[m['mid']]}/{expect}")
        res["OK" if not p else "BAD"] += 1
        if p:
            bad += 1
            out(f"BAD {m['mid']} {' '.join(p)}")
    trash = sum("TRASH" in x["labels"] for x in meta.values())
    out(f"Gmail messages: {len(ids)} (trash {trash})")
    out(f"Journal check: {dict(res)}")
    return bad


# ---------------------------------------------------------------- cli


def connect(cred, token):
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow
    from googleapiclient.discovery import build

    scope = ["https://www.googleapis.com/auth/gmail.modify"]
    c = (
        Credentials.from_authorized_user_file(token, scope)
        if Path(token).exists()
        else None
    )
    if not c or not c.valid:
        if c and c.expired and c.refresh_token:
            c.refresh(Request())
        else:
            c = InstalledAppFlow.from_client_secrets_file(cred, scope).run_local_server(
                port=0
            )
        fd = os.open(token, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(c.to_json())
    return Gmail(build("gmail", "v1", credentials=c, cache_discovery=False))


def main(argv=None) -> int:
    sys.stdout.reconfigure(line_buffering=True)  # progress reaches log files promptly
    a = argparse.ArgumentParser(
        prog="gmail-eml-migrator",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    a.add_argument("cmd", choices=["scan", "stats", "run", "verify"])
    a.add_argument(
        "--workdir",
        type=Path,
        required=True,
        help="holds source/, state/, reports/ and OAuth files (personal data)",
    )
    a.add_argument(
        "--source",
        type=Path,
        help="EML root with received/ and sent/ (default: WORKDIR/source)",
    )
    a.add_argument(
        "--db", type=Path, help="state database (default: WORKDIR/state/migration.db)"
    )
    a.add_argument("--box", choices=list(BOXES))
    a.add_argument("--limit", type=int)
    a.add_argument(
        "--apply", action="store_true", help="perform Gmail writes (default: dry run)"
    )
    a.add_argument(
        "--trash-old",
        action="store_true",
        help="move verified old copies to Trash (needs --apply)",
    )
    a.add_argument(
        "--both-to-sent",
        action="store_true",
        help="treat mail found in both received and sent as SENT",
    )
    a.add_argument(
        "--recheck",
        action="store_true",
        help="re-decide DONE messages whose kept copy was not inserted by this tool",
    )
    a.add_argument(
        "--report",
        type=Path,
        help="CSV report path (default: WORKDIR/reports/<time>-<box>-<mode>.csv)",
    )
    a.add_argument(
        "--credentials",
        type=Path,
        help="OAuth client file (default: WORKDIR/credentials.json)",
    )
    a.add_argument(
        "--token", type=Path, help="OAuth token file (default: WORKDIR/token.json)"
    )
    args = a.parse_args(argv)
    w = args.workdir
    args.source = args.source or w / "source"
    args.db = args.db or w / "state" / "migration.db"
    args.credentials = args.credentials or w / "credentials.json"
    args.token = args.token or w / "token.json"
    if args.trash_old and not args.apply:
        a.error("--trash-old requires --apply")
    if args.cmd == "run" and not args.box:
        a.error("run needs --box received|sent")
    if args.limit is not None and args.limit < 1:
        a.error("--limit must be positive")

    db = open_db(args.db)
    lock = open(args.db.with_suffix(".lock"), "w")  # noqa: SIM115  held until exit
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        sys.exit("another gmail-eml-migrator run is using this state db")

    if args.cmd == "scan":
        print(scan(db, args.source))
        return 0
    if args.cmd == "stats":
        msgs = load_messages(db)
        print(
            "files:",
            db.execute("SELECT COUNT(*) FROM files").fetchone()[0],
            " unique messages:",
            len(msgs),
        )
        print(
            "by box/status:",
            dict(Counter((m["box"], m["problem"] or "READY") for m in msgs)),
        )
        print("date fixed from Received:", sum(m["date_fixed"] for m in msgs))
        print(
            "journal:",
            dict(
                db.execute(
                    "SELECT state, COUNT(*) FROM journal GROUP BY state"
                ).fetchall()
            ),
        )
        return 0

    g = connect(str(args.credentials), str(args.token))
    account = g.account()
    print("Account:", account)
    bound = db.execute("SELECT v FROM meta WHERE k='account'").fetchone()
    if bound and bound[0] != account:
        sys.exit(
            f"state db belongs to {bound[0]}; refusing to run against another account"
        )
    if args.cmd == "verify":
        return 1 if verify(db, g) else 0
    if args.apply:
        if input(f"Type {account} to authorize Gmail writes: ").strip() != account:
            sys.exit("not authorized")
        if (
            args.trash_old
            and input(
                "Type TRASH to allow moving verified old copies to Trash: "
            ).strip()
            != "TRASH"
        ):
            sys.exit("not authorized")
        db.execute("INSERT OR IGNORE INTO meta VALUES('account', ?)", (account,))
        db.commit()
    mode = "apply" if args.apply else "dry"
    rp = (
        args.report
        or w / "reports" / f"{datetime.now():%Y%m%d-%H%M%S}-{args.box}-{mode}.csv"
    )
    rp.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with open(rp, "a", newline="", encoding="utf-8-sig") as f:
        stats = migrate(
            db,
            g,
            args.box,
            apply=args.apply,
            trash_old=args.trash_old,
            limit=args.limit,
            both_to_sent=args.both_to_sent,
            recheck=args.recheck,
            report=f,
        )
    print("Summary:", dict(stats))
    print("Report:", rp)
    return 1 if stats["ERROR"] else 0
