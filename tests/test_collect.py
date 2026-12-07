import builtins as _bi
import dis as _dis
import inspect as _insp
import inspect as _inspect
import io
import os
import re
import re as _re
import shutil
import sqlite3
import sys
import tempfile
import tempfile as _tf
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from datetime import timedelta as _td

import fixtures

from jobhunt import paths
from jobhunt.collect import (
    commands,
    company_boards,
    cooldowns,
    dashboard,
    database,
    geography,
    job_sources,
    liveness,
    net,
    pipeline,
    postings,
    scorer,
    settings,
    term_match,
)


def _selftest_migration():
    """Open a database written by an older version and make sure it still works.

    A fresh database always has every column, so schema bugs only appear on a
    real user's existing file. This builds the OLD shape on purpose.
    """
    old_db = os.path.join(paths.HERE, "selftest_old.db")
    if os.path.exists(old_db):
        os.remove(old_db)
    raw = sqlite3.connect(old_db)
    # the schema as it shipped before 'track' and 'dkey' existed
    raw.executescript("""
        CREATE TABLE jobs (
            uid TEXT PRIMARY KEY, source TEXT NOT NULL, title TEXT NOT NULL,
            company TEXT, location TEXT, url TEXT, posted_at TEXT, salary TEXT,
            tags TEXT, description TEXT, score INTEGER DEFAULT 0, reasons TEXT,
            status TEXT NOT NULL DEFAULT 'new', note TEXT DEFAULT '',
            first_seen TEXT NOT NULL, last_seen TEXT NOT NULL);
        INSERT INTO jobs (uid,source,title,company,location,url,posted_at,salary,
                          tags,description,score,reasons,status,first_seen,last_seen)
        VALUES ('old:1','jooble','Data Scientist','Hera','Northport','http://x',
                '','','','Python and machine learning.',90,'old','shortlist','t','t');
    """)
    raw.commit()
    raw.close()

    conn = database.db_connect(old_db)  # must migrate, not explode
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(jobs)")}
    assert "dkey" in cols and "track" in cols, cols
    row = conn.execute("SELECT * FROM jobs WHERE uid='old:1'").fetchone()
    assert row["status"] == "shortlist", "migration lost a saved job"
    assert row["dkey"], "existing rows were not back-filled with a dupe key"

    # the operations that run right after opening must work on a migrated file
    job = postings.make_job(
        "arbeitnow",
        "Data Scientist",
        "Hera",
        ident="z",
        url="http://y",
        location="Northport",
        description="Python and machine learning.",
    )
    job["score"], job["reasons"], job["track"] = 50, "r", "local"
    assert database.upsert(conn, job) is False, "duplicate was inserted after migration"
    database.collapse_duplicates(conn)
    conn.execute(
        "SELECT * FROM jobs WHERE status NOT IN ('hidden','duplicate','filtered')"
    ).fetchall()
    conn.close()
    os.remove(old_db)


test_db = os.path.join(paths.HERE, "selftest.db")

_BAD_ORDER = "(alive " + "= 0)"

_duids = ("x:dd1", "x:dd2", "x:dd3")

_jq = []

_qs = []

_tried = []

_tried2 = []

_asked2 = []

_good = [
    ("https://boards.greenhouse.io/stripe/jobs/4567", "greenhouse", "stripe"),
    ("https://job-boards.greenhouse.io/figma/jobs/12", "greenhouse", "figma"),
    ("https://boards.eu.greenhouse.io/soundcloud/jobs/9", "greenhouse", "soundcloud"),
    ("https://boards-api.greenhouse.io/v1/boards/acme/jobs", "greenhouse", "acme"),
    ("https://jobs.lever.co/spotify/abc-123", "lever", "spotify"),
    ("https://jobs.eu.lever.co/bolt/xyz", "lever", "bolt"),
    ("https://api.lever.co/v0/postings/netflix", "lever", "netflix"),
    ("https://jobs.ashbyhq.com/openai/role-7", "ashby", "openai"),
    ("https://api.ashbyhq.com/posting-api/job-board/ramp", "ashby", "ramp"),
    ("Apply here: https://jobs.lever.co/deel/9 (no cover letter)", "lever", "deel"),
]

_rows = [
    "https://boards.greenhouse.io/Stripe/jobs/1",
    "https://boards.greenhouse.io/stripe/jobs/2",
    "https://jobs.lever.co/spotify/a",
    "https://remotive.com/remote-jobs/x",
]

_steps = []

_o = (paths.DB_PATH, commands.cmd_retag, commands.cmd_fetch, commands.cmd_discover)

_saved_tok = dashboard.ACCESS_TOKEN

_so2 = sys.stdout

_old_cfg_fn = settings.load_config

_hcfg = {
    "remote_terms": ["remote"],
    "exclude_terms": [],
    "exclude_remote_only": ["hybrid", "on-site", "onsite", "relocation required"],
    "score_terms": {"python": 10, "linux": 10, "kubernetes": 8},
    "locations": ["northport"],
    "min_score": 1,
    "min_relevance": 10,
    "sources": ["remotive"],
}

_xcfg = dict(
    _hcfg, exclude_terms=["relocation required", "unpaid", "us only", "security clearance"]
)

_mvocab = dict(term_match.DEFAULT_SCORE_TERMS)

_og = (paths.DB_PATH, paths.HERE, settings.load_config)

_rocfg = {
    "remote_terms": ["remote"],
    "exclude_terms": [],
    "score_terms": {"python": 12},
    "locations": ["northport"],
    "min_score": 1,
    "min_relevance": 5,
}

_gcfg = {
    "remote_terms": ["remote"],
    "exclude_terms": [],
    "score_terms": {"physics": 12, "calculus": 11},
    "locations": ["northport", "italy", "italia"],
    "min_score": 1,
    "min_relevance": 5,
}

_rcfg = {
    "remote_terms": ["remote"],
    "exclude_terms": [],
    "score_terms": {"python": 10, "sql": 10, "data": 6},
    "locations": ["northport"],
    "min_score": 0,
    "min_relevance": 10,
    "sources": ["remotive"],
}

_itdesc = (
    "Per azienda cliente ricerchiamo un Responsabile IT. Gestione "
    "dell'infrastruttura informatica aziendale, amministrazione "
    "dei server e delle reti, coordinamento dell'help desk interno "
    "e dei sistemi informativi. Esperienza in ambito sistemistico, "
    "ambienti Windows e Linux. Sede: Northport."
)

_spec = [
    ("sr1", "Fresh Remote", "2026-11-26T10:00:00Z", 30, "new", None),
    ("sr2", "Old Remote", "2026-08-01T10:00:00Z", 70, "new", None),
    ("sr3", "No Date Board", "", 50, "new", None),
    ("sr4", "Dead But Fresh", "2026-11-27T09:00:00Z", 95, "shortlist", 0),
]

_srows = []

_pill_rows = [
    ("pl1", "Skipped Job", "skipped", None, ["skipped"]),
    ("pl2", "Marked Expired", "expired", None, ["expired"]),
    ("pl3", "Dead By Check", "shortlist", 0, ["expired"]),
    ("pl4", "Live Job", "new", 1, []),
    ("pl5", "Applied Job", "applied", 1, ["applied"]),
]

uids = {}

live_page = (
    "<h1>Data Analyst</h1><p>Apply now. We are hiring a data "
    "analyst to join our team in Northport.</p>"
)

dead_cases = [
    (404, "https://x/j/1", "<h1>Not found</h1>"),
    (410, "https://x/j/1", ""),
    (200, "https://x/j/1", "<p>This job has expired and is no longer accepting applications.</p>"),
    (200, "https://x/j/1", "<p>Questo annuncio non è più disponibile.</p>"),
    (200, "https://x/j/1", "<p>L’annuncio è scaduto. Vedi altre offerte.</p>"),
    (200, "https://x/j/1", "<p>Diese Stelle ist nicht mehr verfügbar.</p>"),
    (200, "https://x/jobs/expired/55", live_page),  # the URL gives it away
]

_ds = "Python and SQL work on security data. " * 5

vocab = ["a", "b", "c", "d", "e"]

jconf = {"_requests": 6, "_asked": ["python"], "request_budget": 500, "queries_per_fetch": 6}

verdicts = {}

keep = [
    ("Tirocinio Sviluppo Software", "Tirocinio, container, java"),
    ("Junior Cloud Engineer", "Container, deployment, advanced"),
    ("Tirocinio Reti", "Container, sistemi linux, advanced"),
    ("Junior DevOps", "Container, deployment, linux, advanced"),
]

drop = [
    ("Addetto alle pulizie", "Pulizie uffici serali, advanced"),
    ("Cameriere", "Servizio al tavolo, ristorante, advanced"),
    ("Stage Marketing", "Social media, campagne pubblicitarie, advanced"),
    ("Magazziniere", "Carico scarico merci, advanced"),
]


def test_collect_exists():
    database.repair_selftest_junk()
    _selftest_migration()
    if os.path.exists(test_db):
        os.remove(test_db)


