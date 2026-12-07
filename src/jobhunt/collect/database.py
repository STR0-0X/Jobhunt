"""SQLite storage for postings, duplicates and metadata."""

import os
import re
import sqlite3
from datetime import datetime, timezone

from jobhunt import paths
from jobhunt.collect import cooldowns
from jobhunt.models import Job

# ---------------------------------------------------------------- storage

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    uid         TEXT PRIMARY KEY,
    source      TEXT NOT NULL,
    title       TEXT NOT NULL,
    company     TEXT,
    location    TEXT,
    url         TEXT,
    posted_at   TEXT,
    salary      TEXT,
    tags        TEXT,
    description TEXT,
    score       INTEGER DEFAULT 0,
    reasons     TEXT,
    status      TEXT NOT NULL DEFAULT 'new',
    note        TEXT DEFAULT '',
    track       TEXT DEFAULT '',
    dkey        TEXT DEFAULT '',
    feedback    INTEGER DEFAULT 0,
    first_seen  TEXT NOT NULL,
    last_seen   TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_jobs_status ON jobs(status);
CREATE INDEX IF NOT EXISTS idx_jobs_score  ON jobs(score);
CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT
);
"""


# NOTE: no index on dkey here. CREATE TABLE IF NOT EXISTS does nothing to a
# database made by an older version, so an index declared here would be built
# against a table that has no dkey column yet. Indexes for migrated columns
# are created below, after the column is guaranteed to exist.


_SCHEMA_READY = set()  # paths already set up in this process


def now_iso():
    """One timestamp format, used wherever a row records when something happened."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def db_connect(path: str | None = None) -> sqlite3.Connection:
    # Resolved at call time, not import time, so DB_PATH can be redirected.
    path = path or paths.DB_PATH
    conn = sqlite3.connect(path, timeout=30)
    conn.row_factory = sqlite3.Row

    # Schema work takes a WRITE lock, so it must not run on every connection:
    # the dashboard opens one per page load, and that would fight with retag
    # or fetch running in another window. Once per process per file is enough.
    key = os.path.abspath(path)
    if key in _SCHEMA_READY:
        return conn

    conn.executescript(SCHEMA)
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(jobs)")}
    changed = False
    if "track" not in cols:
        conn.execute("ALTER TABLE jobs ADD COLUMN track TEXT DEFAULT ''")
        changed = True
    if "dkey" not in cols:
        conn.execute("ALTER TABLE jobs ADD COLUMN dkey TEXT DEFAULT ''")
        for r in conn.execute("SELECT uid, company, title FROM jobs").fetchall():
            conn.execute(
                "UPDATE jobs SET dkey=? WHERE uid=?", (dupe_key(r["company"], r["title"]), r["uid"])
            )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_jobs_dkey ON jobs(dkey)")
        changed = True

    # Older versions used one 'dismissed' status for two different things:
    # jobs the scorer rejected and jobs the person hid. Because of that,
    # re-scoring could never bring a job back. Auto-rejected jobs become
    # 'filtered' (reversible); 'hidden' is reserved for the person's own
    # decision from here on.
    if conn.execute("SELECT 1 FROM jobs WHERE status='dismissed' LIMIT 1").fetchone():
        conn.execute("UPDATE jobs SET status='filtered' WHERE status='dismissed'")
        changed = True

    if "feedback" not in cols:
        conn.execute("ALTER TABLE jobs ADD COLUMN feedback INTEGER DEFAULT 0")
        # Saving or applying is already a recorded judgement; seed from it so
        # the first `learn` run has something to work with.
        conn.execute("UPDATE jobs SET feedback=1 WHERE status IN ('shortlist','applied')")
        changed = True
    elif not conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='index' AND name=?", ("idx_jobs_dkey",)
    ).fetchone():
        conn.execute("CREATE INDEX IF NOT EXISTS idx_jobs_dkey ON jobs(dkey)")
        changed = True

    # Liveness. -1 never checked, 1 the posting still loads, 0 it is gone.
    if "alive" not in cols:
        conn.execute("ALTER TABLE jobs ADD COLUMN alive INTEGER DEFAULT -1")
        conn.execute("ALTER TABLE jobs ADD COLUMN checked_at TEXT DEFAULT ''")
        changed = True

    # When you last changed this job's status. Nothing recorded it, so after
    # pressing Applied on two jobs by accident there was no way to tell which
    # two - the Applied list is long and they look like every other row.
    if "status_at" not in cols:
        conn.execute("ALTER TABLE jobs ADD COLUMN status_at TEXT DEFAULT ''")
        changed = True

    # Companies that will not take another application for a while. A new
    # table, so CREATE IF NOT EXISTS is safe on an old database.
    cooldowns._ensure_cooldowns(conn)

    if changed:
        conn.commit()
    _SCHEMA_READY.add(key)
    return conn


