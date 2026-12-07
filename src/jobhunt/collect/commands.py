"""Collector commands: refresh, fetch, check, retag, learn, ..."""

import csv
import json
import math
import os
import re
import shutil
import sys
import urllib.error
import urllib.parse
import urllib.request

from jobhunt import paths
from jobhunt.collect import (
    company_boards,
    dashboard,
    database,
    job_sources,
    liveness,
    pipeline,
    scorer,
    settings,
    term_match,
)

# ---------------------------------------------------------------- commands


def jooble_budget_line(conn, conf):
    """What this fetch cost and what is left of the free key."""
    used = int(conf.get("_requests", 0))
    if not used:
        return ""
    total = database.meta_get(conn, "jooble_requests", 0) + used
    database.meta_set(conn, "jooble_requests", total)
    budget = int(conf.get("request_budget", 0) or 0)
    asked = ", ".join(q for q in conf.get("_asked", []) if q)
    line = f"jooble: {used} request{'s' if used != 1 else ''} this run"
    if asked:
        line += f" ({asked})"
    if budget:
        left = max(0, budget - total)
        line += f"\n  {left} of {budget} left on the free key"
        # Estimate in whole fetches, which is what a day costs — a one-off
        # `find` spends one request and should not claim 499 days of runway.
        per = int(conf.get("_per_fetch") or conf.get("queries_per_fetch") or used)
        if per:
            line += f" — about {left // per} more fetches"
        if left < used * 5:
            line += "\n  ! nearly out. Trim 'queries_per_fetch' or ask Jooble to raise the cap."
    return line


def cmd_refresh(skip_discover=False):
    """The whole cycle, in the order that matters.

    Each step feeds the next, and the order is not arbitrary:

      1. retag   - rules changed, so bring back stored jobs that now pass.
                   Costs nothing; no network.
      2. fetch   - pull postings that were never stored at all.
      3. discover- mine the links that fetch just brought in for company
                   ATS boards. Needs step 2 to have run first, or there are
                   no new links to mine.
      4. fetch   - pull from the boards step 3 just found. Without this the
                   new boards sit unused until the next run.

    Doing these by hand in the wrong order quietly wastes a step, which is
    the whole reason this exists.
    """

    def banner(n, of, label):
        print("\n" + "=" * 62)
        print(f" step {n} of {of}: {label}")
        print("=" * 62, flush=True)

    total = 3 if skip_discover else 4
    had_db = os.path.exists(paths.DB_PATH)

    banner(1, total, "re-scoring what you already have")
    if had_db:
        cmd_retag()
    else:
        print("no jobs.db yet - nothing to re-score. Skipping to the fetch.")

    banner(2, total, "fetching new postings")
    cmd_fetch()

    if not skip_discover:
        banner(3, total, "looking for company job boards in those links")
        found = []
        added = cmd_discover(found_jobs=found) or 0

        # Discovery tested each new board by downloading its jobs, so they
        # are stored from here. This step used to run the whole fetch again
        # - every feed, every board - to download them a second time.
        if found:
            banner(4, total, f"storing the jobs from the {added} new board(s)")
            cmd_fetch(jobs=found, recheck_saved=False)
        else:
            print("\nNo new boards, so nothing more to store.")

    print("\n" + "=" * 62)
    print(" done. Open the dashboard with start.bat.")
    print("=" * 62)


