"""Diagnostics for a broken setup."""

import os
import sys

from jobhunt import paths
from jobhunt.collect import (
    company_boards,
    dashboard,
    database,
    job_sources,
    postings,
    scorer,
    settings,
)
from jobhunt.letters import drafting, evidence_lines, factbase, fit_paragraph, llm, prompts

OK, WARN, BAD = "✓", "!", "✗"


results = []


def check(name, fn):
    try:
        status, detail = fn()
    except Exception as exc:
        status, detail = BAD, f"{type(exc).__name__}: {exc}"
    results.append((status, name, detail))
    print(f"  {status}  {name:<34} {detail}")
    return status


def main():
    print("\njobhunt doctor\n" + "-" * 62)

    # ---- 1. environment
    def py():
        v = sys.version_info
        if v < (3, 8):
            return BAD, f"Python {v.major}.{v.minor} — need 3.8+"
        return OK, f"Python {v.major}.{v.minor}.{v.micro}"

    check("python version", py)

    def files():
        missing = [
            f
            for f in ("config.json", "facts.md")
            if not os.path.exists(os.path.join(paths.HERE, f))
        ]
        if missing:
            return BAD, "missing: " + ", ".join(missing)
        return OK, "both present"

    if check("files in place", files) == BAD:
        return summarize()

    # ---- 2. config
    def cfg_check():
        cfg = settings.load_config()
        n = len(cfg.get("score_terms", {}))
        boards = sum(
            len(cfg.get(k, [])) for k in ("greenhouse_boards", "lever_boards", "ashby_boards")
        )
        note = f"{n} score terms, min_score {cfg.get('min_score')}, {boards} company boards"
        return (WARN if boards == 0 else OK), note

    check("config.json parses", cfg_check)
    cfg = settings.load_config()

    # ---- 3. feeds (one real request each)
    def feed(fn, *args):
        def run():
            got = fn(*args)
            if not got:
                return WARN, "reachable but returned 0 jobs"
            return OK, f"{len(got)} jobs"

        return run

    print("\n  feeds")
    live = 0
    for label, fn, args in (
        ("remotive", job_sources.fetch_remotive, ()),
        ("remoteok", job_sources.fetch_remoteok, ()),
        ("himalayas", job_sources.fetch_himalayas, ()),
        ("jobicy", job_sources.fetch_jobicy, ()),
    ):
        # active_sources, not cfg["sources"]: the keyless defaults are merged
        # in, so a board can be live without being named in config.json.
        if label not in job_sources.active_sources(cfg):
            continue
        # A board you have blocked is not fetched, so probing it reports a
        # board that is reachable and irrelevant - and spends a request on
        # somewhere you deliberately stopped using.
        if scorer.source_excluded(label, cfg):
            print(f"  {label} — blocked in exclude_domains, not fetched")
            continue
        if check(f"  {label}", feed(fn, *args)) == OK:
            live += 1
    if cfg.get("wwr_feeds"):
        if scorer.source_excluded("wwr", cfg):
            print("  weworkremotely — blocked in exclude_domains, not fetched")
        elif check("  weworkremotely", feed(job_sources.fetch_wwr, cfg["wwr_feeds"][:1])) == OK:
            live += 1
    gh = company_boards.merge_board_tokens(cfg, "greenhouse_boards")
    lv = company_boards.merge_board_tokens(cfg, "lever_boards")
    ash = company_boards.merge_board_tokens(cfg, "ashby_boards")
    total_boards = len(gh) + len(lv) + len(ash)
    if total_boards:
        print(
            f"  {total_boards} company boards configured "
            f"(greenhouse {len(gh)}, lever {len(lv)}, ashby {len(ash)}) "
            f"— probing two of each"
        )
    else:
        print(
            "  no company boards yet — run jobhunt discover after a fetch. "
            "Those boards are free and are where the volume is."
        )
    for token in gh[:2]:
        check(f"  greenhouse/{token}", feed(job_sources.fetch_greenhouse, token))
    for token in lv[:2]:
        check(f"  lever/{token}", feed(job_sources.fetch_lever, token))
    for token in ash[:2]:
        check(f"  ashby/{token}", feed(job_sources.fetch_ashby, token))

    # ---- 4. scoring, against real postings
    print("\n  pipeline")

    def scoring():
        jobs = []
        for fn in (
            job_sources.fetch_remotive,
            job_sources.fetch_remoteok,
            job_sources.fetch_himalayas,
        ):
            try:
                jobs.extend(fn())
            except Exception:
                continue
        if not jobs:
            return WARN, "no feed reachable, cannot test scoring on real data"
        kept = []
        for j in jobs:
            j["score"], j["reasons"] = scorer.score_job(j, cfg)
            if j["score"] >= cfg.get("min_score", 0):
                kept.append(j)
        if not kept:
            return WARN, (
                f"0 of {len(jobs)} passed — min_score "
                f"{cfg.get('min_score')} is too high, or filters too tight"
            )
        kept.sort(key=lambda j: -j["score"])
        pct = 100 * len(kept) // len(jobs)
        return OK, f"{len(kept)} of {len(jobs)} passed ({pct}%), top: {kept[0]['title'][:38]}"

    check("scoring on live postings", scoring)

    def dbcheck():
        path = os.path.join(paths.HERE, "doctor-tmp.db")
        if os.path.exists(path):
            os.remove(path)
        conn = database.db_connect(path)
        job = postings.make_job(
            "doctor", "Test Role", "Test Co", url="http://x", description="remote python"
        )
        job["score"], job["reasons"] = 1, "t"
        first = database.upsert(conn, job)
        second = database.upsert(conn, job)
        conn.commit()
        conn.close()
        os.remove(path)
        if not (first and not second):
            return BAD, "deduplication is broken"
        return OK, "write + dedup working"

    check("database", dbcheck)

    def dash():
        path = os.path.join(paths.HERE, "doctor-tmp2.db")
        if os.path.exists(path):
            os.remove(path)
        conn = database.db_connect(path)
        job = postings.make_job("doctor", "Test Role", "Test Co", url="http://x", description="d")
        job["score"], job["reasons"] = 5, "r"
        database.upsert(conn, job)
        conn.commit()
        rows = conn.execute("SELECT * FROM jobs").fetchall()
        page = dashboard.render_dashboard(rows)
        conn.close()
        os.remove(path)
        return (OK, f"renders ({len(page)} bytes)") if "<table" in page else (BAD, "render failed")

    check("dashboard", dash)

    # ---- 5. facts
    def facts():
        raw = open(os.path.join(paths.HERE, "facts.md"), encoding="utf-8").read()
        text = factbase.strip_todos(raw)
        sections = factbase.parse_facts(text)
        flat = factbase.all_fact_strings(sections)
        ident = factbase.identity_from_text(raw)
        todos = raw.count("TODO")
        if not factbase.facts_is_filled(sections):
            return BAD, "too empty to draft from"
        if not ident.get("name"):
            return WARN, f"{len(flat)} facts, but no name set in identity"
        detail = f"{len(flat)} usable facts, {todos} TODO left"
        return (WARN if todos else OK), detail

    check("facts.md", facts)

    # ---- 6. model
    def model():
        backend = os.environ.get("MODEL_BACKEND", "ollama")
        name = os.environ.get("MODEL_NAME", "(default)")
        out = llm.call_model(
            'Reply with exactly this JSON and nothing else: {"ok": true}',
            system="Return only JSON.",
            max_tokens=50,
        )
        parsed = llm.extract_json(out)
        if parsed.get("ok") is not True:
            return WARN, f"{backend}/{name} replied but not as asked: {str(out)[:60]}"
        return OK, f"{backend}/{name} responding"

    model_status = check("model backend", model)

    # ---- 6b. the settings that decide how good the letters are
    def window():
        """num_ctx is the one that bites. Ollama's own default is 2048 and it
        throws away the overflow from the FRONT of the prompt, which is where
        facts.md sits — so the model writes about you having read almost none
        of you, and nothing downstream can recover from that."""
        if os.environ.get("MODEL_BACKEND", "ollama").lower() != "ollama":
            return OK, "not applicable on this backend"
        ctx = int(os.environ.get("OLLAMA_NUM_CTX", "8192"))
        facts_path = os.path.join(paths.HERE, "facts.md")
        # Measured, not guessed. The old estimate added a flat 9000 chars for
        # "prompt + posting + answer" and reported ~4,600 tokens when the
        # real figure was ~4,190 - close enough to be believed and wrong
        # enough to make a fine setting look marginal.
        need = 0
        if os.path.exists(facts_path):
            with open(facts_path, encoding="utf-8") as fh:
                facts = factbase.strip_todos(fh.read())
            sec = factbase.parse_facts(facts)
            bullets = "\n".join(evidence_lines.candidate_bullets(sec))
            need = (
                len(prompts.SYSTEM) + len(prompts.DRAFT_PROMPT) + len(facts) + len(bullets) + 4000
            ) // 4 + 400
        if not need:
            return OK, f"context {ctx} tokens"
        if ctx < need:
            return BAD, (
                f"context is {ctx} tokens but a draft needs about "
                f"{need}. It is raised automatically per draft, up "
                f"to {llm.CTX_CEILING} - set OLLAMA_NUM_CTX={need + 512}"
                f" to stop paying for that every run"
            )
        return OK, (
            f"context {ctx} tokens, a draft needs ~{need} - "
            f"{ctx - need} spare. {fit_paragraph.SAMPLES} samples per paragraph"
        )

    check("prompt window", window)

    # ---- 7. one real draft, end to end
    def draft():
        if model_status != OK:
            return WARN, "skipped (model not reachable)"
        raw = open(os.path.join(paths.HERE, "facts.md"), encoding="utf-8").read()
        text = factbase.strip_todos(raw)
        sections = factbase.parse_facts(text)
        job = {
            "uid": "doctor:1",
            "title": "Machine Learning Engineer",
            "company": "Example Co",
            "location": "Remote, EMEA",
            "url": "https://example.com/job",
            "description": "Remote EMEA. Python, machine learning, data pipelines. "
            "Experience with PyTorch or scikit-learn required.",
        }
        d = drafting.draft_for_job(job, text, sections, verify=True)
        bullets = len(d.get("resume_bullets", []))
        # The letter is assembled from these parts now; "cover_letter" is the
        # old single-blob field and is usually empty, so counting it reported
        # a 0-word letter on a perfectly good draft.
        letter = " ".join(
            [d.get("letter_opening", "")]
            + list(d.get("letter_body") or [])
            + [
                d.get("fit") or "",
                d.get("why_company") or "",
                d.get("letter_closing", ""),
                d.get("cover_letter", ""),
            ]
        )
        words = len(letter.split())
        flagged = len(d.get("_unsupported", [])) + len(d.get("_dropped_bullets", []))
        source = d.get("_body_source", "?")
        if bullets == 0:
            return WARN, "model returned no usable bullets — try a stronger model"
        if not (d.get("fit") or "").strip():
            return (
                WARN,
                f"{bullets} bullets, {words}-word letter, but NO fit "
                f"paragraph — the part that argues you suit the job",
            )
        if source == "plain":
            return WARN, (
                f"{bullets} bullets, {words}-word letter, but every "
                f"paragraph the model wrote was rejected — the letter "
                f"fell back to plain statements of fact"
            )
        return OK, (
            f"{bullets} bullets, {words}-word letter, {flagged} flagged, body from the model"
        )

    check("full draft (nothing saved)", draft)

    return summarize()


def summarize():
    print("-" * 62)
    bad = [r for r in results if r[0] == BAD]
    warn = [r for r in results if r[0] == WARN]
    if bad:
        print(f"\n{len(bad)} broken:")
        for _, name, detail in bad:
            print(f"  ✗ {name.strip()} — {detail}")
    if warn:
        print(f"\n{len(warn)} worth a look:")
        for _, name, detail in warn:
            print(f"  ! {name.strip()} — {detail}")
    if not bad and not warn:
        print("\nEverything works. Run: jobhunt fetch && jobhunt serve")
    elif not bad:
        print("\nNothing broken. The chain runs end to end.")
    print()
    return 1 if bad else 0