def test_collect_geography_must_not_qualify_an_irrelevant_job():
    cfg = {
        "remote_terms": ["remote"],
        "locations": ["northport", "italia"],
        "score_terms": {"sales": 5, "python": 8, "sdr": 6},
        "exclude_terms": ["unpaid"],
        "exclude_remote_only": ["onsite"],
        "min_score": 0,
    }

    # --- geography must not qualify an irrelevant job ----------------------
    gated = dict(cfg, min_relevance=10, bonus_terms={"northport": 14, "english": 2})
    cleaner = postings.make_job(
        "t",
        "Addetto alle pulizie",
        "CleanCo",
        location="Northport",
        description="Pulizie uffici. Italiano.",
    )
    s_clean, why, _ = scorer.score_job(cleaner, gated)
    assert s_clean < 0, f"a cleaning job in Northport still qualifies on location alone ({s_clean})"
    assert "nothing relevant" in why, why

    dev = postings.make_job(
        "t",
        "Python Developer",
        "Illy",
        location="Northport",
        description="Python, sales engineering. Italiano, English.",
    )
    s_dev, _, _ = scorer.score_job(dev, gated)
    assert s_dev > 0, "a relevant Northport job was dropped by the relevance gate"

    far = postings.make_job(
        "t", "Python Developer", "Globex", location="Remote", description="Python, sales. English."
    )
    s_far, _, _ = scorer.score_job(far, gated)
    assert s_dev > s_far, "location should still break the tie between two relevant jobs"
    # ...but only as a tiebreaker: it cannot rescue an irrelevant posting
    assert s_clean < s_far
    # --- "ai" is Italian for "to the" -------------------------------------
    # Every Italian posting contains it. Before the guard, a retail trainee in
    # Westmarch scored 61 on "ai +13" and nothing else.
    ital = dict(
        cfg,
        min_relevance=12,
        score_terms={"ai": 13, "python": 12, "machine learning": 14, "ai engineer": 16},
        bonus_terms={"northport": 14, "internship": 8, "trainee": 8},
        guarded_terms=term_match.GUARD_DEFAULTS,
    )
    retail = postings.make_job(
        "jooble",
        "Store Manager Trainee OVS SpA (Westmarch)",
        "OVS",
        location="Northport",
        description=(
            "Offriamo un percorso di formazione rivolto ai neolaureati. "
            "Il candidato si occuperà della vendita e dell'assistenza "
            "ai clienti del punto vendita, ai sensi del D.Lgs 81/08."
        ),
    )
    s_retail, why_retail, _ = scorer.score_job(retail, ital)
    assert s_retail < 0, f"Italian 'ai' still qualifies a retail job ({s_retail}: {why_retail})"
    assert "ai +13" not in why_retail, why_retail

    # --- invariants that span the three files ----------------------------
    # Nearly every bug fixed twice in this project was the same shape: a fix
    # landed in one file while an identical code path in another kept the
    # bug. The list, in order:
    #
    #   check_style knew about adverbs, strip_bad_sentences did not
    #   the PDF carried the fit paragraph, the markdown did not
    #   both carried it, the submit queue rebuilt the letter without it
    #   overlap_score and rank_by_overlap scored bullets differently
    #   "(alive = 0)" sorted NULL first here AND in apply.py
    #   guarded short terms protected the scorer but not the drafter
    #   cmd_retag rebuilt a job without the url the board filter needs
    #
    # Every one of those was found by the user, in a letter the user had already
    # sent or a job the user had already saved. These checks read the sibling files
    # as text and fail if a known shape comes back anywhere, so the next one
    # is caught here instead of in the user's inbox.
    # Assembled, so this file does not trip its own check.
    _pkg = {
        "jobhunt.py": fixtures.package_source("collect"),
        "tailor.py": fixtures.package_source("letters"),
        "apply.py": fixtures.package_source("apply"),
    }
    _sib = {
        "jobhunt.py": _pkg["jobhunt.py"] + fixtures.test_source("test_collect"),
        "tailor.py": _pkg["tailor.py"] + fixtures.test_source("test_letters"),
        "apply.py": _pkg["apply.py"] + fixtures.test_source("test_submit_queue"),
    }

    def _code_only(text):
        """Strip comments and docstrings: naming a bug is not committing it."""
        text = _re.sub('"""(?:.|\\n)*?"""', '""', text)
        text = _re.sub("'''(?:.|\\n)*?'''", "''", text)
        kept = []
        for ln in text.split("\n"):
            # A test that proves the old behaviour still misbehaves has to
            # contain the old expression. One marker, used on single lines,
            # so the exemption is visible where it is taken.
            if "xfile-ok" in ln:
                continue
            kept.append(ln.split("#", 1)[0])
        return "\n".join(kept)

    # The selftest must never open the real database.
    #
    # Three blocks added on 27 Nov used a bare db_connect(), which is the
    # DEFAULT path - the user's own jobs.db. So running the selftest wrote
    # fake rows into the user's data and then read the user's real rows back, and the user's data
    # failed the assertions. A test that depends on what is in the user's database
    # is not a test. Each block now gets its own temporary file.
    _self_src = _code_only(_sib.get("jobhunt.py", ""))
    if "def cmd_selftest():" in _self_src:
        _body = _self_src.split("def cmd_selftest():", 1)[1].split("\ndef ", 1)[0]
        # Assembled, or this check matches its own error message - the same
        # way the (alive = 0) guard did.
        _bare = "db_connect" + "()"
        assert _bare not in _body, (
            "cmd_selftest opens the real jobs.db again. Give the block its "
            "own temp database - a test must not read or write his data."
        )
        # A LIKE on a uid fragment also reaches rows that merely contain
        # those letters. "%dd%" matched real postings.
        _frag = "uid LIKE " + "'%"
        assert _frag not in _body, (
            "a selftest query matches uids by fragment; list the uids "
            "explicitly so it cannot pick up anything else"
        )

    for _name, _src in _pkg.items():
        _c = _code_only(_src)
        # NULL sorts first in SQLite, so this expression puts the postings
        # nothing has checked ahead of every posting known to be live.
        assert _BAD_ORDER not in _c, (
            _name + " orders by " + _BAD_ORDER + " again. That is NULL for "
            "an unchecked posting and SQLite sorts NULL first. Use the CASE "
            "form: live, then unchecked, then confirmed gone."
        )

    if "tailor.py" in _sib and "jobhunt.py" in _sib:
        # "ai" is Italian for "to the". The scorer and the drafter both read
        # posting text, and for months only the scorer guarded short terms.
        assert "guarded_terms" in _code_only(_sib["jobhunt.py"]), (
            "the scorer lost its guarded-terms protection"
        )
        assert "_GUARDED_SUBJECTS" in _code_only(_sib["tailor.py"]), (
            "the drafter lost its short-term guard. Without it 'supporto ai "
            "clienti' on a shop-floor advert claims AI coursework."
        )
        # A name check is weak: a half-finished rename leaves the name in
        # place. What actually pins the behaviour is the case in tailor.py's
        # own selftest, so require that the case is still there. The two
        # together mean the guard cannot be removed quietly, and cannot be
        # broken without its own file failing.
        for _case in (
            "Supporto ai clienti",  # Italian "to the"
            "merci ai reparti",  # and again
            "Write HTML, CSS and JavaScript",
        ):  # the html/ml trap
            assert _case in _code_only(_sib["tailor.py"]), (
                "tailor.py lost the test case " + repr(_case) + ". It pins a "
                "bug that reached a sent letter; do not delete it."
            )

    if "tailor.py" in _sib:
        _t = _code_only(_sib["tailor.py"])
        # One assembly of the letter, and every renderer goes through it.
        assert _t.count("def letter_paragraphs(") == 1, (
            "the letter is assembled in more than one place again"
        )
        assert "def has_banned_phrase(" in _t, (
            "the banned-phrase check was split into two matchers again"
        )
        # Fit and ranking are deliberately two functions over one base;
        # three attempts at a single formula all broke in different ways.
        assert "def rank_score(" in _t and "def overlap_score(" in _t, (
            "rank_score and overlap_score were merged again"
        )

    if "apply.py" in _sib:
        _a = _code_only(_sib["apply.py"])
        # The queue must READ the assembled letter. Rebuilding it is how it
        # shipped a letter missing the one paragraph that argued the job,
        # while the PDF and the markdown both had it.
        assert 'draft.get("letter_paragraphs")' in _a, (
            "the submit queue rebuilds the letter instead of reading it"
        )

    # A .bat named in the README that does not exist is a dead end for
    # someone who only double-clicks, and the README promised jobhunt check for
    # weeks with no such file. Worth reporting - but it is a DOCUMENTATION
    # problem, and this check is run by start.bat, which treats a failing
    # self-test as a reason not to launch. It blocked the whole app over a
    # missing table row in a markdown file. A warning, never a failure:
    # nothing here can produce a wrong job or a wrong letter.
    # The README/.bat mismatch is a warning and must stay one. As an assert
    # it stopped start.bat from launching at all - the app refused to run
    # because a markdown table was missing a row. Nothing in doc_warnings()
    # can cause a wrong job or a wrong letter, so nothing in it is fatal.
    _dw = commands.doc_warnings()
    assert isinstance(_dw, list), "doc_warnings must return a list, not raise"
    _dwsrc = _insp.getsource(commands.doc_warnings)
    assert "assert" not in _dwsrc and "raise" not in _dwsrc, (
        "doc_warnings started failing instead of warning. A documentation "
        "mismatch must never stop the app from starting."
    )

    for _line in commands.doc_warnings():
        print("  note: " + _line)

    # The board filter checks the link host, so retag has to pass the url.
    assert '"description", "url"' in _insp.getsource(commands.cmd_retag), (
        "cmd_retag dropped url again; the board filter cannot see the link"
    )

    # --- a posting you threw out must not come back ----------------------
    # Saving jobs, then starting a new stack, and the first few are always
    # expired: the dashboard only ever excluded 'hidden' and 'duplicate', so
    # a job marked expired or skipped in the submit queue went straight back
    # into the browsable pool, got saved again, got drafted again, and led
    # the next queue.
    # Its own database. Sharing test_db let these rows reach later
    # blocks: three of them are status='shortlist', which put them at
    # the front of the liveness-check queue and failed a test that has
    # nothing to do with them.
    _tabconn = database.db_connect(os.path.join(_tf.mkdtemp(), "tabs.db"))
    for ident, title, st, sc in (
        ("dd1", "Dead One", "expired", 40),
        ("dd2", "Skipped One", "skipped", 39),
        ("dd3", "Live One", "new", 38),
    ):
        j = postings.make_job(
            "x",
            title,
            "Co",
            ident=ident,
            url="http://x/" + ident,
            location="Remote",
            description="Python.",
        )
        j["score"], j["reasons"], j["track"] = sc, "python +12", "remote"
        database.upsert(_tabconn, j)
        _tabconn.execute("UPDATE jobs SET status=? WHERE uid=?", (st, j["uid"]))
    _tabconn.commit()
    dpage = dashboard.render_dashboard(
        _tabconn.execute("SELECT * FROM jobs WHERE uid IN (?,?,?)", _duids).fetchall()
    )
    # --- every name a function reaches for actually exists ----------------
    # `import time` was missing while cmd_discover called time.sleep, and
    # py_compile is happy with that: a missing global is a runtime error, so
    # it surfaces only when the user double-clicks. This walks the bytecode of
    # every function in the file and checks each global it loads resolves.
    _bad = []
    for _nm, _fn in sorted(globals().items()):
        if not callable(_fn) or not hasattr(_fn, "__code__"):
            continue
        if getattr(_fn, "__module__", None) != __name__:
            continue
        for _ins in _dis.get_instructions(_fn):
            if _ins.opname != "LOAD_GLOBAL":
                continue
            _ref = _ins.argval
            if _ref not in globals() and not hasattr(_bi, _ref):
                _bad.append(f"{_nm}() -> {_ref}")
    assert not _bad, (
        "these functions reference names that do not exist "
        "(an import is missing): " + ", ".join(sorted(set(_bad)))
    )

    # --- a new board must reach someone who already has a config.json -----
    # config.json is the user's file and is never shipped, so a source that only
    # runs when it is listed there would never run at all. Same shape as the
    # replace-vs-merge bug, five times over.
    _as = job_sources.active_sources({"sources": ["remotive", "jooble"]})
    assert "jooble" in _as, _as
    assert "jobicy" in _as and "himalayas" in _as, (
        f"a keyless default board is unreachable without a config edit: {_as}"
    )
    assert _as[0] == "remotive", f"config order was not kept first: {_as}"
    assert len(_as) == len(set(_as)), f"a board is listed twice: {_as}"
    # An empty config still gets the defaults.
    assert "jobicy" in job_sources.active_sources({}), job_sources.active_sources({})
    # And exclude_domains is still how a board gets switched off.
    assert scorer.source_excluded("remoteok", {"exclude_domains": ["remoteok.com"]}), (
        "a blocked board stopped being blocked"
    )

    # --- Jobicy: documented endpoint, keyword search, 100 a page ----------
    # Three things were wrong at once. The path api/v2/remote-jobs is not the
    # documented one (api/jobs is). count was 50 when the maximum and the
    # default are both 100. And it browsed, when `tag` searches title and
    # description and the rate limit is 30 requests a second - the most
    # headroom of any board here, entirely unused.

    def _jobicy_api(url, *a, **k):
        _jq.append(url)
        import urllib.parse as _up

        qs = _up.parse_qs(_up.urlparse(url).query)
        if "cursor" in qs:
            return {"jobs": [], "nextCursor": None}
        tag = qs.get("tag", [""])[0]
        return {
            "jobs": [
                {
                    "id": f"{tag or 'browse'}-1",
                    "jobTitle": (tag or "Browse").title(),
                    "companyName": "Co",
                    "url": f"http://j/{tag}",
                    "jobGeo": "Anywhere",
                }
            ],
            "nextCursor": "n1" if not tag else None,
        }

    _real_http, net.http_json = net.http_json, _jobicy_api
    try:
        _jobs = job_sources.fetch_jobicy(queries=["data analyst", "python"])
    finally:
        net.http_json = _real_http
    assert _jq, "fetch_jobicy made no request at all"
    assert all("/api/jobs" in u for u in _jq), f"not using the documented endpoint: {_jq[0]}"
    assert all("api/v2/remote-jobs" not in u for u in _jq), (
        f"still on the undocumented v2 path: {_jq[0]}"
    )
    assert any("count=100" in u for u in _jq), f"count is not at the maximum of 100: {_jq[0]}"
    assert any("tag=data+analyst" in u or "tag=data%20analyst" in u for u in _jq), (
        f"no keyword search was issued: {_jq}"
    )
    assert {j["source"] for j in _jobs} == {"jobicy"}, (
        f"wrong source tag: {[j['source'] for j in _jobs]}"
    )
    # A browse pass still runs, for anything the queries don't name.
    assert any("tag=" not in u for u in _jq), (
        "the browse pass was dropped; new postings outside the query list would never be seen"
    )

    # --- six platforms, not three -----------------------------------------
    for _url, _kind, _tok in (
        ("https://apply.workable.com/acme/j/ABC123", "workable", "acme"),
        ("https://jobs.smartrecruiters.com/Deloitte/744000", "smartrecruiters", "Deloitte"),
        ("https://acme.recruitee.com/o/data-analyst", "recruitee", "acme"),
    ):
        assert company_boards.ats_token_from_url(_url) == (_kind, _tok), (
            f"{_url} -> {company_boards.ats_token_from_url(_url)}"
        )
    # Recruitee puts the company in the SUBDOMAIN, so the pattern has to
    # capture before the host rather than after it.
    assert company_boards.ats_token_from_url("https://recruitee.com/about") is None, (
        "recruitee's own marketing site was read as a company board"
    )
    # Every board kind must have a fetcher, or the plan raises KeyError at
    # fetch time - after the requests have already been made.
    for _k in company_boards.BOARD_KEYS:
        assert _k in company_boards.BOARD_FETCHERS, f"{_k} has no fetcher"
    assert set(company_boards._KIND_KEY.values()) == set(company_boards.BOARD_KEYS), (
        "kind map is out of step"
    )

    # --- a board gets a fair chance, then stops costing requests ----------
    assert not company_boards.board_is_spent({"polled": 1, "jobs": 0, "hits": 0}), (
        "a board was written off after one poll"
    )
    assert company_boards.board_is_spent({"polled": 2, "jobs": 0, "hits": 0}), (
        "a slug that never returned a posting is still being polled"
    )
    assert not company_boards.board_is_spent({"polled": 9, "jobs": 400, "hits": 1}), (
        "a board that produced a real job was written off"
    )
    assert company_boards.board_is_spent({"polled": 3, "jobs": 200, "hits": 0}), (
        "a board hiring 200 people for work he cannot do is still being "
        "polled every run - this is the case that eats the whole budget"
    )
    assert not company_boards.board_is_spent({"polled": 3, "jobs": 5, "hits": 0}), (
        "a small quiet board was written off too early"
    )

    # --- the rotation: proven first, spent dropped, Workable capped -------
    _sdir = tempfile.mkdtemp(prefix="jobhunt-boards-")
    _seed = os.path.join(_sdir, "boards.csv")
    with open(_seed, "w", encoding="utf-8") as _fh:
        _fh.write("ats,slug,company_name,open_jobs,board_url,api_url\n")
        # giants: must never be picked while real employers are waiting
        for _i in range(30):
            _fh.write(f"smartrecruiters,big{_i},Dominos{_i},{25000 - _i},u,u\n")
        # real employers, across platforms
        for _i in range(40):
            _fh.write(f"workable,wk{_i},W{_i},{300 - _i},u,u\n")
        for _i in range(40):
            _fh.write(f"greenhouse,gh{_i},G{_i},{200 - _i},u,u\n")
        for _i in range(40):
            _fh.write(f"ashby,as{_i},A{_i},{150 - _i},u,u\n")
    _old_seed, company_boards.SEED_PATH = company_boards.SEED_PATH, _seed
    try:
        _seeds = company_boards.load_seed_boards()
        assert len(_seeds) == 150, len(_seeds)  # 30 giants + 120 real
        assert _seeds[0][2] >= _seeds[-1][2], "seed list is not biggest-first"

        # TWO proven boards with different hit rates, or reversing the sort
        # changes nothing and the ordering is untested.
        _store = {
            "greenhouse_boards": ["proven", "okay", "dud", "newish"],
            "stats": {
                "greenhouse:proven": {"polled": 4, "jobs": 100, "hits": 40},  # 40%
                "greenhouse:okay": {"polled": 4, "jobs": 100, "hits": 2},  # 2%
                "greenhouse:dud": {"polled": 3, "jobs": 200, "hits": 0},
            },
        }
        _pick = company_boards.select_boards({}, store=_store, budget=20)
        assert _pick[0] == ("greenhouse", "proven"), (
            f"the board that actually produces jobs is not first: {_pick[:3]}"
        )
        assert _pick.index(("greenhouse", "proven")) < _pick.index(("greenhouse", "okay")), (
            f"boards are not ordered by hit rate: {_pick[:4]}"
        )
        assert ("greenhouse", "dud") not in _pick, (
            "a board that never produced a scoring job is still polled"
        )
        assert ("greenhouse", "newish") in _pick, "an unseen board was skipped"
        assert len(_pick) == 20, f"budget ignored: {len(_pick)} boards"
        # Workable is rate limited hard; it must not take the whole run even
        # though it holds the biggest boards in this seed file.
        _wk = sum(1 for k, _ in _pick if k == "workable")
        assert _wk <= 2, f"workable took {_wk} of 20 slots; it blocks for a day"

        # Rotation: a later run starts further down the list.
        _later = company_boards.select_boards({}, store=dict(_store, seed_cursor=30), budget=20)
        assert _later != _pick, "the rotation restarts at the same place"

        # budget 0 means no board polling at all, not "all of them".
        assert company_boards.select_boards({}, store=_store, budget=0) == []

        # These two check that select_boards USES the ordering and the
        # interleave, not merely that those functions work on their own.
        # Testing the helpers in isolation passed happily while the calls
        # were deleted from select_boards.
        _comp = company_boards.select_boards({}, store=_store, budget=30)
        _bigs = [s for k, s in _comp if s.startswith("big")]
        assert not _bigs, (
            f"25,000-opening franchises were picked while real employers were waiting: {_bigs[:4]}"
        )
        _kinds = {k for k, _ in _comp}
        assert len(_kinds) >= 3, (
            "one platform took the whole slice; the interleave is not being "
            f"applied: {sorted(_kinds)}"
        )
    finally:
        company_boards.SEED_PATH = _old_seed
        shutil.rmtree(_sdir, ignore_errors=True)

    # --- the giants are not where the user's jobs are ----------------------------
    # The biggest board in the list is Domino's with 25,013 openings, then
    # supermarket and hotel groups and several staffing agencies. Ordering by
    # size spends the whole budget there before reaching a software company.
    assert company_boards.seed_priority(25013) > company_boards.seed_priority(120), (
        "a 25,000-opening franchise outranks a 120-opening employer"
    )
    assert company_boards.seed_priority(120) == 0 and company_boards.seed_priority(30) == 0, (
        "the real band"
    )
    assert company_boards.seed_priority(3) > company_boards.seed_priority(200), (
        "a one-role board outranks a real one"
    )
    assert company_boards.seed_priority(800) < company_boards.seed_priority(5000), (
        "large beats gigantic"
    )

    # One platform must not take the whole slice. SmartRecruiters holds the
    # biggest boards and took 52 of 80 slots before this.
    _mixed = company_boards.interleave_by_kind(
        [("smartrecruiters", f"s{i}") for i in range(30)]
        + [("greenhouse", f"g{i}") for i in range(4)]
    )
    assert _mixed[0][0] != _mixed[1][0], f"not interleaved: {_mixed[:4]}"
    _first8 = [k for k, _ in _mixed[:8]]
    assert _first8.count("greenhouse") >= 3, (
        f"greenhouse squeezed out of the first slots: {_first8}"
    )
    # Nothing may be lost or duplicated by the interleave.
    assert len(_mixed) == 34 and len(set(_mixed)) == 34, len(_mixed)

    # --- what a board produced is written down ----------------------------
    _ldir = tempfile.mkdtemp(prefix="jobhunt-learn-")
    _lpath = os.path.join(_ldir, "discovered-boards.json")
    try:
        _n = company_boards.record_board_results(
            {
                "greenhouse:acme": [50, 3, {}],
                "workable:beta": [10, 0, {}],
                "remotive": [300, 5, {}],  # an aggregator: no colon
                "adzuna:it": [40, 2, {}],  # an aggregator WITH a colon,
                "jobicy": [90, 4, {}],
            },  # which is the one that slips
            store={},
            path=_lpath,
        )
        assert _n == 2, f"recorded {_n} boards; only two of those are boards"
        _st = company_boards.board_stats(company_boards.load_discovered(_lpath))
        assert _st["greenhouse:acme"]["hits"] == 3, _st
        assert "remotive" not in _st, "an aggregator was filed as a board"
        assert "adzuna:it" not in _st, (
            "adzuna:it was filed as a company board. It has a colon like a "
            "board key but adzuna is an aggregator, and treating it as a "
            "board would let the rotation 'retire' it."
        )
        # A second run accumulates rather than overwriting.
        company_boards.record_board_results(
            {"greenhouse:acme": [50, 2, {}]},
            store=company_boards.load_discovered(_lpath),
            path=_lpath,
        )
        _st = company_boards.board_stats(company_boards.load_discovered(_lpath))
        assert _st["greenhouse:acme"]["hits"] == 5, _st
        assert _st["greenhouse:acme"]["polled"] == 2, _st
    finally:
        shutil.rmtree(_ldir, ignore_errors=True)

    # --- Remotive and Arbeitnow: why these two are NOT searched -----------
    # Recorded so the next pass does not "fix" them into something worse.
    #
    # Remotive: omitting `limit` returns every active listing in ONE request,
    # and they cap callers at 4 requests a day. Eight keyword searches would
    # cost eight of those four and return a subset of what one call already
    # gives. Browsing is correct here; searching is a downgrade.
    _rsrc = "\n".join(
        l.split("#", 1)[0] for l in _insp.getsource(job_sources.fetch_remotive).split("\n")
    )
    assert ("limit" + "=") not in _rsrc, "the Remotive fetch is capping itself"
    assert "search=" not in _rsrc, (
        "Remotive is being keyword-searched. It allows 4 requests a day and "
        "one unlimited call already returns the whole feed."
    )

    # Arbeitnow: their API documents exactly one parameter, visa_sponsorship.
    # There is no keyword search to use, so paging is the only lever and
    # arbeitnow_pages in config.json is the only dial.
    _asrc = _insp.getsource(job_sources.fetch_arbeitnow)
    assert "page=" in _asrc, "arbeitnow lost its paging"
    assert "search=" not in _asrc and "&q=" not in _asrc, (
        "a search parameter was invented for Arbeitnow; their API documents "
        "only visa_sponsorship, so this will be silently ignored"
    )

    # --- a metered API is never switched on for the user -----------------------
    # Adzuna is configured in config.json - key, four queries, Italy, radius
    # - and has never run, because it is not in "sources". It is tempting to
    # read credentials as intent and switch it on. It is not: registration
    # gives 25 calls and then it is a paid monthly plan, and that config
    # spends 8 a fetch. The budget here is zero, not cents. Only naming it
    # in "sources" turns it on.
    _apl = pipeline.build_plan(
        {
            "sources": ["remotive"],
            "adzuna": {"app_id": "x", "app_key": "y", "country": "it", "queries": ["data analyst"]},
        }
    )
    assert not any(n == "adzuna" for n, _, _ in _apl), (
        "adzuna was switched on because credentials exist. It bills after 25 "
        "calls; having a key is not permission to spend it."
    )
    # Named explicitly, it runs - the user's call, not the tool's.
    _ypl = pipeline.build_plan({"sources": ["adzuna"], "adzuna": {"app_id": "x", "app_key": "y"}})
    assert any(n == "adzuna" for n, _, _ in _ypl), "adzuna does not run even when asked for by name"

    # --- the plan actually contains what we think it does -----------------
    # Deleting a plan line is invisible to every other test here: the feeds
    # are stubbed, so nothing notices a feed that is simply never called.
    _buf, _so = io.StringIO(), sys.stdout
    try:
        sys.stdout = _buf
        _plan = pipeline.build_plan(
            {"sources": ["himalayas", "remotive"], "greenhouse_boards": ["acme"]}
        )
        _blocked = pipeline.build_plan(
            {"sources": ["himalayas", "remoteok"], "exclude_domains": ["remoteok.com"]}
        )
    finally:
        sys.stdout = _so
    _names = [n for n, _, _ in _plan]
    assert "himalayas" in _names, _names
    assert "himalayas-search" in _names, (
        "the Himalayas search is not in the plan, so the roles he actually "
        f"wants are never requested: {_names}"
    )
    assert "remotive" in _names and "greenhouse/acme" in _names, _names
    # Every search-driven feed must be HANDED the query list. Each one
    # degrades silently without it - fetch_himalayas_search([]) returns [],
    # fetch_jobicy() with no queries quietly goes back to browsing - so
    # there is no error to notice, just the jobs not arriving. Checking one
    # of them is not enough; the last omission was jobicy's.
    for _feed in ("himalayas-search", "jobicy"):
        _fargs = [a for n, _, a in _plan if n == _feed]
        assert _fargs, f"{_feed} is missing from the plan: {_names}"
        assert _fargs[0] and _fargs[0][0], (
            f"{_feed} was given no queries, so it silently browses: {_fargs}"
        )
        assert "data analyst" in _fargs[0][0], _fargs[0][0]
    # A blocked board is absent from the plan entirely, not filtered later.
    assert not any(n.startswith("remoteok") for n, _, _ in _blocked), [n for n, _, _ in _blocked]

    # --- searching the board beats downloading a slice of it --------------
    # The browse feed returns the most recent jobs in order. Paged to 240 out
    # of ~95,000 that is a quarter of one percent, so a "data analyst" role
    # is essentially never in it - which is why the user finds these by hand on
    # himalayas.app/jobs/worldwide/data-analyst and never on the dashboard.
    # Asking the board for what the user wants is a different operation.

    def _search_api(url, *a, **k):
        _qs.append(url)
        # one result per query, so the count proves which queries ran
        import urllib.parse as _up

        q = _up.parse_qs(_up.urlparse(url).query).get("q", [""])[0]
        page = int(_up.parse_qs(_up.urlparse(url).query).get("page", ["1"])[0])
        if page > 1:
            return {"jobs": [], "totalCount": 1}
        return {
            "jobs": [
                {
                    "title": q.title(),
                    "companyName": "Co",
                    "applicationLink": f"http://s/{q}/{page}",
                    "guid": f"{q}-{page}",
                    "locationRestrictions": "Worldwide",
                }
            ],
            "totalCount": 1,
        }

    _real_http, net.http_json = net.http_json, _search_api
    try:
        _found = job_sources.fetch_himalayas_search(["data analyst", "python developer"], pages=3)
    finally:
        net.http_json = _real_http
    assert len(_found) == 2, f"search returned {len(_found)} jobs: {_found}"
    # The source must stay "himalayas" - REMOTE_ONLY_SOURCES keys off it, and
    # a different name would stop these being treated as remote at all.
    assert {j["source"] for j in _found} == {"himalayas"}, (
        f"search jobs carry the wrong source: {[j['source'] for j in _found]}"
    )
    assert any("q=data+analyst" in u or "q=data%20analyst" in u for u in _qs), _qs
    # It must stop a query when a page comes back empty, not burn the budget.
    assert len(_qs) == 4, f"made {len(_qs)} requests for 2 queries: {_qs}"

    # The query list is merged, so a new default reaches the user unedited.
    _dq = job_sources.search_queries({"search_queries": ["mine"]})
    assert "mine" == _dq[0], _dq
    assert len(_dq) > 1, f"the default queries were replaced by config: {_dq}"
    assert len(_dq) == len(set(_dq)), f"a query is listed twice: {_dq}"

    # --- Himalayas: cursor OR offset, whichever the API actually uses -----
    # Their own two documents disagree. The API reference says cursor is
    # preferred and offset is deprecated; their GitHub README says "there is
    # no cursor" and documents offset. A cursor-only implementation against
    # an offset API gets nextCursor=None, stops after one page, and returns
    # 20 jobs - which is the bug it was supposed to fix. So: follow a cursor
    # if one comes back, fall back to offset if not, and stop on totalCount.
    def _offset_api(total):
        """An API with no cursor at all, paging by offset."""
        calls = []

        def fn(url, *a, **k):
            calls.append(url)
            off = 0
            for part in url.split("?", 1)[-1].split("&"):
                if part.startswith("offset="):
                    off = int(part.split("=", 1)[1])
            page = [
                {
                    "title": f"J{i}",
                    "companyName": "C",
                    "applicationLink": f"http://o/{i}",
                    "guid": f"g{i}",
                }
                for i in range(off, min(off + 20, total))
            ]
            return {"jobs": page, "totalCount": total}

        return fn, calls

    _fn, _calls = _offset_api(55)
    _real_http, net.http_json = net.http_json, _fn
    try:
        _got = job_sources.fetch_himalayas(pages=12)
    finally:
        net.http_json = _real_http
    assert len(_got) == 55, (
        f"an offset-paged API gave only {len(_got)} jobs - cursor-only "
        "paging stops after the first page"
    )
    assert any("offset=20" in u for u in _calls), _calls
    # It must stop at totalCount, not keep asking for empty pages.
    assert len(_calls) == 3, f"made {len(_calls)} calls for 55 jobs: {_calls}"

    # A cursor API still works, and offset is not sent once a cursor is in play.
    _cc = []

    def _cursor_api(url, *a, **k):
        _cc.append(url)
        n = len(_cc)
        if n > 3:
            return {"jobs": [], "totalCount": 60}
        return {
            "jobs": [
                {
                    "title": f"C{i}",
                    "companyName": "C",
                    "applicationLink": f"http://c/{n}/{i}",
                    "guid": f"c{n}{i}",
                }
                for i in range(20)
            ],
            "totalCount": 60,
            "nextCursor": f"cur{n}" if n < 3 else None,
        }

    _real_http, net.http_json = net.http_json, _cursor_api
    try:
        _got2 = job_sources.fetch_himalayas(pages=12)
    finally:
        net.http_json = _real_http
    assert len(_got2) == 60, f"cursor paging collected {len(_got2)}"
    assert "cursor=cur1" in _cc[1], _cc
    assert "offset=" not in _cc[1], f"sent offset alongside a cursor: {_cc[1]}"

    # limit is capped at 20 by the API; asking for more is meaningless.
    assert "limit=20" in _cc[0], _cc[0]

    # --- Lever serves EU companies from a different host ------------------
    # A European company on api.eu.lever.co 404s on api.lever.co, so trying
    # only the US host makes every EU Lever board look like a dead token -
    # and `discover` would then remember it as dead and stop asking.

    def _eu_only(url, *a, **k):
        _tried.append(url)
        if "api.eu.lever.co" not in url:
            raise urllib.error.HTTPError(url, 404, "Not Found", None, None)
        return [
            {
                "text": "Backend Engineer",
                "id": "1",
                "hostedUrl": "https://jobs.eu.lever.co/bolt/1",
                "categories": {"location": "Remote"},
            }
        ]

    _real_http, net.http_json = net.http_json, _eu_only
    try:
        _lev = job_sources.fetch_lever("bolt")
    except Exception as _exc:
        # Bare, this surfaces as "self-test failed: HTTP Error 404", which
        # tells the user nothing. Say which host was missing.
        raise AssertionError(
            "fetch_lever gave up without trying Lever's EU host. An EU "
            f"company 404s on api.lever.co, so it looks like a dead board. "
            f"Hosts tried: {_tried} ({_exc})"
        )
    finally:
        net.http_json = _real_http
    assert len(_lev) == 1, f"the EU Lever host was never tried: {_tried}"
    assert any("api.eu.lever.co" in u for u in _tried), _tried

    # ...and a US-hosted company must not pay for a second request.

    def _us_ok(url, *a, **k):
        _tried2.append(url)
        return [{"text": "Engineer", "id": "2", "hostedUrl": "http://x", "categories": {}}]

    _real_http, net.http_json = net.http_json, _us_ok
    try:
        job_sources.fetch_lever("netflix")
    finally:
        net.http_json = _real_http
    assert len(_tried2) == 1, f"a working host was followed by another call: {_tried2}"

    # --- Himalayas pages by cursor; limit= is ignored by the API -----------
    _pages, _asked = [], []

    def _fake_http(url, *a, **k):
        _asked.append(url)
        return _pages[len(_asked) - 1] if len(_asked) <= len(_pages) else {}

    _pages = [
        {
            "jobs": [
                {"title": f"Job {i}", "companyName": "Co", "applicationLink": f"http://x/{i}"}
                for i in range(20)
            ],
            "nextCursor": "c1",
        },
        {
            "jobs": [
                {"title": f"Job {20 + i}", "companyName": "Co", "applicationLink": f"http://y/{i}"}
                for i in range(20)
            ],
            "nextCursor": "c2",
        },
        {
            "jobs": [{"title": "Job 40", "companyName": "Co", "applicationLink": "http://z/0"}]
        },  # no cursor: stop
    ]
    _real_http, net.http_json = net.http_json, _fake_http
    try:
        _got = job_sources.fetch_himalayas(pages=12)
    finally:
        net.http_json = _real_http
    assert len(_got) == 41, f"cursor paging collected {len(_got)}, wanted 41"
    assert len(_asked) == 3, f"made {len(_asked)} calls, wanted 3"
    assert "cursor=c1" in _asked[1], _asked
    assert "cursor=c2" in _asked[2], _asked
    # It must stop when a page carries no cursor, not keep asking forever.
    assert len(_asked) == 3, "kept paging past the last page"

    # ...and it must not loop forever if the API keeps handing back a cursor.

    def _endless(url, *a, **k):
        # Refuses to be called forever: without this, removing the page
        # budget hangs the whole suite instead of failing it, and a hang on
        # start.bat looks like a broken program rather than a broken test.
        _asked2.append(url)
        assert len(_asked2) <= 6, (
            "fetch_himalayas has no page budget - it followed the cursor "
            f"{len(_asked2)} times and would not have stopped"
        )
        return {
            "jobs": [{"title": "J", "companyName": "C", "applicationLink": "http://e/1"}],
            "nextCursor": "always",
        }

    _real_http, net.http_json = net.http_json, _endless
    try:
        job_sources.fetch_himalayas(pages=5)
    finally:
        net.http_json = _real_http
    assert len(_asked2) == 5, f"page budget ignored: {len(_asked2)} calls"

    # --- ATS tokens harvested out of links the user already has -----------------
    # Every aggregator posting links to the employer's real ATS, and those
    # boards are free JSON with no key. One Remotive row for one job at a
    # company is therefore a pointer to that company's ENTIRE openings list.
    # This is the part that compounds: the more the aggregators give, the
    # more company boards get polled directly on the next run.
    for _url, _kind, _tok in _good:
        _got = company_boards.ats_token_from_url(_url)
        assert _got == (_kind, _tok), f"{_url} -> {_got}, wanted {(_kind, _tok)}"

    # Things that must NOT be read as a company token.
    for _bad in (
        "https://remotive.com/remote-jobs/software-dev/engineer-123",
        "https://himalayas.app/jobs/acme-engineer",
        "https://it.jooble.org/away/12345",
        "https://boards.greenhouse.io/",
        "https://jobs.lever.co/",
        "https://api.ashbyhq.com/posting-api/job-board/",
        "https://www.arbeitnow.com/view/slug-123",
        "",
        None,
    ):
        assert company_boards.ats_token_from_url(_bad) is None, (
            f"{_bad!r} was mistaken for an ATS board"
        )

    # Harvesting a whole set dedupes case-insensitively and keeps the kinds
    # apart, because "stripe" and "Stripe" are one board, not two requests.
    _found = company_boards.harvest_ats_tokens(_rows)
    assert len(_found["greenhouse_boards"]) == 1, _found
    assert _found["lever_boards"] == ["spotify"], _found
    assert _found["ashby_boards"] == [], _found

    # A discovered board must ADD to whatever is in config.json, never
    # replace it - the fifth time this project has needed that said out loud.
    _bcfg = {"greenhouse_boards": ["mine"]}
    _merged = company_boards.merge_board_tokens(
        _bcfg, "greenhouse_boards", {"greenhouse_boards": ["found", "MINE"]}
    )
    assert _merged[0] == "mine" and "found" in _merged, _merged
    assert len(_merged) == 2, f"case-duplicate board polled twice: {_merged}"

    # --- refresh runs the cycle in the order that makes each step work ----
    # Done by hand in the wrong order a step is silently wasted: discover
    # before fetch has no new links to mine, and a fetch before discover
    # never sees the boards it found. The order is the whole point.
    _rdir = tempfile.mkdtemp(prefix="jobhunt-refresh-")
    paths.DB_PATH = os.path.join(_rdir, "jobs.db")
    commands.cmd_retag = lambda: _steps.append("retag")
    # "fetch" goes online; "store" only saves jobs already downloaded.
    commands.cmd_fetch = lambda jobs=None, recheck_saved=True: _steps.append(
        "fetch" if jobs is None else ("store", len(jobs), recheck_saved)
    )

    def _disc(*a, found_jobs=None, **k):
        _steps.append("discover")
        if found_jobs is not None:
            found_jobs.extend([{"title": "a"}, {"title": "b"}])
        return 2

    commands.cmd_discover = _disc
    _buf, _so = io.StringIO(), sys.stdout
    try:
        sys.stdout = _buf
        open(paths.DB_PATH, "w").close()  # a database exists
        commands.cmd_refresh()
        # Discovery tests a new board by downloading its jobs. Step 4 used to
        # throw those away and run the WHOLE fetch again - every feed and
        # every board - to get them back. It stores what it already has.
        assert _steps == ["retag", "fetch", "discover", ("store", 2, False)], _steps

        # Nothing discovered => nothing to store.
        _steps.clear()
        commands.cmd_discover = lambda *a, **k: (_steps.append("discover"), 0)[1]
        commands.cmd_refresh()
        assert _steps == ["retag", "fetch", "discover"], (
            f"a pointless second step ran with no new boards: {_steps}"
        )

        # With no database there is nothing to re-score, and retag must not
        # be called - it would create one and operate on an empty file.
        _steps.clear()
        os.remove(paths.DB_PATH)
        commands.cmd_refresh()
        assert "retag" not in _steps, f"retag ran with no database: {_steps}"
        assert _steps[0] == "fetch", _steps
    finally:
        sys.stdout = _so
        (paths.DB_PATH, commands.cmd_retag, commands.cmd_fetch, commands.cmd_discover) = _o
        shutil.rmtree(_rdir, ignore_errors=True)

    # --- the posting keeps its shape ------------------------------------
    _sh = postings.strip_html(
        "&lt;h3&gt;What you&#39;ll do&lt;/h3&gt;&lt;ul&gt;&lt;li&gt;Build "
        "reports&lt;/li&gt;&lt;li&gt;Own &lt;b&gt;SQL&lt;/b&gt; "
        "models&lt;/li&gt;&lt;/ul&gt;",
        keep_lines=True,
    )
    assert _sh == "What you'll do\n- Build reports\n- Own SQL models", repr(_sh)
    assert postings.strip_html("<p>a</p><p>b</p>") == "a b"
    assert (
        postings.make_job("x", "T", "C", description="<li>One</li><li>Two</li>")["description"]
        == "- One\n- Two"
    )

    # --- the dashboard on this computer never asks for the phone token ---
    dashboard.ACCESS_TOKEN = "secret-token"
    try:

        def _req(ip, host, path="/", **hdr):
            h = dashboard.Handler.__new__(dashboard.Handler)
            h.client_address = (ip, 50000)
            h.path = path
            h.headers = {"Host": host, **hdr}
            return h._authorised()[0]

        assert _req("127.0.0.1", "localhost:8765"), "own browser was refused"
        assert _req("127.0.0.1", "127.0.0.1:8765")
        assert _req("::1", "[::1]:8765")
        # the phone on the Wi-Fi: token or cookie, nothing else
        assert not _req("192.168.1.20", "192.168.1.5:8765")
        assert _req("192.168.1.20", "192.168.1.5:8765", "/?t=secret-token")
        assert _req("192.168.1.20", "192.168.1.5:8765", Cookie="jh=secret-token")
        # the tunnel arrives from localhost too, and must still need it
        assert not _req("127.0.0.1", "abc.trycloudflare.com")
        assert not _req("127.0.0.1", "localhost:8765", **{"Cf-Ray": "8a1"})
        assert not _req("127.0.0.1", "localhost:8765", **{"X-Forwarded-For": "1.2.3.4"})
        # a web page pointing the browser at localhost under its own name
        assert not _req("127.0.0.1", "evil.example:8765")
    finally:
        dashboard.ACCESS_TOKEN = _saved_tok
    # one dashboard per port: a second bind fails instead of sharing it
    if os.name == "nt":
        assert dashboard.DashServer.allow_reuse_address is False

    # --- whole postings, not the first 4,000 characters -----------------
    # The requirements a letter has to answer usually come after the company
    # introduction, and the introduction alone often filled 4,000 characters.
    _ddir = tempfile.mkdtemp(prefix="jobhunt-desc-")
    try:
        _dc = database.db_connect(os.path.join(_ddir, "jobs.db"))
        _long = "About us. " * 500 + "Requirements: Python, SQL."
        _dj = postings.make_job(
            "greenhouse:acme",
            "Data Analyst",
            "acme",
            ident="1",
            url="http://d/1",
            description=_long[:4000],
        )
        _dj["score"], _dj["reasons"], _dj["track"] = 40, "", "remote"
        database.upsert(_dc, _dj)
        _dc.execute("UPDATE jobs SET status='shortlist', note='mine' WHERE uid='greenhouse:acme:1'")
        assert len(_long) > 4000
        _dj2 = dict(_dj, description=_long)
        database.upsert(_dc, _dj2)
        _row = _dc.execute(
            "SELECT description, status, note FROM jobs WHERE uid='greenhouse:acme:1'"
        ).fetchone()
        assert _row["description"].endswith("Requirements: Python, SQL."), (
            "a longer description did not replace the cut one"
        )
        assert (_row["status"], _row["note"]) == ("shortlist", "mine")
        database.upsert(_dc, dict(_dj, description="short"))
        assert len(_dc.execute("SELECT description FROM jobs").fetchone()[0]) > 4000, (
            "a shorter fetch overwrote the full description"
        )
        # Saved jobs stored cut are re-fetched, one call per board.
        _dc.execute("UPDATE jobs SET description=? WHERE uid='greenhouse:acme:1'", (_long[:4000],))
        _calls = []

        def _fake_gh(token):
            _calls.append(token)
            return [
                dict(_dj, description=_long),
                dict(_dj, uid="greenhouse:acme:999", description=_long),
            ]

        _grown = liveness.refresh_cut_descriptions(_dc, fetchers={"greenhouse_boards": _fake_gh})
        assert _grown == 1 and _calls == ["acme"], (_grown, _calls)
        assert (
            _dc.execute(
                "SELECT length(description) FROM jobs WHERE uid='greenhouse:acme:1'"
            ).fetchone()[0]
            > 4000
        )
        _dc.close()
    finally:
        shutil.rmtree(_ddir, ignore_errors=True)

    # --- the fetch runs sites side by side, politely ---------------------
    # start.bat made about 120 requests one after another, each allowed 25
    # seconds, so one hanging server held the whole launch. Sites now run in
    # parallel; each site still gets only a few connections, and Workable -
    # which blocks for a day after a burst - only ever one.
    _act, _peak, _lk = {}, {}, threading.Lock()

    def _slow(site, secs, fail=False):
        def f():
            with _lk:
                _act[site] = _act.get(site, 0) + 1
                _peak[site] = max(_peak.get(site, 0), _act[site])
            try:
                time.sleep(secs)
                if fail:
                    raise TimeoutError("timed out")
                return [{"site": site}]
            finally:
                with _lk:
                    _act[site] -= 1

        return f

    _plan = (
        [(f"workable/w{i}", _slow("workable", 0.05), ()) for i in range(4)]
        + [(f"greenhouse/g{i}", _slow("greenhouse", 0.05), ()) for i in range(8)]
        + [
            ("himalayas", _slow("himalayas", 0.05), ()),
            ("himalayas-search", _slow("himalayas", 0.05), ()),
            ("jobicy", _slow("jobicy", 0.05, fail=True), ()),
        ]
    )
    _t0 = time.time()
    _res = pipeline.run_plan(_plan, report=lambda line: None)
    _took = time.time() - _t0
    assert _peak["workable"] == 1, f"Workable got {_peak['workable']} at once"
    assert 2 <= _peak["greenhouse"] <= pipeline.SITE_LIMITS["greenhouse"], _peak
    assert _peak["himalayas"] == 1, "Himalayas' feed and search hit the same server at once"
    assert isinstance(_res["jobicy"], Exception), "a failure was swallowed"
    assert all(isinstance(_res[n], list) for n, _f, _a in _plan if n != "jobicy"), (
        "one failed site stopped the others"
    )
    assert _took < 0.75 * 0.05 * len(_plan), f"still one request at a time ({_took:.2f}s)"
    # ...and jobs come back in plan order, not finishing order, so which
    # copy of a duplicate is stored first does not depend on network luck.
    _ord = [("a/1", _slow("a", 0.15), ()), ("b/1", _slow("b", 0.01), ())]
    try:
        sys.stdout = io.StringIO()
        assert [j["site"] for j in pipeline.collect({}, plan=_ord)] == ["a", "b"]
    finally:
        sys.stdout = _so2

    # --- a launch re-checks what is waiting, not what is done -----------
    # "saved" included applied jobs, so every start.bat opened up to 120
    # postings - most of them applications already sent - and opened them
    # again on the next launch minutes later. draft.bat still checks every
    # saved job right before drafting; a launch only needs the saved jobs
    # not looked at recently.
    _qdir = tempfile.mkdtemp(prefix="jobhunt-recheck-")
    try:
        _qc = database.db_connect(os.path.join(_qdir, "jobs.db"))
        _now = datetime.now(timezone.utc)
        for _id, _st, _ago in (
            ("fresh", "shortlist", 1),
            ("stale", "shortlist", 48),
            ("never", "shortlist", None),
            ("sent", "applied", None),
        ):
            _j = postings.make_job(
                "test", _id, "Co", ident=_id, url=f"http://q/{_id}", description="Python."
            )
            _j["score"], _j["reasons"], _j["track"] = 30, "", "remote"
            database.upsert(_qc, _j)
            _at = (
                "" if _ago is None else (_now - timedelta(hours=_ago)).isoformat(timespec="seconds")
            )
            _qc.execute(
                "UPDATE jobs SET status=?, checked_at=? WHERE uid=?", (_st, _at, f"test:{_id}")
            )
        _qc.commit()
        _due = sorted(r["title"] for r in liveness.launch_recheck(_qc))
        assert _due == ["never", "stale"], f"a launch re-checks the wrong postings: {_due}"
        # draft.bat's own check is untouched: every saved job, applied too
        assert len(liveness.jobs_to_check(_qc, 120, "saved")) == 4
        _qc.close()
    finally:
        shutil.rmtree(_qdir, ignore_errors=True)
    # ...and that is the set cmd_fetch actually checks.
    assert "launch_recheck(conn)" in _insp.getsource(commands.cmd_fetch), (
        "cmd_fetch does not use the launch re-check rule"
    )

    # --- discover: verify, remember, and never touch config.json ----------
    _ddir = tempfile.mkdtemp(prefix="jobhunt-discover-")
    _old_db, _old_disc = paths.DB_PATH, company_boards.DISCOVERED_PATH
    _old_gh, _old_lv, _old_ash = (
        job_sources.fetch_greenhouse,
        job_sources.fetch_lever,
        job_sources.fetch_ashby,
    )
    paths.DB_PATH = os.path.join(_ddir, "jobs.db")
    company_boards.DISCOVERED_PATH = os.path.join(_ddir, "discovered-boards.json")
    settings.load_config = lambda: {"greenhouse_boards": ["already"]}
    # stripe answers, deadco does not - so one is stored and one is remembered
    # as dead, and the next run must not ask about it again.
    job_sources.fetch_greenhouse = lambda t: [{"x": 1}] if t.lower() == "stripe" else []
    job_sources.fetch_lever = lambda t: [{"x": 1}]
    job_sources.fetch_ashby = lambda t: []
    try:
        # Explicit path, not the default: the guard further down forbids a
        # bare db_connect() in here, and it is right to. Rows go in through
        # the real upsert so this test cannot drift from the real schema.
        _c = database.db_connect(paths.DB_PATH)
        for _i, _u in enumerate(
            (
                "https://boards.greenhouse.io/stripe/jobs/1",
                "https://boards.greenhouse.io/deadco/jobs/2",
                "https://jobs.lever.co/spotify/abc",
                "https://boards.greenhouse.io/already/jobs/3",
                "https://remotive.com/remote-jobs/plain-1",
            )
        ):
            _j = postings.make_job(
                "test", f"Title {_i}", "Co", ident=f"disc-{_i}", url=_u, description=""
            )
            _j["score"], _j["reasons"], _j["track"] = 1, "", "remote"
            database.upsert(_c, _j)
        _c.commit()
        _c.close()

        _buf, _so = io.StringIO(), sys.stdout
        _kept = []
        try:
            sys.stdout = _buf
            commands.cmd_discover(found_jobs=_kept)
        finally:
            sys.stdout = _so
        _out1 = _buf.getvalue()
        # The jobs it downloaded to test each board are handed back, so the
        # launch stores them instead of fetching those boards again.
        assert len(_kept) == 2, f"discovered boards' jobs were dropped: {_kept}"
        _store = company_boards.load_discovered(company_boards.DISCOVERED_PATH)
        assert "stripe" in _store.get("greenhouse_boards", []), _store
        assert "spotify" in _store.get("lever_boards", []), _store
        assert "deadco" not in _store.get("greenhouse_boards", []), (
            "a board that answered nothing was stored anyway"
        )
        assert "greenhouse:deadco" in _store.get("rejected", {}), (
            "a dead board was not remembered, so it gets re-polled forever"
        )
        # A board already in config.json must not be re-verified.
        assert "already" not in str(_store.get("greenhouse_boards")), _store

        # Second run: nothing new, and the dead one is not asked about again.
        _asked = []
        job_sources.fetch_greenhouse = lambda t: _asked.append(t) or []
        _buf2, _so = io.StringIO(), sys.stdout
        try:
            sys.stdout = _buf2
            commands.cmd_discover()
        finally:
            sys.stdout = _so
        assert _asked == [], f"re-polled known boards: {_asked}"
        assert "Nothing new" in _buf2.getvalue(), _buf2.getvalue()

        # The merge is what the collector actually uses.
        _merged = company_boards.merge_board_tokens(
            {"greenhouse_boards": ["already"]},
            "greenhouse_boards",
            company_boards.load_discovered(company_boards.DISCOVERED_PATH),
        )
        assert _merged == ["already", "stripe"], _merged
    finally:
        paths.DB_PATH = _old_db
        company_boards.DISCOVERED_PATH = _old_disc
        settings.load_config = _old_cfg_fn
        job_sources.fetch_greenhouse = _old_gh
        job_sources.fetch_lever = _old_lv
        job_sources.fetch_ashby = _old_ash
        shutil.rmtree(_ddir, ignore_errors=True)

    # discover must never write to config.json. The user's edits live there.
    _dsrc = _insp.getsource(commands.cmd_discover)
    assert "config.json" not in _dsrc.replace("config.json is never", ""), (
        "cmd_discover mentions writing config.json"
    )
    assert "open(DISCOVERED_PATH" in _dsrc or "DISCOVERED_PATH + " in _dsrc, (
        "discover is not writing to its own file"
    )

    # --- "hybrid" in a culture blurb is not a hybrid job ------------------
    # exclude_remote_only kills a remote posting outright, and it was reading
    # the whole description. Six of forty realistic remote postings died on
    # the sentence "we operate a hybrid work model" - including DevOps and
    # SRE roles in Europe the user can actually take. The scope rule above already
    # reads the location field only, for exactly this reason; this check did
    # not. A word in a benefits blurb describes the company, not the job.

    def _rscore(title, loc, desc):
        return scorer.score_job(
            postings.make_job(
                "remotive", title, "Co", location=loc, tags="remotive", description=desc
            ),
            _hcfg,
        )[0]

    # Boilerplate must not kill the posting.
    for _blurb in (
        "We operate a hybrid work model and value flexibility.",
        "Our teams are hybrid-friendly and distributed.",
        "Occasional on-site visits to customers may be needed.",
        "We have onsite perks at our hubs for those nearby.",
    ):
        assert _rscore("DevOps Engineer", "Europe", "Python, Linux, Kubernetes. " + _blurb) > 0, (
            "a remote posting was killed by culture boilerplate: " + _blurb
        )

    # A job that really is hybrid still dies - said in the title...
    assert _rscore("DevOps Engineer (Hybrid)", "Europe", "Python, Linux, Kubernetes.") < 0, (
        "a hybrid job in the title was let through"
    )
    # ...or in the location, which is where a board states the arrangement.
    assert _rscore("DevOps Engineer", "Hybrid - Milano", "Python, Linux, Kubernetes.") < 0, (
        "a hybrid job in the location was let through"
    )
    # ...or stated in the description as a requirement on THIS role, which is
    # the one description signal worth trusting.
    for _real in (
        "You will be in the office 3 days a week.",
        "This role requires relocation to Berlin.",
        "Candidates must relocate to our Dublin office.",
    ):
        assert _rscore("DevOps Engineer", "Europe", "Python, Linux, Kubernetes. " + _real) < 0, (
            "a genuine office requirement was let through: " + _real
        )

    # An office phrase in a NEGATED or OPTIONAL sentence is not a
    # requirement. Remote ads talk about offices constantly - to say you
    # don't have to go to one, or that you may if you like. retag applies
    # these rules to everything already stored, so a phrase that misfires
    # does not just drop new postings, it filters jobs the user already has.
    for _ok in (
        "This role does not require relocation.",
        "No relocation required.",
        "We offer relocation assistance if you want to move.",
        "You do not need to be willing to relocate.",
        "Zero days in the office - we are fully remote.",
        "You can work from our office or from home, your choice.",
        "No need to commute to our office.",
        "In-office attendance is optional.",
        "There is no requirement to attend our office.",
        "Relocation to Berlin is available but never expected.",
        # These DO contain a surviving phrase, so they exercise the
        # guard rather than the trimmed list.
        "You are not required to relocate.",
        "Never requires relocation.",
        "You will not be in the office 3 days a week unless you want to.",
    ):
        _sc = scorer.score_job(
            postings.make_job(
                "remotive",
                "DevOps Engineer",
                "Co",
                location="Europe",
                tags="remotive",
                description="Python, Linux. " + _ok,
            ),
            _hcfg,
        )[0]
        assert _sc > 0, f"a remote job was dropped by a negated phrase: {_ok}"

    # ...while the real requirement still fires.
    for _no in (
        "You will be in the office 3 days a week.",
        "This role requires relocation to Berlin.",
        "Candidates must relocate to our Dublin office.",
        "You are required to relocate within 3 months.",
        "Two days per week in the office is mandatory.",
    ):
        _sc = scorer.score_job(
            postings.make_job(
                "remotive",
                "DevOps Engineer",
                "Co",
                location="Europe",
                tags="remotive",
                description="Python, Linux. " + _no,
            ),
            _hcfg,
        )[0]
        assert _sc < 0, f"a real office requirement was let through: {_no}"

    # The two negation checks are layered on purpose, not duplicated. If
    # someone later decides one is redundant and deletes it, this says which
    # case each one is actually carrying.
    assert not term_match.has_term("no relocation required here", "relocation required"), (
        "has_term stopped handling negation immediately before the term"
    )
    assert term_match.has_term("this is not an unpaid internship", "unpaid"), (
        "has_term now handles distant negation too - if that is deliberate, "
        "phrase_is_asserted may be redundant; check before deleting either"
    )
    assert not geography.phrase_is_asserted("this is not an unpaid internship", "unpaid"), (
        "phrase_is_asserted stopped covering the wider window"
    )
    assert geography.phrase_is_asserted("unpaid internship, no stipend", "unpaid"), (
        "phrase_is_asserted was fooled by a negative after the phrase"
    )

    # exclude_terms has the same trap, and it is a hard -100 before anything
    # else runs. "relocation required" ships in the default list, so a
    # posting whose selling point is "No relocation required." was thrown
    # out by that very sentence.

    def _xs(desc):
        return scorer.score_job(
            postings.make_job(
                "remotive",
                "DevOps Engineer",
                "Co",
                location="Europe",
                tags="remotive",
                description="Python, Linux. " + desc,
            ),
            _xcfg,
        )[0]

    assert _xs("No relocation required.") > 0, (
        "a posting was excluded by the sentence saying it was suitable"
    )
    assert _xs("This is not an unpaid internship.") > 0, "negated 'unpaid'"
    assert _xs("No security clearance required.") > 0, "negated clearance"

    # The guard must NOT excuse a real exclusion that happens to contain a
    # negative of its own. This is why only the text BEFORE the phrase is
    # read: "US only, no exceptions" has a "no" in it, and reading the whole
    # sentence would wave through exactly the job that must be dropped.
    assert _xs("US only, no exceptions.") < 0, (
        "a US-only posting was let through by its own 'no exceptions'"
    )
    assert _xs("Unpaid internship, no stipend.") < 0, "unpaid was excused"
    assert _xs("This role requires relocation to Berlin, no exceptions.") < 0, (
        "a relocation requirement was excused by a trailing negative"
    )
    # And a plain assertion is still caught.
    assert _xs("Relocation required for this role.") < 0, "plain assertion"

    # Setting your own onsite_requirements must ADD to the built-ins, not
    # replace them. This project has shipped that bug four times -
    # remote_scopes, score_terms, guarded_terms, exclude_domains - and every
    # time it silently disabled the defaults for anyone with the key set.
    _mcfg = dict(_hcfg, onsite_requirements=["must wear a hat"])
    assert (
        scorer.score_job(
            postings.make_job(
                "remotive",
                "DevOps Engineer",
                "Co",
                location="Europe",
                tags="remotive",
                description="Python. In the office 3 days a week.",
            ),
            _mcfg,
        )[0]
        < 0
    ), "a custom onsite_requirements list replaced the built-in phrases"
    assert (
        scorer.score_job(
            postings.make_job(
                "remotive",
                "DevOps Engineer",
                "Co",
                location="Europe",
                tags="remotive",
                description="Python. You must wear a hat.",
            ),
            _mcfg,
        )[0]
        < 0
    ), "a custom onsite_requirements phrase was ignored"

    # --- a maths posting must score on maths, not by accident -------------
    # The xAI "AI Tutor, Math" posting scored 36 on the word "ai" and zero
    # on mathematics, because "statistics" and "statistica" were the only
    # maths terms in the whole vocabulary. It reached the dashboard by luck.
    _mcfg = {
        "remote_terms": ["remote"],
        "exclude_terms": [],
        "score_terms": _mvocab,
        "locations": ["northport"],
        "min_score": 10,
        "min_relevance": 10,
        "sources": ["jobicy"],
    }
    for _t, _d in (
        (
            "AI Tutor, Math",
            "Evaluate model reasoning in mathematics: linear "
            "algebra, calculus, differential equations.",
        ),
        (
            "Quantitative Analyst",
            "Linear algebra, probability theory, numerical methods, convex optimization.",
        ),
        ("Tutor di Matematica", "Algebra lineare, analisi matematica, equazioni differenziali."),
        # One cluster each, so removing any single term fails a case. A
        # posting naming four maths subjects passes on whichever one
        # survives and proves nothing about the other three.
        ("Tutor", "Calculus only."),
        ("Analyst", "Probability theory only."),
        ("Engineer", "Numerical methods only."),
        ("Scientist", "Convex optimization only."),
        ("Researcher", "Discrete mathematics only."),
    ):
        _sc, _why, _ = scorer.score_job(
            postings.make_job("jobicy", _t, "Co", location="Worldwide", tags="", description=_d),
            _mcfg,
        )
        assert _sc > 0, f"{_t!r} scores nothing on mathematics: {_why}"
    # ...and it must be the maths doing it, not a stray "ai" in the title.
    _noai = scorer.score_job(
        postings.make_job(
            "jobicy",
            "Tutor, Math",
            "Co",
            location="Worldwide",
            tags="",
            description="Linear algebra, calculus, differential equations, probability theory.",
        ),
        _mcfg,
    )
    assert _noai[0] > 0, (
        f"a maths posting with no 'ai' anywhere in it still scores nothing: {_noai[1]}"
    )
    assert "mathematic" in _noai[1] or "algebra" in _noai[1] or "calculus" in _noai[1], (
        f"the score did not come from the mathematics: {_noai[1]}"
    )

    # --- company cooldowns ------------------------------------------------
    # SoundForge accepts two applications per 90 days. The user sent two, and
    # everything after that went nowhere - but the tool kept surfacing,
    # drafting and queueing SoundForge postings, because nothing in it knew
    # a COMPANY could be closed. A cooldown is per company, not per posting:
    # a new SoundForge listing fetched tomorrow has to be held too.
    _cdir = tempfile.mkdtemp(prefix="jobhunt-cool-")
    _cdb = os.path.join(_cdir, "jobs.db")
    _now = datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc)
    try:
        _cc = database.db_connect(_cdb)

        def _ins(ident, company, title, status="new", at=""):
            _j = postings.make_job(
                "test",
                title,
                company,
                ident=ident,
                url=f"http://cool/{ident}",
                description="Python.",
            )
            _j["score"], _j["reasons"], _j["track"] = 30, "", "remote"
            database.upsert(_cc, _j)
            _cc.execute(
                "UPDATE jobs SET status=?, status_at=? WHERE uid=?", (status, at, f"test:{ident}")
            )

        # The user's real situation: two SoundForge applications, 6 and 5 days ago.
        _ins("e1", "SoundForge", "Data Engineer", "applied", (_now - _td(days=6)).isoformat())
        _ins("e2", "Soundforge", "AI Engineer", "applied", (_now - _td(days=5)).isoformat())
        _ins("e3", "SoundForge Inc.", "Backend Engineer", "shortlist")
        _ins("e4", "SoundForge - Ireland", "Platform Engineer", "new")
        _ins("o1", "Keystone", "Python Engineer", "shortlist")
        _ins("n1", "", "Junior Systems Administrator", "new")
        _ins("old", "Oldco", "Analyst", "applied", (_now - _td(days=200)).isoformat())
        _cc.commit()

        # One company, however the boards spell it.
        _k = cooldowns.company_key("SoundForge")
        assert _k and all(
            cooldowns.company_key(c) == _k
            for c in ("Soundforge", "SoundForge Inc.", "SoundForge - Ireland")
        ), [
            cooldowns.company_key(c)
            for c in ("SoundForge", "Soundforge", "SoundForge Inc.", "SoundForge - Ireland")
        ]
        assert cooldowns.company_key("Keystone") != _k

        # A posting with no company name cannot start a cooldown - otherwise
        # every nameless Jooble posting would be frozen at once.
        try:
            cooldowns.set_cooldown(_cc, "", days=90, now=_now)
            raise AssertionError("a cooldown was set on an empty company name")
        except ValueError:
            pass

        # Counted from the user's FIRST application inside the window, not from
        # the day the user presses the button: 90 days from six days ago is 84
        # days from now. Counting from today would hold the user back six days
        # longer than the company does.
        _info = cooldowns.set_cooldown(_cc, "SoundForge", days=90, now=_now)
        assert _info["days_left"] == 84, _info
        # An application from 200 days ago is outside the window and does
        # not count: the cooldown starts today.
        assert cooldowns.set_cooldown(_cc, "Oldco", days=90, now=_now)["days_left"] == 90

        _cool = cooldowns.cooled_companies(_cc, now=_now)
        assert _k in _cool, _cool
        assert cooldowns.company_key("Keystone") not in _cool

        # Ends on its own. The day after, SoundForge is open again and the
        # ending is announced for two weeks, then quietly dropped.
        _later = _now + _td(days=85)
        assert _k not in cooldowns.cooled_companies(_cc, now=_later), "the cooldown did not end"
        _note = [n for n in cooldowns.cooldown_notices(_cc, now=_later) if n["key"] == _k]
        assert _note, "nothing reminded him that SoundForge is open again"
        assert _note[0]["waiting"] == 2, (
            f"the reminder does not say how many postings are waiting for him: {_note}"
        )
        assert not [
            n
            for n in cooldowns.cooldown_notices(_cc, now=_now + _td(days=84 + 15))
            if n["key"] == _k
        ], "the reminder never goes away"

        # The dashboard: every SoundForge posting held, whatever the
        # spelling, with the days counting down; nothing else touched.
        _page = dashboard.dashboard_page(_cc, now=_now)

        def _row(uid):
            _i = _page.index(f"setStatus('{uid}'")
            return _page[_page.rindex("<tr", 0, _i) : _i]

        for _u in ("test:e3", "test:e4"):
            assert 'data-cool="1"' in _row(_u), f"{_u} is not held"
        for _u in ("test:o1", "test:n1"):
            assert 'data-cool="0"' in _row(_u), f"{_u} was held by mistake"
        assert "84 days left" in _page, "the countdown is not on the page"
        assert 'id="c-cool"' in _page, "there is no Cooldown tab"
        # SoundForge x4 and Oldco are cooled; Keystone and the nameless
        # posting are not. The counts are what the tabs open with, before
        # any script runs.
        assert 'id="c-cool">5<' in _page, "the Cooldown tab count is wrong"
        assert 'id="c-all">2<' in _page, "cooled postings are still counted in All"
        assert "tab==='cool'" in _page, "the Cooldown tab filters nothing"
        assert "function setCooldown" in _page and "'/cooldown'" in _page, (
            "there is no button to start a cooldown"
        )

        # A database from before application dates were recorded must not
        # crash the button; it simply counts from today.
        _old = sqlite3.connect(":memory:")
        _old.execute("CREATE TABLE jobs (uid TEXT, company TEXT, status TEXT)")
        _old.execute("INSERT INTO jobs VALUES ('x','Acme','applied')")
        assert cooldowns.set_cooldown(_old, "Acme", days=30, now=_now)["days_left"] == 30
        _old.close()

        # Pressed on a posting, it finds the company from the posting.
        _cc2 = database.db_connect(_cdb)
        _r = cooldowns.cooldown_request(_cc2, "test:o1", 60, now=_now)
        assert _r["company"] == "Keystone" and _r["days_left"] == 60, _r
        try:
            cooldowns.cooldown_request(_cc2, "test:n1", 90, now=_now)
            raise AssertionError("a nameless posting started a cooldown")
        except ValueError as _exc:
            assert "company" in str(_exc).lower(), _exc
        # Zero days ends it early - and removes it, so ending a cooldown
        # yourself does not then announce "Keystone is taking applications
        # again" as if it had news. A zero-day cooldown is also instantly
        # inactive, so checking only cooled_companies passed with the
        # removal deleted; the reminder is where the difference shows.
        cooldowns.cooldown_request(_cc2, "test:o1", 0, now=_now)
        assert cooldowns.company_key("Keystone") not in cooldowns.cooled_companies(_cc2, now=_now)
        assert not [
            c
            for c in cooldowns.all_cooldowns(_cc2, now=_now)
            if c["key"] == cooldowns.company_key("Keystone")
        ], "ending a cooldown early left it on record"
        assert not [
            n
            for n in cooldowns.cooldown_notices(_cc2, now=_now)
            if n["key"] == cooldowns.company_key("Keystone")
        ], "ending a cooldown early announced it as news"
        _cc2.close()
        _cc.close()
    finally:
        shutil.rmtree(_cdir, ignore_errors=True)

    # The live server must use the page builder that knows about cooldowns,
    # and must answer the button. A helper nothing calls has fooled this
    # project several times.
    _srv = _insp.getsource(dashboard.Handler)
    assert "dashboard_page(" in _srv, "the live dashboard does not render cooldowns"
    assert '"/cooldown"' in _srv and "cooldown_request(" in _srv, (
        "the server does not answer the Cooldown button"
    )

    # --- the dashboard shows every posting, and counts every posting -----
    # The user's All tab read exactly 999. The page loaded only the top 1,200 rows
    # and counted inside them, so 1,299 new postings plus 201 filtered ones
    # came out as "All 999" - and the more got filtered, the LOWER All went
    # (3,500 new + 500 filtered read 700). The cap existed because the
    # in-page sort re-read every row on every comparison: 12 seconds a click
    # at 10,000 rows. The sort now reads each row once.
    _bdir = tempfile.mkdtemp(prefix="jobhunt-big-")
    try:
        _bc = database.db_connect(os.path.join(_bdir, "jobs.db"))
        for _i in range(1500):
            _j = postings.make_job(
                "test",
                f"Analyst {_i}",
                f"Co{_i}",
                ident=f"b{_i}",
                url=f"http://big/{_i}",
                description="Python.",
            )
            _j["score"], _j["reasons"], _j["track"] = 50, "", "remote"
            database.upsert(_bc, _j)
        # the filtered ones score higher, so they took the slots first
        _bc.execute(
            "UPDATE jobs SET status='filtered', score=90 "
            "WHERE uid IN (SELECT uid FROM jobs LIMIT 201)"
        )
        _bc.commit()
        _bpage = dashboard.dashboard_page(_bc)
        _bc.close()
        _bcount = dict(re.findall(r'id="c-(\w+)">(\d+)<', _bpage))
        assert _bcount.get("all") == "1299", (
            f"All shows {_bcount.get('all')} of 1299 stored postings"
        )
        assert _bcount.get("filtered") == "201", _bcount
        assert len(re.findall(r"<tr\s", _bpage)) == 1500, (
            "some stored postings are not on the dashboard at all"
        )
    finally:
        shutil.rmtree(_bdir, ignore_errors=True)
    # ...and the sort must stay cheap enough to allow that: keys read once,
    # not inside the comparator.
    _sortjs = _bpage.split("function sortRows(){", 1)[1].split("\n}\n", 1)[0]
    _cmp = (
        _sortjs.split("keyed.sort(", 1)[1].split(");", 1)[0]
        if "keyed.sort(" in _sortjs
        else _sortjs
    )
    assert "dataset" not in _cmp and "key(" not in _cmp, (
        "the sort comparator reads the page again; 10,000 rows took 12 s a click"
    )

    # --- what the market asks for that the user's record never mentions ----------
    # A letter for an "AI Tutor, Math" role talked about sensor data and
    # business insights. Nothing was broken: facts.md contained no
    # mathematics at all, so the drafter had nothing to cite, and
    # score_terms contained none either, so the posting scored on the word
    # "ai" and reached the dashboard by accident. A whole pillar of an
    # engineering degree was invisible, and a bad letter was the only thing
    # that surfaced it. This turns that into a number.
    _gdir = tempfile.mkdtemp(prefix="jobhunt-gaps-")
    paths.DB_PATH = os.path.join(_gdir, "jobs.db")
    paths.HERE = _gdir
    settings.load_config = lambda: {"score_terms": {"python": 16, "ai": 13}}
    try:
        with open(os.path.join(_gdir, "facts.md"), "w", encoding="utf-8") as _fh:
            _fh.write(
                "## skills\n- Python\n## education\n"
                "### M.Sc. Computer Engineering\n"
                "- AI and Robotics specialization\n"
            )
        _c = database.db_connect(paths.DB_PATH)
        for _i, (_t, _d) in enumerate(
            (
                (
                    "AI Tutor, Math",
                    "linear algebra, calculus, differential equations, probability theory",
                ),
                (
                    "Quantitative Analyst",
                    "linear algebra, probability theory, numerical methods, Python",
                ),
                (
                    "ML Research Engineer",
                    "mathematics: linear algebra, calculus, probability theory",
                ),
                ("Data Scientist", "probability theory, linear algebra, calculus, Python"),
                ("Backend Engineer", "Python, REST APIs, Docker"),
                # Boilerplate every advert carries. Without it in the fixtures,
                # deleting the noise filter changes nothing and the filter is
                # untested.
                (
                    "Developer",
                    "Requirements: experience with the role. Responsibilities and qualifications.",
                ),
                (
                    "Analyst",
                    "Requirements: experience with the role and "
                    "responsibilities. Qualifications preferred.",
                ),
                (
                    "Consultant",
                    "Experience required. Requirements and responsibilities. Qualifications.",
                ),
            )
        ):
            _j = postings.make_job(
                "test", _t, "Co", ident=f"gap{_i}", url=f"http://x/{_i}", description=_d
            )
            _j["score"], _j["reasons"], _j["track"] = 20, "", "remote"
            database.upsert(_c, _j)
        # Only what the user APPLIED to counts. Everything above is marked
        # applied; the rows below are postings the collector brought in and
        # the user never chose, and a term they all share must not be reported -
        # it describes the market's noise, not the jobs the user is going for.
        _c.execute("UPDATE jobs SET status='applied' WHERE uid LIKE 'test:gap%'")
        for _i in range(6):
            _j = postings.make_job(
                "test",
                f"Warehouse {_i}",
                "Co",
                ident=f"noapply{_i}",
                url=f"http://y/{_i}",
                description="Forklift licence and pallet handling.",
            )
            _j["score"], _j["reasons"], _j["track"] = 20, "", "local"
            database.upsert(_c, _j)
        _c.commit()
        _c.close()
        _buf, _so = io.StringIO(), sys.stdout
        try:
            sys.stdout = _buf
            commands.cmd_gaps(top=20)
        finally:
            sys.stdout = _so
        _out = _buf.getvalue().lower()
        for _want in ("linear algebra", "probability", "calculus"):
            assert _want in _out, (
                f"the gap report missed {_want!r}, which four of five stored "
                f"postings asked for:\n{_out}"
            )
        # Read the reported phrases as a list, not by string-matching the
        # whole report - a substring check here passes for the wrong reason
        # the moment the wording changes.
        _listed = []
        for _line in _buf.getvalue().split("\n"):
            _parts = _line.strip().split(None, 1)
            if len(_parts) == 2 and _parts[0].isdigit():
                _listed.append(_parts[1].strip().lower())
        assert "linear algebra" in _listed, _listed
        assert not any("forklift" in _p or "pallet" in _p for _p in _listed), (
            f"postings he never applied to were read into the gap report: {_listed}"
        )
        assert "applied to" in _buf.getvalue().lower(), (
            "the report does not say it only read the jobs he applied to:\n" + _buf.getvalue()
        )
        # ...and it must be reported under the right heading. "linear
        # algebra" IS in the scoring vocabulary now and is NOT in that
        # facts file, so it belongs in the scored-but-unwritten bucket -
        # the one the maths letter came from. Reporting it as "nowhere in
        # your setup" would send the user to fix the wrong file.
        assert "SCORED BUT NOT IN YOUR RECORD" in _buf.getvalue(), _buf.getvalue()
        _head = _buf.getvalue().index("SCORED BUT NOT IN YOUR RECORD")
        _tailpos = _buf.getvalue().find("ASKED FOR OFTEN")
        _first = _buf.getvalue()[_head : _tailpos if _tailpos > 0 else None]
        assert "linear algebra" in _first.lower(), (
            "'linear algebra' is scored but missing from facts.md, and was "
            f"not reported in that bucket:\n{_buf.getvalue()}"
        )
        # Something the user already has must NOT be reported as a gap.
        assert "python" not in _listed, (
            f"'python' is in his skills and was reported as missing: {_listed}"
        )
        # A single word that only occurs inside a reported phrase is noise.
        assert "algebra" not in _listed, f"'algebra' listed next to 'linear algebra': {_listed}"
        assert "linear" not in _listed, _listed
        # ...and boilerplate every advert carries is not a finding. Checked
        # per WORD inside every reported phrase: asserting on exact single
        # words missed it entirely, because the dedup pass had already
        # folded "role" into "the role" and "experience" into "experience
        # with", so the bare words were gone while the phrases remained.
        for _n, _ph in [(0, x) for x in _listed]:
            for _w in _ph.split():
                assert _w not in scorer._GAP_NOISE, (
                    f"boilerplate {_w!r} reported as a gap, inside {_ph!r}: {_listed}"
                )
        # A phrase must not span a comma. "linear algebra, calculus" became
        # "algebra calculus", a subject nobody asked for and nobody has.
        assert "algebra calculus" not in _listed, (
            "a reported phrase spans a comma, so it names something no "
            f"posting actually asked for: {_listed}"
        )
        for _ph in _listed:
            assert not _ph.endswith(" only"), f"a phrase ran past a full stop: {_ph!r}"
    finally:
        (paths.DB_PATH, paths.HERE, settings.load_config) = _og
        shutil.rmtree(_gdir, ignore_errors=True)

    # --- the fetch reports kept-per-source, not just fetched --------------
    # The fetch printed "remotive: 312" and, four lines later, a dashboard
    # with one remote job in it. Both numbers were true and neither was the
    # one that mattered. This drives the real cmd_fetch against a stub feed
    # and reads what it prints.
    _fdir = tempfile.mkdtemp(prefix="jobhunt-fetchcount-")
    _old_db = paths.DB_PATH
    _old_collect, _old_cfg = pipeline.collect, settings.load_config
    paths.DB_PATH = os.path.join(_fdir, "jobs.db")
    _feed = []
    for _i in range(6):  # six US-only: reachable by nobody here
        _feed.append(
            postings.make_job(
                "remotive",
                f"Data Engineer {_i}",
                "Co",
                location="USA",
                tags="remotive",
                description="Python and SQL.",
            )
        )
    for _i in range(2):  # two the user can actually take
        _feed.append(
            postings.make_job(
                "remotive",
                f"Data Engineer EU {_i}",
                "Co",
                location="Europe",
                tags="remotive",
                description="Python and SQL.",
            )
        )
    # Jooble keeps three of four. A board losing a minority is working, and
    # must get no drop-reason line - otherwise the line appears on every
    # source and stops meaning anything.
    for _i in range(3):
        _feed.append(
            postings.make_job(
                "jooble",
                f"Sistemista {_i}",
                "Co",
                location="Northport",
                description="Linux e Active Directory.",
            )
        )
    _feed.append(
        postings.make_job(
            "jooble", "Barista", "Co", location="Northport", description="Servizio al banco."
        )
    )
    pipeline.collect = lambda cfg: list(_feed)
    settings.load_config = lambda: {
        "remote_terms": ["remote"],
        "exclude_terms": [],
        "score_terms": {"python": 10, "sql": 10, "linux": 10, "active directory": 8},
        "locations": ["northport"],
        "min_score": 1,
        "min_relevance": 5,
        "sources": ["remotive", "jooble"],
    }
    _buf, _stdout = io.StringIO(), sys.stdout
    try:
        sys.stdout = _buf
        commands.cmd_fetch()
    finally:
        sys.stdout = _stdout
        paths.DB_PATH = _old_db
        pipeline.collect = _old_collect
        settings.load_config = _old_cfg
        shutil.rmtree(_fdir, ignore_errors=True)
    _out = _buf.getvalue()
    assert "remotive: 2 of 8 kept" in _out, "the fetch is not reporting kept-per-source:\n" + _out
    # Six of eight dropped, so the reason is worth naming, and it must be the
    # geography - not the old wrong "neither remote nor in your area".
    assert "mostly remote but tied to" in _out, "the drop reason is missing or wrong:\n" + _out
    assert "jooble: 3 of 4 kept" in _out, _out
    # It dropped one, so it HAS a reason on file - and must still not be
    # given the line, which is what makes this check bite.
    _jline = [l for l in _out.split("\n") if "jooble:" in l][0]
    assert "mostly" not in _jline, (
        "a board that kept three of four was given a drop reason: " + _jline
    )

    # Every board listed as remote-only must actually be treated as remote.
    # jobicy was added as a source after the Remotive fix and was never put
    # in REMOTE_ONLY_SOURCES, so its postings were dropped as "neither
    # remote nor in your area" - the same bug, a second time.
    for _board in sorted(geography.REMOTE_ONLY_SOURCES):
        _rj = postings.make_job(
            _board, "Engineer", "Co", location="Worldwide", tags="", description="Python work."
        )
        assert "remote" in geography.classify(_rj, _rocfg), (
            f"{_board} is listed as remote-only but is not classified remote"
        )
    # ...and every keyless remote board in DEFAULT_SOURCES is in that list.
    for _board in scorer.DEFAULT_SOURCES:
        if _board in ("arbeitnow",):  # European, lists onsite too
            continue
        assert _board in geography.REMOTE_ONLY_SOURCES, (
            f"{_board} is fetched by default but is not in "
            "REMOTE_ONLY_SOURCES, so its postings will be dropped as "
            "'neither remote nor in your area'"
        )

    # --- the location field says "International"; the posting says not ----
    # xAI, "AI Tutor, Physics": location field "Remote, International", and
    # the description: "LOCATION: Remote (United States, United Kingdom,
    # Canada, Australia, and India)". Italy is not on the list. The scope
    # rule read the field only, stripped "remote" and "international", found
    # nothing left, and called it open to the world.
    #
    # Reading only the field is right for boilerplate - that is what fixed
    # "we operate a hybrid work model". But an explicit "Location:" line or
    # a "Remote (country, country)" list is not boilerplate. It is the
    # employer stating, about this job, who can apply.

    def _geo(loc, desc):
        return scorer.score_job(
            postings.make_job(
                "greenhouse:xai",
                "AI Tutor, Physics",
                "xAI",
                location=loc,
                description=desc + " Physics, calculus.",
            ),
            _gcfg,
        )

    _x = _geo(
        "Remote, International",
        "LOCATION: Remote (United States, United Kingdom, Canada, "
        "Australia, and India); for US-based candidates, please note "
        "that we are unable to hire in Wyoming and Illinois.",
    )
    assert _x[0] < 0, (
        "the xAI posting restricted to US/UK/CA/AU/IN reached the dashboard "
        f"for someone in Italy: {_x[1]}"
    )
    assert "description" in _x[1].lower(), (
        f"the reason does not say where the restriction came from: {_x[1]}"
    )

    # A list that includes somewhere the user CAN work from is open.
    for _desc in (
        "LOCATION: Remote (Europe, United States)",
        "Location: Remote - EMEA",
        "Candidates must be based in Italy or Spain.",
        "Remote (Worldwide)",
        "Location: Remote, EU only",
    ):
        _r = _geo("Remote", _desc)
        assert _r[0] > 0, f"a list including his region was dropped: {_desc!r} -> {_r[1]}"

    # An explicit restriction to elsewhere is dropped.
    for _desc in (
        "You must be based in the United States.",
        "Open only to candidates based in Canada.",
        "We are only able to hire candidates located in the UK.",
    ):
        _r = _geo("Remote", _desc)
        assert _r[0] < 0, f"an explicit restriction was ignored: {_desc!r} -> {_r[1]}"

    # Negated, it is the opposite statement. Written with NO open word after
    # it: the first version ended "- we hire anywhere", which rescued the
    # job by itself and left the negation check untested.
    for _desc in (
        "No need to be based in the United States.",
        "You do not need to be located in Canada.",
    ):
        _r = _geo("Remote", _desc)
        assert _r[0] > 0, f"a negated restriction was read as a restriction: {_desc!r} -> {_r[1]}"

    # The parenthetical form on its own, not on a "Location:" line - the
    # xAI text matches both patterns, so it never tested this one alone.
    _r = _geo("Remote", "This role is Remote (United States and Canada only).")
    assert _r[0] < 0, f"a 'Remote (country, country)' list was ignored: {_r[1]}"

    # Not a restriction: offices, history, a parenthetical that names no place.
    for _desc in (
        "We have offices in San Francisco and London.",
        "Founded in the United States in 2015.",
        "Remote (but please overlap a few hours with CET).",
    ):
        _r = _geo("Remote", _desc)
        assert _r[0] > 0, f"boilerplate was read as a restriction: {_desc!r} -> {_r[1]}"

    # --- a remote-only board does not have to say "remote" ----------------
    # On Remotive, Himalayas and the rest, the location field says which
    # countries the employer can hire in - "USA", "Europe", "EMEA" - not
    # whether the job is remote. classify() looked for the word "remote"
    # there, never found it, and threw the posting away before the geography
    # rule could decide anything. Nine of sixteen typical Remotive rows died
    # that way, including the Europe and EMEA ones the user can take.
    for _loc in ("Europe", "EMEA", "Worldwide", "Anywhere", "USA"):
        _j = postings.make_job(
            "remotive",
            "Data Engineer",
            "Co " + _loc,
            location=_loc,
            tags="remotive",
            description="Python and SQL data pipelines.",
        )
        assert "remote" in geography.classify(_j, _rcfg), (
            f"a Remotive posting in {_loc!r} was not treated as remote"
        )
    # ...and a board that is NOT remote-only still needs the evidence.
    _onsite = postings.make_job(
        "jooble",
        "Data Engineer",
        "Co",
        location="Milano",
        description="Python and SQL data pipelines.",
    )
    assert "remote" not in geography.classify(_onsite, _rcfg), "a Jooble posting was assumed remote"

    # The geography rule then decides, which is the point: Europe and EMEA
    # are reachable, the US ones are not, and the reason given is the real
    # one rather than "neither remote nor in your area".
    _kept, _geo = [], []
    for _loc in ("Worldwide", "Anywhere", "Europe", "EMEA", "USA", "USA, Canada", "India"):
        _j = postings.make_job(
            "remotive",
            "Data Engineer",
            "Co " + _loc,
            location=_loc,
            tags="remotive",
            description="Python and SQL data pipelines.",
        )
        _sc, _why, _ = scorer.score_job(_j, _rcfg)
        (_kept if _sc > 0 else _geo).append((_loc, _why))
    assert [l for l, _ in _kept] == ["Worldwide", "Anywhere", "Europe", "EMEA"], _kept
    assert all("tied to" in w for _, w in _geo), _geo

    # Remotive's default limit is every active listing, so asking for 200 was
    # capping a feed that would otherwise return the lot.
    # Naming the bug in a comment is not committing it, so the comment goes
    # before the needle does. (_code_only is defined further down, with the
    # cross-file checks; this is the same strip, one line of it.)
    _fetch_src = "\n".join(
        _ln.split("#", 1)[0] for _ln in _insp.getsource(job_sources.fetch_remotive).split("\n")
    )
    assert ("limit" + "=") not in _fetch_src, "the Remotive fetch is capping itself again"

    # --- a blocked board is not fetched at all ----------------------------
    # weworkremotely and remoteok are fetched DIRECTLY, not relayed, and both
    # now charge to reach the application - so every posting they return
    # costs a request and a dashboard row that cannot be acted on. Filtering
    # the rows afterwards still pays for them.
    _bcfg = {
        "sources": ["remotive", "remoteok", "himalayas", "wwr", "arbeitnow", "jooble"],
        "remote_terms": ["remote"],
        "exclude_terms": [],
        "score_terms": {"python": 8, "sql": 8},
        "locations": ["northport"],
        "min_score": 0,
    }
    assert scorer.source_excluded("remoteok", _bcfg) == "remoteok.com"
    assert scorer.source_excluded("wwr", _bcfg) == "weworkremotely.com"
    for _keep in ("remotive", "himalayas", "arbeitnow", "jooble"):
        assert not scorer.source_excluded(_keep, _bcfg), _keep

    # ...and the rows already stored go too, matched on the link's host.
    for _src, _url in (
        ("remoteok", "https://remoteok.com/remote-jobs/12345"),
        ("wwr", "https://weworkremotely.com/remote-jobs/xyz"),
    ):
        _j = postings.make_job(
            _src,
            "Senior Python Dev",
            "Acme " + _src,
            url=_url,
            location="Remote",
            tags=_src,
            description="Python, SQL.",
        )
        _sc, _why, _ = scorer.score_job(_j, _bcfg)
        assert _sc < 0 and "excluded board" in _why, (_src, _sc, _why)
    # a board that is NOT blocked still scores
    _ok = postings.make_job(
        "remotive",
        "Data Analyst",
        "Initech",
        url="https://remotive.com/remote-jobs/55",
        location="Remote",
        tags="remotive",
        description="Python, SQL.",
    )
    assert scorer.score_job(_ok, _bcfg)[0] > 0, "an allowed board was blocked too"

    # Reversible: allow_domains wins over the default block list, so nothing
    # here is a decision you cannot take back.
    _allowed = dict(_bcfg, allow_domains=["remoteok.com"])
    assert not scorer.source_excluded("remoteok", _allowed), (
        "allow_domains does not put a board back"
    )
    assert scorer.source_excluded("wwr", _allowed) == "weworkremotely.com", (
        "allow_domains released a board it was not given"
    )
    # ...and the defaults merge under the config rather than replacing it.
    assert "jobleads.com" in scorer.excluded_domains(_bcfg), (
        "the built-in block list is not applied"
    )
    assert "mysite.com" in scorer.excluded_domains(dict(_bcfg, exclude_domains=["mysite.com"])), (
        "a domain added in config.json is being discarded"
    )

    # --- an accidental Applied must be undoable ---------------------------
    # The Applied button became a dead badge with no click handler, so a
    # mis-click was permanent as far as the page was concerned: the only way
    # back was pressing Save and understanding that it meant "not applied".
    _ap = dashboard.render_dashboard([])
    _js = _ap[_ap.index("function renderActions") : _ap.index("function parseQuery")]
    assert "'shortlist', 'done'" in _js, "the Applied badge has no undo again"
    assert "click to undo" in _js, "the undo is not discoverable"
    # ...and it asks first, because un-applying a job you really did apply to
    # is exactly as easy a mistake in the other direction.
    # The message itself, not the word "confirm" - that appears in the helper
    # whether or not the undo passes one, so the first version of this check
    # passed with the confirmation removed.
    assert "It goes back to Saved" in _js, "undo fires without confirming"

    # --- when you pressed it ----------------------------------------------
    # Nothing recorded the time of a status change, so two jobs marked
    # applied by accident looked like every other applied row.
    _n = datetime.now(timezone.utc)
    for _delta, _want in (
        (_td(seconds=20), "just now"),
        (_td(minutes=7), "7m ago"),
        (_td(hours=3), "3h ago"),
        (_td(days=1), "yesterday"),
        (_td(days=5), "5d ago"),
    ):
        assert liveness.ago_label((_n - _delta).isoformat(timespec="seconds"), _n) == _want, (
            _delta,
            liveness.ago_label((_n - _delta).isoformat(timespec="seconds"), _n),
        )
    assert liveness.ago_label("") == "" and liveness.ago_label("whenever") == "", (
        "a missing or unparseable stamp must render nothing, not a wrong age"
    )

    _wdb = os.path.join(_tf.mkdtemp(), "when.db")
    _wc = database.db_connect(_wdb)
    assert "status_at" in [c[1] for c in _wc.execute("PRAGMA table_info(jobs)")], (
        "the status_at column was not added"
    )
    for _ident, _title in (("w1", "Just Applied"), ("w2", "Applied Earlier")):
        _j = postings.make_job(
            "x",
            _title,
            "Co " + _ident,
            ident=_ident,
            url="http://x/" + _ident,
            location="Northport",
            description="Python.",
        )
        _j["score"], _j["reasons"], _j["track"] = 50, "python +12", "local"
        database.upsert(_wc, _j)
    _wc.execute(
        "UPDATE jobs SET status='applied', status_at=? WHERE uid='x:w1'",
        (_n.isoformat(timespec="seconds"),),
    )
    _wc.execute(
        "UPDATE jobs SET status='applied', status_at=? WHERE uid='x:w2'",
        ((_n - _td(days=4)).isoformat(timespec="seconds"),),
    )
    _wc.commit()
    _wpage = dashboard.render_dashboard(
        _wc.execute("SELECT * FROM jobs WHERE uid IN ('x:w1','x:w2')").fetchall()
    )
    _wc.close()
    for _chunk in re.split(r"<tr\s", _wpage)[1:]:
        if ">Just Applied</a>" in _chunk:
            assert "just now" in _chunk, "a fresh action shows no time"
        if ">Applied Earlier</a>" in _chunk:
            assert "4d ago" in _chunk, _chunk[:200]
            assert "just now" not in _chunk

    # --- IT operations is part of the user's record too ---------------------------
    # "Responsabile IT" at Wyser, Northport, 60k, was disqualified with "scored
    # 0 on skills" while its description named sistemistico, infrastruttura
    # informatica, help desk, sistemi informativi, amministrazione dei server,
    # reti, Windows and Linux. Eight phrases for work the user has done - the
    # vocabulary was built around AI, data and security and covered none of
    # it. config.json is the user's and is never shipped over, so this has to live
    # in code and merge underneath it.
    # The relevance gate is what disqualified it, so the test needs a config
    # that has one - the bare fixture above does not, and without it a
    # cleaning job in Northport qualifies on the location bonus alone.
    _itcfg = dict(cfg, min_relevance=12, bonus_terms={"northport": 14})
    _itjob = postings.make_job(
        "jooble", "Responsabile IT", "Wyser", location="Northport", description=_itdesc
    )
    _its, _itwhy, _ittrack = scorer.score_job(_itjob, _itcfg)
    assert _its > 0, f"an IT manager role in Northport still scores {_its}: {_itwhy}"
    assert _ittrack == "local", _ittrack
    for _t in ("Sistemista Junior", "Tecnico Informatico", "IT Support Specialist"):
        _j = postings.make_job(
            "x",
            _t,
            "Co " + _t,
            location="Northport",
            description="Gestione reti e server, help desk interno, assistenza informatica.",
        )
        assert scorer.score_job(_j, _itcfg)[0] > 0, _t

    # ...and none of it may let the junk back in. A location alone must still
    # not qualify anything.
    for _t, _d in (
        ("Addetto alle pulizie", "Pulizie uffici e scale."),
        ("Barista", "Preparazione caffe e servizio al banco."),
        ("Magazziniere", "Carico e scarico merci ai reparti."),
        ("Store Manager Trainee", "Gestione punto vendita."),
    ):
        _j = postings.make_job("x", _t, "Co " + _t, location="Northport", description=_d)
        assert scorer.score_job(_j, _itcfg)[0] < 0, f"{_t} qualified on location alone"

    # "it" is the commonest word in English and ordinary in Italian copy, so
    # it is guarded: capitals, or a context word that makes it a department.
    _chatty = postings.make_job(
        "x",
        "Receptionist",
        "Hotel",
        location="Northport",
        description="You will greet guests and make it a "
        "pleasant stay. It is a varied role and it "
        "suits someone who enjoys it.",
    )
    assert scorer.score_job(_chatty, _itcfg)[0] < 0, (
        "the pronoun 'it' is scoring as the IT department"
    )

    # Defaults merge UNDER config, both for terms and for guards. Each was
    # "config or defaults", so a config that defined the key at all silently
    # discarded every built-in - the same flaw as the remote scopes.
    _narrow = dict(_itcfg, score_terms={"python": 8})
    assert scorer.score_job(_itjob, _narrow)[0] > 0, (
        "the config's score_terms is replacing the defaults again"
    )
    _owned = dict(_itcfg, score_terms=dict(_itcfg["score_terms"], **{"responsabile it": 99}))
    assert "responsabile it +99" in scorer.score_job(_itjob, _owned)[1], (
        "a weight set in config.json is not winning over the default"
    )
    assert "it" in term_match.guard_map(dict(_itcfg, guarded_terms={"ai": ["machine"]})), (
        "the config's guarded_terms is replacing the defaults again"
    )

    # --- the fixtures must be removable from a real database --------------
    # Three blocks used a bare db_connect(), so every selftest run inserted
    # "Dead One", "Skipped Job", "Fresh Remote" and the rest into the user's own
    # jobs.db. The repair must take those out and leave everything else,
    # including a real posting whose uid merely contains the same letters.
    _rdb = os.path.join(_tf.mkdtemp(), "repair.db")
    _rc = database.db_connect(_rdb)
    for _ident, _title, _src in (
        ("12345", "Programmatore Python", "jooble"),
        ("addon-77", "Data Analyst", "greenhouse"),
        ("999", "Stage Informatica", "jooble"),
    ):
        _j = postings.make_job(
            _src,
            _title,
            "Co " + _ident,
            ident=_ident,
            url="http://x/" + _ident,
            location="Remote",
            description="Python.",
        )
        _j["score"], _j["reasons"], _j["track"] = 40, "python +12", "remote"
        database.upsert(_rc, _j)
    for _ident, _title in (
        ("dd1", "Dead One"),
        ("pl1", "Skipped Job"),
        ("sr1", "Fresh Remote"),
        ("oo1", "Too1"),
    ):
        _j = postings.make_job(
            "x",
            _title,
            "Co " + _ident,
            ident=_ident,
            url="http://x/" + _ident,
            location="Remote",
            description="Python.",
        )
        _j["score"], _j["reasons"], _j["track"] = 40, "python +12", "remote"
        database.upsert(_rc, _j)
    _rc.commit()
    _rc.close()
    assert database.repair_selftest_junk(_rdb) == 4
    _rc = database.db_connect(_rdb)
    _left = sorted(r["title"] for r in _rc.execute("SELECT title FROM jobs"))
    _rc.close()
    assert _left == ["Data Analyst", "Programmatore Python", "Stage Informatica"], _left
    # "addon-77" contains "dd" and must survive - a fragment match would have
    # deleted a real posting.
    assert "Data Analyst" in _left, "the repair deleted a real posting"
    assert database.repair_selftest_junk(_rdb) == 0, "the repair is not idempotent"
    # ...and it must not CREATE a database. sqlite3.connect makes an empty
    # file for a path that does not exist, which is how the selftest kept
    # touching the real jobs.db after every other write had been moved out.
    _absent = os.path.join(_tf.mkdtemp(), "nothing-here.db")
    assert database.repair_selftest_junk(_absent) == 0
    assert not os.path.exists(_absent), "the repair created a database where there was none"

    # --- sorting by date, for the boards that publish one -----------------
    # Only some feeds give a date: Remotive, RemoteOK, Himalayas and company
    # boards usually do, Jooble mostly does not. So "Newest posted" needs the
    # undated ones to sort LAST rather than count as new, and "Recently
    # found" exists because first_seen is known for every posting.
    # Its own database. Sharing test_db let these rows reach later
    # blocks: three of them are status='shortlist', which put them at
    # the front of the liveness-check queue and failed a test that has
    # nothing to do with them.
    _sconn = database.db_connect(os.path.join(_tf.mkdtemp(), "sort.db"))
    # Distinct companies: upsert deduplicates on company+title, so reusing
    # one company silently dropped three of the four rows and the test then
    # failed on a count rather than on the sort.
    for ident, title, posted, score, st, alive in _spec:
        j = postings.make_job(
            "x",
            title,
            "Co " + ident,
            ident=ident,
            url="http://x/" + ident,
            location="Remote",
            description="Python.",
            posted_at=posted,
        )
        j["score"], j["reasons"], j["track"] = score, "python +12", "remote"
        database.upsert(_sconn, j)
        _sconn.execute("UPDATE jobs SET status=?, alive=? WHERE uid=?", (st, alive, j["uid"]))
    _sconn.commit()
    _spage = dashboard.render_dashboard(
        _sconn.execute(
            "SELECT * FROM jobs WHERE uid IN ('x:sr1','x:sr2','x:sr3','x:sr4')"
        ).fetchall()
    )
    _sconn.close()

    # "Last actioned" is how you find the job you just applied to without
    # reading the title: it is the newest action, so it comes first.
    assert 'value="acted"' in _spage, "no way to sort by what you last touched"
    assert "data-acted=" in _spage, "the rows carry no action time to sort on"
    # An expired or skipped row IS an action, so this one sort must not bury
    # the dead ones the way the others do.
    assert "deadLast" in _spage, "the dead-last rule is still applied to the actioned sort"

    assert 'id="sort"' in _spage, "no way to change the sort"
    for opt in ('value="fit"', 'value="posted"', 'value="found"'):
        assert opt in _spage, opt
    assert "function sortRows()" in _spage, "the sort is not implemented"
    assert "sortRows();" in _spage.split("function applyFilter(){", 1)[1][:300], (
        "applyFilter does not reorder, so the sort only hits visible rows"
    )
    assert "jh_sort" in _spage, "the sort choice is not remembered"

    for chunk in re.split(r"<tr\s", _spage)[1:]:
        _want = [t for _, t, _, _, _, _ in _spec if ">" + t + "</a>" in chunk]
        if not _want:
            continue
        _srows.append(
            {
                "title": _want[0],
                "score": float(re.search(r'data-score="(\d+)"', chunk).group(1)),
                "age": re.search(r'data-age="([^"]*)"', chunk).group(1),
                "dead": " gone" in chunk,
            }
        )
    assert len(_srows) == 4, _srows
    # The dated rows carry a number, the undated one carries nothing - not a
    # zero, which would have made it the newest posting on the board.
    _by = {r["title"]: r for r in _srows}
    assert _by["No Date Board"]["age"] == "", _by["No Date Board"]
    assert float(_by["Fresh Remote"]["age"]) < float(_by["Old Remote"]["age"])

    def _order(mode):
        def k(r):
            if mode == "posted":
                return float(r["age"]) if r["age"] else float("inf")
            return -r["score"]

        return [r["title"] for r in sorted(_srows, key=lambda r: (r["dead"], k(r), -r["score"]))]

    assert _order("posted") == ["Fresh Remote", "Old Remote", "No Date Board", "Dead But Fresh"], (
        _order("posted")
    )
    assert _order("fit") == ["Old Remote", "No Date Board", "Fresh Remote", "Dead But Fresh"], (
        _order("fit")
    )
    # A confirmed-dead posting is last in every sort, however fresh or
    # well-scoring it is. Still visible, because the check can be wrong.
    for _m in ("fit", "posted"):
        assert _order(_m)[-1] == "Dead But Fresh", (_m, _order(_m))

    # Every verdict you make on a posting has to be visible ON the row, not
    # inferred from which tab you happen to be looking at.
    #
    # The expired pill only fired on alive == 0, so a posting YOU marked
    # expired in the submit queue carried no badge and looked identical to a
    # live one. Skipped had no badge at all.
    # Its own database. Sharing test_db let these rows reach later
    # blocks: three of them are status='shortlist', which put them at
    # the front of the liveness-check queue and failed a test that has
    # nothing to do with them.
    pconn = database.db_connect(os.path.join(_tf.mkdtemp(), "pills.db"))
    for ident, title, st, alive, _ in _pill_rows:
        j = postings.make_job(
            "x",
            title,
            "Co",
            ident=ident,
            url="http://x/" + ident,
            location="Remote",
            description="Python.",
        )
        j["score"], j["reasons"], j["track"] = 40, "python +12", "remote"
        database.upsert(pconn, j)
        pconn.execute("UPDATE jobs SET status=?, alive=? WHERE uid=?", (st, alive, j["uid"]))
    pconn.commit()
    ppage = dashboard.render_dashboard(
        pconn.execute(
            "SELECT * FROM jobs WHERE uid IN ('x:pl1','x:pl2','x:pl3','x:pl4','x:pl5')"
        ).fetchall()
    )
    pconn.close()
    for chunk in re.split(r"<tr[\s>]", ppage):
        for _, title, st, alive, want in _pill_rows:
            if title not in chunk:
                continue
            got = [
                m[1]
                for m in re.findall(r"pill (\w+)'>([\w ]+)<", chunk)
                if m[1] in ("skipped", "expired", "applied")
            ]
            assert got == want, (title, st, alive, got, want)
    # Amber, not red: skipping is a reversible decision, expired is the
    # posting being gone. They must not read the same at a glance.
    assert ".pill.skipped{" in ppage, "the skipped badge has no style"
    assert ".pill.gone{" in ppage

    assert 'data-dead="1"' in dpage, "expired rows are not marked for the tab"
    assert dpage.count('data-dead="1"') == 2, dpage.count('data-dead="1"')
    assert 'data-tab="dead"' in dpage, "no tab to put them in"
    # Still rendered, never deleted: the check can be wrong and a silent
    # deletion would cost a job without saying so.
    assert "Dead One" in dpage and "Skipped One" in dpage, (
        "an expired posting must still be reachable, just out of the way"
    )
    # ...and they are not counted in All, which is what put them back in view
    assert '<span class="count" id="c-dead">2</span>' in dpage, dpage[:0]
    assert '<span class="count" id="c-all">1</span>' in dpage, (
        "expired jobs are still being counted in the main pool"
    )

    # Both exclusions have to be in the client-side filter too, or the rows
    # are hidden from the count and still shown in the table.
    assert "tr.dataset.dead === '1'" in dpage, (
        "inTab cannot keep expired rows out of the other tabs"
    )

    # --- NULL sorts first in SQLite, and that was the other half ---------
    # "(alive = 0)" is NULL for a posting nothing has checked, and NULL sorts
    # FIRST ascending - so never-checked postings led every list ahead of the
    # ones known to be live, and the oldest saves are exactly the ones most
    # likely to have closed by the time you reach them.
    for ident, alive, score in (("oo1", 0, 90), ("oo2", None, 80), ("oo3", 1, 70)):
        j = postings.make_job(
            "x",
            "T" + ident,
            "Co",
            ident=ident,
            url="http://x/" + ident,
            location="Remote",
            description="Python.",
        )
        j["score"], j["reasons"], j["track"] = score, "python +12", "remote"
        database.upsert(_tabconn, j)
        _tabconn.execute(
            "UPDATE jobs SET status='shortlist', alive=? WHERE uid=?", (alive, j["uid"])
        )
        uids[j["uid"]] = ident
    _tabconn.commit()
    got = [
        uids[r["uid"]]
        for r in _tabconn.execute(
            "SELECT uid FROM jobs WHERE status='shortlist' "
            "AND uid IN ('x:oo1','x:oo2','x:oo3') "
            "ORDER BY CASE WHEN alive IS NULL THEN 1 WHEN alive = 0 THEN 2 "
            "              ELSE 0 END, score DESC"
        )
    ]
    assert got == ["oo3", "oo2", "oo1"], f"live first, unchecked next, gone last - got {got}"
    # the old expression, kept as the thing not to go back to
    old_order = [
        uids[r["uid"]]
        for r in _tabconn.execute(
            "SELECT uid FROM jobs WHERE status='shortlist' "
            "AND uid IN ('x:oo1','x:oo2','x:oo3') "
            "ORDER BY (alive = 0), score DESC"
        )
    ]  # xfile-ok: proves the old bug
    assert old_order[0] == "oo2", "the NULL-first behaviour this guards against has changed"
    _tabconn.close()

    # Both order-by sites must use the CASE form.
    dash_src = (
        _insp.getsource(dashboard.Handler.do_GET) if hasattr(dashboard.Handler, "do_GET") else ""
    )
    assert "(alive " + "= 0), score DESC" not in dash_src, (
        "the dashboard went back to the NULL-first ordering"
    )

    # --- retag must not resurrect what you threw out ---------------------
    rt = _insp.getsource(commands.cmd_retag)
    assert '"expired", "skipped"' in rt, (
        "retag can overwrite your own expired/skipped verdict again"
    )
    assert "confirmed_gone" in rt, "retag can bring a confirmed-dead posting back as 'new'"

    # --- boards that charge you to apply ---------------------------------
    # Jooble indexes other boards and relays whatever they list, so a
    # subscription wall arrives on the dashboard looking like any other job
    # and the first you know of it is the paywall. Its link is a masked
    # it.jooble.org/away/ redirect, so the board name has to be found in the
    # "source" tag or the company field instead.
    paywalled = dict(ital, exclude_domains=["jobleads.com", "talent.com"])
    relay = postings.make_job(
        "jooble",
        "Software Engineer",
        "Corvant",
        url="https://it.jooble.org/away/-1056740574124185361",
        location="Northport",
        tags="Full-time, jobleads.com",
        description="Sviluppo software, Python, machine learning.",
    )
    s_relay, why_relay, _ = scorer.score_job(relay, paywalled)
    assert s_relay < 0, f"a paywalled relay still scored {s_relay}"
    assert "jobleads" in why_relay, why_relay

    # ...the same posting is fine once the board is not blocked. It takes
    # allow_domains now: the block list ships with defaults, so simply
    # omitting exclude_domains no longer un-blocks anything.
    assert scorer.score_job(relay, dict(ital, allow_domains=["jobleads.com"]))[0] > 0, (
        "the posting itself was the problem, not the board"
    )

    # the host, when the link is not masked
    direct = postings.make_job(
        "x",
        "Software Engineer",
        "Corvant",
        url="https://www.jobleads.com/job/99",
        location="Northport",
        tags="",
        description="Sviluppo software, Python, machine learning.",
    )
    assert scorer.score_job(direct, paywalled)[0] < 0, "the link host was not checked"

    # ...and the company field, which some relays fill with their own name
    named = postings.make_job(
        "jooble",
        "Software Engineer",
        "JobLeads",
        url="https://it.jooble.org/away/-1",
        location="Northport",
        tags="Full-time",
        description="Sviluppo software, Python, machine learning.",
    )
    assert scorer.score_job(named, paywalled)[0] < 0, "the company field was not checked"

    # A blocked domain must not swallow an innocent one. "notjobleads.com"
    # ends with the same letters and is a different site.
    for innocent_url, innocent_tags in (
        ("https://notjobleads.com/job/1", ""),
        ("https://jobs.lever.co/acme/1", "Full-time, acme careers"),
        ("https://it.jooble.org/away/-2", "Full-time, Corvant careers"),
    ):
        ok = postings.make_job(
            "x",
            "Software Engineer",
            "Acme",
            url=innocent_url,
            location="Northport",
            tags=innocent_tags,
            description="Sviluppo software, Python, machine learning.",
        )
        assert scorer.score_job(ok, paywalled)[0] > 0, innocent_url

    # retag has to be able to apply this too. It rebuilds the job from the
    # database row, and left the url out — so the one command whose job is to
    # apply current rules to everything could not see the link host.
    assert '"description", "url"' in _inspect.getsource(commands.cmd_retag), (
        "cmd_retag dropped url again; the board filter cannot see the link"
    )

    # the capital letter alone is enough to believe it
    caps = postings.make_job(
        "x",
        "Applied AI Engineer",
        "Co",
        location="Remote",
        description="Work on AI products with a small team.",
    )
    s_caps, why_caps, _ = scorer.score_job(caps, ital)
    assert s_caps > 0, f"a real AI job was blocked by the guard ({why_caps})"
    assert "ai +13" in why_caps, why_caps

    # ...and so is a nearby context word, even in lowercase and in Italian
    low = postings.make_job(
        "x",
        "Sviluppatore",
        "Co",
        location="Northport",
        description="Lavorerai su progetti di ai e machine learning.",
    )
    assert scorer.score_job(low, ital)[0] > 0, "lowercase 'ai' next to ML should count"

    # an ALL-CAPS Italian heading must not pass as an acronym
    shout = postings.make_job(
        "x",
        "Addetto Vendita",
        "OVS",
        location="Northport",
        description="PERCORSO RIVOLTO AI NEOLAUREATI. Vendita assistita.",
    )
    assert scorer.score_job(shout, ital)[0] < 0, "all-caps Italian heading beat the guard"

    # 'ml' must not score off a volume in a lab or retail ad
    mls = postings.make_job(
        "x",
        "Addetto Laboratorio",
        "Co",
        location="Northport",
        description="Preparazione di campioni da 500 ml in provetta.",
    )
    assert scorer.score_job(mls, dict(ital, score_terms={"ml": 11, "python": 12}))[0] < 0, (
        "'ml' scored off millilitres"
    )

    # two guarded terms must not vouch for each other: "ai" lists "ml" as
    # context and "ml" lists "ai", so a care-worker ad once scored 48 on
    # "supporto ai familiari" plus "500 ml".
    circ = postings.make_job(
        "x",
        "Operatore Socio Sanitario",
        "Co",
        location="Northport",
        description="Assistenza ai pazienti, supporto ai familiari. "
        "Somministrazione di 500 ml di soluzione.",
    )
    s_circ, why_circ, _ = scorer.score_job(circ, dict(ital, score_terms={"ai": 13, "ml": 11}))
    assert s_circ < 0, f"guarded terms are still vouching for each other: {why_circ}"
    # ...while a genuine AI/ML title still gets both
    both = postings.make_job(
        "x",
        "AI/ML Engineer",
        "Co",
        location="Remote",
        description="ai/ml engineer for recommendation systems.",
    )
    assert scorer.score_job(both, dict(ital, score_terms={"ai": 13, "ml": 11}))[0] > 0, (
        "'ai/ml' in a title stopped scoring"
    )

    # --- expiry: a verdict only on clear evidence -------------------------
    for status, url, body in dead_cases:
        assert liveness.liveness_verdict(status, url, body) == "dead", (status, body[:40])

    # Ambiguous responses must never be called dead: being blocked or rate
    # limited says nothing about the job, and burying a live one is the
    # expensive mistake.
    for status in (401, 403, 429, 500, 502, 503):
        assert liveness.liveness_verdict(status, "https://x/j/1", "") == "unknown", status
    assert liveness.liveness_verdict(200, "https://x/j/1", live_page) == "live"
    assert liveness.liveness_verdict(200, "https://x/j/1", "") == "live"
    # accents and curly apostrophes must not hide a match
    assert liveness.liveness_verdict(200, "https://x/j", "<p>Offerta scaduta</p>") == "dead"

    noon = datetime(2026, 11, 25, 12, tzinfo=timezone.utc)
    for stamp in (
        "2026-11-20T10:00:00Z",
        "2026-11-20 10:00:00",
        "Thu, 20 Nov 2026 10:00:00 +0000",  # the T in "Thu" is not ISO
        "2026-11-20",
        "20 Nov 2026",
        "20.11.2026",
        "2026/11/20",
    ):
        assert liveness.age_days(stamp, noon) == 5, (stamp, liveness.age_days(stamp, noon))
    assert liveness.age_days("") is None and liveness.age_days("whenever") is None, (
        "a date the feed didn't give must not become an age"
    )
    assert liveness.age_days("2026-11-25T09:00:00Z", noon) == 0, "today is not old"

    samples = [
        postings.make_job(
            "test",
            "Remote Sales Development Rep",
            "Acme",
            url="http://x/1",
            description="Remote role, outbound sales.",
        ),
        postings.make_job(
            "test",
            "Remote Python Support Engineer",
            "Globex",
            url="http://x/2",
            description="Remote. Python and SDR tooling.",
        ),
        postings.make_job(
            "test",
            "Unpaid Remote Intern",
            "Initech",
            url="http://x/3",
            description="Unpaid remote internship.",
        ),
        postings.make_job(
            "test",
            "Python Developer",
            "Illy",
            location="Northport, Italy",
            url="http://x/4",
            description="On site in Northport. Python.",
        ),
        postings.make_job(
            "test",
            "Diesel Mechanic",
            "Initech",
            location="Bologna",
            url="http://x/5",
            description="Diesel engines. No remote option.",
        ),
        postings.make_job(
            "test",
            "Tirocinio Data Analyst",
            "UniTS",
            location="Northport",
            url="http://x/6",
            description="Tirocinio curriculare a Northport.",
        ),
    ]
    conn = database.db_connect(test_db)
    kept = []
    for job in samples:
        job["score"], job["reasons"], job["track"] = scorer.score_job(job, cfg)
        if job["score"] >= cfg["min_score"]:
            kept.append(job)
            database.upsert(conn, job)
    conn.commit()

    titles = [j["title"] for j in kept]
    assert len(kept) == 4, f"expected 4 kept, got {len(kept)}: {titles}"
    assert "Python Developer" in titles, (
        "a local on-site Northport job must survive — that was the whole point"
    )
    assert "Tirocinio Data Analyst" in titles, "local internship was dropped"
    assert "Diesel Mechanic" not in titles, "job outside your area should be dropped"
    assert "Unpaid Remote Intern" not in titles, "exclude_terms stopped working"

    tracks = {j["title"]: j["track"] for j in kept}
    assert tracks["Python Developer"] == "local", tracks
    assert tracks["Remote Python Support Engineer"] == "remote", tracks

    # 'onsite' kills a remote-only job but must not kill a local one.
    #
    # This case used to read description="Remote but onsite quarterly." and
    # expect -100. That expectation was wrong: flying to the office once a
    # quarter is how distributed companies work, not a reason to throw the
    # job away, and treating it as one is what was eating the DevOps and SRE
    # roles in Europe. The kill now has to come from the title or the
    # location - where a board actually states the arrangement.
    quarterly = postings.make_job(
        "test",
        "Remote Analyst",
        "Co",
        location="Remote",
        url="http://x/7",
        description="Remote role, onsite quarterly meetup.",
    )
    s, why, _ = scorer.score_job(quarterly, cfg)
    assert s != -100, f"a quarterly meetup killed a remote job: {why}"

    onsite_remote = postings.make_job(
        "test",
        "Remote Analyst (Onsite)",
        "Co",
        location="Remote",
        url="http://x/7b",
        description="Data analysis.",
    )
    s, _, _ = scorer.score_job(onsite_remote, cfg)
    assert s == -100, "exclude_remote_only did not fire on a remote-only job"

    # --- remote scope: a job tied to another city is not a remote job -------
    def _track(title, loc, desc):
        j = postings.make_job("t", title, "Co", location=loc, description=desc)
        return scorer.score_job(j, cfg)[2]

    def _survives(title, loc, desc):
        j = postings.make_job("t", title, "Co", location=loc, description=desc)
        return scorer.score_job(j, cfg)[0] > -50

    # A location that places NO restriction must survive. "worldwide" and
    # "global" were in the list but "world", "globally" and "earth" were not,
    # so "Remote, Anywhere in the World" left the word "world" behind and was
    # dropped as a job tied to a place called World. The most open postings on
    # the board were the ones being thrown away - the exact inverse of what
    # this rule is for.
    for _loc in (
        "Remote, Anywhere in the World",
        "Anywhere in the World",
        "Remote, Anywhere on Earth",
        "Remote - Globally",
        "Fully Remote, Global",
        "Remote (Global, Async)",
        "100% Remote, Worldwide",
        "Remote (Any Location)",
        "Remote / Distributed team",
        "Lavoro agile",
        "Smart working",
        "Fully remote - work from anywhere",
    ):
        assert geography.remote_scope_is_open({"location": _loc}, cfg), (
            f"{_loc!r} places no restriction and must not be dropped"
        )
    # ...and the restrictions this rule exists for still bite.
    for _loc in (
        "Remote (US only)",
        "Remote - Paris",
        "Remote within Germany",
        "Remote (India)",
        "Remote, San Francisco Bay Area",
        "Remote, Austin TX",
        "Remote - Spain",
        "Remote, Brazil only",
    ):
        assert not geography.remote_scope_is_open({"location": _loc}, cfg), (
            f"{_loc!r} is tied to a place you cannot work from"
        )

    # The config's list is MERGED with the defaults, never substituted for
    # them. It used to be "cfg.get(...) or DEFAULT_SCOPES", so any config
    # with a remote_scopes key ignored the defaults entirely - and every
    # later improvement to them silently did nothing. Adding "world" to the
    # defaults fixed nothing at all until this changed.
    _narrow = dict(cfg, remote_scopes=["remote"])
    assert geography.remote_scope_is_open({"location": "Remote, Anywhere in the World"}, _narrow), (
        "the config list is replacing the defaults again"
    )
    # ...and a scope only in the config still works.
    _custom = dict(cfg, remote_scopes=["remote", "latam"])
    assert geography.remote_scope_is_open({"location": "Remote, LATAM"}, _custom)
    assert not geography.remote_scope_is_open(
        {"location": "Remote, LATAM"}, dict(cfg, remote_scopes=["remote"])
    ), "a config-only scope is not being honoured"

    assert not _survives(
        "Senior Engineer", "Paris, France", "Great team. Remote-friendly culture."
    ), "a Paris job described as remote-friendly must not count as remote"
    assert not _survives("Backend Dev", "Remote (Germany)", "Remote within Germany."), (
        "remote restricted to another country should be dropped"
    )
    assert not _survives("Analyst", "Remote (US)", "US-based remote."), (
        "US-restricted remote should be dropped"
    )
    assert _survives("ML Engineer", "Remote, EMEA", "Fully remote across EMEA."), (
        "genuinely open remote was dropped"
    )
    assert _survives("Dev", "Remote - Worldwide", "Remote anywhere."), (
        "worldwide remote was dropped"
    )
    assert _survives("DevOps", "", "Remote position, docker."), (
        "a posting with no location must fall back to its description"
    )
    assert (
        _track("Intern", "Remote / Northport", "Tirocinio, remote or Northport") == "remote+local"
    ), "a job open both ways should carry both tracks"

    assert geography.remote_scope_is_open({"location": "Remote, EMEA"}, cfg)
    assert geography.remote_scope_is_open({"location": ""}, cfg)
    assert not geography.remote_scope_is_open({"location": "Amsterdam, Netherlands"}, cfg)
    assert geography.remote_scope_is_open({"location": "Remote - Northport"}, cfg), (
        "your own city must never count as a restriction"
    )

    # --- US-only, said in the title or at the bottom of the advert ----------
    # Wardline: location "Remote", title "(Remote in the U.S.)", last line
    # "Applicants must be authorized to work for any employer in the U.S."
    # All 62 of its postings reached the dashboard and one reached the
    # submit queue, where its form asked for US work authorization.
    for _t in (
        "SecOps Data & Analytics Engineer - North Central region (Remote in the U.S.)",
        "Associate Cloud Security Engineer- AWS- Remote (Anywhere in the U.S.)",
        "AI Security Engineer - Mid-Atlantic region (Remote in VA, MD, PA, NC, DE, NJ, or DC)",
        "Senior Backend Engineer (USA Only, 100% Remote)",
        "Data Analyst - Remote, US",
        "Engineer, Remote (US or Canada)",
        "Developer (Remote, LATAM)",
        "IoT Architect (Americas only)",
        "Junior Product Manager (UK Based)",
    ):
        assert not _survives(_t, "Remote", _ds), f"a US/elsewhere-only title got through: {_t}"
        assert geography.title_location_limit({"title": _t}, cfg), _t
    for _t in (
        "Sales Engineer (US Market)",
        "Data Engineer (EMEA)",
        "Data Engineer - Remote, Europe",
        "ML Engineer (m/f/d)",
        "Backend Engineer - Remote (Anywhere in the World)",
        "Engineer (Remote - Italia)",
        "Engineer (Remote in Europe or US)",
        "Join us - Data Engineer",
        "Analyst (Remote, Worldwide)",
        "Lifecycle Marketing Lead (US b2c subscription only)",
        "Python Developer - Remote, Northport",
    ):
        assert not geography.title_location_limit({"title": _t}, cfg), (
            f"an open title was read as tied to a place: {_t}"
        )
    for _d in (
        "<p>Note: Applicants must be authorized to work for any "
        "employer in the U.S. We are unable to sponsor.</p>",
        "Remote workforce primarily (U.S. based only, some travel).",
        "Candidates must be legally authorized to work in the US or the UK.",
        "You must be eligible to work in Canada.",
        "Must be a U.S. citizen.",
        "This role requires US citizenship due to contracts.",
    ):
        assert not _survives("Data Engineer", "Remote", _ds + _d), (
            f"a US/elsewhere-only description got through: {_d}"
        )
    for _d in (
        "For U.S.-based roles, applicants must be authorized to work in the United States.",
        "If you are located in the US, you must be authorized to work in the United States.",
        "You don't need to be authorized to work in the US.",
        "You must be authorized to work in the EU.",
        "Must be able to work in the U.S. Eastern time zone.",
        "Must be authorized to work in the country where you reside.",
        "Contact us only by email.",
        "BENEFITS - (U.S. only) 100% coverage of medical and dental.",
        "US based applicants only $138,905 - $285,982 USD",
        "The salary range listed applies to US-based candidates only.",
        "Remote hiring. US based applicants only $138,905 - $285,982.",
        "Candidates must be eligible to work in US time zones (EST).",
        "Remote (Worldwide). Must be authorized to work in Italia.",
    ):
        assert _survives("Data Engineer", "Remote", _ds + _d), (
            f"an open description was read as US-only: {_d}"
        )
    # Saved before the check existed: the queue asks the same question.
    assert geography.place_limit(
        {"title": "Data Engineer (Remote in the U.S.)", "location": "Remote", "description": _ds},
        cfg,
    ).startswith("remote but tied to")
    assert (
        geography.place_limit(
            {"title": "Data Engineer", "location": "Remote", "description": _ds}, cfg
        )
        == ""
    )

    # --- a description that merely NAMES your country is not a local job ----
    assert not _survives(
        "Software Engineer Intern - Fullstack - Amsterdam",
        "Amsterdam",
        "We are a European company with offices in Germany, France and Italy. "
        "Join our Amsterdam team.",
    ), "an Amsterdam job must not be local just because its text says Italy"
    assert _track("Data Engineer", "Northport", "Ruolo presso la sede.") == "local"
    assert _track("Tirocinio", "Northport, Italia", "Tirocinio curriculare.") == "local"
    assert _track("Analyst", "Milano, Italia", "Sede Milano.") == "local", (
        "a real Italian location should still register as local"
    )
    assert _track("Dev", "Berlin, Germany", "Our clients are based in Italy and Spain.") == "", (
        "client countries in the description must not place the job"
    )

    # word boundaries: 'sdr' must not match inside 'diesel'/'vessel'-style words
    assert not term_match.has_term("diesel vessel hustler", "esl"), "substring match leaked through"
    assert term_match.has_term("we use python daily", "python")
    # negation: 'no remote work' must not count as a remote job
    assert not term_match.has_term("onsite only, no remote work", "remote"), "negation not handled"
    assert term_match.has_term("remote first team, no remote-only exceptions", "remote")
    dupes = sum(1 for j in kept if database.upsert(conn, j))
    assert dupes == 0, "re-fetch created duplicates"

    conn.execute("UPDATE jobs SET status='applied' WHERE title LIKE 'Python Dev%'")
    conn.commit()
    for job in kept:
        database.upsert(conn, job)
    conn.commit()
    status = conn.execute("SELECT status FROM jobs WHERE title LIKE 'Python Dev%'").fetchone()[0]
    assert status == "applied", "re-fetch clobbered a saved status"

    rows = conn.execute("SELECT * FROM jobs").fetchall()
    page = dashboard.render_dashboard(rows)
    assert "Python" in page and "<table" in page, "dashboard failed to render"
    for label in ("All", "Remote", "Local", "Internships"):
        assert f">{label}<" in page, f"{label} tab missing"
    assert 'data-track="local"' in page, "local track not emitted to the page"
    assert 'data-intern="1"' in page, "internship not flagged to the page"
    assert "pill intern" in page, "internship badge missing"

    # --- search has to see the whole record, not just what is printed ------
    # The employer's name can live in the tags — on a Jooble row that is where
    # the original board or company site lands — and tags were never printed,
    # so searching for a company that was plainly in the database found nothing.
    tagged = postings.make_job(
        "jooble",
        "Cloud Engineer",
        "",
        ident="tagged",
        url="http://x/tagged",
        location="Northport",
        tags="Lumio, tempo pieno",
        description="Python, Kubernetes.",
    )
    tagged["score"], tagged["reasons"], tagged["track"] = 50, "python +12", "local"
    database.upsert(conn, tagged)
    conn.commit()
    tag_row = conn.execute("SELECT * FROM jobs WHERE uid=?", (tagged["uid"],)).fetchone()
    tag_page = dashboard.render_dashboard([tag_row])
    searchable = tag_page.split('data-q="')[1].split('"')[0]
    assert "Lumio" in searchable, "a company name held only in tags is still unsearchable"
    assert "Cloud Engineer" in searchable and "Northport" in searchable, searchable
    assert "tempo pieno" in tag_page, "tags are stored but never shown"
    assert tag_page.count(">jooble<") == 1, "the source pill is printed twice"
    assert 'onclick="tagSearch(this)"' in tag_page, "tags are not clickable"

    # An agency names itself in the first line of the description, not in the
    # company field, so searching for one you had already applied to found
    # nothing while the name sat in the database.
    agency = postings.make_job(
        "jooble",
        "Data Analyst",
        "Azienda Cliente",
        ident="agy",
        url="http://x/agy",
        location="Northport",
        tags="jooble",
        description="Adecco Italia S.p.A. ricerca per azienda "
        "cliente un Data Analyst. SQL e Power BI.",
    )
    agency["score"], agency["reasons"], agency["track"] = 50, "sql +10", "local"
    database.upsert(conn, agency)
    conn.commit()
    arow = conn.execute("SELECT * FROM jobs WHERE uid=?", (agency["uid"],)).fetchone()
    apage = dashboard.render_dashboard([arow])
    assert "Adecco" in apage.split('data-q="')[1].split('"')[0], (
        "an agency named only in the description is unsearchable"
    )
    assert 'id="more"' in apage, "no way to say a match is hidden by a filter"
    assert 'data-tab="' in apage, "setTab cannot find a tab button without one"

    # --- query rotation: same cost per fetch, far more ground covered ------
    assert database.rotate(vocab, 0, 2) == ["a", "b"]
    assert database.rotate(vocab, 2, 2) == ["c", "d"]
    assert database.rotate(vocab, 4, 2) == ["e", "a"], "the window must wrap"
    assert database.rotate(vocab, 7, 3) == ["c", "d", "e"], "offset must wrap too"
    assert database.rotate(vocab, 0, 99) == vocab, "asking for more than exists is fine"
    assert database.rotate([], 3, 2) == []
    # every term gets asked within one full cycle, and none twice in it
    seen_terms, off = [], 0
    for _ in range(len(vocab)):
        window = database.rotate(vocab, off, 2)
        seen_terms += window
        off += len(window)
    assert set(seen_terms) == set(vocab), "a term would never be asked"

    assert database.meta_get(conn, "jooble_offset", 0) == 0, "meta should start empty"
    database.meta_set(conn, "jooble_offset", 6)
    conn.commit()
    assert database.meta_get(conn, "jooble_offset", 0) == 6, "rotation offset did not persist"
    database.meta_set(conn, "jooble_offset", 12)
    assert database.meta_get(conn, "jooble_offset", 0) == 12, "meta did not update in place"
    assert database.meta_get(conn, "nope", 5) == 5, "a missing key must fall back"

    first = commands.jooble_budget_line(conn, jconf)
    assert "6 requests" in first and "494 of 500 left" in first, first
    assert "about 82 more fetches" in first, first  # 494 // 6
    second = commands.jooble_budget_line(conn, jconf)
    assert "488 of 500 left" in second, "spend is not accumulating"
    assert commands.jooble_budget_line(conn, {"_requests": 0}) == "", (
        "a run that asked nothing should say nothing"
    )
    low = commands.jooble_budget_line(
        conn, {"_requests": 6, "request_budget": 500, "queries_per_fetch": 6}
    )
    assert "nearly out" not in low, low
    database.meta_set(conn, "jooble_requests", 495)
    assert "nearly out" in commands.jooble_budget_line(
        conn, {"_requests": 2, "request_budget": 500, "queries_per_fetch": 6}
    ), "no warning near the cap"
    # a one-off `find` spends one request; it must not claim 499 days of runway
    database.meta_set(conn, "jooble_requests", 0)
    one = commands.jooble_budget_line(
        conn, {"_requests": 1, "request_budget": 500, "_per_fetch": 6}
    )
    assert "about 83 more fetches" in one, one
    database.meta_set(conn, "jooble_requests", 0)
    conn.commit()

    # --- expiry, end to end ------------------------------------------------
    # A stub checker stands in for the network: the sandbox cannot reach a job
    # board, so what is tested here is the bookkeeping, not the sites.

    def fake_check(url):
        return verdicts.get(url, ("unknown", "stub"))

    targets = conn.execute(
        "SELECT uid, url, title, company, status, alive FROM jobs WHERE url <> ''"
    ).fetchall()
    assert targets, "no rows with urls to check"
    verdicts[targets[0]["url"]] = ("dead", "")
    verdicts[targets[1]["url"]] = ("live", "")
    tally = liveness.check_jobs(conn, targets, workers=3, checker=fake_check)
    assert tally["dead"] == 1 and tally["live"] == 1, tally
    assert tally["unknown"] == len(targets) - 2, tally

    states = dict(conn.execute("SELECT uid, alive FROM jobs").fetchall())
    assert states[targets[0]["uid"]] == 0, "a dead posting was not recorded"
    assert states[targets[1]["uid"]] == 1, "a live posting was not recorded"
    assert states[targets[2]["uid"]] == -1, (
        "an unreachable posting must stay unknown, not be called dead"
    )

    # an unreachable check must not erase a verdict already on record
    verdicts.clear()
    liveness.check_jobs(conn, targets, workers=2, checker=fake_check)
    assert dict(conn.execute("SELECT uid, alive FROM jobs").fetchall())[targets[0]["uid"]] == 0, (
        "a timeout wiped a real verdict"
    )

    # Same ordering as the dashboard. This test had its own copy of the
    # query, with the old NULL-first expression, which is the duplicated-path
    # smell that produced most of the bugs in this project.
    rows = conn.execute(
        "SELECT * FROM jobs WHERE status NOT IN ('hidden','duplicate') "
        "ORDER BY CASE WHEN alive IS NULL THEN 1 WHEN alive = 0 THEN 2 "
        "              ELSE 0 END, score DESC, first_seen DESC"
    ).fetchall()
    page = dashboard.render_dashboard(rows)
    assert "pill gone" in page, "expired badge missing from the dashboard"
    assert rows[-1]["alive"] == 0, "an expired posting did not sink to the bottom"
    assert targets[0]["title"] in page, "an expired job must still be visible, just demoted"

    # saved jobs are checked before anything else
    conn.execute("UPDATE jobs SET status='shortlist' WHERE uid = ?", (targets[-1]["uid"],))
    conn.commit()
    assert liveness.jobs_to_check(conn, 3, "auto")[0]["uid"] == targets[-1]["uid"], (
        "saved jobs should be first in the check queue"
    )
    assert all(
        r["status"] in ("shortlist", "applied") for r in liveness.jobs_to_check(conn, 50, "saved")
    ), "scope 'saved' leaked"

    # --- the real config must be able to read Italian ----------------------
    # Jooble Italy returns Italian descriptions. English-only scoring made the
    # relevance gate silently delete most local postings.
    real = settings.load_config()
    if real.get("min_relevance"):
        it_keep = [
            (
                "Tirocinio Sviluppo Software",
                "Tirocinio curriculare presso il reparto di sviluppo software. Programmazione.",
            ),
            ("Stage Analisi Dati", "Stage curriculare in analisi dati e statistica."),
            (
                "Tirocinio Intelligenza Artificiale",
                "Tirocinio in ambito intelligenza artificiale e apprendimento automatico.",
            ),
            (
                "Tirocinio Ricerca e Sviluppo",
                "Tirocinio curriculare, ricerca e sviluppo. Ingegneria informatica.",
            ),
        ]
        for title_, desc in it_keep:
            j = postings.make_job("t", title_, "Co", location="Northport", description=desc)
            sc = scorer.score_job(j, real)[0]
            assert sc >= real.get("min_score", 0), (
                f"Italian posting dropped by the relevance gate: {title_} ({sc})"
            )
        for title_, desc in (
            ("Tirocinio Risorse Umane", "Tirocinio curriculare in HR. Selezione del personale."),
            ("Addetto alle pulizie", "Pulizie uffici serali."),
            ("Stage Marketing", "Stage curriculare marketing e social media."),
        ):
            j = postings.make_job("t", title_, "Co", location="Northport", description=desc)
            assert scorer.score_job(j, real)[0] < real.get("min_score", 0), (
                f"irrelevant Italian posting still qualifies: {title_}"
            )

    # --- seniority demotes, it never deletes -------------------------------
    pen = dict(cfg, min_score=12, min_relevance=0, penalty_terms={"senior": 30, "5+ years": 30})
    junior = postings.make_job(
        "t",
        "Python Developer",
        "Co",
        location="Remote",
        description="Python. Great for a first role.",
    )
    senior = postings.make_job(
        "t",
        "Senior Python Developer",
        "Co",
        location="Remote",
        description="Python. 5+ years required.",
    )
    s_jun, _, _ = scorer.score_job(junior, pen)
    s_sen, why_sen, _ = scorer.score_job(senior, pen)
    assert s_sen < s_jun, f"senior role not demoted ({s_sen} vs {s_jun})"
    assert s_sen >= pen["min_score"], (
        f"a penalty pushed a relevant job out of sight entirely ({s_sen})"
    )
    assert "senior -30" in why_sen, why_sen

    # an internship is never a senior role, whatever its description says
    pen_i = dict(
        pen, score_terms={"python": 12}, penalty_terms={"senior": 30, "manager": 20, "5+ years": 30}
    )
    intern = postings.make_job(
        "t",
        "Tirocinio Data Analyst",
        "Co",
        location="Northport",
        description="Tirocinio curriculare. Python. Affiancherai il nostro "
        "team senior e riporterai al manager di reparto.",
    )
    s_int, why_int, _ = scorer.score_job(intern, pen_i)
    assert "senior -30" not in why_int and "manager -20" not in why_int, why_int
    assert "internship: seniority ignored" in why_int, why_int
    plain = postings.make_job(
        "t",
        "Senior Data Analyst",
        "Co",
        location="Northport",
        description="Python. Senior role, 5+ years.",
    )
    assert scorer.score_job(plain, pen_i)[0] < s_int, (
        "a real senior role should still rank below an internship"
    )
    # and the exemption can be switched off
    assert (
        "senior -30" in scorer.score_job(intern, dict(pen_i, penalty_exempt_internships=False))[1]
    )

    # "title:" terms must look at the title only
    tcfg = dict(cfg, min_score=12, min_relevance=0, penalty_terms={"title:staff": 50})
    staff_role = postings.make_job(
        "t",
        "Staff Data Scientist",
        "Co",
        location="Remote",
        description="Python, machine learning.",
    )
    has_staff_word = postings.make_job(
        "t",
        "Data Scientist",
        "Co",
        location="Remote",
        description="Python, machine learning. Join our staff of 40 people.",
    )
    assert scorer.score_job(staff_role, tcfg)[0] < scorer.score_job(has_staff_word, tcfg)[0], (
        "'staff' in a description should not be penalised like a Staff title"
    )
    assert "staff -50" in scorer.score_job(staff_role, tcfg)[1]
    # ...and it still outranks something that fails relevance outright
    junk = postings.make_job(
        "t", "Addetto alle pulizie", "Co", location="Northport", description="Pulizie uffici."
    )
    assert s_sen > scorer.score_job(junk, dict(pen, min_relevance=10))[0]

    # --- the same posting from several boards is ONE job -------------------
    assert database.dupe_key(
        "Gruppo Lumen S.p.A.", "Tirocinio Data Scientist"
    ) == database.dupe_key("Gruppo Lumen", "Tirocinio Data Scientist")
    assert database.dupe_key("Doctolib", "Software Engineer Intern (x/f/m)") == database.dupe_key(
        "Doctolib", "Software Engineer Intern"
    )
    assert database.dupe_key("Acme", "Data Analyst - Remote") == database.dupe_key(
        "Acme", "Data Analyst"
    ), "'remote' in a title is not identity"
    assert database.dupe_key("Acme", "Data Analyst") != database.dupe_key("Acme", "Data Engineer")

    dconn = database.db_connect(test_db)
    for src, uid in (("jooble", "a"), ("arbeitnow", "b"), ("remotive", "c")):
        j = postings.make_job(
            src,
            "Data Scientist",
            "Hera",
            ident=uid,
            url=f"http://x/{uid}",
            location="Northport",
            description="Python, machine learning, data analyst.",
        )
        j["score"], j["reasons"], j["track"] = scorer.score_job(j, cfg)
        database.upsert(dconn, j)
    dconn.commit()
    n = dconn.execute("SELECT COUNT(*) FROM jobs WHERE title='Data Scientist'").fetchone()[0]
    assert n == 1, f"the same posting was stored {n} times"

    # one you already acted on must survive a collapse, not the newer copy
    dconn.execute(
        "INSERT INTO jobs (uid,source,title,company,location,url,"
        "posted_at,salary,tags,description,score,reasons,track,dkey,"
        "status,first_seen,last_seen) VALUES "
        "('dup:1','x','Data Scientist','Hera','Northport','http://y',"
        "'','','','',5,'','local',?,'new','t','t')",
        (database.dupe_key("Hera", "Data Scientist"),),
    )
    dconn.execute("UPDATE jobs SET status='shortlist' WHERE uid LIKE 'jooble%'")
    dconn.commit()
    assert database.collapse_duplicates(dconn) == 1
    kept = dconn.execute(
        "SELECT uid FROM jobs WHERE title='Data Scientist' AND status != 'duplicate'"
    ).fetchall()
    assert len(kept) == 1 and kept[0]["uid"].startswith("jooble"), (
        "collapsing a duplicate threw away the copy you had saved"
    )
    dconn.close()

    # --- a saved job must be un-saveable from the dashboard ----------------
    conn.execute("UPDATE jobs SET status='shortlist' WHERE title LIKE 'Tirocinio%'")
    conn.commit()
    saved_page = dashboard.render_dashboard(conn.execute("SELECT * FROM jobs").fetchall())
    assert "Unsave" in saved_page, "no way to un-save a job you no longer want"
    assert "'new',this)" in saved_page, "Unsave does not return the job to the list"
    # tab counts must be addressable so the filter can keep them honest
    for key in ("all", "remote", "local", "intern"):
        assert f'id="c-{key}"' in saved_page, f"tab count {key} is not updatable"
    assert 'id="savednote"' in saved_page, "no pointer to saved-but-hidden jobs"

    # --- marking applied must be visible, not a silent database change ------
    conn.execute("UPDATE jobs SET status='applied' WHERE title LIKE 'Python Dev%'")
    conn.commit()
    ap = dashboard.render_dashboard(conn.execute("SELECT * FROM jobs").fetchall())
    assert "pill done" in ap, "an applied job carries no badge"
    assert "Applied</button>" in ap and 'class="done"' in ap, (
        "the Applied button looks identical before and after being pressed"
    )
    assert 'id="appliedcount"' in ap, "nowhere shows how many you have applied to"

    # --- acting on a row must not throw you back to the top of the page ----
    assert "location.reload()" not in ap, (
        "a status change still reloads the page, losing your tab and scroll"
    )
    assert "renderActions" in ap, "buttons are not rebuilt from the row's state"
    assert "window.scrollTo(0, keepY)" in ap, "scroll position is not pinned"
    assert 'data-tab="filtered"' in ap, "tabs cannot be restored after a refresh"
    assert "localStorage" in ap and "catch(e){}" in ap, (
        "view memory must not break where storage is unavailable"
    )

    # --- search must not match inside words --------------------------------
    assert "parseQuery" in ap and "matchesQuery" in ap, (
        "search is still a plain substring match: 'ai' would hit 'maintenance'"
    )
    assert "(?<!\\\\w)" in ap, "no word-start anchor in the search matcher"
    assert "toLowerCase().includes(q)" not in ap, "old substring search remains"
    assert 'id="q"' in ap and "exact" in ap, "no hint that quoting means exact"
    # the JS block must reach the browser with its backslashes intact
    assert "\\\\s+" in ap and "\\\\$&" in ap, "regex escapes were mangled on the way into the page"
    conn.execute("UPDATE jobs SET status='new' WHERE title LIKE 'Python Dev%'")
    conn.commit()

    # --- learning from your corrections ------------------------------------
    t1, _ = commands._learn_terms("Tirocinio curriculare, sviluppo software e reti.")
    assert "sviluppo software" in t1, t1
    assert "curriculare sviluppo" not in t1, (
        "a bigram was built across a comma, inventing a phrase nobody wrote"
    )
    t2, _ = commands._learn_terms("Experience with linux. Docker too.")
    assert "linux" in t2 and "linux." not in t2, t2
    assert "linux docker" not in t2, "bigram crossed a full stop"

    ldb = os.path.join(tempfile.mkdtemp(), "learn.db")
    lconn = database.db_connect(ldb)
    for i, (t_, d_) in enumerate(keep + drop):
        # the board name sits in tags, and kept jobs all came from one board:
        # exactly the leak that made "joinrs" the strongest suggestion
        j = postings.make_job(
            "x",
            t_,
            "Joinrs Spa" if i < len(keep) else "Altro Srl",
            ident=f"l{i}",
            url=f"http://x/l{i}",
            location="Northport",
            description=d_,
        )
        j["score"], j["reasons"], j["track"] = 0, "", ""
        database.upsert(lconn, j)
        lconn.execute(
            "UPDATE jobs SET feedback=?, source=?, tags=? WHERE uid=?",
            (
                1 if i < len(keep) else -1,
                "joinrs" if i < len(keep) else "jooble",
                "joinrs" if i < len(keep) else "jooble",
                j["uid"],
            ),
        )
    lconn.commit()
    lconn.close()
    _old, paths.DB_PATH = paths.DB_PATH, ldb
    try:
        import contextlib  # io is imported at module level

        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            commands.cmd_learn()
        out = buf.getvalue()
    finally:
        paths.DB_PATH = _old
    assert "container" in out, f"learn missed the word that separates kept from dropped:\n{out}"
    assert "cloud" not in out, "learn is re-suggesting a term config.json already scores"
    assert "joinrs" not in out, (
        "learn suggested a JOB BOARD name: where a job was listed is not a skill"
    )
    assert "altro" not in out and "spa" not in out, (
        "learn suggested an employer name as if it were a skill"
    )
    assert "advanced" not in out, "filler adjective suggested; it appears in both groups equally"
    assert "pulizie" not in out and "marketing" not in out, (
        f"learn suggested vocabulary from the jobs you rejected:\n{out}"
    )
    assert "pulizie" not in out and "marketing" not in out, (
        f"learn suggested vocabulary from the jobs you rejected:\n{out}"
    )
    shutil.rmtree(os.path.dirname(ldb), ignore_errors=True)

    # --- rejected jobs must be auditable and recoverable -------------------
    conn.execute("UPDATE jobs SET status='filtered' WHERE title LIKE 'Remote Sales%'")
    conn.commit()
    fpage = dashboard.render_dashboard(conn.execute("SELECT * FROM jobs").fetchall())
    assert ">Filtered out<" in fpage, "no way to see what the rules threw away"
    assert 'data-filtered="1"' in fpage, "filtered rows are not marked"
    assert "Bring back" in fpage, "a filtered job cannot be recovered"

    # re-scoring must RESTORE a job that now passes, not leave it rejected
    rdb = os.path.join(_tf.mkdtemp(), "restore.db")
    rconn = database.db_connect(rdb)
    good = postings.make_job(
        "t",
        "Remote Python Developer",
        "Co",
        location="Remote",
        url="http://x/1",
        description="Remote. Python and sales.",
    )
    good["score"], good["reasons"], good["track"] = scorer.score_job(good, cfg)
    database.upsert(rconn, good)
    # pretend an older, stricter config had rejected it
    rconn.execute("UPDATE jobs SET status='filtered', score=-40")
    rconn.commit()
    _old_db, paths.DB_PATH = paths.DB_PATH, rdb
    _quiet, _so = io.StringIO(), sys.stdout
    try:
        # Swallowed: "re-scored 1 jobs" printed underneath "Checking the
        # code..." reads like the self-test just rewrote the user's database.
        sys.stdout = _quiet
        commands.cmd_retag()
    finally:
        sys.stdout = _so
        paths.DB_PATH = _old_db
    rconn.close()
    # Reopened rather than reused, and closed again: Windows will not delete a
    # file while any handle is open on it, so a connection left dangling here
    # silently leaves a temp directory behind on every run.
    bconn = database.db_connect(rdb)
    back = bconn.execute("SELECT status FROM jobs WHERE uid=?", (good["uid"],)).fetchone()[0]
    bconn.close()
    assert back == "new", f"a job rejected under old rules was not brought back (status={back})"
    shutil.rmtree(os.path.dirname(rdb), ignore_errors=True)

    # internship detection, including Italian
    assert dashboard.is_internship(
        {"title": "Tirocinio curriculare", "tags": "", "description": ""}
    )
    assert dashboard.is_internship({"title": "Stage marketing", "tags": "", "description": ""})
    assert dashboard.is_internship(
        {"title": "Data Analyst", "tags": "", "description": "This is an internship."}
    )
    assert not dashboard.is_internship(
        {"title": "Senior Engineer", "tags": "", "description": "Permanent role."}
    )
    assert not dashboard.is_internship(
        {"title": "Internal Tools Engineer", "tags": "", "description": "Build internal tooling."}
    ), "'internal' must not be read as 'intern'"
    conn.close()
    os.remove(test_db)
    print("selftest passed: scoring, dedup, status persistence, dashboard render")