def cmd_gaps(top=28):
    """What the market keeps asking for that your record does not mention.

    This exists because of a letter for an "AI Tutor, Math" role that talked
    about sensor data and business insights. Nothing was broken: facts.md
    contained no mathematics at all - no calculus, no linear algebra, no
    differential equations - so the drafter had nothing to cite, and
    score_terms contained no mathematics either, so the posting scored on
    the word "ai" and reached the dashboard by accident.

    A whole pillar of an engineering degree was invisible to the tool, and
    the only way that surfaced was a bad letter. This makes it a number
    instead: terms that recur across the postings you have collected, and
    appear in neither your scoring vocabulary nor your facts file.
    """
    cfg = settings.load_config()
    if not os.path.exists(paths.DB_PATH):
        print("No jobs.db yet. Run start.bat first.")
        return
    facts_path = os.path.join(paths.HERE, "facts.md")
    facts = ""
    if os.path.exists(facts_path):
        with open(facts_path, encoding="utf-8") as fh:
            facts = fh.read().lower()
    known = {str(k).lower() for k in (cfg.get("score_terms") or {})}
    known |= {str(k).lower() for k in term_match.DEFAULT_SCORE_TERMS}

    # Only the jobs the user APPLIED to. The whole collected pool is mostly the
    # market's noise - warehouses, nursing agencies, things that scored once
    # and were never chosen - and its recurring words describe that noise,
    # not the work the user is actually going for. What the user applied to is the
    # direction; the gaps that matter are the ones in that direction.
    conn = database.db_connect()
    rows = list(
        conn.execute(
            "SELECT title, description FROM jobs "
            "WHERE status = 'applied' AND description IS NOT NULL"
        )
    )
    conn.close()
    if not rows:
        print("You have not marked anything as applied yet, so there is nothing to read.")
        print("Mark jobs Applied on the dashboard or in submit.bat, then run this again.")
        return

    # Count phrases, not single words: "linear algebra" is the useful unit
    # and "linear" on its own is noise.
    counts, titles = {}, {}
    for title, desc in rows:
        blob = f"{title or ''} {desc or ''}".lower()
        seen = set()
        # Split on punctuation first. Without it a two-word phrase spans a
        # comma and "linear algebra, calculus" invents "algebra calculus",
        # which no posting asked for and which sends the user looking for a
        # subject that does not exist.
        for chunk in re.split(r"[.;:,()\[\]{}/|!?\n\u2013\u2014]+", blob):
            words = re.findall(r"[a-z][a-z+#.]{2,}", chunk or "")
            for n in (1, 2):
                for i in range(len(words) - n + 1):
                    phrase = " ".join(words[i : i + n])
                    if phrase in seen:
                        continue
                    seen.add(phrase)
                    counts[phrase] = counts.get(phrase, 0) + 1
                    titles.setdefault(phrase, title or "")

    floor = max(3, len(rows) // 50)
    missing, unwritten = [], []
    for phrase, n in counts.items():
        if n < floor:
            continue
        in_scoring = phrase in known
        in_facts = phrase in facts
        if in_scoring and in_facts:
            continue
        parts = phrase.split()
        # NOTE: this overlaps the single-word guard below, which also
        # consults _GAP_NOISE. Removing either one alone breaks no test;
        # removing both does. Kept deliberately - this one catches a
        # multi-word phrase made entirely of boilerplate ("the role",
        # "experience with"), the other catches a bare noise word, and a
        # phrase can be one without being the other.
        if any(w in scorer._GAP_NOISE for w in parts):
            continue
        if len(parts) == 1 and (len(phrase) < 4 or phrase in scorer._GAP_NOISE):
            continue
        # A two-word phrase whose halves are both already known adds nothing.
        if len(parts) == 2 and all(w in known or w in facts for w in parts):
            continue
        if in_scoring and not in_facts:
            # The ranking knows about it, the record does not. These jobs
            # reach the dashboard and then get a letter that cannot mention
            # the one thing the posting is about. This is the bucket the
            # "AI Tutor, Math" letter came from.
            unwritten.append((n, phrase))
        elif not in_scoring:
            missing.append((n, phrase))
    # The "inside" set spans BOTH buckets. Computed per-bucket, "linear
    # algebra" lands in one and the bare "linear" in the other, so neither
    # filters the other and the same finding is reported twice under
    # different headings.
    inside = set()
    for _, phrase in missing + unwritten:
        if " " in phrase:
            inside.update(phrase.split())

    def tidy(rows_in):
        """Sort, and drop a single word that only ever appears inside a
        two-word phrase already listed. "linear algebra" is the useful line;
        "linear" and "algebra" under it are the same finding three times."""
        rows_in.sort(key=lambda r: (-r[0], r[1]))
        return [(n, ph) for n, ph in rows_in if " " in ph or ph not in inside]

    missing, unwritten = tidy(missing), tidy(unwritten)

    print(f"Read the {len(rows)} jobs you applied to.\n")
    if not missing and not unwritten:
        print("Nothing recurring is missing from your scoring vocabulary or your facts file.")
        return

    if unwritten:
        print("SCORED BUT NOT IN YOUR RECORD")
        print("These rank jobs up, and then the letter cannot mention them,")
        print("because facts.md does not say you have them. This is where")
        print("the maths-tutoring letter about sensor data came from.")
        print(f"{'postings':>9}  phrase")
        for n, phrase in unwritten[:top]:
            print(f"{n:>9}  {phrase}")
        print("  -> if you have it, write it into facts.md and the drafter")
        print("     can cite it. If you don't, drop it from score_terms so")
        print("     these jobs stop ranking up.\n")

    if missing:
        print("ASKED FOR OFTEN, AND NOWHERE IN YOUR SETUP")
        print(f"{'postings':>9}  phrase")
        for n, phrase in missing[:top]:
            print(f"{n:>9}  {phrase}")
        print("  -> you HAVE it but never wrote it down: add to facts.md")
        print("  -> you have it and want these ranked up: add to score_terms")
        print("  -> you do not have it: ignore the line, the tool is right")
        print("     to stay quiet about it")


def cmd_discover(budget=120, found_jobs=None):
    """Harvest company ATS boards out of the links already in jobs.db.

    Writes discovered-boards.json. config.json is never touched: the user's edits
    live there and the tool has no business rewriting them.
    """
    cfg = settings.load_config()
    if not os.path.exists(paths.DB_PATH):
        print("No jobs.db yet — fetch some jobs first, then run this.")
        return 0
    conn = database.db_connect()
    texts = []
    for url, desc in conn.execute("SELECT url, description FROM jobs"):
        texts.append(url or "")
        texts.append(desc or "")  # apply links often sit in the body
    conn.close()

    found = company_boards.harvest_ats_tokens(texts)
    store = company_boards.load_discovered()
    rejected = store.get("rejected") or {}
    known = {
        key: {str(t).lower() for t in (store.get(key) or [])} for key in company_boards.BOARD_KEYS
    }
    configured = {
        key: {str(t).lower() for t in (cfg.get(key) or [])} for key in company_boards.BOARD_KEYS
    }

    probes = {
        "greenhouse_boards": job_sources.fetch_greenhouse,
        "lever_boards": job_sources.fetch_lever,
        "ashby_boards": job_sources.fetch_ashby,
    }
    kinds = {v: k for k, v in company_boards._KIND_KEY.items()}

    candidates = []
    for key in company_boards.BOARD_KEYS:
        for token in found[key]:
            low = token.lower()
            if low in known[key] or low in configured[key]:
                continue  # already polled every run
            if f"{kinds[key]}:{low}" in rejected:
                continue  # checked before, answered nothing
            candidates.append((key, token))

    print(
        f"{sum(len(found[k]) for k in company_boards.BOARD_KEYS)} board links in your "
        f"database, {len(candidates)} of them new."
    )
    if not candidates:
        total = sum(len(store.get(k) or []) for k in company_boards.BOARD_KEYS)
        print(f"Nothing new to check. {total} company boards already stored.")
        return 0

    if len(candidates) > budget:
        print(f"  checking the first {budget} this run; run it again for more.")
        candidates = candidates[:budget]

    # Probed side by side, with the same per-site limits as a fetch, instead
    # of one at a time with a pause after each.
    plan = [(f"{kinds[key]}/{token}", probes[key], (token,)) for key, token in candidates]
    results = pipeline.run_plan(plan, report=lambda line: None)
    added, dead = 0, 0
    for (key, token), (name, _fn, _args) in zip(candidates, plan):
        kind = kinds[key]
        got = results.get(name)
        if isinstance(got, list) and got:
            store.setdefault(key, []).append(token)
            added += 1
            print(f"  + {kind}/{token}: {len(got)} jobs")
            # Kept: these ARE the board's jobs. Fetching the board again to
            # get them is what made a launch run the whole fetch twice.
            if found_jobs is not None:
                found_jobs.extend(got)
        else:
            dead += 1
            rejected[f"{kind}:{token.lower()}"] = database.now_iso()[:10]

    store["rejected"] = rejected
    store["checked_at"] = database.now_iso()
    tmp = company_boards.DISCOVERED_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(store, fh, indent=2, sort_keys=True)
    os.replace(tmp, company_boards.DISCOVERED_PATH)

    total = sum(len(store.get(k) or []) for k in company_boards.BOARD_KEYS)
    print(f"\n{added} new company boards added, {dead} answered nothing.")
    print(f"{total} company boards will be polled on every fetch from now on.")
    if added:
        print("Run jobhunt fetch to pull from them.")
    return added


def drop_headline(reasons):
    """The gist of why a posting was dropped, short enough to count."""
    text = str(reasons or "").strip()
    if not text:
        return "scored too low"
    head = text.split(";")[0].split("(")[0].strip()
    return (head or "scored too low")[:46]


def cmd_fetch(jobs=None, recheck_saved=True):
    """Fetch, score and store. Given `jobs`, only score and store those.

    The second form is for jobs already downloaded elsewhere - discover
    tests a new board by fetching it - so they are not fetched twice.
    """
    cfg = settings.load_config()
    conn = database.db_connect()
    # Where last fetch left off in the query list, so this one asks new things.
    jconf = cfg.get("jooble") if jobs is None else None
    if isinstance(jconf, dict):
        jconf["_offset"] = database.meta_get(conn, "jooble_offset", 0)
    if jobs is None:
        print("fetching...")
        jobs = pipeline.collect(cfg)
    if isinstance(jconf, dict) and jconf.get("_asked"):
        database.meta_set(
            conn, "jooble_offset", int(jconf.get("_offset", 0)) + len(jconf["_asked"])
        )
    added = kept = 0
    by_track = {}
    job_sources.SOURCE_TOTALS.clear()  # last run's numbers are not this run's
    # Per-source fetched-vs-kept, because the fetch count alone hid a real
    # bug for weeks: Remotive handed over hundreds of postings and one
    # reached the dashboard, and the only number on screen was the hundreds.
    per_source = {}
    for job in jobs:
        tally = per_source.setdefault(str(job.get("source") or "?"), [0, 0, {}])
        tally[0] += 1
        job["score"], job["reasons"], job["track"] = scorer.score_job(job, cfg)
        if job["score"] < cfg.get("min_score", 0):
            why = drop_headline(job.get("reasons"))
            tally[2][why] = tally[2].get(why, 0) + 1
            continue
        tally[1] += 1
        kept += 1
        by_track[job["track"] or "untagged"] = by_track.get(job["track"] or "untagged", 0) + 1
        if database.upsert(conn, job):
            added += 1
    conn.commit()

    # Saved jobs are the ones you are about to spend an hour drafting for, and
    # there are rarely more than a few dozen, so they are worth re-checking on
    # every fetch. The rest go through `check`, which is bounded.
    saved = liveness.launch_recheck(conn) if recheck_saved else []
    if saved:
        print(f"re-checking {len(saved)} saved postings...")
        gone = liveness.check_jobs(conn, saved)["dead"]
        if gone:
            print(f"  {gone} of your saved jobs have been taken down.")

    budget = jooble_budget_line(conn, jconf) if isinstance(jconf, dict) else ""
    conn.commit()
    total = conn.execute("SELECT COUNT(*) FROM jobs WHERE status='new'").fetchone()[0]
    conn.close()
    print(f"\n{len(jobs)} seen, {kept} passed filters, {added} new.")
    # Remember what each company board produced, so the next fetch can put
    # the ones that pay off first and stop polling the ones that never do.
    learned = company_boards.record_board_results(per_source)
    if learned:
        print(f"  (board results recorded for {learned} company boards)")

    for name in sorted(per_source):
        seen_n, kept_n, why = per_source[name]
        line = f"  {name}: {kept_n} of {seen_n} kept"
        # If the board told us how many it holds, say so. "20 of 95,000"
        # would have made the one-page fetch obvious immediately.
        board_total = job_sources.SOURCE_TOTALS.get(name)
        if board_total and board_total > seen_n * 1.5:
            line += f" (the board has {board_total:,} - fetched {seen_n})"
        # Name the commonest reason when a board loses more than half of
        # what it brought. Below that the board is working and the line is
        # just noise.
        if why and kept_n * 2 < seen_n:
            top, count = max(why.items(), key=lambda kv: (kv[1], kv[0]))
            line += f" - mostly {top} ({count})"
        print(line)
    if budget:
        print(budget)
    if by_track:
        print("  " + " · ".join(f"{k}: {v}" for k, v in sorted(by_track.items())))
    print(f"{total} jobs waiting in the dashboard — run: `jobhunt serve`")


def cmd_find(text, radius=None):
    """Ask Jooble one question now, instead of waiting for it to come round.

    For the case this was written for: you see a posting on a board, it looks
    right, and it is not on your dashboard — because nothing you fetch asks
    that question. One request, scored and stored like any other job.
    """
    text = (text or "").strip()
    if not text:
        print('usage: `jobhunt find` "manufacturing data analyst"')
        return
    cfg = settings.load_config()
    conf = dict(cfg.get("jooble") or {})
    if not (conf.get("api_key") or os.environ.get("JOOBLE_API_KEY", "")):
        print("no jooble api_key in config.json — nothing to search with.")
        return
    conf["_per_fetch"] = conf.get("queries_per_fetch") or 6  # for the budget line
    conf["queries"] = [text]
    conf["queries_per_fetch"] = 1
    conf["_offset"] = 0
    if radius:
        conf["radius_km"] = int(radius)
    print(
        f'searching jooble for "{text}" '
        f"within {conf.get('radius_km', 40)}km of {conf.get('location', '')}...\n"
    )
    try:
        jobs = job_sources.fetch_jooble(conf)
    except Exception as exc:
        print(f"search failed: {exc}")
        return

    conn = database.db_connect()
    added = shown = 0
    for job in sorted(jobs, key=lambda j: j["title"]):
        job["score"], job["reasons"], job["track"] = scorer.score_job(job, cfg)
        kept = job["score"] >= cfg.get("min_score", 0)
        if kept:
            if database.upsert(conn, job):
                added += 1
            shown += 1
            print(f"  {job['score']:>4}  {job['title'][:60]} - {job['company'][:28]}")
        else:
            print(f"  {'--':>4}  {job['title'][:60]} ({job['reasons'][:60]})")
    budget = jooble_budget_line(conn, conf)
    conn.commit()
    conn.close()
    print(f"\n{len(jobs)} found, {shown} passed your filters, {added} new to the dashboard.")
    if len(jobs) and not shown:
        print(
            "All of them were filtered out — run with a wider radius, or check\n"
            "the Filtered tab to see why they scored low."
        )
    if budget:
        print(budget)


def cmd_check(limit=250, scope="auto"):
    """Open saved and high-scoring postings and mark the ones that are gone."""
    conn = database.db_connect()
    if scope == "saved":
        # draft.bat runs this right before drafting, so the letters get the
        # whole posting, requirements included.
        grown = liveness.refresh_cut_descriptions(conn)
        if grown:
            print(
                f"fetched the full text of {grown} saved posting(s) that had "
                f"been stored cut short.\n"
            )
    rows = liveness.jobs_to_check(conn, limit, scope)
    if not rows:
        print("nothing to check.")
        conn.close()
        return
    print(f"checking {len(rows)} postings ({liveness.CHECK_WORKERS} at a time)...\n")

    seen = [0]

    def progress(row, verdict, note):
        seen[0] += 1
        if verdict == "dead":
            print(f"  gone   {row['title'][:48]} - {row['company'][:24]} {note}")
        elif seen[0] % 25 == 0:
            print(f"  ...{seen[0]}/{len(rows)}")

    tally = liveness.check_jobs(conn, rows, progress=progress)
    still = conn.execute(
        "SELECT COUNT(*) FROM jobs WHERE alive=0 AND "
        "status NOT IN ('hidden','duplicate','filtered')"
    ).fetchone()[0]
    conn.close()
    print(
        f"\n{tally['live']} live, {tally['dead']} gone, "
        f"{tally['unknown']} unreachable (left as they were)."
    )
    print(f"{still} expired postings now sit at the bottom of the dashboard.")


def cmd_export():
    conn = database.db_connect()
    rows = conn.execute(
        "SELECT title, company, location, track, score, status, posted_at, url "
        "FROM jobs WHERE status NOT IN ('hidden','duplicate','filtered') ORDER BY score DESC"
    ).fetchall()
    path = os.path.join(paths.HERE, "jobs.csv")
    with open(path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(
            ["title", "company", "location", "track", "score", "status", "posted", "url"]
        )
        writer.writerows([tuple(r) for r in rows])
    conn.close()
    print(f"wrote {len(rows)} rows to {path}")


def cmd_retag():
    """Re-score every stored job against the current config.

    Changing scoring rules doesn't retroactively fix jobs already in the
    database — they keep whatever tags they were given when first seen. This
    applies the current rules to everything. Jobs you saved or applied to are
    re-scored but never hidden; their status is yours, not the scorer's.
    """
    cfg = settings.load_config()
    conn = database.db_connect()
    merged = database.collapse_duplicates(conn)
    rows = conn.execute("SELECT * FROM jobs WHERE status != 'duplicate'").fetchall()
    changed = hidden = restored = 0
    stale_saved = []
    total_rows = len(rows)
    if total_rows > 400:
        print(f"re-scoring {total_rows} jobs...", flush=True)
    for i, r in enumerate(rows):
        if total_rows > 400 and i and i % 500 == 0:
            print(f"   {i}/{total_rows}", flush=True)
        # "url" included: the blocked-board filter checks the link's host,
        # and leaving it out meant a retag could not see it — so a paywalled
        # board already in the database would survive the very command whose
        # job is to apply the current rules to everything.
        job = {
            k: (r[k] or "") for k in ("title", "company", "location", "tags", "description", "url")
        }
        score, reasons, track = scorer.score_job(job, cfg)
        was_track, was_score = (r["track"] or ""), r["score"]
        # 'hidden' is the person's own call and is never reversed here.
        # 'expired' and 'skipped' are your verdicts on a posting, the same
        # as 'hidden', and retag must not overwrite them. Without this an
        # expired job whose score fell under new rules became 'filtered',
        # and the next retag brought 'filtered' back to 'new' - so a posting
        # you had already thrown out reappeared in the pool two commands
        # later and got saved again.
        protected = r["status"] in ("shortlist", "applied", "hidden", "expired", "skipped")
        passes = score >= cfg.get("min_score", 0)

        if not passes and r["status"] == "shortlist":
            stale_saved.append((score, r["title"], r["company"]))

        if not passes and not protected:
            conn.execute(
                "UPDATE jobs SET score=?, reasons=?, track=?, status='filtered' WHERE uid=?",
                (score, reasons, track, r["uid"]),
            )
            hidden += 1
            continue

        # A job the scorer rejected under older rules must come BACK when the
        # rules improve. Without this, every config fix is one-way and the
        # list can only ever shrink. But not one the liveness check has
        # already confirmed gone: a better score does not reopen a closed
        # posting, and bringing it back only puts it in front of you again.
        row_keys = r.keys()
        confirmed_gone = ("alive" in row_keys) and r["alive"] == 0
        if passes and r["status"] == "filtered" and not confirmed_gone:
            conn.execute(
                "UPDATE jobs SET score=?, reasons=?, track=?, status='new' WHERE uid=?",
                (score, reasons, track, r["uid"]),
            )
            restored += 1
            continue

        if score != was_score or track != was_track:
            conn.execute(
                "UPDATE jobs SET score=?, reasons=?, track=? WHERE uid=?",
                (score, reasons, track, r["uid"]),
            )
            changed += 1
    conn.commit()
    left = conn.execute(
        "SELECT COUNT(*) FROM jobs WHERE status NOT IN ('hidden','duplicate','filtered')"
    ).fetchone()[0]
    by = conn.execute(
        "SELECT track, COUNT(*) c FROM jobs WHERE status NOT IN ('hidden','duplicate','filtered') "
        "GROUP BY track ORDER BY c DESC"
    ).fetchall()
    conn.close()
    if merged:
        print(f"merged {merged} duplicate posting(s) from other job boards.")
    print(
        f"re-scored {len(rows)} jobs: {changed} re-tagged, "
        f"{restored} brought back, {hidden} filtered out."
    )
    print(f"{left} remain - " + " - ".join(f"{(r['track'] or 'untagged')}: {r['c']}" for r in by))
    if stale_saved:
        stale_saved.sort()
        print(f"\n{len(stale_saved)} job(s) you saved now score below the bar.")
        print("Kept them, because saving was your decision, not the scorer's.")
        print("Use the Unsave button in the dashboard to clear any you don't want:")
        for score, title, company in stale_saved[:10]:
            print(f"   {score:>5}  {title[:48]} - {company[:22]}")
        if len(stale_saved) > 10:
            print(f"   ... and {len(stale_saved) - 10} more")


_STOP_LEARN = set(
    """
a abbiamo accordo ad agli ai al alla alle allo altre altri anche and are as at
attività aziendale azienda be been being by che chi ci come con contratto cui da
dal dalla dalle dei del della delle dello di dove due e ed ha hai hanno has have
i il in is it la le lo loro ma me mesi mi nel nella nelle non nostra nostro o of
ogni on or ore our per più può qualche quale quali quando questa queste questi
questo ruolo saranno sarà se sede sei sempre senza si sia siamo sono su sua sue
sui sul sulla suo team the their this through to tra tramite tu tue tuo tutte
tutti un una uno verrà vi via volta vuoi we will with you your your's più anni
anno mese settimana giorno giorni full part time lavoro offerta ricerca ricerchiamo
cerca cerchiamo selezione candidato candidati candidatura profilo figura risorsa
risorse inserimento inserire ambito settore gruppo società spa srl inc ltd gmbh
nuovo nuova nuove nuovi grande grandi piccolo importante primo prima dopo
tempo pieno parziale determinato indeterminato stipendio retribuzione contratto
ccnl assunzione colloquio disponibilita immediata sede luogo orario turni
advanced basic intermediate excellent strong good great solid proven knowledge
skills skill ability abilities experience esperienza conoscenza conoscenze
requisiti requirements offriamo cerchiamo cercasi opportunity opportunita
growth crescita ambiente team work working role position posizione mansioni
attivita responsabilities responsabilita benefits benefit welcome join
""".split()
)


def _learn_words(text):
    out = []
    for w in re.findall(r"[a-zàèéìòù0-9+#.]{3,}", (text or "").lower()):
        w = w.strip(".")  # keep node.js and c++, drop a sentence's stop
        if w and w not in _STOP_LEARN and not w.isdigit():
            out.append(w)
    return out


def _learn_terms(text, title=""):
    """Unigrams and bigrams worth considering as scoring terms.

    Bigrams are built per clause. Pairing across a comma or full stop invents
    phrases nobody wrote, like "curriculare sviluppo".
    """
    terms = set()
    for clause in re.split(r"[,.;:!?()\[\]/|\n•\-–—]+", (text or "")):
        words = _learn_words(clause)
        terms.update(words)
        for a, b in zip(words, words[1:]):
            terms.add(f"{a} {b}")
    return terms, set(_learn_words(title))


def cmd_learn(apply_changes=False):
    """Suggest scoring terms from the jobs you kept versus the ones you didn't.

    Every Save, Applied, Hide and Bring-back is a label. This compares the
    vocabulary of jobs you wanted against jobs you rejected and reports the
    words that separate them, which is how the filter stops repeating a
    mistake instead of you re-tuning it by hand.
    """
    cfg = settings.load_config()
    conn = database.db_connect()
    # 'tags' is deliberately not learned from: for most feeds it holds the
    # board name, and board names have huge apparent lift purely because of
    # which aggregator you happened to browse. That is leakage, not signal.
    pos = conn.execute("SELECT title, description FROM jobs WHERE feedback = 1").fetchall()
    neg = conn.execute(
        "SELECT title, description FROM jobs WHERE feedback = -1 "
        "OR (status = 'filtered' AND feedback = 0)"
    ).fetchall()
    # Every employer and every source name, so neither can be mistaken for a
    # skill. "joinrs" is where a job was listed; it says nothing about the job.
    proper = set()
    for row in conn.execute("SELECT DISTINCT company, source FROM jobs"):
        for value in (row["company"], row["source"]):
            for word in re.findall(r"[a-zàèéìòù0-9]{3,}", (value or "").lower()):
                proper.add(word)
    conn.close()

    print(f"learning from {len(pos)} job(s) you kept and {len(neg)} you didn't.")
    if len(pos) < 3:
        print("\nNot enough yet. Save a few more jobs, or use Bring back on the")
        print("Filtered tab for ones that should not have been dropped, then")
        print("run this again. Three is the bare minimum; ten is useful.")
        return
    if len(neg) < 3:
        print("\nAlmost nothing to contrast against. Hide a few bad matches first.")
        return

    pos_df, neg_df, title_hits = {}, {}, {}
    for rows, bucket in ((pos, pos_df), (neg, neg_df)):
        for r in rows:
            # Title and description are separate texts. Joining them lets a
            # bigram straddle the join and invent pairs like "scientist data".
            terms = set()
            for part in (r["title"], r["description"]):
                terms |= _learn_terms(part)[0]
            for t in terms:
                bucket[t] = bucket.get(t, 0) + 1
            if bucket is pos_df:
                for t in _learn_words(r["title"]):
                    title_hits[t] = title_hits.get(t, 0) + 1

    known = set()
    for key in ("score_terms", "bonus_terms", "penalty_terms"):
        known |= {k.lower().replace("title:", "") for k in cfg.get(key, {})}
    known |= {k.lower() for k in cfg.get("locations", [])}
    known |= {k.lower() for k in cfg.get("remote_terms", [])}
    # "machine learning" being configured also covers "machine" and "learning":
    # suggesting the halves of a phrase you already score is just noise.
    known_words = {w for term in known for w in term.split()}

    npos, nneg = len(pos), len(neg)
    suggestions = []
    for term, pc in pos_df.items():
        if pc < max(2, npos * 0.15) or term in known:
            continue
        # a bigram made only of words you already score adds nothing
        if " " in term and all(w in known for w in term.split()):
            continue
        # an employer or a job board is not a skill
        if any(w in proper for w in term.split()):
            continue
        if " " not in term and term in known_words:
            continue
        nc = neg_df.get(term, 0)
        p_rate, n_rate = pc / npos, nc / nneg
        lift = (p_rate + 0.02) / (n_rate + 0.02)
        if lift < 2.5:  # 2.0 let through filler like "advanced"
            continue
        weight = max(4, min(14, round(5 * math.log2(lift))))
        if term in title_hits:
            weight = min(14, weight + 2)
        suggestions.append((lift, weight, term, pc, nc))

    suggestions.sort(reverse=True)
    # a bigram makes its own words redundant
    chosen, covered = [], set()
    for lift, weight, term, pc, nc in suggestions:
        if " " in term:
            chosen.append((lift, weight, term, pc, nc))
            covered |= set(term.split())
    for lift, weight, term, pc, nc in suggestions:
        if " " not in term and term not in covered:
            chosen.append((lift, weight, term, pc, nc))
    chosen.sort(reverse=True)
    chosen = chosen[:25]

    if not chosen:
        print("\nNothing stands out yet — the two groups use similar language.")
        print("More Save/Hide decisions will sharpen it.")
        return

    print(f"\n{'weight':>7}  {'in kept':>8} {'in dropped':>11}   term")
    for lift, weight, term, pc, nc in chosen:
        print(f"{weight:>7}  {pc:>8} {nc:>11}   {term}")

    if not apply_changes:
        print("\nThese are suggestions only. To add them to config.json, run")
        print("jobhunt learn again and answer yes, or: `jobhunt learn` --apply")
        return

    backup = paths.CONFIG_PATH + ".backup"
    shutil.copy(paths.CONFIG_PATH, backup)
    with open(paths.CONFIG_PATH, encoding="utf-8") as fh:
        raw = json.load(fh)
    raw.setdefault("score_terms", {})
    raw["score_terms"]["_learned"] = 0
    for _, weight, term, _, _ in chosen:
        raw["score_terms"][term] = weight
    with open(paths.CONFIG_PATH, "w", encoding="utf-8") as fh:
        json.dump(raw, fh, indent=2, ensure_ascii=False)
    print(
        f"\nadded {len(chosen)} term(s) to config.json "
        f"(previous version saved as {os.path.basename(backup)})."
    )
    print("Now run jobhunt retag to apply them to the jobs you already have.")


def cmd_probe(name):
    """Fetch one source and print what it actually returned.

    Feed shapes change and I can't reach these APIs to verify them. If a source
    comes back empty, run this and send me the output — it shows the real field
    names so the parser can be fixed exactly rather than guessed at.
    """
    cfg = settings.load_config()
    fns = {
        "remotive": (job_sources.fetch_remotive, ()),
        "remoteok": (job_sources.fetch_remoteok, ()),
        "himalayas": (job_sources.fetch_himalayas, ()),
        "wwr": (job_sources.fetch_wwr, (cfg.get("wwr_feeds", []),)),
        "arbeitnow": (job_sources.fetch_arbeitnow, (1,)),
        "jooble": (job_sources.fetch_jooble, (cfg.get("jooble", {}),)),
        "adzuna": (job_sources.fetch_adzuna, (cfg.get("adzuna", {}),)),
    }
    if name not in fns:
        print("probe one of: " + ", ".join(fns))
        return
    fn, args = fns[name]
    print(f"probing {name}...")
    try:
        jobs = fn(*args)
    except Exception as exc:
        print(f"  FAILED: {type(exc).__name__}: {exc}")
        return
    print(f"  returned {len(jobs)} jobs")
    if not jobs:
        print(
            "  (parsed to zero — the feed answered but the field names "
            "likely differ; send me this output)"
        )
        return
    j = jobs[0]
    print("  first job, as parsed:")
    for k in ("title", "company", "location", "url", "posted_at", "salary", "tags"):
        val = str(j.get(k, ""))
        print(f"    {k:<10} {(val[:70] + '…') if len(val) > 70 else val or '(empty)'}")
    desc = j.get("description", "")
    print(f"    {'desc':<10} {len(desc)} chars")
    blank = [k for k in ("title", "company", "url") if not j.get(k)]
    if blank:
        print(f"  ⚠ these came back empty and shouldn't be: {', '.join(blank)}")
    score, reasons, track = scorer.score_job(j, cfg)
    print(f"  scored {score} (track: {track or 'none'}) — {reasons}")


def doc_warnings():
    """Mismatches between the README and the launchers. Cosmetic by
    definition: reported, never fatal."""
    out = []
    readme = os.path.join(paths.HERE, "README.md")
    if not os.path.exists(readme):
        return out
    try:
        with open(readme, encoding="utf-8") as fh:
            text = fh.read()
        have = {
            f
            for d in (paths.HERE, os.path.join(paths.HERE, "scripts", "windows"))
            if os.path.isdir(d)
            for f in os.listdir(d)
            if f.endswith(".bat")
        }
    except OSError:
        return out
    named = set(re.findall(r"([a-z0-9_-]+\.bat)", text))
    missing = sorted(named - have)
    undocumented = sorted(have - named)
    if missing:
        out.append(
            "the README mentions "
            + ", ".join(missing)
            + " but there is no such file. Harmless, but don't go "
            "looking for it."
        )
    if undocumented:
        out.append(
            ", ".join(undocumented) + " works but isn't in the "
            "README's list of double-clicks. Also harmless."
        )
    return out


# ---------------------------------------------------------------- entry


def cmd_boards(limit=40):
    """Which boards your postings actually come from, and how many each.

    Jooble is an aggregator, so "jooble" on the dashboard says nothing about
    where a job will send you when you click it. This reads the source board
    out of the tags and lists it with counts, so a site that charges you to
    apply shows up as a number rather than as a surprise on the twentieth
    application. Anything here that wasted your time goes in
    config.json -> exclude_domains, then run retag.
    """
    cfg = settings.load_config()
    conn = database.db_connect()
    rows = conn.execute(
        "SELECT tags, company, url, score, status FROM jobs WHERE status != 'duplicate'"
    ).fetchall()
    counts, excluded = {}, {}
    for r in rows:
        job = {
            "tags": r["tags"] or "",
            "company": r["company"] or "",
            "url": r["url"] or "",
            "title": "",
            "location": "",
            "description": "",
        }
        hit = scorer.blocked_domain(job, cfg)
        # The source board is the last comma-separated tag Jooble sets, and
        # it is the only field that names where the link actually goes.
        name = ""
        for part in reversed((r["tags"] or "").split(",")):
            part = part.strip()
            if part and part.lower() not in (
                "full-time",
                "part-time",
                "remote",
                "local",
                "expired",
                "contract",
                "internship",
                "",
            ):
                name = part
                break
        if not name:
            try:
                host = urllib.parse.urlparse(job["url"]).netloc.lower()
                name = host[4:] if host.startswith("www.") else host
            except Exception:
                name = "(unknown)"
        bucket = excluded if hit else counts
        bucket[name or "(unknown)"] = bucket.get(name or "(unknown)", 0) + 1
    conn.close()

    def show(title, data):
        if not data:
            return
        print(f"\n{title}")
        for name, n in sorted(data.items(), key=lambda kv: -kv[1])[:limit]:
            print(f"  {n:>5}  {name}")

    show("Boards your jobs come from:", counts)
    show("Already blocked (exclude_domains):", excluded)
    if not counts and not excluded:
        print("No jobs stored yet — run fetch first.")
    else:
        print(
            "\nTo block one: add it to exclude_domains in config.json, "
            "then run jobhunt retag.\nNothing is deleted; blocked jobs just "
            "stop showing."
        )


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "fetch"
    if cmd == "fetch":
        cmd_fetch()
    elif cmd == "serve":
        args = sys.argv[2:]
        lan = "--lan" in args or "--phone" in args
        port = next((int(a) for a in args if a.isdigit()), 8765)
        dashboard.cmd_serve(port, lan=lan)
    elif cmd == "tunnel":
        port = next((int(a) for a in sys.argv[2:] if a.isdigit()), 8765)
        dashboard.cmd_tunnel(port)
    elif cmd == "export":
        cmd_export()
    elif cmd == "selftest":
        sys.exit("The tests live in tests/: run  python -m pytest")
    elif cmd == "probe":
        cmd_probe(sys.argv[2] if len(sys.argv) > 2 else "")
    elif cmd == "retag":
        removed = database.repair_selftest_junk()
        if removed:
            print(f"removed {removed} fixture row(s) an earlier broken selftest wrote into jobs.db")
        cmd_retag()
    elif cmd == "boards":
        cmd_boards()
    elif cmd == "learn":
        cmd_learn("--apply" in sys.argv)
    elif cmd == "find":
        args = [a for a in sys.argv[2:] if not a.startswith("--")]
        rad = next((a.split("=", 1)[1] for a in sys.argv[2:] if a.startswith("--radius=")), None)
        cmd_find(" ".join(args), rad)
    elif cmd == "refresh":
        cmd_refresh(skip_discover="--no-discover" in sys.argv)
    elif cmd == "gaps":
        cmd_gaps()
    elif cmd == "discover":
        cmd_discover(int(sys.argv[2]) if len(sys.argv) > 2 else 120)
    elif cmd == "check":
        args = sys.argv[2:]
        limit = next((int(a) for a in args if a.isdigit()), 250)
        cmd_check(limit, "saved" if "--saved" in args else "all" if "--all" in args else "auto")
    else:
        print(__doc__)
