"""Company job boards: discovery, seeding and rotation."""

import csv
import json
import os
import re

from jobhunt import paths
from jobhunt.collect import database

# --------------------------------------------------------------- ATS boards
#
# Greenhouse, Lever and Ashby publish every company's whole careers page as
# free JSON with no key and no paywall. The aggregators, meanwhile, syndicate
# only a slice of each company's openings - and every posting they do send
# carries a link to the real board. So one Remotive row is a pointer to a
# company's entire list, and harvesting those links turns a thinning
# aggregator feed into a widening set of direct sources. This is the only
# part of the collector that gets better the longer it runs.
DISCOVERED_PATH = os.path.join(paths.HERE, "discovered-boards.json")


BOARD_KEYS = (
    "greenhouse_boards",
    "lever_boards",
    "ashby_boards",
    "workable_boards",
    "smartrecruiters_boards",
    "recruitee_boards",
)


_KIND_KEY = {
    "greenhouse": "greenhouse_boards",
    "lever": "lever_boards",
    "ashby": "ashby_boards",
    "workable": "workable_boards",
    "smartrecruiters": "smartrecruiters_boards",
    "recruitee": "recruitee_boards",
}


# Workable blocks for up to a day after a burst, so it gets the smallest
# share of each fetch. The others tolerate far more.
BOARD_SHARE = {"workable": 0.1}


BOARD_FETCHERS = {}  # filled in below, once the fetchers exist


_ATS_PATTERNS = (
    (
        "greenhouse",
        re.compile(
            r"(?:job-)?boards(?:-api)?(?:\.eu)?\.greenhouse\.io/"
            r"(?:v1/boards/)?([A-Za-z0-9][A-Za-z0-9_-]{1,48})",
            re.I,
        ),
    ),
    (
        "lever",
        re.compile(
            r"(?:jobs|api)(?:\.eu)?\.lever\.co/"
            r"(?:v0/postings/)?([A-Za-z0-9][A-Za-z0-9_-]{1,48})",
            re.I,
        ),
    ),
    (
        "ashby",
        re.compile(
            r"(?:jobs|api)\.ashbyhq\.com/"
            r"(?:posting-api/job-board/)?([A-Za-z0-9][A-Za-z0-9_-]{1,48})",
            re.I,
        ),
    ),
    # apply.workable.com/COMPANY/j/ABC123 and the widget API form
    (
        "workable",
        re.compile(
            r"(?:apply|www)?\.?workable\.com/"
            r"(?:api/v1/widget/accounts/)?([A-Za-z0-9][A-Za-z0-9_-]{1,48})",
            re.I,
        ),
    ),
    # jobs.smartrecruiters.com/COMPANY/123 and careers.smartrecruiters.com
    (
        "smartrecruiters",
        re.compile(
            r"(?:jobs|careers|api)\.smartrecruiters\.com/"
            r"(?:v1/companies/)?([A-Za-z0-9][A-Za-z0-9_.-]{1,48})",
            re.I,
        ),
    ),
    # COMPANY.recruitee.com/o/role — the slug is the SUBDOMAIN here, so this
    # pattern captures before the host, not after it.
    ("recruitee", re.compile(r"(?:^|//|\.)([A-Za-z0-9][A-Za-z0-9_-]{1,48})\.recruitee\.com", re.I)),
)


# Path segments that are part of the URL's own structure, not a company.
_ATS_NOT_TOKENS = frozenset(
    (
        "jobs",
        "job",
        "v0",
        "v1",
        "boards",
        "postings",
        "posting-api",
        "job-board",
        "api",
        "embed",
        "www",
        "search",
        "apply",
        "careers",
        "en",
        "us",
        "login",
        "static",
        "assets",
    )
)


def ats_token_from_url(url):
    """('greenhouse'|'lever'|'ashby', token) for an ATS link, else None.

    Case is preserved: Ashby board names are not always lowercase.
    """
    text = str(url or "")
    for kind, pattern in _ATS_PATTERNS:
        found = pattern.search(text)
        if not found:
            continue
        token = found.group(1)
        if len(token) < 2 or token.lower() in _ATS_NOT_TOKENS:
            continue
        return kind, token
    return None


