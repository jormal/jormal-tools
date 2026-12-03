# gmail-eml-migrator

Migrate local EML files into a Gmail account with their original dates, without
creating duplicates of mail that is already there. The default is a dry run.

## Setup

1. In Google Cloud, enable the Gmail API and create an OAuth client of type
   *Desktop app*. Download it as `credentials.json`.
2. Create a work directory **outside any repository**. It holds personal mail
   and OAuth tokens:

   ```text
   <workdir>/
   |-- credentials.json        # OAuth client (chmod 600)
   |-- token.json              # created on first login (scope: gmail.modify)
   |-- source/
   |   |-- received/**/*.eml   # inserted with INBOX
   |   `-- sent/**/*.eml       # inserted with SENT
   |-- state/migration.db      # file index + write journal (keep it: resume info)
   `-- reports/*.csv           # one report per run
   ```

Subfolders under `received/` and `sent/` are scanned recursively; their structure
is not mapped to labels.

## Usage

```bash
W=~/mail-migration
./tools.py gmail-eml-migrator scan  --workdir $W     # index source/ (local only)
./tools.py gmail-eml-migrator stats --workdir $W     # local summary
./tools.py gmail-eml-migrator run --workdir $W --box sent --both-to-sent            # dry run
./tools.py gmail-eml-migrator run --workdir $W --box sent --both-to-sent --limit 10 --apply
./tools.py gmail-eml-migrator run --workdir $W --box received --both-to-sent --apply
./tools.py gmail-eml-migrator verify --workdir $W    # read-only check against Gmail
./tools.py gmail-eml-migrator run --workdir $W --box received --both-to-sent --apply --trash-old
```

Recommended order: dry run both boxes, apply a small `--limit`, check the result in a
mail client, apply everything, `verify`, and only then `--trash-old`.

| Option | Meaning |
|---|---|
| `--apply` | Write to Gmail. Asks you to type the account address. |
| `--trash-old` | With `--apply`: move verified old copies to Trash. Asks you to type `TRASH`. |
| `--both-to-sent` | Mail found in both `received/` and `sent/` is treated as sent. Without it, it stays `REVIEW_BOTH_MAILBOXES`. |
| `--recheck` | Decide again for finished messages whose kept Gmail copy was not inserted by this tool. |
| `--limit N` | Process at most N messages. |
| `--source`, `--db`, `--report`, `--credentials`, `--token` | Override paths under `--workdir`. |

Pass the same `--both-to-sent` choice to every run.

## How it decides

- Identity is the Message-ID plus a content signature: key headers, the Date
  instant, and each MIME part's type, filename and sha256 of the decoded payload.
  Transfer encoding and line endings do not matter.
- Gmail is searched by Message-ID, including Spam and Trash. Results per message:
  - `NEW`: not in Gmail. Inserted as read with `internalDateSource=dateHeader`.
  - `EXISTING`: already present with the right date, content and mailbox.
  - `FIX_LABELS`: present and correct except for labels, which are fixed in place.
  - `REPAIR`: present with a wrong date, or sent mail without `SENT`. The message is
    inserted again and checked. Labels such as UNREAD, STARRED and user labels are
    carried over.
  - Suffix `_OLD_RETAINED` or `_CLEANED`: whether the old copies were kept or
    moved to Trash.
  - `REVIEW_*`: left alone for a person to decide. Reasons: bad date, bad
    Message-ID, parse error, conflicting content, mail in both boxes, a copy that
    is only in Trash, Spam or Draft, or unsupported labels.
- A `Date` without a usable time zone is repaired only in the uploaded copy, and
  only when exactly one offset matches the newest `Received` header within
  5 minutes. The original value is kept in `X-Original-Date`.

## Safety

- Original EML files are only read. Nothing is ever permanently deleted.
- Old copies are trashed only after the new copy's content, date and labels
  are verified.
- Every write is journaled in SQLite. If a write's outcome is uncertain (5xx or a
  network error), the Gmail history is checked before retrying, so a lost response
  never creates a second copy. An interrupted run resumes where it stopped.
- `--apply` stops at the first error.
- The state database is bound to the first account it wrote to.
- Requests are paced to stay under the 6,000 units/minute per-user quota.

## Gmail behaviours worth knowing

- Mail uploaded over IMAP (e.g. by Thunderbird) can report the right
  `internalDate` through the API while Gmail displays and searches it under the
  upload day. A copy only counts as correctly dated when a search limited to
  ±2 days of its Date also finds it. Use `--recheck` to repair such copies left
  by an earlier run.
- Gmail adds `SENT` by itself to inserted mail whose From is the account. Received
  mail tolerates that label. It cannot be removed.
- Gmail replaces a malformed `Message-ID` (no angle brackets or no `@domain`) with
  its own `<…@mail.gmail.com>` value on insert, and adds a `Received` header. Such
  mail can no longer be found by its original Message-ID, so this tool leaves it
  as `REVIEW_BAD_MESSAGE_ID`. To migrate it by hand, first search Gmail by sender
  and date, insert it once, and compare content without the `Message-ID` header.
  Never re-run that by-hand insert: it cannot detect the existing copy.
