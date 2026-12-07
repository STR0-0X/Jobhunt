"""Per-company cooldowns after an application."""

import sqlite3
from datetime import datetime, timedelta, timezone

from jobhunt.collect import database

# ------------------------------------------------------------ cooldowns
#
# Some companies cap applications: SoundForge takes two per 90 days, and
# anything after that is silently ignored. A cooldown is per COMPANY, not per
# posting, because a new listing from the same company fetched tomorrow has
# to be held too. It is an overlay, not a status: nothing about a posting is
# changed, so when the cooldown ends everything comes back exactly as it was.
COOLDOWN_DAYS = 90


COOLDOWN_NOTICE_DAYS = 14  # how long "you can apply again" stays up


def company_key(company):
    """One company however the boards spell it.

    The same normalisation dupe_key uses for its company half, so
    "SoundForge", "Soundforge", "SoundForge Inc." and "SoundForge -
    Ireland" are one company. "" for a posting with no company name.
    """
    return database.dupe_key(company or "", "").split("|", 1)[0].strip()


def _ensure_cooldowns(conn):
    conn.execute(
        "CREATE TABLE IF NOT EXISTS cooldowns ("
        " company_key TEXT PRIMARY KEY,"
        " company     TEXT,"
        " starts      TEXT,"
        " until       TEXT,"
        " days        INTEGER,"
        " set_at      TEXT)"
    )


def _when(stamp):
    """A stored timestamp as an aware datetime, or None."""
    try:
        when = datetime.fromisoformat(str(stamp or "").replace("Z", "+00:00"))
    except ValueError:
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    return when


def _days_until(until, now):
    """Whole days left, counting a part-day as a day. Negative once over."""
    seconds = (until - now).total_seconds()
    whole = int(seconds // 86400)
    return whole + (1 if seconds % 86400 else 0) if seconds > 0 else whole


def set_cooldown(conn, company, days=COOLDOWN_DAYS, now=None):
    """Put a company on cooldown, counted from the user's first application to it.

    Counted from the first application inside the window, not from the day
    the button is pressed: the user applied to SoundForge six and five days ago,
    so their 90 days end in 84, and starting the clock today would hold the user
    back six days longer than the company does. An application older than
    the window does not count - that limit has already reset.
    """
    _ensure_cooldowns(conn)
    key = company_key(company)
    if not key:
        raise ValueError(
            "this posting has no company name, so there is no company to put on cooldown"
        )
    now = now or datetime.now(timezone.utc)
    days = int(days)
    window_start = now - timedelta(days=days)
    starts = now
    try:
        applied = conn.execute(
            "SELECT company, status_at FROM jobs WHERE status = 'applied'"
        ).fetchall()
    except sqlite3.OperationalError:
        # A database from before status_at existed: no application dates to
        # count from, so the cooldown starts today rather than crashing.
        applied = []
    for row in applied:
        if company_key(row[0]) != key:
            continue
        when = _when(row[1])
        if when and window_start <= when <= now and when < starts:
            starts = when
    until = starts + timedelta(days=days)
    conn.execute(
        "INSERT INTO cooldowns (company_key, company, starts, until, days, "
        "set_at) VALUES (?,?,?,?,?,?) ON CONFLICT(company_key) DO UPDATE SET "
        "company=excluded.company, starts=excluded.starts, "
        "until=excluded.until, days=excluded.days, set_at=excluded.set_at",
        (
            key,
            company,
            starts.isoformat(timespec="seconds"),
            until.isoformat(timespec="seconds"),
            days,
            now.isoformat(timespec="seconds"),
        ),
    )
    conn.commit()
    return {
        "key": key,
        "company": company,
        "starts": starts.isoformat(timespec="seconds"),
        "until": until.isoformat(timespec="seconds"),
        "days": days,
        "days_left": _days_until(until, now),
    }


def clear_cooldown(conn, company):
    """End a cooldown early."""
    _ensure_cooldowns(conn)
    conn.execute("DELETE FROM cooldowns WHERE company_key = ?", (company_key(company),))
    conn.commit()


def all_cooldowns(conn, now=None):
    """Every recorded cooldown, with days left (negative once it has ended)."""
    now = now or datetime.now(timezone.utc)
    try:
        rows = conn.execute(
            "SELECT company_key, company, starts, until, days FROM cooldowns"
        ).fetchall()
    except sqlite3.Error:  # an old database, before the table
        return []
    out = []
    for key, company, starts, until, days in rows:
        end = _when(until)
        if end is None:
            continue
        out.append(
            {
                "key": key,
                "company": company,
                "starts": starts,
                "until": until,
                "days": days,
                "days_left": _days_until(end, now),
                "active": end > now,
            }
        )
    return out


def cooled_companies(conn, now=None):
    """{company_key: cooldown} for every company that is still closed."""
    return {c["key"]: c for c in all_cooldowns(conn, now) if c["active"]}


def cooldown_notices(conn, now=None):
    """Cooldowns that ended recently: the reminder that the user can apply again.

    Each says how many saved or new postings from that company are waiting,
    because "SoundForge is open again" is worth less than "SoundForge is
    open again and two of their postings are waiting for you".
    """
    now = now or datetime.now(timezone.utc)
    notices = []
    for c in all_cooldowns(conn, now):
        if c["active"] or -c["days_left"] > COOLDOWN_NOTICE_DAYS:
            continue
        waiting = sum(
            1
            for row in conn.execute("SELECT company FROM jobs WHERE status IN ('new','shortlist')")
            if company_key(row[0]) == c["key"]
        )
        notices.append(dict(c, waiting=waiting, ended_ago=-c["days_left"]))
    return notices


def cooldown_request(conn, uid, days, now=None):
    """What the Cooldown button does: find the posting's company and set or
    clear it. Kept out of the HTTP handler so it can be tested directly."""
    row = conn.execute("SELECT company FROM jobs WHERE uid = ?", (uid,)).fetchone()
    if row is None:
        raise ValueError("no such posting")
    company = row[0] or ""
    if not company_key(company):
        raise ValueError(
            "this posting has no company name, so there is no company to put on cooldown"
        )
    if int(days) <= 0:
        clear_cooldown(conn, company)
        return {"key": company_key(company), "company": company, "cleared": True, "days_left": 0}
    return set_cooldown(conn, company, days=int(days), now=now)
