"""Drafting one job end to end, and the saved-jobs queue."""

import os
import re
import sqlite3
import sys

from jobhunt import paths
from jobhunt.collect import cooldowns
from jobhunt.letters import (
    composer,
    evidence_lines,
    factbase,
    factcheck,
    fit_paragraph,
    letter_body,
    llm,
    phrasing,
    prompts,
    prose,
    screening,
    vocabulary,
)
from jobhunt.models import Draft, Job, Sections


def draft_for_job(
    job: Job, facts_text: str, sections: Sections, verify: bool = True, ask_model: bool = False
) -> Draft:
    raw_company = str(job.get("company") or "").strip()
    job = dict(job, company=evidence_lines.display_company(job))
    # Ranking needs the tools: lines, and every ranking call site is below
    # this one. Set once here rather than threaded through eight signatures.
    vocabulary._RANK_SECTIONS = sections
    candidates = evidence_lines.candidate_bullets(sections)
    desc = (job["description"] or "").strip()

    def answers_prompt():
        return prompts.ANSWERS_PROMPT.format(
            facts=facts_text,
            title=job["title"],
            company=job["company"],
            location=job["location"],
            description=desc[:3500] or "(no description provided)",
            short_note=prompts.SHORT_DESC_NOTE if len(desc) < 400 else "",
        )

    # Screening answers are composed like the letter. The model is asked
    # only about questions of the user's that the composer does not recognise; with
    # the four in facts.md now, a draft makes no model call at all.
    _ident = factbase.identity_from_text(facts_text)
    _letter = composer.compose_letter(dict(job), sections, _ident)
    composed_answers, unanswered = screening.compose_answers(
        job, sections, _ident, _letter, screening.screening_questions(sections)
    )
    if unanswered or ask_model:
        raw = llm.call_model(
            answers_prompt()
            + "\n\nAnswer only these questions:\n"
            + "\n".join(f"- {q}" for q in unanswered),
            system=prompts.SYSTEM,
        )
        draft = llm.extract_json(raw)
        draft["screening_answers"] = [
            qa
            for qa in (draft.get("screening_answers") or [])
            if (qa.get("question") or "").strip().rstrip(":?").lower()
            not in {c["question"].rstrip(":?").lower() for c in composed_answers}
        ]
    else:
        draft = {"screening_answers": []}

    # --- resume bullets ---------------------------------------------------
    # Preferred path: the model returns NUMBERS, so there is no text of its
    # own to check. Everything else is a fallback for models that ignore that.
    kept, dropped, seen = [], [], set()

    for n in draft.get("resume_bullet_ids", []) or []:
        try:
            idx = int(n) - 1
        except (TypeError, ValueError):
            continue
        if 0 <= idx < len(candidates) and candidates[idx] not in seen:
            kept.append(candidates[idx])
            seen.add(candidates[idx])

    permitted = factbase.all_fact_strings(sections)
    for bullet in draft.get("resume_bullets", []) or []:
        canonical = evidence_lines.match_fact(bullet, permitted)
        if canonical and canonical not in seen:
            kept.append(canonical)
            seen.add(canonical)
        elif not canonical:
            dropped.append(bullet)

    if not kept and candidates:
        # The model paraphrased everything. Rather than ship a resume with no
        # experience section, fall back to keyword overlap with the posting.
        kept = vocabulary.rank_by_overlap(candidates, job)
        draft["_fallback_bullets"] = True

    draft["resume_bullets"] = kept
    draft["_dropped_bullets"] = dropped
    draft["_sections"] = sections  # static resume sections, copied as written

    # --- gaps must not repeat matched requirements ------------------------
    matched_reqs = {
        str(m.get("requirement", "")).strip().lower() for m in draft.get("matched", []) or []
    }
    draft["gaps"] = [
        g for g in (draft.get("gaps") or []) if str(g).strip().lower() not in matched_reqs
    ]

    # --- style and tense, enforced in code --------------------------------
    def letter_text(d):
        return " ".join(
            [d.get("letter_opening", "")]
            + list(d.get("letter_body") or [])
            + [d.get("why_company") or "", d.get("letter_closing", "")]
            + [a.get("answer", "") for a in (d.get("screening_answers") or [])]
        )

    problems = phrasing.check_style(letter_text(draft), sections, job)
    if problems:
        # One retry, quoting the exact offences back. Small models respond far
        # better to "you wrote this, it is not allowed" than to a rule list.
        phrases = sorted({p for kind, p in problems if kind == "phrase"})
        tenses = [p for kind, p in problems if kind == "tense"]
        complaint = [
            "Your draft broke these rules. Rewrite it, same structure, same JSON keys, same facts."
        ]
        if phrases:
            complaint.append(
                "Remove these phrases entirely: " + ", ".join(f'"{p}"' for p in phrases)
            )
        if tenses:
            complaint.append(
                "These sentences call a finished job current. Every role in "
                "FACTS has an end date. Write them in the past tense:\n"
                + "\n".join(f"- {t}" for t in tenses)
            )
        try:
            retry = llm.extract_json(
                llm.call_model(
                    answers_prompt() + "\n\n" + "\n\n".join(complaint), system=prompts.SYSTEM
                )
            )
            # The job goes in here too. Without it the role-name check does
            # not run on a retried letter, and a retry is exactly when the
            # model is already misbehaving.
            if not phrasing.check_style(letter_text(retry), sections, job):
                for key in (
                    "letter_opening",
                    "letter_body",
                    "why_company",
                    "letter_closing",
                    "screening_answers",
                ):
                    if retry.get(key):
                        draft[key] = retry[key]
                # Re-check, do not assume. This used to set problems = []
                # unconditionally, so a retry was TRUSTED: whatever the model
                # returned the second time went straight out, including the
                # same phrases it was asked to remove. And because the
                # stripping block below is guarded by "if problems", a
                # successful retry skipped every filter in it.
                problems = phrasing.check_style(letter_text(draft), sections, job)
        except (llm.ModelError, RuntimeError):
            pass

    # Unconditional. Stripping is cheap and idempotent, and gating it on
    # "did check_style find something" meant the locality filter, the
    # invented-consequence filter and the screening-answer filters only ran
    # on drafts that happened to also contain a banned phrase. A draft that
    # was stylistically clean but claimed to live in Northport for a job in
    # Dublin went out untouched.
    if True:
        # Remove the offending sentences rather than print them.
        # A locality claim has to be stripped from whatever the MODEL wrote,
        # not only from the fallback I write. The fix for "the role at EY in
        # Northport" went into plain_opening, and the model's own opening -
        # "applying for this position in Northport" - was never looked at. Two
        # paths, one of them fixed, again; the harness caught it this time
        # because a stub was built to produce it.
        local_ok = letter_body.job_is_local(job)

        def clean(text):
            text = phrasing.strip_bad_sentences(text, sections)
            if local_ok or not text:
                return text
            kept = [
                x.strip()
                for x in phrasing._SENTENCE.split(text)
                if x.strip()
                and not letter_body._PLACES_CLAIM.search(x)
                and not letter_body._RELOCATION_CLAIM.search(x)
            ]
            return " ".join(kept).strip()

        def clean_prose(blob):
            return fit_paragraph.tidy_prose(clean(blob), sections, job)

        draft["letter_opening"] = clean_prose(draft.get("letter_opening", ""))
        draft["letter_body"] = [
            s for s in (clean_prose(b) for b in (draft.get("letter_body") or [])) if s
        ]
        draft["why_company"] = clean_prose(draft.get("why_company") or "")
        draft["letter_closing"] = clean_prose(draft.get("letter_closing", ""))
        for qa in draft.get("screening_answers") or []:
            qa["answer"] = fit_paragraph.tidy_prose(
                phrasing.strip_bad_sentences(qa.get("answer", ""), sections), sections, job
            )
            # "I am already living in Northport, which eliminates the need for
            # relocation" went out for a job in Ireland, because Jooble fills
            # the location field with the region you searched.
            # job_is_local, not foreign_posting. A global EY role names no
            # country at all, so the foreign test passed it and the answer
            # still said "currently based in Northport, which eliminates the
            # need for relocation" to a posting that is not in Northport.
            if not letter_body.job_is_local(job) and letter_body._RELOCATION_CLAIM.search(
                qa["answer"] or ""
            ):
                qa["answer"] = ""
            # A screening answer is read as closely as the letter, and this
            # one was not filtered at all. It produced: "...managing system
            # administration on ServiceNow and developing JavaScript
            # solutions for automation and problem-solving, WHICH ARE KEY
            # RESPONSIBILITIES IN THE JUNIOR DATA ANALYST POSITION." They are
            # not. That is a false statement about the employer's own job,
            # made to the employer.
            kept = []
            jw = prose._stems(
                " ".join([job.get("title", ""), (job.get("description") or "")[:4000]])
            )
            for sent in phrasing._SENTENCE.split(qa["answer"] or ""):
                if not sent.strip():
                    continue
                if fit_paragraph.irrelevant_tool(sent, sections, jw, ()):
                    continue
                if fit_paragraph.invents_causation(sent, sections):
                    continue
                if fit_paragraph._ROLE_CLAIM.search(sent) and not fit_paragraph._requirement_backed(
                    sent, jw
                ):
                    continue
                if fit_paragraph.claims_unbacked_skill(sent, sections):
                    continue
                kept.append(sent.strip())
            qa["answer"] = " ".join(kept).strip()
        draft["screening_answers"] = [
            qa for qa in (draft.get("screening_answers") or []) if qa.get("answer")
        ]
        draft["_style_removed"] = [p for _, p in problems]

    # --- the letter, composed from the user's record and this posting -------------
    ident = factbase.identity_from_text(facts_text)
    composed = composer.compose_letter(job, sections, ident)
    draft.update({k: v for k, v in composed.items() if not k.startswith("_")})
    draft["_body_source"] = "composed"
    draft["_composed"] = True
    draft["_matched_used"] = composed.get("_cited") or []

    # --- the screening answers: the model's text, read as closely --------
    allowed_all = prose.permitted_words(
        sections,
        job.get("title", ""),
        job.get("company", ""),
        (job.get("description") or "")[:4000],
    )
    for qa in draft.get("screening_answers") or []:
        trimmed = prose.keep_grounded(qa.get("answer", ""), allowed_all)
        if trimmed:
            qa["answer"] = trimmed
        qa["answer"] = fit_paragraph.drop_unbacked_skills(qa.get("answer", ""), sections)
    draft["screening_answers"] = [
        qa
        for qa in (draft.get("screening_answers") or [])
        if (qa.get("answer") or "").strip() and not fit_paragraph.not_english(qa.get("answer", ""))
    ]

    factcheck.truth_pass(draft, job, sections, ident, terms=factcheck.stated_terms(facts_text))
    # The company by its name, not its URL slug, wherever the model copied
    # the slug: "the team at basewell".
    if raw_company and raw_company != job["company"]:
        slug = re.compile(r"(?<![\w.-])" + re.escape(raw_company) + r"(?![\w-])")
        for qa in draft.get("screening_answers") or []:
            qa["answer"] = slug.sub(job["company"], qa.get("answer") or "")

    # How much of the posting the user's record answers. Nothing at all means the
    # letter can only describe the user's record, and the submit page says so.
    draft["_match_count"] = composed.get("_answered", 0)
    draft["_thin"] = draft["_match_count"] < 2

    # Filtered here, at the end, too: a style retry replaces the model's
    # answers wholesale, and it answered the composed questions again.
    taken = {c["question"].rstrip(":?").lower() for c in composed_answers}
    model_answers = [
        qa
        for qa in (draft.get("screening_answers") or [])
        if (qa.get("question") or "").strip().rstrip(":?").lower() not in taken
    ]
    draft["_unsupported"] = []
    answers = " ".join(a.get("answer", "") for a in model_answers)
    # The user's questions in the user's order: composed answers and any the model wrote.
    order = [q for q, _ in screening.screening_questions(sections)]
    merged = composed_answers + model_answers
    merged.sort(
        key=lambda qa: next(
            (
                i
                for i, q in enumerate(order)
                if q.lower() == (qa.get("question") or "").strip().rstrip(":").lower()
            ),
            len(order),
        )
    )
    draft["screening_answers"] = merged
    if verify and answers.strip():
        try:
            result = llm.extract_json(
                llm.call_model(
                    prompts.CHECK_PROMPT.format(facts=facts_text, draft=answers),
                    system="You are a strict fact-checker. Return only JSON.",
                    max_tokens=800,
                )
            )
            draft["_unsupported"] = result.get("unsupported", [])
        except llm.ModelError as exc:
            draft["_unsupported"] = [{"claim": "(fact-check did not run)", "why": str(exc)}]
    return draft


