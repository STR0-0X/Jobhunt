"""Is a posting still open? Expiry detection and re-checks."""

import concurrent.futures
import re
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

from jobhunt.collect import company_boards, database, net, postings

# Written the way the page writes them; folded once here so accents, curly
# apostrophes and capitals can't make a phrase miss. Add to this list if a
# board gets past it — it is the whole vocabulary of the check.
DEAD_PHRASES = [
    postings._fold(p)
    for p in (
        # English
        "no longer available",
        "no longer accepting applications",
        "no longer accepting candidates",
        "this job has expired",
        "job posting has expired",
        "this posting has expired",
        "position has been filled",
        "this vacancy has closed",
        "vacancy is now closed",
        "applications are closed",
        "applications have closed",
        "position is no longer open",
        "job is no longer open",
        "this job is closed",
        "job not found",
        "offer has expired",
        "this offer has expired",
        # Italian
        "non è più disponibile",
        "non è più attivo",
        "non è più attiva",
        "annuncio scaduto",
        "offerta scaduta",
        "annuncio non più disponibile",
        "posizione non più disponibile",
        "candidature chiuse",
        "selezione chiusa",
        "annuncio è scaduto",
        "ricerca chiusa",
        "offerta non più disponibile",
        "non più disponibile",
        # German (arbeitnow)
        "nicht mehr verfügbar",
        "nicht mehr verfuegbar",
        "stelle ist besetzt",
        "anzeige ist abgelaufen",
    )
]


_DATE_FORMATS = (
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%d %H:%M",
    "%Y-%m-%d",
    "%d %b %Y %H:%M:%S",
    "%d %b %Y",
    "%b %d %Y",
    "%Y/%m/%d",
    "%d.%m.%Y",
    "%d/%m/%Y",
)