def harvest_ats_tokens(texts):
    """Scan links (or whole descriptions) for company board tokens."""
    out = {key: [] for key in BOARD_KEYS}
    seen = {key: set() for key in BOARD_KEYS}
    for text in texts:
        hit = ats_token_from_url(text)
        if not hit:
            continue
        kind, token = hit
        key = _KIND_KEY[kind]
        if token.lower() in seen[key]:
            continue  # one board, not two requests
        seen[key].add(token.lower())
        out[key].append(token)
    return out


SEED_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "boards.csv")


# 15,647 company boards holding ~693,000 open jobs, from the open list at
# github.com/storesignalhq/ats-job-boards (CC BY 4.0). Polling all of them
# every fetch is impossible, so they feed a rotation instead: a bounded slice
# each run, and boards that produce jobs which actually score get polled
# again while the dead ones fall away. Volume on its own is noise; this is
# what turns it into relevance.
SEED_COLUMNS = ("ats", "slug", "open_jobs")


def load_seed_boards(path=None):
    """[(kind, slug, open_jobs)] from the bundled list, biggest boards first."""
    target = path or SEED_PATH
    out = []
    try:
        with open(target, encoding="utf-8", newline="") as fh:
            for row in csv.DictReader(fh):
                kind = str(row.get("ats") or "").strip().lower()
                slug = str(row.get("slug") or "").strip()
                if not slug or kind not in _KIND_KEY:
                    continue
                try:
                    size = int(row.get("open_jobs") or 0)
                except (TypeError, ValueError):
                    size = 0
                out.append((kind, slug, size))
    except (OSError, ValueError, csv.Error):
        return []
    out.sort(key=lambda r: -r[2])
    return out


def seed_priority(size):
    """Sort bucket for a board nothing is known about yet.

    Biggest-first looks obvious and is wrong. The top of the list is
    Domino's with 25,013 openings, then supermarket and hotel groups, a
    personal-training franchise and several staffing agencies. Those are
    high-volume, near-zero relevance, and they would eat the entire request
    budget before a single software company was reached.

    A company with 15-400 openings is the shape of a real employer with an
    engineering team. There are 5,425 of those in the list, against 52
    giants. Tiny boards go behind them: often one role, often stale.
    """
    if 15 <= size <= 400:
        return 0  # real employers: 5,425 of them
    if 400 < size <= 1500:
        return 1  # large, still plausible
    if size < 15:
        return 2  # one or two roles, often stale
    return 3  # franchises and staffing agencies


def interleave_by_kind(pairs):
    """Round-robin across platforms so one cannot take the whole slice.

    SmartRecruiters holds the biggest boards, and without this it took 52 of
    80 slots on the first run - leaving Greenhouse and Ashby, where the
    software companies are, with almost nothing.
    """
    queues = {}
    for kind, slug in pairs:
        queues.setdefault(kind, []).append(slug)
    out = []
    while queues:
        for kind in list(queues):
            if not queues[kind]:
                del queues[kind]
                continue
            out.append((kind, queues[kind].pop(0)))
    return out


def board_stats(store):
    """What each board has produced so far, keyed "kind:slug"."""
    stats = store.get("stats")
    return stats if isinstance(stats, dict) else {}


def board_is_spent(record):
    """True once a board has had a fair chance and given nothing useful.

    Two different kinds of nothing:
      - polled twice and never returned a single posting: the slug is dead,
        or the company has closed its board. Stop.
      - returned plenty of postings over three or more polls and not one of
        them ever scored: a real board, hiring for work the user cannot do. Also
        stop - this is the case that would otherwise waste the whole budget
        on warehouses and nursing agencies.
    """
    polled = int(record.get("polled") or 0)
    jobs = int(record.get("jobs") or 0)
    hits = int(record.get("hits") or 0)
    if polled >= 2 and jobs == 0:
        return True
    if polled >= 3 and jobs >= 30 and hits == 0:
        return True
    return False