_NOISE_IN_TITLE = re.compile(
    r"\((?:m|f|d|w|x|h)(?:\s*/\s*(?:m|f|d|w|x|h))+\)"  # (m/f/d), (x/f/m)
    r"|\b(?:remote|hybrid|on-?site|full[- ]time|part[- ]time)\b"
    r"|\b\d{4}\b",
    re.I,
)


def dupe_key(company, title):
    """Identity of a POSTING, independent of which board it came from.

    The same job reaches us from Jooble, Arbeitnow and a company board with
    three different ids, and Jooble alone returns it once per search query.
    Without this the dashboard shows the same role four times.
    """
    t = _NOISE_IN_TITLE.sub(" ", (title or "").lower())
    t = re.sub(r"[^a-z0-9]+", " ", t)
    c = re.sub(r"[^a-z0-9]+", " ", (company or "").lower())
    # drop company-form suffixes so "Acme" and "Acme S.p.A." agree
    c = re.sub(r"\b(spa|s p a|srl|s r l|inc|ltd|llc|gmbh|bv|sa|ag|plc|group)\b", " ", c)
    # ...and the country a board tacks on. The same EY posting arrived twice,
    # as "EY" and as "Hale & Barrow - Ireland", and was drafted and applied
    # to twice.
    c = _drop_trailing_place(c)
    return (" ".join(c.split()) + "|" + " ".join(t.split())).strip()


_COMPANY_COUNTRY = (
    "ireland",
    "irlanda",
    "italy",
    "italia",
    "uk",
    "united kingdom",
    "england",
    "germany",
    "germania",
    "deutschland",
    "france",
    "francia",
    "spain",
    "spagna",
    "netherlands",
    "belgium",
    "austria",
    "switzerland",
    "svizzera",
    "poland",
    "portugal",
    "usa",
    "india",
    "emea",
    "global",
    "international",
)


def _drop_trailing_place(c):
    """Strip a country or region tacked onto the END of a company name.

    Only the end. The pattern a board adds is "Company - Country", as in
    "Hale & Barrow - Ireland". Stripping these words anywhere turned
    "International Business Machines" into "business machines", whose
    initials are "bm" and no longer match "IBM".
    """
    words = c.split()
    while words and words[-1] in _COMPANY_COUNTRY:
        words.pop()
    return " ".join(words)


def initials_key(company, title):
    """A second identity, so an acronym matches the name it stands for.

    "EY" and "Hale & Barrow" normalise to different company tokens, so the
    same posting survived deduplication twice. Taking the initials of a
    multi-word name catches the common case (EY, IBM, KPMG) without a table
    of aliases to maintain.

    Only used for titles specific enough that two employers are unlikely to
    advertise the same one: "Data Analyst" at two companies is two jobs,
    "Junior Data Analyst AI & Data Consulting Hybrid Global" is one posting
    served twice.
    """
    t = _NOISE_IN_TITLE.sub(" ", (title or "").lower())
    t = " ".join(re.sub(r"[^a-z0-9]+", " ", t).split())
    if len(t.split()) < 4:
        return ""
    c = dupe_key(company, "").rstrip("|")
    words = c.split()
    if len(words) >= 2:
        token = "".join(w[0] for w in words)
    elif len(words) == 1 and len(words[0]) <= 4:
        token = words[0]
    else:
        return ""
    return token + "|" + t


def meta_get(conn, key, default=0):
    try:
        row = conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
    except sqlite3.Error:  # table arrives with the migration
        return default
    if row is None:
        return default
    try:
        return type(default)(row["value"])
    except (TypeError, ValueError):
        return default


def meta_set(conn, key, value):
    conn.execute(
        "INSERT INTO meta (key, value) VALUES (?,?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (key, str(value)),
    )


def rotate(items, offset, count):
    """A window of `count` items starting at `offset`, wrapping around.

    Jooble's free key is capped at 500 requests for good, and one query is one
    request. Asking the same six questions every day spends the budget on the
    same answers; rotating through a longer list covers far more ground for
    exactly the same cost, a few days later.
    """
    if not items:
        return []
    count = max(1, min(int(count), len(items)))
    start = int(offset) % len(items)
    return [items[(start + i) % len(items)] for i in range(count)]


# How much of a posting to keep. It was 4,000 characters, and the company
# introduction often filled them; the requirements came after.
DESC_KEEP = 20000


DESC_WAS_CUT = 3990  # stored by the old limit, so probably cut