def ago_label(stamp, now=None):
    """ "3m ago", "2h ago", "yesterday" - or "" when nothing was recorded."""
    raw = str(stamp or "").strip()
    if not raw:
        return ""
    try:
        when = datetime.fromisoformat(raw)
    except ValueError:
        return ""
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    secs = ((now or datetime.now(timezone.utc)) - when).total_seconds()
    if secs < 0:
        return ""
    if secs < 90:
        return "just now"
    if secs < 3600:
        return f"{int(secs // 60)}m ago"
    if secs < 86400:
        return f"{int(secs // 3600)}h ago"
    days = int(secs // 86400)
    return "yesterday" if days == 1 else f"{days}d ago"


def age_days(posted_at, now=None):
    """How old a posting says it is, or None if the feed didn't say.

    Every board writes the date differently and some write nothing, so this
    gives up quietly rather than guessing. Age is a hint, not a verdict — a
    good role can sit open for months and a bad one expires in a week.
    """
    raw = str(posted_at or "").strip()
    if not raw:
        return None
    if raw.isdigit() and len(raw) >= 10:  # epoch seconds or ms
        try:
            stamp = int(raw[:13]) / (1000 if len(raw) >= 13 else 1)
            when = datetime.fromtimestamp(stamp, timezone.utc)
            return max(0, ((now or datetime.now(timezone.utc)) - when).days)
        except (ValueError, OSError, OverflowError):
            return None
    cleaned = re.sub(r"^[A-Za-z]{3,9},\s*", "", raw)  # "Thu, " in RSS
    # Only the ISO separator, not the T in "Thu" — that one cost an hour.
    cleaned = re.sub(r"(?<=\d)T(?=\d)", " ", cleaned)
    cleaned = re.sub(r"\s*(?:Z|[+-]\d{2}:?\d{2})\s*$", "", cleaned)
    cleaned = re.sub(r"\s+(?:GMT|UTC|[A-Z]{3,4})\s*$", "", cleaned)
    if ":" in cleaned:  # fractional seconds
        cleaned = re.sub(r"\.\d+\s*$", "", cleaned)  # (not "20.11.2026")
    cleaned = cleaned.strip()
    for fmt in _DATE_FORMATS:
        try:
            when = datetime.strptime(cleaned, fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
        days = ((now or datetime.now(timezone.utc)) - when).days
        return days if -2 <= days < 4000 else None
    return None


def liveness_verdict(status, final_url, body):
    """'dead', 'live' or 'unknown' from one page load. Pure, so it is testable
    without the network — which is the only way this could be tested at all."""
    if status in (404, 410):
        return "dead"
    if status != 200:
        return "unknown"  # 403 blocked, 429 throttled, 5xx their problem
    url = postings._fold(final_url)
    if re.search(r"(?:expired|no-longer|not-found|job-?gone|offerta-scaduta)", url):
        return "dead"
    text = postings._fold(postings.strip_html(body))[:60000]
    text = " ".join(text.split())
    if any(p in text for p in DEAD_PHRASES):
        return "dead"
    return "live"


def check_url(url: str, timeout: float = 12) -> tuple[str, str]:
    """Load one posting. Returns ('dead'|'live'|'unknown', short note)."""
    if not url:
        return "unknown", "no url"
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": net.UA,
            "Accept": "text/html,application/xhtml+xml",
            "Accept-Language": "it,en;q=0.8",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read(200000).decode("utf-8", "replace")
            status = getattr(resp, "status", None) or resp.getcode()
            return liveness_verdict(status, resp.geturl(), body), ""
    except urllib.error.HTTPError as exc:
        try:
            body = exc.read(80000).decode("utf-8", "replace")
        except Exception:
            body = ""
        verdict = liveness_verdict(exc.code, url, body)
        return verdict, f"http {exc.code}"
    except Exception as exc:  # DNS, TLS, timeout, reset
        return "unknown", type(exc).__name__.lower()


CHECK_WORKERS = 6  # polite: six open sockets, not sixty


def check_jobs(conn, rows, workers=CHECK_WORKERS, checker=check_url, progress=None):
    """Open each posting and record whether it is still there.

    Only the main thread touches SQLite — connections are not safe to share —
    so the workers do nothing but fetch and hand back a verdict.
    """
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    tally = {"dead": 0, "live": 0, "unknown": 0}
    if not rows:
        return tally
    workers = max(1, min(int(workers), len(rows)))
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(checker, r["url"]): r for r in rows}
        for done in concurrent.futures.as_completed(futures):
            row = futures[done]
            try:
                verdict, note = done.result()
            except Exception as exc:  # a worker must not stop the run
                verdict, note = "unknown", type(exc).__name__.lower()
            tally[verdict] += 1
            # 'unknown' is not written as a verdict: a block or a timeout says
            # nothing about the job, and recording it as alive=-1 again would
            # wipe a real answer from an earlier run.
            if verdict != "unknown":
                conn.execute(
                    "UPDATE jobs SET alive = ?, checked_at = ? WHERE uid = ?",
                    (1 if verdict == "live" else 0, now, row["uid"]),
                )
            if progress:
                progress(row, verdict, note)
    conn.commit()
    return tally


def jobs_to_check(conn, limit, scope="auto"):
    """Which postings are worth a request, most useful first.

    Saved jobs first — those are the ones about to cost you an hour of
    drafting — then high scorers, never checked before the stale ones.
    """
    where = {
        "saved": "status IN ('shortlist','applied')",
        "all": "status NOT IN ('hidden','duplicate','filtered')",
        "auto": "status NOT IN ('hidden','duplicate','filtered')",
    }.get(scope, "status NOT IN ('hidden','duplicate','filtered')")
    return conn.execute(
        f"SELECT uid, url, title, company, status, alive FROM jobs "
        f"WHERE {where} AND url <> '' "
        f"ORDER BY (status='shortlist') DESC, (checked_at='') DESC, "
        f"         checked_at ASC, score DESC LIMIT ?",
        (limit,),
    ).fetchall()


RECHECK_HOURS = 12


def launch_recheck(conn, limit=120, hours=RECHECK_HOURS):
    """Saved jobs to re-open on a launch: not applied, not looked at lately.

    Applied jobs are left out - the application is sent, and whether the
    posting is still up changes nothing. Anything checked in the last
    `hours` is left out too: start.bat re-opened the same postings on every
    launch, minutes apart. draft.bat runs `check --saved`, which still checks
    every saved job right before drafting.
    """
    cutoff = (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat(timespec="seconds")
    return conn.execute(
        "SELECT uid, url, title, company, status, alive FROM jobs "
        "WHERE status = 'shortlist' AND url <> '' "
        "AND (checked_at IS NULL OR checked_at = '' OR checked_at < ?) "
        "ORDER BY (checked_at IS NULL OR checked_at = '') DESC, checked_at ASC "
        "LIMIT ?",
        (cutoff, limit),
    ).fetchall()


def refresh_cut_descriptions(conn, statuses=("shortlist",), fetchers=None):
    """Full descriptions for saved jobs that were stored cut at 4,000 chars.

    One request per job board, not per job: a board's feed has all its
    postings, and saved jobs cluster on a few boards (Keystone,
    Wardline, Basewell...). Returns how many descriptions got longer.
    """
    fetchers = company_boards.BOARD_FETCHERS if fetchers is None else fetchers
    marks = ",".join("?" * len(statuses))
    rows = conn.execute(
        f"SELECT uid, source, length(COALESCE(description,'')) n FROM jobs "
        f"WHERE status IN ({marks})",
        tuple(statuses),
    ).fetchall()
    by_board = {}
    for r in rows:
        kind, _, token = (r["source"] or "").partition(":")
        if r["n"] >= database.DESC_WAS_CUT and kind in company_boards._KIND_KEY and token:
            by_board.setdefault((kind, token), set()).add(r["uid"])
    grown = 0
    for (kind, token), uids in sorted(by_board.items()):
        try:
            got = fetchers[company_boards._KIND_KEY[kind]](token)
        except Exception as exc:  # one dead board must not stop drafting
            print(f"  could not reach {kind}/{token}: {exc}")
            continue
        for job in got:
            if job.get("uid") in uids:
                desc = (job.get("description") or "")[: database.DESC_KEEP]
                cur = conn.execute(
                    "UPDATE jobs SET description = ? WHERE uid = ? AND "
                    "length(COALESCE(description,'')) < length(?)",
                    (desc, job["uid"], desc),
                )
                grown += cur.rowcount
    conn.commit()
    return grown
