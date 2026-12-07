import json
import os
import shutil
import sqlite3
import tempfile
import threading
import urllib.request
from http.server import HTTPServer

from jobhunt import paths
from jobhunt.apply import submit_queue
from jobhunt.collect import cooldowns

# ---------------------------------------------------------------- selftest

facts = """## identity
name: Alex Morgan
email: a@b.c

## ats
first_name: Alex
last_name: Morgan
phone: 000 000 0000
linkedin_url: TODO
city: Northport

## experience
### Research Assistant — Eastbridge Institute (Jan 2023 – Feb 2024, Eastbridge)
- Designed and tested an ML-based sensor

### Data Analyst Intern — Northwind Software Development Ltd (Jul 2023 – Sep 2023, Eastbridge)
- Preprocessed and cleaned large datasets
"""

commented = """## ats
first_name: Alex
<!-- date_of_birth and nationality are used ONLY by the Europass renderer,
 which expects them. They are left off the compact CV on purpose: outside
 Europe they invite discrimination. -->
city: Northport
"""

job = {
    "uid": "t:1",
    "title": "ML Engineer",
    "company": "Acme",
    "location": "Remote",
    "source": "test",
    "url": "https://x/1",
}

draft = {
    "letter_opening": "I am applying for this role.",
    "letter_body": ["I analysed 1.2 million tweets."],
    "why_company": "NEEDS_RESEARCH",
    "letter_closing": "Happy to discuss.",
    "cover_letter": "Short letter.",
    "screening_answers": [
        {"question": "Why remote?", "answer": "Because."},
        {"question": "Notice period?", "answer": "[YOUR NOTICE PERIOD]"},
    ],
    "_unsupported": [{"claim": "Invented thing", "why": "not in facts"}],
}

with_fit = dict(draft, fit="Acme asks for Python, and the work above is where I have used it.")

opened = []

real_connect = sqlite3.connect

evil_job = dict(job, title="X<script>alert(1)</script>")