def select_boards(cfg, store=None, budget=None):
    """Which boards to poll this fetch, in order.

    Proven boards first, then unseen ones biggest-first, rotating so the
    list is worked through across runs rather than restarted every time.
    """
    store = load_discovered() if store is None else store
    budget = int(budget if budget is not None else cfg.get("boards_per_fetch", 80))
    if budget <= 0:
        return []
    stats = board_stats(store)

    known = []
    seen = set()
    for key in BOARD_KEYS:
        kind = pipeline._KEY_KIND[key]
        for slug in merge_board_tokens(cfg, key, store):
            ident = f"{kind}:{slug.lower()}"
            if ident in seen:
                continue
            seen.add(ident)
            known.append((kind, slug))

    proven, unproven = [], []
    for kind, slug in known:
        record = stats.get(f"{kind}:{slug.lower()}") or {}
        if board_is_spent(record):
            continue
        if int(record.get("hits") or 0) > 0:
            proven.append((kind, slug, record))
        else:
            unproven.append((kind, slug, record))
    # Best hit rate first among the boards that have actually paid off.
    proven.sort(key=lambda r: -(int(r[2].get("hits") or 0) / max(1, int(r[2].get("jobs") or 1))))

    graded = []
    for kind, slug, size in load_seed_boards():
        ident = f"{kind}:{slug.lower()}"
        if ident in seen:
            continue
        if board_is_spent(stats.get(ident) or {}):
            continue
        graded.append((seed_priority(size), -size, kind, slug))
    graded.sort()

    # Interleave WITHIN each priority band, never across them. Doing it
    # across the whole list put SmartRecruiters' 25,000-opening franchises
    # straight back at the front: round-robin takes one board per platform
    # per turn, so a platform whose only entries are giants still gets a
    # slot in the first few picks. Banding first means the giants cannot be
    # reached until the 5,425 real employers are exhausted, which in
    # practice is never - and that is the correct outcome.
    bands = {}
    for priority, _negative_size, kind, slug in graded:
        bands.setdefault(priority, []).append((kind, slug))

    cursor = int(store.get("seed_cursor") or 0)
    fresh = []
    for priority in sorted(bands):
        band = bands[priority]
        # Rotate inside the band, so successive runs work through it rather
        # than re-polling its head forever.
        if band:
            start = cursor % len(band)
            band = band[start:] + band[:start]
        fresh.extend(interleave_by_kind(band))

    order = [(k, s) for k, s, _ in proven] + [(k, s) for k, s, _ in unproven] + fresh

    # Per-platform caps. Workable blocks for a day after a burst, so it
    # never takes more than its share of a run.
    caps = {kind: max(1, int(budget * share)) for kind, share in BOARD_SHARE.items()}
    picked, used = [], {}
    for kind, slug in order:
        if len(picked) >= budget:
            break
        if kind in caps and used.get(kind, 0) >= caps[kind]:
            continue
        used[kind] = used.get(kind, 0) + 1
        picked.append((kind, slug))
    return picked


def record_board_results(per_source, store=None, path=None):
    """Remember what each board produced, so the rotation can learn.

    `per_source` is cmd_fetch's tally: {source: [seen, kept, reasons]}, and a
    board's source is "kind:slug".
    """
    target = path or DISCOVERED_PATH
    store = load_discovered(target) if store is None else store
    stats = dict(board_stats(store))
    touched = 0
    for source, tally in (per_source or {}).items():
        if ":" not in str(source):
            continue  # an aggregator, not a board
        kind = str(source).split(":", 1)[0].lower()
        if kind not in _KIND_KEY:
            continue
        key = str(source).lower()
        record = dict(stats.get(key) or {})
        record["polled"] = int(record.get("polled") or 0) + 1
        record["jobs"] = int(record.get("jobs") or 0) + int(tally[0])
        record["hits"] = int(record.get("hits") or 0) + int(tally[1])
        record["last"] = database.now_iso()[:10]
        stats[key] = record
        touched += 1
    if not touched:
        return 0
    store["stats"] = stats
    store["seed_cursor"] = int(store.get("seed_cursor") or 0) + touched
    try:
        tmp = target + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(store, fh, indent=2, sort_keys=True)
        os.replace(tmp, target)
    except OSError:
        pass  # learning is best-effort
    return touched


def load_discovered(path=None):
    """Boards found by `discover`. Its own file, so config.json is never
    rewritten by the tool and the user's hand edits are never at risk."""
    target = path or DISCOVERED_PATH
    try:
        with open(target, encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def merge_board_tokens(cfg, key, discovered=None):
    """Your config.json boards first, then the discovered ones. Merged, not
    replaced: this project has shipped the replace bug five times."""
    found = load_discovered() if discovered is None else discovered
    out, seen = [], set()
    for token in list(cfg.get(key) or []) + list(found.get(key) or []):
        token = str(token or "").strip().strip("/")
        if not token or token.lower() in seen:
            continue
        seen.add(token.lower())
        out.append(token)
    return out


# Needed only when a function runs; imported last so the modules can refer to each other.
from jobhunt.collect import pipeline  # noqa: E402