# ---------------------------------------------------------------- db


def db():
    if not os.path.exists(paths.DB_PATH):
        sys.exit("No jobs.db — run: `jobhunt fetch`")
    conn = sqlite3.connect(paths.DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def _has_col(conn, name):
    try:
        return any(r[1] == name for r in conn.execute("PRAGMA table_info(jobs)"))
    except Exception:
        return False


def saved_jobs(conn, uid=None, include_dead=False):
    """Saved jobs to draft for, live ones first, confirmed-gone ones omitted.

    Drafting a closed posting costs a minute of model time and then takes a
    slot at the top of the submit queue. Nothing is deleted and nothing is
    unsaved: --include-dead drafts them anyway, because the liveness check
    can be wrong and that call stays yours.

    The CASE is not "(alive = 0)": that is NULL for a posting nothing has
    checked, and SQLite sorts NULL first, so unchecked postings led the list
    ahead of every posting known to be live.
    """
    if uid:
        return conn.execute("SELECT * FROM jobs WHERE uid = ?", (uid,)).fetchall()
    if not _has_col(conn, "alive"):
        return conn.execute(
            "SELECT * FROM jobs WHERE status = 'shortlist' ORDER BY score DESC"
        ).fetchall()
    where = "" if include_dead else " AND (alive IS NULL OR alive != 0)"
    return conn.execute(
        "SELECT * FROM jobs WHERE status = 'shortlist'"
        + where
        + " ORDER BY CASE WHEN alive IS NULL THEN 1 WHEN alive = 0 THEN 2 "
        "              ELSE 0 END, score DESC"
    ).fetchall()


def split_cooled(conn, rows, explicit=False):
    """(ready, held): postings whose company is on cooldown are held.

    The definition of "on cooldown" is jobhunt's, asked rather than copied.
    A posting asked for by uid (explicit=True) is never held: that is the user
    deciding, and the tool does not overrule the user.
    """
    if explicit:
        return list(rows), []

    cooled = cooldowns.cooled_companies(conn)
    if not cooled:
        return list(rows), []
    ready, held = [], []
    for r in rows:
        (held if cooldowns.company_key(r["company"]) in cooled else ready).append(r)
    return ready, held


def dead_saved_count(conn):
    """How many saved jobs the liveness check has confirmed gone."""
    if not _has_col(conn, "alive"):
        return 0
    return conn.execute(
        "SELECT COUNT(*) FROM jobs WHERE status='shortlist' AND alive = 0"
    ).fetchone()[0]


def auto_jobs(conn, min_score, limit):
    """Everything new above a score, best first — no clicking required."""
    return conn.execute(
        "SELECT * FROM jobs WHERE status = 'new' AND score >= ? ORDER BY score DESC LIMIT ?",
        (min_score, limit),
    ).fetchall()