def test_queue_the_queue_has_to_be_workable_without_scrolling():
    fields = submit_queue.load_ats_fields(facts)
    assert fields["first_name"] == "Alex", fields
    assert fields["city"] == "Northport", fields
    assert "linkedin_url" not in fields, "TODO field leaked into the form helper"

    # A multi-line comment is not a pile of form fields. Only its first line
    # starts with "<!--", so the rest used to be parsed as key: value and
    # offered with a copy button, ready to paste into someone's ATS.
    got = submit_queue.load_ats_fields(commented)
    assert got == {"first_name": "Alex", "city": "Northport"}, got
    assert not any("." in k or len(k.split()) > 4 for k in got), got
    assert fields.get("email") == "a@b.c", "identity did not backfill"

    roles = submit_queue.load_roles(facts)
    assert len(roles) == 2, roles
    assert roles[0]["title"] == "Research Assistant", roles[0]
    assert roles[0]["company"] == "Eastbridge Institute", roles[0]
    assert roles[0]["start"] == "Jan 2023" and roles[0]["end"] == "Feb 2024", roles[0]
    assert roles[0]["location"] == "Eastbridge", roles[0]
    assert roles[1]["company"] == "Northwind Software Development Ltd", roles[1]

    page = submit_queue.render(job, draft, "/nope", fields, roles, 3, 7)
    assert "ML Engineer" in page and "Alex" in page
    assert "1.2 million tweets" in page and "Why remote?" in page, (
        "the submit queue is not showing the paragraph-form letter"
    )

    # Nothing in this panel gets copied into an employer's form unless it is
    # sendable as it stands. This page used to manufacture the placeholder
    # itself when why_company was empty, so the PDF was clean and the copy box
    # was not. An instruction to the reader is not part of an application.
    # The fit paragraph is the one paragraph that argues this particular job,
    # and this panel was rebuilding the letter without it: the PDF and the
    # .md had it, the box the user copies out of did not. draft.json now carries
    # the assembled letter, and the fallback below it has to agree.
    pf = submit_queue.render(job, with_fit, "/nope", fields, roles, 3, 7)
    assert "where I have used it" in pf, (
        "the fit paragraph never reached the submit queue's copy box"
    )
    pre = submit_queue.render(
        job,
        dict(with_fit, letter_paragraphs=["Opening sentence.", "Middle.", "Closing."]),
        "/nope",
        fields,
        roles,
        3,
        7,
    )
    assert "Middle." in pre and "where I have used it" not in pre, (
        "the assembled letter in draft.json was ignored in favour of a rebuild"
    )

    assert "ADD ONE SENTENCE" not in page, "the queue still writes its own placeholder"
    assert "NEEDS_RESEARCH" not in page, "NEEDS_RESEARCH reached the copy box"
    assert "YOUR NOTICE PERIOD" not in page, (
        "a placeholder screening answer is still offered as copyable"
    )
    assert "Notice period?" not in page, (
        "an unanswerable screening question should drop with its answer"
    )
    assert "Because." in page, "a real screening answer was dropped"
    # a folder drafted before paragraphs existed must still display
    old_only = {
        k: v for k, v in draft.items() if not k.startswith("letter_") and k != "why_company"
    }
    assert "Short letter." in submit_queue.render(job, old_only, "/nope", fields, roles, 0, 1)
    assert "Invented thing" in page, "unsupported-claim warning missing from submit view"
    assert "Research Assistant" in page, "work history missing"
    assert "3 applied" in page and "7 in queue" in page

    # --- the queue has to be workable without scrolling ---------------------
    assert page.count('class="nav nav') == 2, (
        "the controls should be at the top and the bottom, not only the bottom"
    )
    assert 'class="nav navtop"' in page and 'class="nav navbot"' in page, (
        "the two navs are not distinguishable"
    )
    # ".top" is already the page header and sets justify-content:space-between;
    # reusing it for the nav spread the buttons across the whole width.
    assert 'class="nav top"' not in page, "nav reused the header's class name"
    # Unsave is not Skip. Skip means "not now" and leaves a skipped badge on
    # the dashboard row; Unsave puts the job back in the pool as if it had
    # never been saved, so it can be saved again later without carrying a
    # decision it did not get.
    # "a" acts instantly and the page reloads onto a different job, so an
    # accidental press was unrecoverable here - you had to go to the
    # dashboard and hunt for a title you never read. The next page offers to
    # undo it, for a minute.
    assert 'id="undobar"' in page, "no undo bar after an action"
    assert "function undoLast()" in page, "the undo bar cannot undo"
    assert "jh_last" in page, "the last action is not remembered"
    assert "60000" in page, "the undo offer never expires"
    assert "'shortlist'" in page, "undo must put the job back to saved"
    # A scraped title goes into a <script>, so it must be escaped for that
    # context and not merely JSON-encoded.
    assert "<\\/" in page or "window.__title" in page
    _evil = submit_queue.render(dict(job, title="X</script>alert(1)"), None, "", {}, [], 0, 1)
    assert "</script>alert(1)" not in _evil, "a job title can close the script block"

    assert "Unsave" in page, "no way to unsave from the submit queue"
    assert "'new')" in page, "Unsave does not set the status back to new"
    assert "e.key === 'u'" in page, "unsave has no keyboard shortcut"
    assert "<b>u</b> unsave" in page, "the u shortcut is not documented"
    assert "'skipped')" in page and "'new')" in page, "Skip and Unsave must be separate actions"

    for label in ("Mark applied", "Skip", "Unsave", "Expired", "Hide"):
        assert page.count(f">{label}") >= 2 or page.count(label) >= 2, (
            f"{label} is not on both navs"
        )
    assert "scrollRestoration" in page, "without this the next job loads at the old scroll position"
    assert "if(BUSY) return" in page, "a double tap could skip two jobs"
    for key in ("'x'", "'h'"):
        assert key in page, f"no keyboard shortcut for {key}"

    assert "looks closed" not in page, "a live job was labelled closed"
    dead_page = submit_queue.render(dict(job, alive=0), draft, "/nope", fields, roles, 3, 7)
    assert "looks closed" in dead_page, "no warning on an expired posting"
    assert "Open application form" in dead_page, (
        "an expired posting must still be openable — the check can be wrong"
    )


def test_queue_render():
    empty = submit_queue.render(None, None, "", {}, [], 0, 0)
    assert "Nothing in the queue" in empty


