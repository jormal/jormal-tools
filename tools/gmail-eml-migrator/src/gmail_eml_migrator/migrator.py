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

import contextlib
import hashlib
import json
import re
import time
from datetime import UTC, datetime, timedelta, timezone
from email import policy
from email.parser import BytesParser
from email.utils import format_datetime, parsedate_to_datetime, parsedate_tz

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