def upsert(conn: sqlite3.Connection, job: Job) -> bool:
    """Insert a job, or refresh last_seen if we've seen it before.

    Status and note are never overwritten — your decisions survive re-fetches.
    """
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    cur = conn.execute("SELECT uid FROM jobs WHERE uid = ?", (job["uid"],))
    if cur.fetchone():
        # A longer description replaces a shorter one: postings were stored
        # cut at 4,000 characters, which on Keystone, Basewell or Paywise
        # is mostly the company introduction - the requirements a letter
        # has to answer were never kept.
        desc = (job.get("description") or "")[:DESC_KEEP]
        conn.execute(
            "UPDATE jobs SET last_seen = ?, score = ?, reasons = ?, track = ?, "
            "description = CASE WHEN length(?) > length(COALESCE(description, ''))"
            " THEN ? ELSE description END WHERE uid = ?",
            (now, job["score"], job["reasons"], job.get("track", ""), desc, desc, job["uid"]),
        )
        return False

    # Same posting already here under another board's id? Refresh it, don't
    # add a second copy.
    dk = dupe_key(job["company"], job["title"])
    if dk.strip("|"):
        twin = conn.execute("SELECT uid FROM jobs WHERE dkey = ? LIMIT 1", (dk,)).fetchone()
        if twin:
            conn.execute("UPDATE jobs SET last_seen = ? WHERE uid = ?", (now, twin["uid"]))
            return False

    conn.execute(
        """INSERT INTO jobs (uid, source, title, company, location, url, posted_at,
                             salary, tags, description, score, reasons, track,
                             dkey, first_seen, last_seen)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            job["uid"],
            job["source"],
            job["title"],
            job["company"],
            job["location"],
            job["url"],
            job["posted_at"],
            job["salary"],
            job["tags"],
            job["description"][:DESC_KEEP],
            job["score"],
            job["reasons"],
            job.get("track", ""),
            dk,
            now,
            now,
        ),
    )
    return True


STATUS_RANK = {"applied": 5, "shortlist": 4, "new": 3, "skipped": 2, "filtered": 1, "hidden": 0}


def collapse_duplicates(conn):
    """Merge copies of one posting that arrived from different boards.

    The survivor is the copy you acted on — applied beats saved beats new —
    so collapsing never loses a decision. The others are marked 'duplicate'
    and stop appearing.
    """
    rows = conn.execute(
        "SELECT uid, company, title, status, score, dkey FROM jobs WHERE status != 'duplicate'"
    ).fetchall()
    groups = {}
    for r in rows:
        dk = r["dkey"] or dupe_key(r["company"], r["title"])
        if dk.strip("|"):
            groups.setdefault(dk, []).append(r)
    # Second pass on the acronym key, so "EY" and "Hale & Barrow - Ireland"
    # land in one group. Keyed separately and merged by uid, so a row cannot
    # be counted twice.
    seen_uids = set()
    for r in rows:
        ik = initials_key(r["company"], r["title"])
        if ik:
            groups.setdefault("i:" + ik, []).append(r)

    merged = 0
    for dk, items in groups.items():
        items = [r for r in items if r["uid"] not in seen_uids]
        if len(items) < 2:
            continue
        items.sort(key=lambda r: (STATUS_RANK.get(r["status"], 0), r["score"] or 0), reverse=True)
        # The survivor is the copy acted on, so no decision is lost, and the
        # losers are only marked - never deleted.
        seen_uids.add(items[0]["uid"])
        for loser in items[1:]:
            conn.execute("UPDATE jobs SET status='duplicate' WHERE uid=?", (loser["uid"],))
            seen_uids.add(loser["uid"])
            merged += 1
    conn.commit()
    return merged


_SELFTEST_JUNK = (
    "x:dd1",
    "x:dd2",
    "x:dd3",
    "x:oo1",
    "x:oo2",
    "x:oo3",
    "x:pl1",
    "x:pl2",
    "x:pl3",
    "x:pl4",
    "x:pl5",
    "x:sr1",
    "x:sr2",
    "x:sr3",
    "x:sr4",
)


def repair_selftest_junk(path=None):
    """Remove rows an earlier, broken selftest wrote into the real database.

    Three test blocks used a bare db_connect(), so every selftest run
    inserted its fixtures - "Dead One", "Skipped One", "Fresh Remote" and the
    rest - into the user's jobs.db. They are identifiable by uid, and nothing
    else can have those uids: the source "x" is not a real feed.
    """
    # Never CREATE the database. sqlite3.connect makes an empty file when the
    # path does not exist, so calling this on a machine with no jobs.db left
    # an empty one behind - which is how the selftest still touched the real
    # database after every other write had been moved to a temp file.
    target = path or paths.DB_PATH
    if not os.path.exists(target):
        return 0
    try:
        conn = db_connect(target)
    except Exception:
        return 0
    try:
        marks = ",".join("?" * len(_SELFTEST_JUNK))
        n = conn.execute(
            f"SELECT COUNT(*) FROM jobs WHERE source='x' AND uid IN ({marks})", _SELFTEST_JUNK
        ).fetchone()[0]
        if n:
            conn.execute(f"DELETE FROM jobs WHERE source='x' AND uid IN ({marks})", _SELFTEST_JUNK)
            conn.commit()
        return n
    except sqlite3.Error:
        return 0
    finally:
        conn.close()