def test_queue_saved_but_only_open_to_people_allowed_to_work_in_the_us():
    # In a temp directory, not the project folder: Windows refuses to delete a
    # file any handle is still open on, so a stray handle would otherwise leave
    # a selftest-apply.db sitting next to your real jobs.db.
    tmpdir = tempfile.mkdtemp(prefix="jobhunt-selftest-")
    real_db, paths.DB_PATH = paths.DB_PATH, os.path.join(tmpdir, "apply.db")
    srv = None
    # Linux happily deletes a file that still has an open handle; Windows
    # refuses, with WinError 32. So a leaked connection is invisible on the
    # machine this is written on and fatal on the machine it runs on. Every
    # connection opened during this block is recorded and checked at the end.

    def tracking_connect(*a, **kw):
        conn = real_connect(*a, **kw)
        opened.append(conn)
        return conn

    def still_open(conn):
        try:
            conn.execute("SELECT 1")
            return True
        except sqlite3.ProgrammingError:  # "Cannot operate on a closed..."
            return False
        except sqlite3.Error:
            return True

    sqlite3.connect = tracking_connect
    try:
        con = sqlite3.connect(paths.DB_PATH)
        con.executescript(
            "CREATE TABLE jobs (uid TEXT PRIMARY KEY, title TEXT, company TEXT,"
            " location TEXT, url TEXT, score INTEGER, status TEXT, source TEXT,"
            " salary TEXT, alive INTEGER DEFAULT -1, checked_at TEXT DEFAULT '');"
        )
        for i, uid in enumerate(("u1", "u2", "u3", "u4")):
            con.execute(
                "INSERT INTO jobs VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (
                    uid,
                    f"Job {i}",
                    "Co",
                    "Remote",
                    "https://x/%s" % uid,
                    90 - i,
                    "shortlist",
                    "test",
                    "",
                    -1,
                    "",
                ),
            )
        con.commit()
        con.close()

        srv = HTTPServer(("127.0.0.1", 0), submit_queue.Handler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        base = "http://127.0.0.1:%d" % srv.server_address[1]

        def post(uid, status):
            req = urllib.request.Request(
                base + "/status",
                data=json.dumps({"uid": uid, "status": status}).encode(),
                headers={"Content-Type": "application/json"},
            )
            with urllib.request.urlopen(req, timeout=5) as r:
                return r.status

        def state(uid):
            c = submit_queue.db()
            row = c.execute("SELECT status, alive FROM jobs WHERE uid=?", (uid,)).fetchone()
            c.close()
            return row["status"], row["alive"]

        assert post("u1", "applied") == 200
        assert state("u1") == ("applied", -1), state("u1")
        assert post("u2", "hidden") == 200
        assert state("u2") == ("hidden", -1), "Hide did not take"
        assert post("u3", "expired") == 200
        assert state("u3") == ("skipped", 0), "Expired must leave the queue AND be recorded as gone"
        c = submit_queue.db()
        assert c.execute("SELECT checked_at FROM jobs WHERE uid='u3'").fetchone()[0], (
            "no timestamp on a manual expiry"
        )
        c.close()

        # Unsave: back to the pool, out of this queue, still on the
        # dashboard where it can be saved again.
        assert post("u1", "new") == 200
        assert state("u1")[0] == "new", state("u1")
        c = submit_queue.db()
        _left = [r["uid"] for r in c.execute("SELECT uid FROM jobs WHERE status='shortlist'")]
        assert "u1" not in _left, "an unsaved job is still in the submit queue"
        # ...and every status change made HERE is stamped, so the dashboard
        # can show "just now" beside it. Actions taken in this queue were not
        # being stamped at all, which is backwards: this is where most jobs
        # get marked.
        # The column is added by jobhunt.py's migration, which this suite
        # does not run - so guarding the assertion on has_column made it
        # vacuous and it passed with the stamping removed. Add the column,
        # then assert for real.
        if not submit_queue.has_column(c, "status_at"):
            c.execute("ALTER TABLE jobs ADD COLUMN status_at TEXT DEFAULT ''")
            c.commit()
        c.close()
        assert post("u1", "shortlist") == 200
        c = submit_queue.db()
        _at = c.execute("SELECT status_at FROM jobs WHERE uid='u1'").fetchone()[0]
        assert _at, "a status change in the queue was not stamped"
        c.close()
        # Put it back where the later tests expect to find it: that post
        # returned u1 to the queue, and a count further down was reading it.
        assert post("u1", "new") == 200
        try:
            post("u4", "nonsense")
            raise AssertionError("the endpoint accepted an unknown status")
        except urllib.error.HTTPError as exc:
            assert exc.code == 400, exc.code
        assert state("u4") == ("shortlist", -1), "a bad request changed a row"

        # with everything resolved, the queue empties rather than repeating
        c = submit_queue.db()
        remaining = c.execute("SELECT COUNT(*) FROM jobs WHERE status='shortlist'").fetchone()[0]
        c.close()  # an unclosed handle here is what broke on Windows
        assert remaining == 1, remaining
        if srv is not None:
            srv.shutdown()  # stop serving
            srv.server_close()  # and release the socket
            srv = None

        # A company on cooldown is held out of the queue. SoundForge takes
        # two applications per 90 days; once both are sent, an SoundForge
        # posting at the top of the queue is twenty minutes of work that
        # goes nowhere.
        c = submit_queue.db()
        c.execute("DELETE FROM jobs")
        for _uid, _co, _sc in (
            ("c1", "SoundForge", 99),
            ("c2", "Soundforge Inc.", 98),
            ("c3", "Keystone", 50),
        ):
            c.execute(
                "INSERT INTO jobs (uid, title, company, location, url,"
                " score, status, source, salary, alive, checked_at)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (
                    _uid,
                    f"Job {_uid}",
                    _co,
                    "Remote",
                    "https://x/" + _uid,
                    _sc,
                    "shortlist",
                    "test",
                    "",
                    -1,
                    "",
                ),
            )
        c.commit()
        cooldowns.set_cooldown(c, "SoundForge", days=90)
        c.close()
        _job, _done, _total, _held, _gone = submit_queue.queue_state()
        assert _job is not None and _job["uid"] == "c3", (
            "the queue handed over an SoundForge posting while SoundForge "
            f"is on cooldown: {_job['uid'] if _job else None}"
        )
        assert _total == 1 and _held == 2, (_total, _held)
        _page = submit_queue.render(_job, {}, "", {}, [], _done, _total, _held)
        assert "2 held" in _page, "the queue does not say anything is held"
        assert "markCooldown(" in _page, "no Cooldown button in the queue"
        # Empty because everything is held is not the same as empty.
        c = submit_queue.db()
        c.execute("UPDATE jobs SET status='applied' WHERE uid='c3'")
        c.commit()
        c.close()
        _job, _done, _total, _held, _gone = submit_queue.queue_state()
        assert _job is None and _held == 2, (_job, _held)
        _empty = submit_queue.render(None, {}, "", {}, [], _done, _total, _held)
        assert "cooldown" in _empty.lower(), (
            "an empty queue does not say two postings are waiting on a "
            "cooldown, so it looks like there is nothing left at all"
        )
        # The empty page must not tell the user to type commands.
        assert "python3 " not in _empty, "the empty queue tells him to run a command"
        # --- saved, but only open to people allowed to work in the US -----
        # Wardline's "(Remote in the U.S.)" reached the queue before the
        # collector could tell, and fill.bat opened a form asking the user to
        # state US work authorization. It stays saved and leaves the queue.
        c = submit_queue.db()
        c.execute("DELETE FROM jobs")
        if not submit_queue.has_column(c, "description"):
            c.execute("ALTER TABLE jobs ADD COLUMN description TEXT DEFAULT ''")
        for _uid, _t, _d in (
            ("w1", "Data Engineer - North Central (Remote in the U.S.)", ""),
            (
                "w2",
                "Data Engineer",
                "Python and SQL. Applicants must be "
                "authorized to work for any employer in the U.S.",
            ),
            ("w3", "Data Engineer", "Python and SQL, from anywhere."),
        ):
            c.execute(
                "INSERT INTO jobs (uid, title, company, location, url,"
                " score, status, source, salary, alive, checked_at,"
                " description) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    _uid,
                    _t,
                    "Co " + _uid,
                    "Remote",
                    "https://x/" + _uid,
                    90 if _uid != "w3" else 10,
                    "shortlist",
                    "test",
                    "",
                    1,
                    "",
                    _d,
                ),
            )
        c.commit()
        c.close()
        _ready, _d1, _h1, _g1, _abroad = submit_queue._queue()
        assert [r["uid"] for r in _ready] == ["w3"], [r["uid"] for r in _ready]
        assert sorted(r["uid"] for r in _abroad) == ["w1", "w2"], _abroad
        assert [j["uid"] for j in submit_queue.queue_jobs()] == ["w3"], (
            "fill.bat would still open a US-only form"
        )
        _page = submit_queue.render(_ready[0], {}, "", {}, [], _d1, 1, 0, 0, len(_abroad))
        assert "2 left out" in _page, "the queue does not say what it left out"
        c = submit_queue.db()
        assert c.execute("SELECT COUNT(*) FROM jobs WHERE status='shortlist'").fetchone()[0] == 3, (
            "leaving the queue unsaved a job"
        )
        c.close()

        # --- how many in the queue are probably gone ----------------------
        # Postings a check found gone already sort last, but nothing said how
        # many there were, so the queue looked longer than the work left in
        # it. The header says: applied, in queue, and how many of those are
        # likely expired.
        c = submit_queue.db()
        c.execute("DELETE FROM jobs")
        for _uid, _st, _alive in (
            ("g1", "shortlist", 1),
            ("g2", "shortlist", 0),
            ("g3", "shortlist", None),
            ("g4", "shortlist", 0),
            ("g5", "shortlist", -1),
            ("a1", "applied", 1),
            ("a2", "applied", 0),
            ("x1", "expired", 0),
        ):
            c.execute(
                "INSERT INTO jobs (uid, title, company, location, url,"
                " score, status, source, salary, alive, checked_at)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (
                    _uid,
                    f"Job {_uid}",
                    f"Co {_uid}",
                    "Remote",
                    "https://x/" + _uid,
                    50,
                    _st,
                    "test",
                    "",
                    _alive,
                    "",
                ),
            )
        # ...and one that is gone AND held: it is not in the queue, so it is
        # not counted as a queued expiry either.
        c.execute(
            "INSERT INTO jobs (uid, title, company, location, url,"
            " score, status, source, salary, alive, checked_at)"
            " VALUES ('h1','Job h1','SoundForge','Remote','https://x/h1',"
            " 50,'shortlist','test','',0,'')"
        )
        c.commit()
        cooldowns.set_cooldown(c, "SoundForge", days=90)
        c.close()
        _st5 = submit_queue.queue_state()
        _job, _done, _total, _held, _gone = _st5
        assert (_done, _total, _held, _gone) == (2, 5, 1, 2), _st5
        assert _job["uid"] != "g2" and _job["uid"] != "g4", "a posting found gone came up first"
        _page = submit_queue.render(_job, {}, "", {}, [], _done, _total, _held, _gone)
        _prog = _page.split('class="prog">', 1)[1].split("</div>", 1)[0]
        for _want in ("2 applied", "5 in queue", "2 likely expired", "1 held"):
            assert _want in _prog, f"header lacks {_want!r}: {_prog}"
        # Nothing gone: say nothing about it.
        _none = submit_queue.render(_job, {}, "", {}, [], _done, _total, 0, 0)
        assert "expired" not in _none.split('class="prog">', 1)[1].split("</div>", 1)[0], (
            "an expiry note with nothing expired"
        )

        # The queue answers its own Cooldown button.
        import inspect as _ins

        assert '"/cooldown"' in _ins.getsource(submit_queue.Handler.do_POST), (
            "the queue's server does not answer the Cooldown button"
        )

        leaks = [c for c in opened if still_open(c)]
        assert not leaks, (
            f"{len(leaks)} database connection(s) left open — fine here, but "
            f"Windows will refuse to delete the file (WinError 32)"
        )
    finally:
        sqlite3.connect = real_connect
        if srv is not None:
            srv.shutdown()
            srv.server_close()
        for c in opened:
            try:
                c.close()
            except Exception:
                pass
        paths.DB_PATH = real_db
        # Best effort: a failed cleanup of a temp file must never fail the
        # suite. Windows can hold the file briefly after the last close.
        shutil.rmtree(tmpdir, ignore_errors=True)


def test_queue_a_quote_in_a_field_must_not_break():
    # a quote in a field must not break out of the HTML attribute
    nasty = submit_queue.render(job, None, "", {"first_name": 'A" onmouseover="x'}, [], 0, 1)
    assert 'onmouseover="x' not in nasty, "field value broke out of its attribute"
    assert "&quot;" in nasty, "quotes were not escaped at all"


def test_queue_render_2():
    assert "<script>alert(1)</script>" not in submit_queue.render(
        evil_job, None, "", {}, [], 0, 1
    ), "job title was not escaped"
    print("selftest passed: ats fields, role parsing, render, escaping")
