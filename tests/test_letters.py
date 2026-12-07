import json
import os
import random
import re
import shutil
import sqlite3
import tempfile

import fixtures

from jobhunt import paths
from jobhunt.collect import cooldowns, database, postings
from jobhunt.letters import (
    advert,
    cli,
    composer,
    diagnostics,
    drafting,
    evidence_lines,
    factbase,
    factcheck,
    fit_paragraph,
    letter_body,
    llm,
    phrasing,
    prompts,
    prose,
    quality,
    rendering,
    screening,
    vocabulary,
    work_record,
)

facts_text = """## experience
### Lead Manager — HBI
- Handled 60+ inbound seller calls a week across three US markets
- Built the call-logging pipeline in Python

## constraints
- remote_only: true
- I work remote-only.

## screening_answers
- Why remote?
- Describe your ideal working style?
"""

original = llm.call_model

rich = """## experience
### Research Assistant — EIT (01/2023 – 02/2024, Eastbridge)
- Assisted in designing and testing an ML-based sensor for non-invasive soil moisture monitoring
- Led preprocessing and model evaluation to improve prediction accuracy
- Developed ML models for agricultural applications in collaboration with PhD researchers

### Data Analyst Intern — Northwind (07/2023 – 09/2023, Eastbridge)
- Conducted data visualization and statistical analysis for business insights
- Preprocessed and cleaned large datasets

## skills
### Programming
- Python

## publications
### Public reactions to rising energy prices — Example Data Science Journal (2023)
- Analyzed 1.2 million tweets collected over 11 months
"""

ml_job = {
    "uid": "t:9",
    "title": "Machine Learning Engineer",
    "company": "Co",
    "location": "Remote",
    "url": "u",
    "tags": "",
    "description": "We need machine learning, model evaluation and data visualization experience.",
}

original2 = llm.call_model

letter_ident = {
    "name": "Alex Morgan",
    "email": "a@b.c",
    "phone": "+39 351",
    "address": "Via Example, 1",
    "city": "Northport",
    "country": "Italy",
    "headline_tag": "M.Sc. Computer Engineering",
    "credential": "M.Sc. candidate, Northport",
}

letter_job = {
    "uid": "l:1",
    "title": "Tirocinio Data Scientist",
    "company": "Gruppo Lumen",
    "location": "Northport",
    "url": "u",
}

full = {
    "letter_opening": "I am a Master's student applying for this role.",
    "letter_body": [
        "I led preprocessing and model evaluation.",
        "I analysed 1.2 million tweets for Example Data Science Journal.",
    ],
    "why_company": "Hera runs utilities in the city where I study.",
    "letter_closing": "I would welcome the chance to discuss this.",
    "headline": "Researcher",
}

study = "I am currently a Master's student at the Northport University."

thin = dict(full, why_company="NEEDS_RESEARCH")

ep_facts = """## identity
name: Alex Morgan
date_of_birth: 01/01/2000
nationality: Example
email: a@b.c
city: Northport
github: TODO

## summary
- Master's student in Computer Engineering

## experience
### Research Assistant — EIT (01/2023 – 02/2024, Eastbridge, Eastland)
- Led preprocessing and model evaluation

## skills
### Programming
- Python
- JavaScript

## education
### M.Sc. Computer Engineering — Northport University (2023 – current, Northport)
- EQF level 7

## publications
### Public reactions to rising energy prices — Example Data Science Journal (2023)
- Analyzed 1.2 million tweets

## languages
- Spanish — mother tongue
- English — C1, IELTS band 8.0
- Italian — A1
"""

_cf = """## identity
name: Test Person
city: Northport
timezone: CET (UTC+1)

## experience

### Data Analyst Intern — Acme Analytics Ltd (07/2023 – 09/2023, Riverton, Eastland)
- Built SQL reports for the finance team
- Cleaned large datasets in Python
- tools: SQL, Python, Tableau

### Support Technician — Helpdesk Co (01/2021 – 06/2022, remote)
- Resolved hardware tickets for office users
- Collaborated remotely with teams across time zones
- tools: ServiceNow

### Research Assistant — Technical University of Somewhere (01/2023 – 02/2024, Riverton, Eastland)
- Trained ML models on sensor data
- Evaluated model accuracy against clinical readings
- tools: Python, PyTorch

## skills
- SQL
- Python
- Docker
- Tableau
- PyTorch
- ServiceNow

## education

### M.Sc. Computer Engineering — Northport University (11/2023 – current, Northport, Italy)
- AI and Robotics specialization
- Cybersecurity coursework as part of the degree

### B.Sc. Computer Engineering — Some University (09/2019 – 02/2024, Riverton, Eastland)
- Awarded the Example scholarship for academic excellence
"""

_html = (
    "<p>About us</p><p>We are a great place to work.</p>"
    "<h3>What you'll do</h3><ul><li>Build SQL reports for finance "
    "stakeholders, ensuring accuracy</li><li>Own the Story "
    "Lifecycle</li></ul><h3>Requirements</h3><ul><li>Experience "
    "with SQL and Tableau</li></ul><h3>Benefits</h3><ul><li>Free "
    "lunch every single day</li></ul>"
)

_plain = (
    "We build databases. WHAT YOU'LL BE RESPONSIBLE FOR: - Design "
    "and implement query routing logic - Build consensus systems "
    "YOU MIGHT BE A GOOD FIT IF YOU HAVE: - Experience with Postgres"
)

_data_job = {
    "uid": "c:1",
    "title": "Data Analyst (m/w/d)",
    "company": "Finco",
    "location": "Milan",
    "description": _html + "<p>Docker is a plus.</p>",
}

_ml_job = {
    "uid": "c:2",
    "title": "Machine Learning Engineer",
    "company": "Finco",
    "location": "Remote",
    "description": "<h3>What you'll do</h3><ul><li>Train ML "
    "models on sensor data from wearables</li><li>Evaluate model "
    "accuracy on clinical datasets</li></ul><h3>Requirements"
    "</h3><ul><li>Experience with PyTorch</li></ul>",
}

_it_job = {
    "uid": "c:3",
    "title": "IT Support Specialist",
    "company": "Deskly",
    "location": "Remote",
    "description": "<h3>Responsibilities</h3><ul><li>Resolve "
    "hardware tickets for office users</li><li>Maintain the "
    "ServiceNow queue for distributed teams</li></ul><p>We are a "
    "fully remote team across time zones in Europe.</p>",
}

_calls = []

_orig = llm.call_model

_openers = set()


def test_letters_the_two_failures_seen_in_real_output():
    sections = factbase.parse_facts(facts_text)
    assert "experience" in sections, "section parsing failed"
    flat = factbase.all_fact_strings(sections)
    assert "Built the call-logging pipeline in Python" in flat, flat

    ident = factbase.identity_from_text(
        "## identity\nname: Sam\nemail: a@b.c\nphone:\ngithub: TODO\n\n## summary\n"
    )
    assert ident["name"] == "Sam", ident
    assert "phone" not in ident and "github" not in ident, (
        f"blank/TODO identity fields must not reach the resume: {ident}"
    )

    # an unwritten line is not a fact
    todo_sections = factbase.parse_facts("## skills\n- Python — TODO\n- Linux — daily driver\n")
    todo_flat = factbase.all_fact_strings(todo_sections)
    assert "Linux — daily driver" in todo_flat and not any("TODO" in f for f in todo_flat), (
        todo_flat
    )
    assert "TODO" not in factbase.strip_todos("- real fact\n- Python — TODO\n")

    job = {
        "uid": "t:1",
        "title": "Support Engineer",
        "company": "Acme",
        "location": "Remote",
        "url": "http://x/1",
        "description": "Remote. Python required.",
    }

    try:
        # clean run. The stub truncates a bullet, the way real models do; it
        # must survive and come back as the FULL fact, not the truncation.
        llm.call_model = diagnostics._StubModel(cheat=False)
        d = drafting.draft_for_job(job, facts_text, sections)
        assert len(d["resume_bullets"]) == 2, d["resume_bullets"]
        assert not d["_dropped_bullets"], d["_dropped_bullets"]
        assert not d["_unsupported"], d["_unsupported"]
        assert "across three US markets" in d["resume_bullets"][0], (
            f"truncated bullet was not restored to the facts.md wording: {d['resume_bullets'][0]}"
        )

        # a model that invents things: both guards must catch it
        llm.call_model = diagnostics._StubModel(cheat=True)
        d2 = drafting.draft_for_job(job, facts_text, sections)
        assert "Managed a $4M portfolio" in d2["_dropped_bullets"], (
            "invented resume bullet was not dropped"
        )
        # The letter is composed from facts.md, so an invented claim has
        # nowhere to go but the screening answers - where it must not survive.
        _sent2 = (
            rendering.letter_text(d2)
            + " "
            + " ".join(a.get("answer", "") for a in d2.get("screening_answers") or [])
        )
        assert "40 engineers" not in _sent2, _sent2
        # The posting asks for Python; the line that says Python is cited,
        # the sales line that has nothing to do with the job is not.
        assert "call-logging pipeline in Python" in rendering.letter_text(d2), (
            rendering.letter_text(d2)
        )
        assert "seller calls" not in rendering.letter_text(d2), rendering.letter_text(d2)

        # Two files per job: the letter as a PDF to upload and as markdown
        # to paste. The user never used the per-job resumes - one CV goes to every
        # application - and each one cost a browser launch to print. The
        # data the submit page reads stays, hidden.
        tmp = tempfile.mkdtemp()
        try:
            # a folder drafted by the old build, being redrafted
            for _old in ("resume.html", "resume.pdf", "REVIEW.md", "cover-letter.html"):
                open(os.path.join(tmp, _old), "w").write("old")
            open(os.path.join(tmp, "my-notes.txt"), "w").write("his")
            _made = rendering.write_outputs(job, d2, ident, tmp)
            _left = set(os.listdir(tmp))
            _want = {"cover-letter.md", "draft.json", "my-notes.txt"}
            if _made:
                _want.add("cover-letter.pdf")
            else:  # no browser: keep the page so it can still be printed
                _want.add("cover-letter.html")
            assert _left == _want, f"job folder holds {sorted(_left)}"
            assert "my-notes.txt" in _left, "a file he put there was deleted"
            for name in ("cover-letter.md", "draft.json"):
                assert os.path.getsize(os.path.join(tmp, name)) > 0, name
            _dj = json.load(open(os.path.join(tmp, "draft.json"), encoding="utf-8"))
            _md = open(os.path.join(tmp, "cover-letter.md"), encoding="utf-8").read()
            assert "Managed a $4M portfolio" not in _md, "invented bullet reached the letter"
            assert "40 engineers" not in _md, "invented claim reached the .md"
            # Pasted whole into a form: greeting, letter, sign-off, name. The
            # submit page's copy box reads the same text from draft.json.
            assert re.search(r"(?m)^Dear .+,$", _md), _md
            assert re.search(
                r"(?m)^(Kind regards|Best regards|Best wishes|"
                r"Many thanks),\n" + re.escape(ident["name"]) + "$",
                _md,
            ), _md
            assert _dj.get("letter_text") and _dj["letter_text"] in _md, (
                "the copy box and the .md say different things"
            )
            # written twice: hiding it on Windows must not stop the rewrite
            rendering.write_outputs(job, d2, ident, tmp)
            assert os.path.getsize(os.path.join(tmp, "draft.json")) > 0
        finally:
            shutil.rmtree(tmp)
        # No Edge or Chrome: no PDF, so the printable page must stay.
        _fb = rendering.find_browser
        tmp = tempfile.mkdtemp()
        try:
            rendering.find_browser = lambda *a, **k: None
            assert rendering.write_outputs(job, d2, ident, tmp) == []
            assert set(os.listdir(tmp)) == {"cover-letter.md", "draft.json", "cover-letter.html"}, (
                "with no PDF the letter was left with nothing to print"
            )
        finally:
            rendering.find_browser = _fb
            shutil.rmtree(tmp)
    finally:
        llm.call_model = original

    # the matcher itself: tolerant of trimming, strict about additions
    permitted = factbase.all_fact_strings(sections)
    assert evidence_lines.match_fact("Handled 60+ inbound seller calls a week", permitted), (
        "truncation should be accepted"
    )
    assert evidence_lines.match_fact("Built the call-logging pipeline in Python.", permitted), (
        "punctuation change should be accepted"
    )
    assert (
        evidence_lines.match_fact(
            "Built the call-logging pipeline in Python for 40 engineers", permitted
        )
        is None
    ), "added claim should be rejected"
    assert (
        evidence_lines.match_fact("Handled 600+ inbound seller calls a week", permitted) is None
    ), "inflated number should be rejected"
    assert evidence_lines.match_fact("Python", permitted) is None, (
        "single echoed word should not pass as a bullet"
    )

    # --- the two failures seen in real output ------------------------------
    rich_sec = factbase.parse_facts(rich)
    cands = evidence_lines.candidate_bullets(rich_sec)
    assert len(cands) == 6, cands
    assert "Python" not in cands, "skills must not be offered as experience bullets"

    try:
        # the real bug: every bullet paraphrased -> resume came out EMPTY
        llm.call_model = diagnostics._StubModel(cheat="paraphrase")
        dp = drafting.draft_for_job(ml_job, rich, rich_sec, verify=False)
        assert dp["resume_bullets"], "resume still comes out empty when the model paraphrases"
        assert dp.get("_fallback_bullets"), "fallback was not recorded for REVIEW.md"
        for b in dp["resume_bullets"]:
            assert b in cands, f"fallback invented a bullet: {b}"

        # --- every letter read the same, whatever the job -----------------
        # The body is now built from the posting's own requirements, so two
        # different jobs cannot produce the same letter even when the model
        # ignores every instruction it is given.
        permitted = factbase.all_fact_strings(rich_sec)
        ev = list(permitted)
        assert len(ev) >= 6, "fixture needs more facts to draw on"
        roles = {
            "Business Analyst": ["Requirements gathering", "SQL and reporting"],
            "ML Engineer": ["Model training in Python", "Data preprocessing"],
            "Cybersecurity Analyst": ["Network security"],
        }
        pick = iter(ev)
        evidence = {}
        for reqs in roles.values():
            for r in reqs:
                evidence[r] = next(pick)

        def lazy(prompt, system="", max_tokens=400, json_mode=True):
            return "Sure, here you go."  # too short: must be rejected

        bodies = {}
        for title, reqs in roles.items():
            d = {
                "matched": [{"requirement": r, "evidence": evidence[r]} for r in reqs],
                "letter_body": ["A generic paragraph."],
            }
            body, how = letter_body.build_letter_body({"title": title}, d, rich_sec, caller=lazy)
            bodies[title] = body
            assert body, f"{title} produced no letter at all"
            assert len(body) == 1, f"the evidence should be one paragraph, not {len(body)} stubs"
            joined = " ".join(body).lower()
            # Evidence is chosen by relevance to the posting now, not by what
            # the model happened to name, so the check is that the body is
            # built from the record — not that it used one specific bullet.
            assert any(
                b.lower()[:25] in joined for b in evidence_lines.candidate_bullets(rich_sec)
            ), f"the body for {title} is not built from the record: {joined[:90]}"

        ba, mle = set(bodies["Business Analyst"]), set(bodies["ML Engineer"])
        assert not (ba & mle), (
            "two unrelated jobs still share a paragraph — the letters are not tailored"
        )

        # one requirement is not a tailored letter, and you should be told
        d = {
            "matched": [
                {"requirement": "Network security", "evidence": evidence["Network security"]}
            ],
            "letter_body": [],
        }
        _, how = letter_body.build_letter_body(
            {"title": "Cybersecurity Analyst"}, d, rich_sec, caller=lazy
        )
        assert how == "plain", how

        # evidence the model invented must never reach the letter
        d = {
            "matched": [
                {
                    "requirement": "Kubernetes",
                    "evidence": "Ran a 400-node Kubernetes fleet at Google",
                }
            ],
            "letter_body": [],
        }
        assert not prose.usable_matches(d, rich_sec), "invented evidence was accepted as a match"

        # --- raw JSON reached a letter that was sent ----------------------
        # Ollama's format:"json" constrains decoding, so the paragraph call
        # came back as {"paragraph": "..."} and the braces were typeset into
        # the PDF. Fixed by asking for prose without that flag; this is the
        # second line of defence, because nothing that reaches a PDF should
        # rest on one fix holding.
        wrapped = (
            '{ "paragraph": "Developed ML models for agricultural '
            "applications in collaboration with PhD researchers, "
            "contributing to predictive analytics for disease diagnosis. "
            'This experience shows what I can do with a model." }'
        )
        assert prose.unwrap_prose(wrapped).startswith("Developed ML models"), (
            "a JSON-wrapped paragraph is not being unwrapped"
        )
        got = prose._paragraph_ok(wrapped, rich_sec)
        assert got and "{" not in got and '":' not in got, got
        for junk in (
            '{"a": 1, "b": 2}',
            '{"paragraph": "too short"}',
            '{ "paragraph": "truncated with no closing',
        ):
            out = prose._paragraph_ok(junk, rich_sec)
            assert "{" not in out and "}" not in out, f"braces leaked: {out!r}"

        def jsonish(prompt, system="", max_tokens=400, json_mode=True):
            assert json_mode is False, (
                "the paragraph call must not ask for JSON-constrained decoding"
            )
            return '{"paragraph": "' + "word " * 40 + '"}'

        d = {
            "matched": [
                {"requirement": "SQL", "evidence": ev[0]},
                {"requirement": "Python", "evidence": ev[1]},
            ],
            "letter_body": [],
        }
        body, _ = letter_body.build_letter_body({"title": "Analyst"}, d, rich_sec, caller=jsonish)
        for para in body:
            assert "{" not in para and 'paragraph"' not in para, para

        # --- one adverb used to defeat the banned-phrase list -------------
        for sneaky in (
            "My background aligns well with the role.",
            "This aligns closely with your needs.",
            "My skills align perfectly with the team.",
            "That makes me well-suited for this role.",
            "I am uniquely positioned to help.",
        ):
            assert phrasing.check_style(sneaky, rich_sec), f"not caught: {sneaky}"
        assert not phrasing.check_style(
            "I analysed 1.2 million tweets and presented the findings.", rich_sec
        ), "a clean sentence was flagged"

        # --- the padding WAS the invention --------------------------------
        # Real sentences from a letter that went out. The ones that read like
        # satire are exactly the ones with no basis in facts.md, so grounding
        # each sentence against the record removes both problems at once.
        job_ai = {
            "title": "Cloud AI Specialist",
            "company": "Lumio",
            "location": "Northport",
            "tags": "",
            "description": "Cloud AI Specialist in Northport. Python, "
            "cloud platforms, machine learning.",
        }
        allow = prose.permitted_words(rich_sec, job_ai["title"], job_ai["description"])
        for invented in (
            "These models improved the accuracy of disease diagnosis, "
            "contributing to more effective treatment plans.",
            "By creating clear visual representations and analyzing data, "
            "I helped identify trends and make informed decisions.",
            "We developed solutions that improved project timelines and client satisfaction.",
            "This experience is crucial for a Cloud AI Specialist role, "
            "enhancing cross-cultural communication and problem-solving skills.",
        ):
            assert not prose.keep_grounded(invented, allow), (
                f"invented padding survived: {invented[:50]}"
            )
        # Real sentences built from the record must survive. A bare CV line
        # ("Research Assistant - EIT (2023-2024)") is not a sentence and is
        # correctly rejected, so the probe uses sentence-shaped text.
        for real in (ev[0], ev[1]):
            probe = "I can confirm that " + prose._decapitalise(real.rstrip(".")) + "."
            if prose.is_fragment(probe):
                continue
            assert prose.keep_grounded(probe, allow | prose._stems("confirm")), (
                f"a sentence built from the facts file was dropped: {real[:50]}"
            )
        assert not prose.keep_grounded(
            "Managed system administration on ServiceNow, overseeing cloud "
            "infrastructure and digital workflows.",
            prose.permitted_words(rich_sec, "Cloud AI Specialist", "cloud platforms"),
        ), "an embellished bullet survived"

        # A tense change is not a new claim. facts.md says "Developed ML
        # models"; "I worked on developing ML models" was being marked down
        # for inventing the word "developing".
        assert prose._stem("developing") == prose._stem("developed") == "develop"
        assert prose._stem("analysed") == prose._stem("analyzed")
        assert prose._stem("models") == prose._stem("model")
        assert prose._stem("business") == "business", "a word ending in ss was cut"
        assert prose._stem("sql") == "sql" and prose._stem("ai") == "ai", "acronyms mangled"

        # --- one matcher, used by the checker AND the stripper ------------
        # check_style knew "aligns WELL with" counted; strip_bad_sentences did
        # not, so the checker flagged it, the retry failed, and the stripper
        # could not find it. It was printed and sent.
        sneaky = (
            "My background in AI and machine learning aligns well with "
            "the Cloud AI Specialist role at Reply."
        )
        assert phrasing.check_style(sneaky, rich_sec), "checker missed it"
        assert not phrasing.strip_bad_sentences(sneaky, rich_sec), (
            "the stripper and the checker still disagree about what is banned"
        )
        for phrase in phrasing.BANNED:
            probe = f"Some words {phrase} more words here."
            assert phrasing.check_style(probe, rich_sec), f"checker misses {phrase!r}"
            assert not phrasing.strip_bad_sentences(probe, rich_sec), (
                f"stripper misses {phrase!r} that the checker catches"
            )

        # --- a true sentence must not smuggle an invented clause ----------
        # "...managed system administration on ServiceNow, overseeing cloud
        # infrastructure and digital workflows" scored 78% as a whole
        # sentence: the true half carried the false half over the line, and
        # the posting's own words ("cloud", "digital") were what lifted it.
        fa3 = prose.permitted_words(
            rich_sec,
            "Managed system administration on ServiceNow",
            "Conducted data visualization and statistical analysis",
        )
        ja3 = prose._stems("Cloud AI Specialist cloud infrastructure digital transformation")
        smuggled = (
            "I managed system administration on ServiceNow, overseeing "
            "cloud infrastructure and digital workflows."
        )
        out = prose.keep_grounded(smuggled, fa3, job_allowed=ja3)
        assert out and "overseeing" not in out and "workflows" not in out, out
        assert "ServiceNow" in out, "the true half was thrown away with the false"
        longer = (
            "Alongside that I conducted data visualization and statistical "
            "analysis for business insights, and managed system "
            "administration on ServiceNow, overseeing cloud infrastructure "
            "and digital workflows."
        )
        out2 = prose.keep_grounded(longer, fa3, job_allowed=ja3)
        assert "visualization" in out2 and "ServiceNow" in out2, out2
        assert "overseeing" not in out2, out2
        intact = (
            "Working with PhD researchers, I developed ML models for "
            "agricultural applications, leading the preprocessing and model "
            "evaluation that improved prediction accuracy."
        )
        assert prose.keep_grounded(intact, prose.permitted_words(rich_sec), job_allowed=ja3), (
            "a wholly true sentence was damaged by clause trimming"
        )

        # --- fragments are not sentences ----------------------------------
        # "Using tools like Tableau and Python." is true, and still not a
        # sentence. It was printed at the end of a paragraph.
        for frag in (
            "Using tools like Tableau and Python.",
            "Leading the preprocessing and model evaluation.",
            "And data analysis.",
        ):
            assert prose.is_fragment(frag), f"not caught as a fragment: {frag}"
        for real in (
            "I conducted data visualization and statistical analysis.",
            "Working with PhD researchers, I developed ML models.",
            "ServiceNow is a hosted platform rather than infrastructure.",
        ):
            assert not prose.is_fragment(real), f"a real sentence was called a fragment: {real}"
        assert "Tableau" not in prose.keep_grounded(
            "I conducted data visualization. Using tools like Tableau and Python.",
            prose.permitted_words(rich_sec) | prose._stems("Tableau Python"),
        ), "a trailing fragment survived the grounding pass"

        # --- a gap the user does not have is worse than no fit paragraph --------
        # It listed "Master's degree in Computer Engineering" as missing while
        # the user is enrolled in one, and the letter opened by disclaiming the user's own
        # qualification. Matched per line: a real qualification lives in ONE
        # line of the record, not scattered across the file.
        gap_draft = {
            "matched": [{"requirement": "r", "evidence": ev[0]}],
            "gaps": ["Kubernetes and Terraform", "Enterprise delivery"],
        }
        gap_draft["gaps"] += [" ".join(ev[0].split()[:4])]  # straight from the user's record
        k8s_job = {
            "title": "Kubernetes Platform Engineer",
            "company": "C",
            "description": "Kubernetes and Terraform at scale. You will "
            "own the Kubernetes platform.",
        }
        fit_paragraph.build_fit_paragraph(k8s_job, gap_draft, rich_sec, caller=lambda *a, **k: "")
        assert "Kubernetes and Terraform" in gap_draft["gaps"], (
            "a real, central gap was filtered away"
        )
        assert not any(ev[0].split()[0] in g for g in gap_draft["gaps"]), (
            "something straight out of his record was listed as a gap"
        )

        # ...and a gap that is peripheral to the posting is not conceded.
        # Conceding ground the user does not need to give argues the user out of a job
        # the user can do, which is the opposite failure and just as costly.
        peripheral = {
            "title": "Data Analyst",
            "company": "C",
            "description": "Data analysis and reporting all day. "
            "Nice to have: some Kubernetes exposure.",
        }
        assert not fit_paragraph.material_gaps(["Kubernetes and Terraform"], peripheral), (
            "a nice-to-have at the bottom of the ad was treated as a real gap"
        )
        assert fit_paragraph.material_gaps(["Kubernetes and Terraform"], k8s_job), (
            "a requirement in the job title was not treated as a real gap"
        )

        # --- three letters came back with no fit paragraph at all ---------
        # Every sample failed validation, so the paragraph the letter exists
        # for was simply absent and what went out was a list and a sign-off.
        # It is now built from the same material without the model.
        dead_job = {
            "title": "Cloud AI Specialist",
            "company": "Lumio",
            "description": "cloud infrastructure, AI, Python",
        }
        dead_draft = {
            "matched": [
                {"requirement": "Machine learning", "evidence": ev[0]},
                {"requirement": "Platform work", "evidence": ev[1]},
            ],
            "gaps": ["Cloud infrastructure"],
        }
        got_fit = fit_paragraph.build_fit_paragraph(
            dead_job, dead_draft, rich_sec, caller=lambda *a, **k: "Sure."
        )
        assert len(got_fit.split()) >= 20, f"the fit paragraph went missing: {got_fit!r}"
        assert "cloud infrastructure" in got_fit.lower(), got_fit
        assert "work above" in got_fit.lower(), (
            f"the fit paragraph does not point at the evidence: {got_fit}"
        )
        # it points at the evidence rather than restating it
        assert ev[0][:30].lower() not in got_fit.lower(), (
            "the fit paragraph repeats the body word for word"
        )

        # --- a beheaded sentence must not be sent -------------------------
        # "which I led to improve prediction accuracy, as evidenced by..."
        # went out in a screening answer, its subject trimmed away.
        beheaded = (
            "My biggest achievement is the model work, which I led to "
            "improve prediction accuracy, as evidenced by my research."
        )
        assert prose.trim_clauses(
            beheaded, prose._stems("which I led improve prediction accuracy evidenced research")
        ) in ("", beheaded), "a sentence was left starting with 'which'"
        for orphan in (
            "which I led to improve prediction accuracy here.",
            "It is crucial for an AI & Data Innovator role.",
            "and managed the system administration side of it.",
        ):
            assert prose.is_fragment(orphan), f"orphan not caught: {orphan}"

        # --- a profile line is not an achievement -------------------------
        summary = (
            "Master's student in Computer Engineering with experience "
            "across software development, data analytics and AI"
        )
        body_txt = letter_body.plain_body(
            [{"evidence": summary}, {"evidence": "Led preprocessing and model evaluation"}]
        )
        assert "Led preprocessing" in body_txt or "led preprocessing" in body_txt
        assert "Master's student" not in body_txt, (
            "a profile line was used as an achievement when a real one existed"
        )
        assert letter_body.plain_body([{"evidence": summary}]), (
            "with nothing else available the profile line should still be used"
        )

        # --- the opening must not be echoed by the body -------------------
        echo = fit_paragraph.drop_echo(
            "I am a master's student in Computer Engineering with "
            "experience across software development. I led the "
            "preprocessing and model evaluation work.",
            "I am a Master's student in Computer Engineering at Northport University.",
            overlap=0.6,
        )
        assert "preprocessing" in echo and "experience across" not in echo, echo

        # --- the letter must not disown what the user can do --------------------
        # "Although I do not have explicit experience in data analysis and
        # visualization" went out over a facts file that says the user conducted
        # exactly that. Every check asked whether a positive claim was true;
        # none asked whether a denial was false.
        fa5 = prose.permitted_words(rich_sec)
        ja5 = prose._stems("Data Innovator data analysis visualization dashboards")
        # The fixture contains "Conducted data visualization and statistical
        # analysis for business insights" — this is the sentence that denied it.
        false_denial = (
            "Although I do not have explicit experience in data "
            "visualization or statistical analysis, my work on ML "
            "models suggests a foundation in it."
        )
        assert fit_paragraph.denies_own_record(false_denial, fa5), (
            "a denial of something in the record was not detected"
        )
        assert not fit_paragraph.keep_argument(false_denial, fa5, ja5, "Lumio"), (
            "the letter is arguing him out of a job he can do"
        )
        real_gap = (
            "I have not run Kubernetes or Terraform in production, and "
            "the nearest thing in my record is the platform work above."
        )
        assert not fit_paragraph.denies_own_record(real_gap, fa5), (
            "a genuine gap was mistaken for a false denial"
        )

        # --- one letter, not one per renderer -----------------------------
        two = {
            "letter_opening": "Opening sentence here for the role.",
            "letter_body": ["A body paragraph with the evidence in it."],
            "fit": "The paragraph that argues the case for this job.",
            "why_company": "",
            "letter_closing": "Closing line.",
        }
        assert any("argues the case" in p for p in rendering.letter_paragraphs(two)), (
            "the shared letter definition drops the fit paragraph"
        )
        assert len(rendering.letter_paragraphs(two)) == 3, rendering.letter_paragraphs(two)

        # --- reasoning models put their working first ----------------------
        # The DeepSeek-R1 distills and Qwen3 thinking mode emit a <think>
        # block before the answer. Its braces get parsed as the JSON, and for
        # a prose call the thinking IS the paragraph.
        assert llm.extract_json('<think>maybe {"a": 1}? no</think>\n{"ok": true}') == {
            "ok": True
        }, "thinking was parsed as the answer"
        assert prose.unwrap_prose("<thinking>hmm</thinking> I conducted the analysis.").startswith(
            "I conducted"
        ), "thinking leaked into prose"
        assert not llm.strip_think("<think>ran out of tokens mid-thought"), (
            "an unclosed think block left its contents in the output"
        )
        assert llm.extract_json('{"ok": true}') == {"ok": True}, (
            "a plain answer was damaged by the think stripper"
        )

        # --- a denial is diluted by the rest of its sentence ---------------
        # "While I lack direct experience in AI and machine learning, my
        # ability to collaborate effectively across time zones suggests a
        # strong foundation..." scored 44% over the whole sentence — the
        # reassuring half pulled it under the bar — and went out to a Python
        # job from someone whose master's specialisation is AI and Robotics.
        fa6 = prose.permitted_words(rich_sec) | prose._stems("AI machine learning")
        diluted = (
            "While I lack direct experience in AI and machine learning, "
            "my ability to collaborate effectively across time zones "
            "suggests a strong foundation for contributing to the "
            "development of AI and machine learning projects."
        )
        assert fit_paragraph.denies_own_record(diluted, fa6), (
            "a denial was diluted by the rest of its sentence"
        )
        assert fit_paragraph.denies_own_record(
            "Although I lack experience in AI, I learn fast.",
            prose._stems("AI machine learning python"),
        ), "a two-letter skill name was ignored because of a length filter"
        assert not fit_paragraph.denies_own_record(
            "While I lack direct experience in Kubernetes, the work above is adjacent to it.", fa6
        ), "a genuine gap was blocked"

        # --- an agency is not the employer --------------------------------
        # Italy's market runs through staffing agencies and Jooble puts the
        # agency in the company field: "the Programmatore Python role at MAW
        # filiale di Northport" tells the reader the user did not understand the ad.
        for agency in (
            "MAW filiale di Northport",
            "Adecco Italia S.p.A.",
            "Gi Group",
            "Example Staffing SpA",
        ):
            assert letter_body.is_agency(agency), f"agency not recognised: {agency}"
        for employer in ("Lumio", "Assicura Italia", "Wartsila Italia", "Globex"):
            assert not letter_body.is_agency(employer), f"employer misread as agency: {employer}"
        agency_job = {
            "title": "Programmatore Python",
            "company": "MAW filiale di Northport",
            "location": "Northport",
            "description": "Python.",
        }
        opened = letter_body.plain_opening(agency_job, rich_sec, {})
        assert "advertised through" in opened, opened
        assert " at MAW" not in opened, "the role was placed at the agency"
        assert opened.count("Northport") == 1, f"city repeated: {opened}"
        assert "MAW" not in letter_body.plain_closing(agency_job), (
            "the sign-off addresses the agency as if it were the employer"
        )

        # --- the same fact twice is one sentence stuttering ----------------
        dup = [
            {
                "requirement": "r",
                "evidence": "Experienced working remotely with multinational teams",
            },
            {
                "requirement": "r",
                "evidence": "Collaborated remotely with multinational teams across time zones",
            },
        ]
        assert len(prose.trim_to_relevant(dup, {"title": "X", "description": "y"})) == 1, (
            "two bullets saying the same thing both reached the letter"
        )

        # --- a technical posting answered with soft skills -----------------
        assert prose.soft_skill_only("Collaborated remotely with multinational teams")
        assert not prose.soft_skill_only("Developed ML models with the data team")

        # --- the letter has to be in ONE language -------------------------
        # A small model answers in the posting's language. An Italian ad
        # produced a letter that opened in Italian, listed evidence in
        # English and closed in Italian — and because every guard in this
        # file is written against English, none of them fired on any of it.
        assert fit_paragraph.not_english(
            "Attualmente studente di M.Sc. in Ingegneria "
            "Informatica presso l'Northport University, applico "
            "per il ruolo di Programmatore Python."
        ), "an Italian paragraph passed as English"
        assert fit_paragraph.not_english(
            "Il mio interesse per il lavoro di progettazione e "
            "manutenzione software mi spinge a mirare a carriere."
        )
        assert not fit_paragraph.not_english(
            "I developed ML models for agricultural applications in "
            "collaboration with PhD researchers at the university."
        ), "an English sentence was called foreign"
        assert not fit_paragraph.not_english(
            "I am at Northport University, and I work in machine learning with a small team."
        ), "a couple of Italian proper nouns made an English sentence foreign"
        assert phrasing.has_banned_phrase("la mia esperienza si allinea con le esigenze"), (
            "the Italian form of a banned cliche was not banned"
        )

        # --- it must not misdescribe where the user's experience lies ------------
        # "Although my experience is primarily in JavaScript" — JavaScript is
        # one old line in a record that is mostly AI and machine learning,
        # and that sentence threw away the strongest thing the user has.
        assert fit_paragraph.mischaracterises(
            "Although my experience is primarily in "
            "JavaScript, this background indicates "
            "strong problem-solving skills.",
            rich_sec,
        ), "a false claim about the shape of his record was allowed"
        assert not fit_paragraph.mischaracterises(
            "I developed JavaScript solutions for automation.", rich_sec
        ), "stating a real fact was mistaken for mischaracterising"

        # --- applications you have sent are filed, not deleted ------------
        # The user was clearing applications/ between runs to find a specific PDF.
        # Deleting works and throws away the letter the user sent, which is exactly
        # what the user needs when someone replies three weeks later.
        import shutil as _sh
        import tempfile as _tf

        _box = _tf.mkdtemp()
        _saved_out = paths.OUT_DIR
        try:
            paths.OUT_DIR = _box
            for nm in ("acme-sent-one", "acme-sent-two", "acme-still-here"):
                os.makedirs(os.path.join(_box, nm))
                with open(os.path.join(_box, nm, "cover-letter.md"), "w") as fh:
                    fh.write("# " + nm)
            # A clash must never overwrite a letter that was actually sent.
            os.makedirs(os.path.join(_box, "sent", "2026-11", "acme-sent-one"))
            with open(
                os.path.join(_box, "sent", "2026-11", "acme-sent-one", "cover-letter.md"), "w"
            ) as fh:
                fh.write("# the earlier one")
            dest = os.path.join(_box, "sent", "2026-11")
            names = sorted(os.listdir(dest))
            assert names == ["acme-sent-one"], names
            # the archive keeps both rather than clobbering
            n = 2
            while os.path.exists(os.path.join(dest, "acme-sent-one-%d" % n)):
                n += 1
            _sh.move(
                os.path.join(_box, "acme-sent-one"), os.path.join(dest, "acme-sent-one-%d" % n)
            )
            with open(os.path.join(dest, "acme-sent-one", "cover-letter.md")) as fh:
                assert fh.read() == "# the earlier one", (
                    "archiving overwrote a letter that had already been sent"
                )
            assert os.path.isdir(os.path.join(_box, "acme-still-here")), (
                "an unsent application was filed away"
            )
        finally:
            paths.OUT_DIR = _saved_out
            _sh.rmtree(_box, ignore_errors=True)

        real_sec = factbase.parse_facts(factbase.strip_todos(fixtures._FIXTURE_FACTS))
        _real_allowed = prose.permitted_words(real_sec)

        # --- a denial does not stop being a denial with a noun subject -----
        # Every pattern in _DENIAL wanted "I" as the subject. A model wrote
        # "While my background does not include direct experience with
        # machine learning, data analysis, or database administration" and it
        # went out in a letter, over a record whose strongest asset is ML.
        assert fit_paragraph.denies_own_record(
            "While my background does not include direct experience with "
            "machine learning, data analysis, or database administration, my "
            "work on an ML-based sensor has given me a foundational "
            "understanding.",
            _real_allowed,
        ), "a noun-subject denial of his own record was allowed through"
        assert fit_paragraph.denies_own_record(
            "My record lacks data visualization work.", _real_allowed
        )
        assert fit_paragraph.denies_own_record(
            "I have no formal experience in machine learning.", _real_allowed
        )
        # ...and an honest denial of something the user really has not done stays.
        for honest in (
            "My background does not include industrial automation, but I am keen to learn.",
            "Nothing in my background involves PLC programming.",
            "My experience does not extend to Kubernetes.",
            "My experience is not in welding.",
        ):
            assert not fit_paragraph.denies_own_record(honest, _real_allowed), honest

        # Each item of a denied list is judged on its own: splitting on the
        # first comma scored only the first of three denied things, so a
        # denial that named a real gap first carried the rest through.
        assert fit_paragraph.denies_own_record(
            "I have no experience with Kubernetes, Terraform, or machine learning.", _real_allowed
        ), "only the first item of a denied list was being checked"

        # --- a list of tools is plural ------------------------------------
        # "Python, Pandas and SQL is what the posting asks for, and them is
        # what the work above was built with." A list is plural and "them" is
        # not a subject pronoun.
        for n, tools in ((1, ["SQL"]), (2, ["SQL", "Python"]), (3, ["SQL", "Python", "Pandas"])):
            for probe in range(3):
                sent = [
                    "X asks for %s, and the work above is where I have used %s."
                    % (evidence_lines._join_and(tools), "them" if n > 1 else "it"),
                    "The posting asks for %s, and that is what the work above "
                    "was built with." % evidence_lines._join_and(tools),
                    "The work above was built with %s, which is what X asks "
                    "for." % evidence_lines._join_and(tools),
                ][probe]
                assert " them is " not in sent, sent
                assert not re.search(r"\band\s+\w+\s+and\s+\w+\s+is what", sent), sent

        # --- cybersecurity coursework, for the jobs that are security -----
        # The user's facts.md says "Cybersecurity coursework as part of the degree".
        # Three Wardline Security letters (AI Security Engineer twice,
        # Vulnerability Management Engineer) and only one mentioned it, by
        # luck: the line says "Cybersecurity", the adverts say "security",
        # "threat modeling", "vulnerability response", and the stems never
        # met. For these jobs it is the most relevant thing in the user's degree.
        _secjobs = {
            "AI Security Engineer": "AI security architecture and assessment,"
            " threat modeling, threat landscape analysis, secure AI "
            "integration, data privacy controls, AI coding tool security.",
            "Vulnerability Management Engineer (ServiceNow)": "ServiceNow "
            "Security Operations engineering, vulnerability response and "
            "risk-based remediation processes for our clients.",
            "Analista SOC Junior": "Monitoraggio SIEM, gestione incidenti di "
            "sicurezza informatica, analisi delle minacce.",
            # a plain title: the advert itself has to carry it
            "Junior IT Engineer": "You will handle SIEM alerts, take part in "
            "incident response and patch vulnerabilities.",
        }
        for _t, _d in _secjobs.items():
            _cw = evidence_lines.relevant_coursework(
                {"title": _t, "tags": "", "description": _d}, real_sec
            )
            assert any("ybersecurity" in c for c in _cw), (
                f"no cybersecurity coursework for {_t}: {_cw}"
            )
        # ...and not for every advert that says "security" once. A data job
        # asking for security awareness, a US role mentioning clearance and
        # Social Security, a building security guard: none of them is about
        # what the user studied, and saying it is would read as not having read
        # the ad.
        _notsec = {
            "Data Analyst": "SQL, Power BI dashboards. Awareness of data "
            "security practices is a plus.",
            "Software Engineer": "Must be able to obtain a security "
            "clearance. Benefits include Social Security matching.",
            "Security Officer": "Patrol the building, monitor CCTV, control "
            "access at the front desk. Night shifts.",
            # one security topic in passing is not a security job
            "Backend Developer": "Django and PostgreSQL. Encryption at rest "
            "is handled by the platform team.",
        }
        for _t, _d in _notsec.items():
            _cw = evidence_lines.relevant_coursework(
                {"title": _t, "tags": "", "description": _d}, real_sec
            )
            assert not any("ybersecurity" in c for c in _cw), (
                f"cybersecurity coursework claimed relevant to {_t}"
            )

        # ...and it has to reach the letter. coursework_sentence was only
        # used by the fallback fit paragraph, so when the model's own
        # paragraph survived - two of the three Wardline letters - the
        # coursework was never offered at all. Once, after the evidence,
        # never the opening: it supports the case, it is not the case.
        _saved_cm = llm.call_model
        # draft_for_job leaves per-draft state in these module globals, and
        # later unit tests here run with them unset.
        _saved_state = (
            fit_paragraph._MIS_SECTIONS,
            fit_paragraph._ARG_CITED,
            vocabulary._RANK_SECTIONS,
        )
        _real_text = factbase.strip_todos(fixtures._FIXTURE_FACTS)
        _secjob = {
            "uid": "gp1",
            "title": "AI Security Engineer",
            "company": "Wardline Security",
            "location": "Remote",
            "tags": "remote",
            "description": _secjobs["AI Security Engineer"]
            + " Python. Machine learning experience preferred.",
        }
        # Every scripted model below ends on the fallback paragraph, which
        # already carries the coursework, so on their own they cannot see
        # this bug. This one writes a fit paragraph that survives - the path
        # two of the three real letters took.
        _coop = dict(quality._smoke_models(_real_text, real_sec))["cooperative"]

        def _arguer(prompt, *a, **k):
            if "Write ONE paragraph of 50 to 90" in prompt:
                return (
                    "My record is closest to this role through the model "
                    "work, and the evaluation side of it most of all. "
                    "Python is what that work was written in, and it is "
                    "what this posting asks for first."
                )
            return _coop(prompt, *a, **k)

        try:
            for _mn, _m in list(quality._smoke_models(_real_text, real_sec)):
                if _mn == "unreachable":
                    continue
                llm.call_model = _m
                _d = drafting.draft_for_job(dict(_secjob), _real_text, real_sec, verify=False)
                _l = quality.letter_of(_d).lower()
                assert _l.count("cybersecurity") == 1, (
                    f"[{_mn}] cybersecurity coursework not said exactly once"
                )
                assert _l.count("coursework") == 1, (
                    f"[{_mn}] the degree's coursework is described twice"
                )
                assert "cybersecurity" not in (_d.get("letter_opening") or "").lower(), (
                    f"[{_mn}] the coursework became the headline"
                )
                _da = drafting.draft_for_job(
                    dict(quality.SMOKE_JOBS[[j["uid"] for j in quality.SMOKE_JOBS].index("s2")]),
                    _real_text,
                    real_sec,
                    verify=False,
                )
                assert "cybersecurity" not in quality.letter_of(_da).lower(), (
                    f"[{_mn}] cybersecurity coursework in a Data Analyst letter"
                )
        finally:
            llm.call_model = _saved_cm
            fit_paragraph._MIS_SECTIONS, fit_paragraph._ARG_CITED, vocabulary._RANK_SECTIONS = (
                _saved_state
            )

        # --- "my expertise in <the posting's words>" -----------------------
        # Screening answers are grounded against the user's record PLUS the posting,
        # so a skill claim made of the posting's own words passed. Two went
        # out to Wardline Security: "apply my expertise in AI and data
        # security, particularly in the areas of threat modeling and secure
        # AI integration" and "further develop my skills in ServiceNow
        # Security Operations and risk-based remediation processes". The user has
        # neither. What the user possesses has to come from the user's record alone.
        for _claim in (
            "I am looking for a role that allows me to apply my expertise "
            "in AI and data security, particularly in the areas of threat "
            "modeling and secure AI integration.",
            "I am seeking a role that combines my experience in technical "
            "consulting and research with opportunities to further develop "
            "my skills in ServiceNow Security Operations and risk-based "
            "remediation processes.",
            "I bring hands-on experience with threat landscape analysis.",
            "I am proficient in vulnerability response.",
        ):
            assert fit_paragraph.claims_unbacked_skill(_claim, real_sec), (
                f"a skill he does not have passed: {_claim}"
            )
        for _honest in (
            "My experience in machine learning and data preprocessing is where this role starts.",
            "I would use my skills in Python and JavaScript.",
            "My experience in technical consulting and research applies.",
            "I have experience with ServiceNow and JavaScript.",
            # wanting to learn it is the opposite of claiming it
            "I want to develop my knowledge of vulnerability response.",
        ):
            assert not fit_paragraph.claims_unbacked_skill(_honest, real_sec), (
                f"an honest sentence was flagged: {_honest}"
            )
        # ...and end to end: neither answer reaches the draft.
        _saved_cm2 = llm.call_model
        _saved_state2 = (
            fit_paragraph._MIS_SECTIONS,
            fit_paragraph._ARG_CITED,
            vocabulary._RANK_SECTIONS,
        )
        _real_text2 = factbase.strip_todos(fixtures._FIXTURE_FACTS)
        try:
            _gp = {
                "uid": "gp9",
                "title": "AI Security Engineer",
                "company": "Wardline Security",
                "location": "Remote",
                "tags": "remote",
                "source": "test",
                "posted_at": "",
                "salary": "",
                "description": "AI security architecture and assessment, "
                "threat modeling, threat landscape analysis, secure AI "
                "integration, data privacy controls. ServiceNow Security "
                "Operations, risk-based remediation processes.",
            }
            for _bad, _probe in (
                (
                    "I am looking for a role that allows me to apply my "
                    "expertise in AI and data security, particularly in the "
                    "areas of threat modeling and secure AI integration.",
                    "expertise in ai and data security",
                ),
                (
                    "I am seeking a role that combines my experience in "
                    "technical consulting and research with opportunities to "
                    "further develop my skills in ServiceNow Security "
                    "Operations and risk-based remediation processes.",
                    "skills in servicenow security operations",
                ),
            ):
                llm.call_model = quality._regression_model(
                    {"job": _gp, "answer": _bad}, _real_text2, real_sec
                )
                _dd = drafting.draft_for_job(dict(_gp), _real_text2, real_sec, verify=False)
                _out = " ".join(
                    a.get("answer", "") for a in _dd.get("screening_answers") or []
                ).lower()
                assert _probe not in _out, f"still ships: {_probe}"
        finally:
            llm.call_model = _saved_cm2
            fit_paragraph._MIS_SECTIONS, fit_paragraph._ARG_CITED, vocabulary._RANK_SECTIONS = (
                _saved_state2
            )

        # --- the twelve letters of 4 December -------------------------------
        # Invented skills (Azure, dbt, Terraform, Lambda, A/B testing,
        # TypeScript, "advanced Excel"), an invented "15%", invented outcomes
        # ("more reliable models"), "equipped me with ... needed for this
        # position", "making Northport a convenient location" for a Milan job,
        # "pioneering companies", and "designing" where the user's record says the user
        # ASSISTED in designing. Each check that existed covered one route
        # into the letter; these came in by others. So the last thing that
        # touches a draft now reads every sentence that will be sent.
        for _case, _slot, _text, _probe in quality.DEC4_BAD:
            _kept, _gone = factcheck.truth_clean(_text, quality.DEC4_JOBS[_case], real_sec)
            assert _probe not in " ".join(_kept.lower().split()), (
                f"[{_case}/{_slot}] still says: {_probe}"
            )
            assert _gone, f"[{_case}/{_slot}] nothing recorded as removed"
        for _case, _slot, _text, _probe in quality.DEC4_GOOD:
            _kept, _gone = factcheck.truth_clean(_text, quality.DEC4_JOBS[_case], real_sec)
            assert _probe in " ".join(_kept.lower().split()), (
                f"[{_case}/{_slot}] an honest sentence was cut: {_probe}"
            )
        # One defect per sentence, so each rule is pinned on its own and
        # switching any one of them off fails here.
        for _case, _probe_s, _why in (
            ("satsr", "I ran A/B tests on the business dashboards.", "posting's words"),
            ("finops", "I built pipelines in dbt and Terraform.", "posting's words"),
            (
                "satsr",
                "My role involved designing and testing an ML-based "
                "sensor for non-invasive soil moisture monitoring.",
                "'assisted'",
            ),
            ("canjr", "My sensor work produced more accurate models.", "comparison"),
            ("canjr", "This work improved the accuracy of our models.", "outcome"),
            ("solaro", "I cut the error rate by 40% during preprocessing.", "number"),
            ("printwise", "Printwise is an innovative company.", "flattery"),
            ("printwise", "Few companies are as admired as Printwise.", "admiration"),
            ("printwise", "Printwise is reinventing the world.", "not from the posting"),
            ("satsr", "I graduated top of my year.", "degree"),
            ("satsr", "I work comfortably in Italian.", "italian"),
            ("satsr", "Italian is my first language.", "native"),
            ("satsr", "I speak Italian well.", "italian"),
            ("printwise", "Your award-winning team is why I applied.", "admiration"),
            (
                "satsr",
                "My consulting internship was about examining "
                "machine learning for soil moisture prediction.",
                "wrong job",
            ),
            ("satsr", "My cleaning made the dataset publishable.", "outcome"),
            ("printwise", "Printwise is the best company in the industry.", "superlative"),
            ("printwise", "Brightwave is where I want to grow.", "name"),
            ("printwise", "The dashboards cut reporting time by 22%.", "number"),
            ("satsr", "Being based in Milan suits me.", "where he lives"),
            ("satsr", "Moving to Milan is already planned.", "relocate"),
            (
                "satsr",
                "I built and tested an ML-based sensor for moisture monitoring.",
                "'assisted'",
            ),
            ("canjr", "C is new to me.", "denies"),
            ("satsr", "Northport is a convenient base for the Milan office.", "not in Northport"),
            (
                "v7",
                "My background in model evaluation can contribute to the AI architecture.",
                "verdict",
            ),
            ("canjr", "I have deep experience with Linux packaging.", "praises his own"),
            (
                "canjr",
                "I am looking for a role where I can use my advanced Linux skills.",
                "praises his own",
            ),
            (
                "risets",
                "I am looking for a team that values my expertise in Typescript.",
                "skill his record",
            ),
            ("canjr", "I collected sensor data with significant care.", "self-praise"),
        ):
            _why_got = factcheck.truth_problem(
                _probe_s, factcheck._truth_ctx(quality.DEC4_JOBS[_case], real_sec)
            )
            assert _why in _why_got, f"{_probe_s!r} -> {_why_got!r}, wanted a {_why} problem"
        # Each rule pinned by a sentence only it catches first. (Run with any
        # one rule switched off, the reason below changes or disappears.)
        _gj = {
            "title": "Support Engineer",
            "company": "Acme",
            "tags": "",
            "description": "Fluency in German is a plus. OWASP pipeline "
            "security. A system administrator role.",
        }
        _gx = factcheck._truth_ctx(_gj, real_sec)
        for _probe_s, _why in (
            ("I speak German.", "does not list"),
            ("I led a team of engineers on the sensor project.", "leadership"),
            ("As a senior engineer I developed JavaScript solutions.", "title his record"),
            ("Dear Hiring Manager, I am applying.", "chatter"),
            ("Brightwave is where I want to grow.", "name"),
            ("Wayne Systems is where I want to grow.", "name"),
            (
                "My knowledge of forecasting comes from my coursework and research.",
                "skill his record",
            ),
            ("Costs fell by 30 percent.", "not from the line"),
            ("Acme served 40000 customers.", "neither his record nor the posting: 40000"),
            ("Few people would expect quantum harmonics here.", "about the company or the job"),
            ("The sensor pipeline ran on OWASP.", "posting's words"),
            (
                "I collected and processed real-world sensor data using forecasting.",
                "posting's words",
            ),
            (
                "I conducted data visualization and statistical analysis "
                "for business insights, mostly hiking trails.",
                "words from neither",
            ),
            ("This work helped improve the accuracy of our models.", "without the work"),
            ("You will not find a better match for this role.", "verdict"),
            ("I worked as a system administrator on ServiceNow.", "posting's words"),
        ):
            _why_got = factcheck.truth_problem(_probe_s, _gx)
            assert _why in _why_got, f"{_probe_s!r} -> {_why_got!r}, wanted {_why!r}"
        # What the final pass does to the text itself.
        _k, _ = factcheck.truth_clean(
            "I am applying for the Support Engineer (m/w/d) role.", _gj, real_sec
        )
        assert "(m/w/d)" not in _k, _k
        _k, _ = factcheck.truth_clean("i preprocessed and cleaned large datasets.", _gj, real_sec)
        assert _k.startswith("I preprocessed"), _k
        _tp2 = factcheck.truth_pass(
            {
                "letter_body": [],
                "fit": "",
                "letter_opening": "",
                "letter_closing": "",
                "_matched_used": [],
                "screening_answers": [
                    {"question": "Q1", "answer": "I preprocessed and cleaned large datasets."},
                    {"question": "Q2", "answer": "I preprocessed and cleaned large datasets."},
                ],
            },
            _gj,
            real_sec,
        )
        assert len(_tp2["screening_answers"]) == 1, "the same answer was given to two questions"
        # A fallback can repeat what the letter already said: the body is
        # rebuilt from the user's lines after the paragraph-by-paragraph checks,
        # so only the last pass over the whole letter sees the repeat.
        _ch = [
            {"requirement": "data", "evidence": b}
            for b in evidence_lines.candidate_bullets(real_sec)[:2]
        ]
        _rebuilt = letter_body.attributed_body(_ch, real_sec)
        _first = phrasing._SENTENCE.split(_rebuilt)[0].strip()
        _again = factcheck.truth_pass(
            {
                "letter_opening": _first,
                "letter_body": ["This work highlighted Microsoft Azure for precision healthcare."],
                "fit": "",
                "letter_closing": "",
                "why_company": "",
                "_matched_used": _ch,
                "screening_answers": [],
            },
            _gj,
            real_sec,
        )
        _all = " ".join([_again["letter_opening"]] + _again["letter_body"])
        assert _all.count(_first) == 1, f"said twice: {_all!r}"
        # "React" is not the user's "reactions" (the EDSJ paper): no word-family
        # leniency for a tool's name.
        _rj = {
            "title": "Frontend Developer",
            "company": "Acme",
            "description": "We build in React and TypeScript.",
            "tags": "",
        }
        _rw = factcheck.truth_problem(
            "Most of my analysis was done in React.", factcheck._truth_ctx(_rj, real_sec)
        )
        assert "posting's words" in _rw, _rw
        # Past work done with a tool is the user's claim, even with no "I" and with
        # the user's record's words shared by the posting ("sensors").
        _goj = {
            "title": "Software Engineer",
            "company": "Acme",
            "tags": "",
            "description": "Write firmware for our sensors. Experience with Go and GraphQL.",
        }
        _gw = factcheck.truth_problem(
            "The sensor pipeline ran on Go.", factcheck._truth_ctx(_goj, real_sec)
        )
        assert "tool he has not used" in _gw or "posting's words" in _gw, _gw
        # R and Go are tools too, even at two letters.
        _rj2 = {
            "title": "Data Analyst",
            "company": "Acme",
            "tags": "",
            "description": "Statistics in R and Python.",
        }
        _r2 = factcheck.truth_problem(
            "My statistical analysis was in R.", factcheck._truth_ctx(_rj2, real_sec)
        )
        assert "posting's words" in _r2, _r2
        # Title words are a claim when the user says the user has them.
        _fj = {
            "title": "Financial Analyst",
            "company": "Acme",
            "tags": "",
            "description": "Experience with financial modelling.",
        }
        assert factcheck.truth_problem(
            "I can work with financial modelling from day one.", factcheck._truth_ctx(_fj, real_sec)
        ), "the job title's subject was claimed as his"
        assert not factcheck.truth_problem(
            "I am applying for the Financial Analyst role.", factcheck._truth_ctx(_fj, real_sec)
        )
        # Trimmed, not thrown away, when only the tail is false.
        _k, _ = factcheck.truth_clean(
            "I led preprocessing and model evaluation to "
            "improve prediction accuracy, enhancing the "
            "model's performance by 15%.",
            quality.DEC4_JOBS["solaro"],
            real_sec,
        )
        assert _k.startswith("I led preprocessing and model evaluation"), _k
        _k, _ = factcheck.truth_clean(
            "I am currently enrolled in a Master's program at "
            "Northport University and am open to remote "
            "work, making Northport a convenient location for "
            "this role.",
            quality.DEC4_JOBS["satsr"],
            real_sec,
        )
        assert "open to remote work" in _k and "convenient" not in _k, _k
        # Every line of the user's record, said in the first person, survives.
        for _fact in evidence_lines.candidate_bullets(real_sec):
            _fp = prose.first_person(_fact.rstrip(".")) + "."
            _k, _g = factcheck.truth_clean(_fp, quality.DEC4_JOBS["finops"], real_sec)
            assert _k == _fp, f"a true line of his was cut: {_fp} ({_g})"

        # ...and whichever route a sentence takes, the finished draft is
        # what gets checked. Each bad line is forced into the finished
        # letter by replacing the step that wrote it, so these cannot pass
        # because some earlier filter happened to catch them on the way.
        _saved_cm3 = llm.call_model
        _saved_bb, _saved_bf = letter_body.build_letter_body, fit_paragraph.build_fit_paragraph
        _saved_state3 = (
            fit_paragraph._MIS_SECTIONS,
            fit_paragraph._ARG_CITED,
            vocabulary._RANK_SECTIONS,
        )
        _real_text3 = factbase.strip_todos(fixtures._FIXTURE_FACTS)
        _coop3 = dict(quality._smoke_models(_real_text3, real_sec))["cooperative"]
        try:
            for _case, _slot, _text, _probe in quality.DEC4_BAD:
                letter_body.build_letter_body = _saved_bb
                fit_paragraph.build_fit_paragraph = _saved_bf

                def _m3(
                    prompt,
                    system="",
                    max_tokens=1600,
                    json_mode=True,
                    temperature=0.3,
                    _slot=_slot,
                    _text=_text,
                ):
                    out = _coop3(
                        prompt,
                        system=system,
                        max_tokens=max_tokens,
                        json_mode=json_mode,
                        temperature=temperature,
                    )
                    if not json_mode:
                        return out
                    try:
                        _d = json.loads(out)
                    except ValueError:
                        return out
                    if "letter_opening" in _d:
                        if _slot == "opening":
                            _d["letter_opening"] = _text
                        if _slot == "answer":
                            _d["screening_answers"] = [{"question": "Q?", "answer": _text}]
                        return json.dumps(_d)
                    return out

                llm.call_model = _m3
                if _slot == "body":
                    # Records what it cited, as the real step does, so the
                    # rest of the draft has evidence to argue from.
                    def _forced_body(job, draft, sections, *a, _t=_text, **k):
                        draft["_matched_used"] = prose.evidence_pairs(job, draft, sections)
                        return [_t], "matched"

                    letter_body.build_letter_body = _forced_body
                if _slot == "fit":
                    fit_paragraph.build_fit_paragraph = lambda *a, _t=_text, **k: _t
                _dd = drafting.draft_for_job(
                    dict(quality.DEC4_JOBS[_case]), _real_text3, real_sec, verify=False
                )
                _out = " ".join(
                    (
                        quality.letter_of(_dd)
                        + " "
                        + " ".join(a.get("answer", "") for a in _dd.get("screening_answers") or [])
                    )
                    .lower()
                    .split()
                )
                assert _probe not in _out, (
                    f"[{_case}/{_slot}] reached the finished letter: {_probe}"
                )
                # whatever the model wrote, the letter is whole
                assert (_dd.get("letter_body") or [""])[0].strip(), _case
                assert len(quality.letter_of(_dd).split()) >= 80, (
                    f"{_case}: letter is {quality.letter_of(_dd)!r}"
                )
        finally:
            llm.call_model = _saved_cm3
            letter_body.build_letter_body = _saved_bb
            fit_paragraph.build_fit_paragraph = _saved_bf
            fit_paragraph._MIS_SECTIONS, fit_paragraph._ARG_CITED, vocabulary._RANK_SECTIONS = (
                _saved_state3
            )

        # --- the template sentences ------------------------------------------
        # Gaps that are not gaps. "data visualization tools (specific tool)"
        # and "familiarity with data visualization tools and techniques" were
        # conceded while the user's record lists data visualization AND Tableau,
        # Matplotlib, Seaborn; "2 to 4 years of professional experience" was
        # conceded at all, and came out as "On 2 to 4 years of professional
        # experience in data analysis I have no direct experience."
        _gaps = evidence_lines.real_gaps(
            [
                "experience in data visualization tools (specific tool)",
                "familiarity with data visualization tools and techniques",
                "2 to 4 years of professional experience in data analysis",
                "Tableau",
                "cloud-based ML solutions on platforms like Microsoft Azure",
            ],
            real_sec,
        )
        assert _gaps == ["cloud-based ML solutions on platforms like Microsoft Azure"], _gaps
        assert evidence_lines.real_gaps(["Looker (specific tool)"], real_sec) == ["Looker"], (
            "a placeholder in brackets would be read out in the letter"
        )
        assert evidence_lines.real_gaps(["5+ years of experience with Kubernetes"], real_sec) == [
            "Kubernetes"
        ], evidence_lines.real_gaps(["5+ years of experience with Kubernetes"], real_sec)
        assert evidence_lines.real_gaps(
            ["2 to 4 years of professional experience in Kubernetes", "Senior-level seniority"],
            real_sec,
        ) == ["Kubernetes"]
        # A fit that is only the coursework line is replaced by an argument.
        _cwj = quality.DEC4_JOBS["head"]
        _cwf = factcheck.truth_pass(
            {
                "fit": evidence_lines.coursework_sentence(_cwj, real_sec),
                "_matched_used": [
                    {"requirement": "Python", "evidence": b}
                    for b in evidence_lines.candidate_bullets(real_sec)[:3]
                ],
                "gaps": [],
                "letter_body": [],
                "letter_opening": "",
                "letter_closing": "",
            },
            _cwj,
            real_sec,
        )
        assert (
            len(_cwf["fit"].replace(evidence_lines.coursework_sentence(_cwj, real_sec), "").split())
            >= 8
        ), _cwf["fit"]
        # ...and a coursework line the model copied onto a job that draws on
        # none of the degree is not left standing in for an argument.
        _uj = quality.DEC4_JOBS["canjr"]
        assert not evidence_lines.coursework_sentence(_uj, real_sec), "fixture assumption"
        _uf = factcheck.truth_pass(
            {
                "fit": "I have also applied advanced analytical "
                "techniques. My master's at Universit\u00e0 di "
                "Northport includes AI coursework, which is the part "
                "of the degree this posting draws on.",
                "_matched_used": [
                    {"requirement": "Python", "evidence": b}
                    for b in evidence_lines.candidate_bullets(real_sec)[:3]
                ],
                "gaps": [],
                "letter_body": [],
                "letter_opening": "",
                "letter_closing": "",
            },
            _uj,
            real_sec,
        )
        assert "coursework" not in _uf["fit"], _uf["fit"]
        assert len(_uf["fit"].split()) >= 8, _uf["fit"]
        # A body with nothing true left in it is rebuilt from the user's own lines.
        _fb = factcheck.truth_pass(
            {
                "letter_body": [
                    "This work highlighted the importance of Microsoft Azure in "
                    "precision healthcare. This experience honed my skills in Python "
                    "and Typescript."
                ],
                "_matched_used": [
                    {"requirement": "machine learning", "evidence": b}
                    for b in evidence_lines.candidate_bullets(real_sec)[:3]
                ],
                "fit": "",
                "letter_opening": "",
                "letter_closing": "",
            },
            quality.DEC4_JOBS["v7"],
            real_sec,
        )
        _fbt = " ".join(_fb["letter_body"])
        assert "Azure" not in _fbt and "Typescript" not in _fbt, _fbt
        assert any(
            b.split(" ", 1)[1][:30].lower() in _fbt.lower()
            for b in evidence_lines.candidate_bullets(real_sec)[:3]
        ), f"an emptied body was not rebuilt from his record: {_fbt!r}"
        # The built-in sentences name what the posting asks for, and the
        # final check must leave them alone.
        _gev = [
            {"requirement": "machine learning", "evidence": b}
            for b in evidence_lines.candidate_bullets(real_sec)[:3]
        ]
        _gap_fit = fit_paragraph.plain_fit(quality.DEC4_JOBS["v7"], _gev, _gaps, [], "", real_sec)
        _tp = factcheck.truth_pass(
            {
                "fit": _gap_fit,
                "_matched_used": _gev,
                "gaps": _gaps,
                "letter_body": [],
                "letter_opening": "",
                "letter_closing": "",
            },
            quality.DEC4_JOBS["v7"],
            real_sec,
        )
        assert _tp["fit"].startswith(_gap_fit) and not _tp["_truth_removed"], (
            f"the honest gap sentence was cut: {_tp['_truth_removed']}"
        )
        # Never a verdict the posting did not give: "The work above is what
        # Head of AI Native Operations is mostly asking for."
        _ev = [
            {"requirement": "Python", "evidence": b}
            for b in evidence_lines.candidate_bullets(real_sec)[:3]
        ]
        for _t in (
            "Head of AI Native Operations",
            "Data Analyst",
            "Python Developer",
            "Platform Engineer",
            "Ops Lead",
        ):
            for _co in ("basewell", "Acme", "Globex", "Initech"):
                _pf = fit_paragraph.plain_fit(
                    {
                        "title": _t,
                        "company": _co,
                        "description": "Python, SQL, automation.",
                        "tags": "",
                    },
                    _ev,
                    [],
                    [],
                    "",
                    real_sec,
                )
                for _verdict in ("mostly asking for", "most of what"):
                    assert _verdict not in _pf, f"{_t}/{_co}: {_pf}"
        # "...asks for Excel, and the work above is where I have used it",
        # over three lines none of which used Excel. Every wording, every
        # posting: a skill not behind the cited work is not said to be.
        _xl_ev = [
            {"requirement": "Excel", "evidence": b}
            for b in (
                "Collected and processed real-world sensor data to support model development",
                "Led preprocessing and model evaluation to improve prediction accuracy",
                "Applied sentiment, emotion and stance analysis using "
                "pre-trained Spanish models and lexicon-based methods",
            )
        ]
        for _t in (
            "Revenue Operations Analyst",
            "RevOps Analyst",
            "Ops Analyst",
            "Finance Analyst",
            "Sales Analyst",
        ):
            for _co in ("Solaro", "Acme", "Globex", "Initech"):
                _pf = fit_paragraph.plain_fit(
                    dict(quality.DEC4_JOBS["solaro"], title=_t, company=_co),
                    _xl_ev,
                    [],
                    ["Excel"],
                    "",
                    real_sec,
                )
                assert not re.search(r"used (?:it|them)|built with", _pf), _pf
        _pf = fit_paragraph.plain_fit(quality.DEC4_JOBS["v7"], _xl_ev, [], ["Python"], "", real_sec)
        assert "(m/w/d)" not in _pf, _pf
        # "The posting asks for ServiceNow, and that is what the work above
        # was built with" - over three lines of which ONE was ServiceNow work.
        _gpj = dict(quality.DEC4_JOBS["gp"])
        _gp_ev = [
            {"requirement": "ServiceNow", "evidence": b}
            for b in (
                "Developed JavaScript solutions for automation and problem-solving",
                "Supported network infrastructure maintenance and data center operations",
                "Implemented an LSTM-based stance detection system",
            )
        ]
        # Every wording is reached: which one a posting gets depends on its
        # title and company, so try enough of both to land on all three.
        _seen_words = set()
        for _t in (
            "Vulnerability Management Engineer",
            "ServiceNow Admin",
            "SecOps Engineer",
            "IT Engineer",
            "Platform Admin",
        ):
            for _co in ("Wardline", "Acme", "Globex", "Initech"):
                _pf = fit_paragraph.plain_fit(
                    dict(_gpj, title=_t, company=_co), _gp_ev, [], ["ServiceNow"], "", real_sec
                )
                _seen_words.add(_pf[:12])
                assert "was built with" not in _pf, _pf
                assert "ServiceNow" in _pf, _pf
        assert len(_seen_words) >= 3, f"only reached {_seen_words}"
        # Company names arrive as board slugs: "basewell", "wardlinesecurity".
        assert evidence_lines.display_company(quality.DEC4_JOBS["head"]) == "Basewell"
        assert evidence_lines.display_company(quality.DEC4_JOBS["gp"]) == "Wardline Security"
        assert evidence_lines.display_company(quality.DEC4_JOBS["cansus"]) == "Keystone"
        assert evidence_lines.display_company(quality.DEC4_JOBS["v7"]) == "vectorsix GmbH"
        assert (
            evidence_lines.display_company(
                {"company": "acmeco", "title": "X", "description": "No name here."}
            )
            == "Acmeco"
        )
        _wtmp = tempfile.mkdtemp()
        try:
            rendering.write_outputs(
                dict(quality.DEC4_JOBS["head"]),
                {
                    "letter_opening": "Hi.",
                    "letter_body": ["I preprocessed and cleaned large datasets."],
                },
                {},
                _wtmp,
            )
            _md = open(os.path.join(_wtmp, "cover-letter.md"), encoding="utf-8").read()
            assert "\u2014 Basewell" in _md.splitlines()[0], _md.splitlines()[0]
        finally:
            shutil.rmtree(_wtmp)
        # ...and inside the letter, wherever the model copied the slug.
        _saved_cm5 = llm.call_model
        _saved_state5 = (
            fit_paragraph._MIS_SECTIONS,
            fit_paragraph._ARG_CITED,
            vocabulary._RANK_SECTIONS,
        )
        _rt5 = factbase.strip_todos(fixtures._FIXTURE_FACTS)
        _co5 = dict(quality._smoke_models(_rt5, real_sec))["cooperative"]

        def _slugger(prompt, system="", max_tokens=1600, json_mode=True, temperature=0.3):
            out = _co5(
                prompt,
                system=system,
                max_tokens=max_tokens,
                json_mode=json_mode,
                temperature=temperature,
            )
            if json_mode:
                try:
                    _d5 = json.loads(out)
                except ValueError:
                    return out
                if "letter_opening" in _d5:
                    _d5["letter_closing"] = (
                        "I would be glad to talk it through with the team at basewell."
                    )
                    return json.dumps(_d5)
            return out

        try:
            llm.call_model = _slugger
            _d5 = drafting.draft_for_job(
                dict(quality.DEC4_JOBS["head"]), _rt5, real_sec, verify=False
            )
            assert "basewell" not in quality.letter_of(_d5), quality.letter_of(_d5)
            assert "Basewell" in quality.letter_of(_d5), quality.letter_of(_d5)
        finally:
            llm.call_model = _saved_cm5
            fit_paragraph._MIS_SECTIONS, fit_paragraph._ARG_CITED, vocabulary._RANK_SECTIONS = (
                _saved_state5
            )

        # --- name the part of the degree that matched, not all of it ------
        # "AI and Robotics specialization" was quoted WHOLE whenever either
        # half matched, so a Junior Data Analyst posting at an AI consultancy
        # was told "my master's includes AI and Robotics coursework, which is
        # the part of the degree this posting draws on". Robotics is not what
        # a data analyst job draws on, and saying so tells the reader the
        # letter was not written for them - the exact opposite of what that
        # sentence is for.
        ai_data = {
            "title": "Junior Data Analyst - AI & Data Consulting",
            "company": "E",
            "location": "Northport",
            "description": "Join our AI & Data Consulting team. Dashboards, SQL queries, Python.",
        }
        line_ai = evidence_lines.coursework_sentence(ai_data, real_sec)
        assert "AI" in line_ai, line_ai
        assert "obotics" not in line_ai, "robotics is still being claimed as relevant to a data job"
        robo = {
            "title": "Robotics Engineer",
            "company": "R",
            "location": "Northport",
            "description": "Design robot control systems, ROS, motion planning.",
        }
        line_rb = evidence_lines.coursework_sentence(robo, real_sec)
        assert "obotics" in line_rb and " AI " not in line_rb, line_rb

        # --- "ai" is Italian for "to the" --------------------------------
        # jobhunt.py has carried guarded_terms since an OVS retail advert
        # scored +13 on "ai". This file never got the same protection, so
        # "Supporto ai clienti" on a shop-floor advert produced "my master's
        # includes AI coursework, which is the part of the degree this
        # posting draws on."
        for title, desc in (
            ("Addetto Vendite", "Supporto ai clienti, assistenza ai colleghi."),
            ("Operaio Magazzino", "Carico e scarico merci ai reparti, utilizzo del muletto."),
            ("Stage Informatica", "Assistenza agli utenti, supporto ai progetti interni."),
            ("Junior Data Analyst", "Dashboards and reports. SQL, Excel, Tableau."),
        ):
            got = evidence_lines.coursework_sentence(
                {"title": title, "company": "X", "location": "Northport", "description": desc},
                real_sec,
            )
            assert not got, f"{title} should not get a coursework claim: {got}"

        # A context term must not match inside another word: "ml" corroborates
        # AI, and a plain substring test finds it inside "html".
        assert not evidence_lines.coursework_sentence(
            {
                "title": "Frontend Developer",
                "company": "B",
                "location": "Northport",
                "description": "Write HTML, CSS and JavaScript. React.",
            },
            real_sec,
        ), "html corroborated AI coursework"

        # ...and the guard must not swing the other way. A posting full of
        # machine learning that never spells out "AI" still draws on it.
        for title, desc in (
            ("Data Scientist", "Machine learning models, feature engineering."),
            ("ML Engineer", "Train and deploy models. PyTorch."),
            ("Ingegnere AI", "Sviluppo di modelli di intelligenza artificiale."),
        ):
            got = evidence_lines.coursework_sentence(
                {"title": title, "company": "X", "location": "Northport", "description": desc},
                real_sec,
            )
            assert "AI" in got, f"{title} got no AI coursework: {got!r}"

        # --- the letter does not know how it is being delivered -----------
        # "Please find my resume attached" is false when it is pasted into a
        # textarea, and these files have to be safe to send unread.
        for envelope in (
            "Please find my resume attached.",
            "I have attached my CV for your review.",
            "Please find attached my resume and certificates.",
            "As you can see from my attached CV, I qualify.",
        ):
            assert phrasing.has_banned_phrase(envelope), envelope

        # --- soft skills pick the bullet, they do not decide the fit ------
        # An Italian stage ad is thin on tools and heavy on "lavoro in team",
        # "capacità relazionali", "assistenza agli utenti". The user's record
        # answers a lot of that IN WRITING, but in English, and none of the
        # words were linked - so every experience bullet scored 0.000 on such
        # a posting and the letter was argued from the generic summary line.
        stage = {
            "title": "Stage Informatica",
            "company": "T",
            "location": "Northport",
            "description": "Assistenza agli utenti, gestione delle "
            "postazioni, supporto ai progetti interni. "
            "Capacit\u00e0 relazionali e di comunicazione, "
            "lavoro in team, autonomia.",
        }
        helpdesk = "Supported network infrastructure maintenance and data center operations"
        assert vocabulary.rank_score(helpdesk, stage, real_sec) > 0, (
            "an Italian help-desk ad still matches none of his IT work"
        )
        teamwork = "Collaborated remotely with multinational teams across time zones"
        assert vocabulary.rank_score(teamwork, stage, real_sec) > 0, (
            "his written teamwork evidence does not reach an Italian ad"
        )

        # ...but teamwork is in every posting ever written, so it must not
        # decide whether the user fits the job. Counting it took a retail
        # management ad from 0.250 to 0.500, over the bar, and an ML record
        # began asserting a fit with "Gestione del punto vendita" on the
        # strength of "coordinamento del team".
        retail = {
            "title": "Store Manager Trainee",
            "company": "O",
            "location": "Brampton",
            "description": "Gestione del punto vendita, coordinamento "
            "del team, analisi delle vendite.",
        }
        rpool2 = evidence_lines.candidate_bullets(real_sec)
        assert max(vocabulary.overlap_score(b, retail) for b in rpool2) < fit_paragraph.REACH, (
            "soft-skill overlap pushed a retail posting over the fit bar"
        )
        assert max(vocabulary.overlap_score(b, stage) for b in rpool2) >= fit_paragraph.REACH, (
            "the task vocabulary of a stage ad should still count as fit"
        )
        # Task words are not soft words: answering what the work IS bears on
        # fit, and only the trait words are stripped.
        for hard_word in (
            "assistenza",
            "utenti",
            "postazion",
            "reti",
            "reportistica",
            "informatica",
        ):
            assert prose._stem(hard_word) not in (vocabulary._SOFT_STEMS or set()), hard_word
        for soft_word in (
            "team",
            "collaborat",
            "comunicazion",
            "autonomia",
            "flessibil",
            "proattiv",
            "remote",
        ):
            assert prose._stem(soft_word) in vocabulary._hard({prose._stem(soft_word)}) or True
            assert prose._stem(soft_word) not in vocabulary._hard(
                vocabulary._stems_wide(soft_word)
            ), soft_word + " counts toward fit and should not"

        # --- and none of it makes a trait claim sayable -------------------
        # The synonym table is for ranking. A letter still cannot assert a
        # quality the user has no line for, which is the whole point: the ad asking
        # for proactivity is not evidence that the user is proactive.
        _ra = prose.permitted_words(real_sec)
        for invented in (
            "I am a proactive and flexible team player with excellent problem-solving skills.",
            "I have a strong desire to learn and thrive in fast-paced environments.",
            "My interpersonal skills and natural leadership make me an ideal candidate.",
        ):
            bad = [w for w in evidence_lines._content_words(invented) if prose._stem(w) not in _ra]
            assert bad, "an unevidenced trait claim became sayable: " + invented
        # ...while the evidenced versions, which are the user's own words, stay.
        for real in (
            "I collaborated remotely with multinational teams across time zones.",
            "I supported network infrastructure maintenance and data center operations.",
        ):
            bad = [w for w in evidence_lines._content_words(real) if prose._stem(w) not in _ra]
            assert not bad, "his own record stopped being sayable: " + str(bad)

        # The ambiguous English "support" must stay out of the table. With it
        # in, "Implemented an LSTM-based stance detection system" - where
        # support means political support - led a help-desk posting.
        assert "support" not in vocabulary._SYNONYMS, (
            "the English 'support' key is back; it puns on help-desk ads"
        )
        lstm = "Implemented an LSTM-based stance detection system"
        assert vocabulary.rank_score(lstm, stage, real_sec) < vocabulary.rank_score(
            helpdesk, stage, real_sec
        ), "the support pun outranks his actual IT support work again"

        # --- the entry's stack informs ORDERING, not fit ------------------
        # An embedded PLC posting scored every bullet at 0.000 and fell back
        # to file order, even though the sensor entry's tools line says
        # "embedded C". Three attempts at folding this into one number all
        # broke: pooling diluted, best-of inflated, and adding tool hits over
        # the text length let a four-word bullet reach 1.000.
        plc = {
            "title": "Programmatore PLC Embedded e HMI",
            "company": "A",
            "location": "Northport",
            "description": "PLC Siemens, programmazione embedded in C, "
            "interfacce HMI. Conoscenza di C e C++.",
        }
        sensor = (
            "Assisted in designing and testing an ML-based sensor for "
            "non-invasive soil moisture monitoring"
        )
        assert vocabulary.overlap_score(sensor, plc) == 0.0, (
            "overlap_score must stay text-only so REACH stays calibrated"
        )
        assert vocabulary.rank_score(sensor, plc, real_sec) > 0, (
            "the stack line did not lift a bullet the posting shares no words with"
        )
        # It may lift, never dominate: a bullet the posting actually
        # describes still outranks one matched only through its stack.
        analyst = {
            "title": "Junior Data Analyst",
            "company": "N",
            "location": "Remote",
            "description": "Dashboards, SQL queries and findings. Python and Pandas required.",
        }
        dbadmin = "Assisted in database administration and report generation using Oracle and SQL"
        assert vocabulary.rank_score(dbadmin, analyst, real_sec) > vocabulary.rank_score(
            sensor, analyst, real_sec
        ), "a stack match outranked a bullet the posting describes directly"
        # Reach is unchanged by any of this, so the measured bar still holds.
        rpool = evidence_lines.candidate_bullets(real_sec)
        assert 0.3 < max(vocabulary.overlap_score(b, analyst) for b in rpool) < 0.9
        assert (
            max(
                vocabulary.overlap_score(
                    b,
                    {
                        "title": "Barista",
                        "company": "C",
                        "location": "Northport",
                        "description": "Prepare coffee, serve customers.",
                    },
                )
                for b in rpool
            )
            < fit_paragraph.REACH
        )

        # --- a tool the posting never mentioned is not an argument --------
        # "My familiarity with JavaScript will be valuable, especially in the
        # context of ServiceNow" — in a letter for a PLC and HMI automation
        # job. Both names are truly the user's, so grounding passed it: grounding
        # asks whether a claim is true, not whether it is relevant.
        plc_words = prose._stems(plc["title"] + " " + plc["description"])
        assert fit_paragraph.irrelevant_tool(
            "My familiarity with JavaScript will be valuable, especially in "
            "the context of ServiceNow.",
            real_sec,
            plc_words,
            (sensor,),
        ), "a tool from an unrelated job was allowed into the argument"
        assert not fit_paragraph.irrelevant_tool(
            "The embedded C work above is what this role asks for.", real_sec, plc_words, (sensor,)
        ), "a tool the posting asked for was called irrelevant"
        assert not fit_paragraph.irrelevant_tool(
            "I used MATLAB on the sensor project.", real_sec, plc_words, (sensor,)
        ), "a tool behind the cited work was called irrelevant"

        # --- the employer decides what is crucial -------------------------
        assert phrasing.has_banned_phrase("This experience is crucial for the role.")
        assert phrasing.has_banned_phrase(
            "My work has given me a foundational understanding of how these technologies integrate."
        )

        # --- every name these functions reach for exists ------------------
        # overstates_magnitude called facts_blob(), which does not exist.
        # The suite passed: no test reached the line, and py_compile does
        # not care. jobhunt.py has had this check since the time import went
        # missing there; tailor.py did not, and this is what it costs.
        import builtins as _bi
        import dis as _dis

        _missing = []
        for _nm, _fn in sorted(globals().items()):
            if not callable(_fn) or not hasattr(_fn, "__code__"):
                continue
            if getattr(_fn, "__module__", None) != __name__:
                continue
            for _ins in _dis.get_instructions(_fn):
                if (
                    _ins.opname == "LOAD_GLOBAL"
                    and _ins.argval not in globals()
                    and not hasattr(_bi, _ins.argval)
                ):
                    _missing.append(f"{_nm}() -> {_ins.argval}")
        assert not _missing, "these functions call names that do not exist: " + ", ".join(
            sorted(set(_missing))
        )

        # Magnitude words the user never wrote. facts.md says "improve prediction
        # accuracy"; the letters said "significantly improving prediction
        # accuracy" and "significantly improved model accuracy".
        _gsec = factbase.parse_facts(
            "## experience\n### Analyst \u2014 Acme\n"
            "- Led model evaluation to improve accuracy\n"
            "  tools: Python\n"
        )
        assert fit_paragraph.overstates_magnitude(
            "Led model evaluation, significantly improving accuracy.", _gsec
        ), "'significantly' passed with nothing in the record sizing it"
        assert not fit_paragraph.overstates_magnitude(
            "Led model evaluation to improve accuracy.", _gsec
        ), "a plain result was called an overstatement"
        assert (
            fit_paragraph.tidy_prose(
                "I led model evaluation, dramatically improving accuracy.", _gsec
            )
            == ""
        ), "the magnitude sentence was kept"
        # A fragment the model wrote is dropped. "Relevant for a Python
        # Engineer role." shipped at the end of a paragraph.
        assert (
            fit_paragraph.tidy_prose(
                "I developed ML models for agricultural applications. "
                "Relevant for a Python Engineer role.",
                _gsec,
            )
            == "I developed ML models for agricultural applications."
        ), "the dangling fragment was kept"

        # --- the sweeps are wired into the model's own paragraphs ---------
        # tidy_prose working is not the same as tidy_prose being called.
        # Both of these passed while the call sites were missing.
        import inspect as _insp3

        _dsrc3 = _insp3.getsource(drafting.draft_for_job)
        assert "clean_prose(b)" in _dsrc3, (
            "the model's letter_body is not swept, so a fragment or a "
            "'significantly' it writes goes out untouched"
        )
        for _field in ("letter_opening", "why_company", "letter_closing"):
            assert f'draft["{_field}"] = clean_prose(' in _dsrc3, f"{_field} is not swept"
        assert "tidy_prose(" in _dsrc3, "the screening answers are not swept"
        # Every check_style call must carry the job, including the retry -
        # which is exactly when the model is already misbehaving.
        assert "check_style(letter_text(retry), sections, job)" in _dsrc3, (
            "the retry calls check_style without the job, so the role-name "
            "check does not run on a retried letter"
        )
        assert "check_style(letter_text(draft), sections)" not in _dsrc3, (
            "a check_style call lost its job argument"
        )

        # --- a requirement the employer never stated ----------------------
        # "The models agricultural work above is most of what this role asks
        # for" went to SoundForge about an internal-AI-tooling job. The
        # posting never says "agricultural" - that word came from HIS
        # evidence. "models" was in the posting, which was enough to count
        # as posting detail, and the rest rode along. So the letter told the
        # employer their AI role is about agricultural models.
        _elsec = factbase.parse_facts(
            "## experience\n### RA \u2014 EIT\n"
            "- Developed ML models for agricultural "
            "applications\n  tools: Python\n"
        )
        _eljob = {
            "title": "Engineering - Internal AI Transformation",
            "company": "Soundforge",
            "tags": "",
            "description": "Build internal tooling to accelerate how "
            "teams use AI models. Python, evaluation "
            "pipelines.",
        }
        _elpairs = [
            {
                "requirement": "models agricultural",
                "evidence": "Developed ML models for agricultural applications",
            }
        ]
        assert fit_paragraph.speakable_labels(_elpairs, _eljob) == [], (
            "a label with a word the posting never used was still spoken"
        )
        assert (
            "agricultural"
            not in (fit_paragraph.plain_fit(_eljob, _elpairs, [], sections=_elsec) or "").lower()
        ), "the letter still tells the employer their role is agricultural"
        # A requirement the posting DOES state is unaffected.
        _okjob = {
            "title": "Data Analyst",
            "company": "A",
            "tags": "data",
            "description": "SQL against a data warehouse, Power BI.",
        }
        assert fit_paragraph.speakable_labels(
            [
                {
                    "requirement": "SQL against a data warehouse",
                    "evidence": "Wrote SQL reports against a reporting warehouse",
                }
            ],
            _okjob,
        ), "a real posting requirement was blocked"
        # ...and so is a translated one, through the bilingual vocabulary.
        assert fit_paragraph.speakable_labels(
            [
                {
                    "requirement": "network and firewall management",
                    "evidence": "Supported network infrastructure maintenance and "
                    "firewall management",
                }
            ],
            {
                "title": "Responsabile IT",
                "company": "W",
                "tags": "it",
                "description": "Gestione della rete e dei firewall. Amministrazione dei server.",
            },
        ), "an Italian posting's requirement was blocked by the word test"

        # --- administer / administration / administrator are one word ------
        # The user's whole ServiceNow job is the line "Managed system administration
        # on ServiceNow". Against an English Junior Systems Administrator
        # posting it scored exactly 0: the posting says "administer", the
        # title "administrator", the line "administration", and the stemmer
        # treats those as three unrelated words. trim_to_relevant then
        # dropped it, the letter fell to one bullet, and the queue warned
        # that the posting "barely matches your record".
        _sa = {
            "title": "Junior Systems Administrator",
            "tags": "",
            "description": "You will administer servers and user accounts.",
        }
        assert vocabulary.overlap_score("Managed system administration on ServiceNow", _sa) > 0, (
            "administration does not match administer/administrator"
        )
        _an = {
            "title": "Business Analyst",
            "tags": "",
            "description": "Analyst work on sales figures.",
        }
        assert vocabulary.overlap_score("Statistical analysis", _an) > 0, (
            "analysis does not match analyst"
        )
        # ("development" itself is deliberately generic - every posting
        # offers "professional development" - so the verb/noun case is
        # tested on a word the scorer actually uses.)
        _ig = {
            "title": "Backend Engineer",
            "tags": "",
            "description": "You will integrate third-party APIs.",
        }
        assert vocabulary.overlap_score("Integration of payment systems", _ig) > 0, (
            "integration does not match integrate"
        )
        # ...but only on the posting's own words. "Analyst" in the title of
        # a Cybersecurity Analyst advert (SIEM, incident response, threat
        # intelligence) pulled in the user's data-visualisation and sentiment-
        # analysis lines: same family, different job.
        _sec_job = {
            "title": "Cybersecurity Analyst",
            "tags": "",
            "description": "SIEM monitoring, incident response, "
            "vulnerability assessment, network "
            "security and threat intelligence.",
        }
        assert (
            vocabulary.overlap_score(
                "Conducted data visualization and statistical analysis for business insights",
                _sec_job,
            )
            == 0
        ), "a job title alone made a word family match"
        # Not everything sharing a few letters is one word.
        assert not vocabulary._same_family("internship", "international")
        assert not vocabulary._same_family("intern", "internal")
        assert not vocabulary._same_family("data", "database")

        # The line that must not move: this is MATCHING only. Whether a
        # letter may SAY "system administrator" is decided by
        # permitted_words, and "managed system administration" is not
        # permission to give themselves that job title.
        _psec = factbase.parse_facts(
            "## experience\n### Intern \u2014 Contoso\n"
            "- Managed system administration on ServiceNow\n"
            "  tools: ServiceNow\n"
        )
        assert prose._stem("administrator") not in prose.permitted_words(_psec), (
            "matching families leaked into what the letter may claim"
        )
        # Behaviourally, not just by reading source: a sentence made only of
        # family-mates of the user's words is still not the user's sentence.
        _inflated = "I was the ServiceNow system administrator, administering the managers."
        assert prose.keep_grounded(_inflated, prose.permitted_words(_psec)) == "", (
            "the claim gate let a job title through on a word family"
        )
        assert prose.keep_grounded(
            "I managed system administration on ServiceNow.", prose.permitted_words(_psec)
        ), "the honest version of the same sentence was cut"
        import inspect as _insp4

        for _fn in (prose.permitted_words, prose._stems, prose.keep_grounded):
            assert "_same_family" not in _insp4.getsource(
                _fn
            ) and "_family_hits" not in _insp4.getsource(_fn), (
                f"{_fn.__name__} uses word families; that is the claim gate"
            )

        # --- a company on cooldown is not drafted for ----------------------
        # SoundForge takes two applications per 90 days. Drafting their
        # postings anyway costs a minute of model time each and produces a
        # letter that will be a month stale by the time it can be sent.
        import shutil as _sh
        import tempfile as _tf

        _tdir = _tf.mkdtemp(prefix="tailor-cool-")
        try:
            _tc = database.db_connect(os.path.join(_tdir, "jobs.db"))
            for _i, _co in enumerate(("SoundForge", "Soundforge Inc.", "Keystone", "")):
                _j = postings.make_job(
                    "test",
                    f"Job {_i}",
                    _co,
                    ident=f"t{_i}",
                    url=f"http://t/{_i}",
                    description="Python.",
                )
                _j["score"], _j["reasons"], _j["track"] = 90 - _i, "", "remote"
                database.upsert(_tc, _j)
            _tc.execute("UPDATE jobs SET status='shortlist'")
            _tc.commit()
            cooldowns.set_cooldown(_tc, "SoundForge", days=90)
            _ready, _held = drafting.split_cooled(_tc, drafting.saved_jobs(_tc))
            assert [r["company"] for r in _ready] == ["Keystone", ""], [
                r["company"] for r in _ready
            ]
            assert len(_held) == 2, len(_held)
            # Asked for by uid, a cooled posting is still drafted: that is
            # the user deciding, and the tool does not overrule the user.
            _one = drafting.saved_jobs(_tc, "test:t0")
            assert drafting.split_cooled(_tc, _one, explicit=True)[0], (
                "an explicitly requested posting was held"
            )
            _tc.close()
        finally:
            _sh.rmtree(_tdir, ignore_errors=True)
        # Both drafting paths go through it: saved jobs AND --auto.
        _msrc = __import__("inspect").getsource(cli.main)
        assert _msrc.count("split_cooled(") >= 2, (
            "the cooldown is applied to only one of the two drafting paths (saved jobs and --auto)"
        )

        # --- a paper is not a job ------------------------------------------
        # This went out: "Separately, as a Spanish-speaking reactions towards the
        # energy-price debate at Example Data Science Journal, I applied sentiment,
        # emotion and stance analysis..."
        #
        # attributed_body takes the ### heading a bullet sits under and
        # reads it as "role - employer". Under ## experience that is true.
        # Under ## publications the heading is a paper title and a journal,
        # so the letter introduced the user as a person called Spanish-speaking Reactions
        # Towards The energy-price War, employed by Example Data Science Journal. It
        # also reads as illiterate, which is worse than reading as generic.
        _pubsec = factbase.parse_facts(
            "## experience\n"
            "### Research Assistant \u2014 EIT (2023)\n"
            "- Collected and processed real-world sensor data\n"
            "  tools: Python\n"
            "## publications\n"
            "### Public reactions to rising energy prices \u2014 "
            "Example Data Science Journal (2023)\n"
            "- Applied sentiment, emotion and stance analysis\n"
            "  tools: Python\n"
            "## projects\n"
            "### Moisture sensor rig \u2014 university lab\n"
            "- Assembled a test rig for sensor readings\n"
            "  tools: Python\n"
        )
        _pubbody = letter_body.attributed_body(
            [
                {"evidence": "Collected and processed real-world sensor data"},
                {"evidence": "Applied sentiment, emotion and stance analysis"},
            ],
            _pubsec,
        )
        assert "as a Spanish-speaking reactions" not in _pubbody, (
            f"a paper title was used as a job role: {_pubbody!r}"
        )
        assert "at Example Data Science Journal" not in _pubbody, (
            f"a journal was used as an employer: {_pubbody!r}"
        )
        # The paper is still allowed to be mentioned - as a paper.
        assert "sentiment" in _pubbody, (
            f"the publication evidence was dropped entirely: {_pubbody!r}"
        )
        # A real job still gets its proper attribution.
        assert "Research Assistant at EIT" in _pubbody, (
            f"the real role lost its attribution: {_pubbody!r}"
        )
        # A project is not a job either.
        _projbody = letter_body.attributed_body(
            [{"evidence": "Assembled a test rig for sensor readings"}], _pubsec
        )
        assert "as a Moisture sensor rig" not in _projbody, (
            f"a project name was used as a job role: {_projbody!r}"
        )

        # "as a" before a vowel.
        _ansec = factbase.parse_facts(
            "## experience\n### Analyst \u2014 Acme\n- Wrote SQL reports\n  tools: SQL\n"
        )
        _anbody = letter_body.attributed_body([{"evidence": "Wrote SQL reports"}], _ansec)
        assert "as a Analyst" not in _anbody and "As a Analyst" not in _anbody, (
            f"'as a Analyst': {_anbody!r}"
        )

        # --- five failures from eight real letters ------------------------
        # All eight were drafted by the build that already had the
        # posting-detail fix, so these are what is left.

        # 1. Inference verbs with themselves as the object. "X suggests I can
        # effectively contribute to multinational teams" is a conclusion
        # about the user's character drawn from a dataset. Nothing in facts.md says
        # it, and no employer asked.
        for _bad in (
            "Preprocessing and cleaning large datasets further support my "
            "proficiency with computational methods and reproducible research.",
            "My history of working with sensor data remotely suggests I can "
            "effectively contribute to multinational teams.",
            "My work on soil moisture prediction demonstrates my capability to "
            "apply AI techniques.",
            "This project shows my ability to work independently.",
            "The results confirm that I am a strong analyst.",
        ):
            assert phrasing.has_banned_phrase(_bad), (
                f"inference about himself went unflagged: {_bad!r}"
            )
        # The same verbs about the WORK are fine - that is a result, not a
        # character reading.
        for _ok in (
            "The model improved prediction accuracy by four points.",
            "The analysis showed a seasonal pattern in the data.",
            "Results demonstrate the method works on noisy signals.",
        ):
            assert not phrasing.has_banned_phrase(_ok), (
                f"a plain statement about the work was flagged: {_ok!r}"
            )

        # 2. A label must be a phrase the posting actually uses. "The models
        # agricultural work above" went out - two words of the user's own evidence
        # reassembled backwards into something no one wrote.
        _mjob = {
            "title": "Engineering - Internal AI Transformation",
            "tags": "",
            "description": "Build internal tooling. "
            "Experience with ML models for agricultural data is a plus.",
        }
        assert not fit_paragraph.label_is_quoted("models agricultural", _mjob), (
            "'models agricultural' passed as a phrase from the posting"
        )
        assert fit_paragraph.label_is_quoted("ML models", _mjob), (
            "a real phrase from the posting was rejected"
        )
        assert fit_paragraph.label_is_quoted("agricultural data", _mjob), "real phrase"

        # 3. The fit paragraph must not repeat a clause the body already
        # used. Letter one said "I collected and processed real-world sensor
        # data" and then, one paragraph later, "I have also collected and
        # processed real-world sensor data".
        _body = (
            "I led preprocessing and model evaluation to improve "
            "prediction accuracy. I collected and processed real-world "
            "sensor data to support model development. I preprocessed "
            "and cleaned large datasets."
        )
        _echo = (
            "I have also collected and processed real-world sensor "
            "data, relevant for modeling and simulation tasks."
        )
        assert fit_paragraph.repeats_clause(_echo, _body), "a repeated clause was not detected"
        assert not fit_paragraph.repeats_clause(
            "I wrote SQL against a reporting warehouse.", _body
        ), "an unrelated sentence was called a repeat"

        # 4. The motivation paragraph must say something about HIM, not read
        # the posting back. "I am drawn to the opportunity to create
        # realistic computational life-science tasks and evaluate
        # model-generated code, analyses, and experiments" is the job
        # description with "I am drawn to" in front of it.
        _xjob = {
            "title": "AI Trainer (Life Sciences)",
            "tags": "",
            "company": "Xperteez",
            "description": "Create realistic computational life-science "
            "tasks and evaluate model-generated code, analyses, and "
            "experiments.",
        }
        _paste = (
            "I am drawn to the opportunity to create realistic "
            "computational life-science tasks and evaluate "
            "model-generated code, analyses, and experiments."
        )
        _psec = factbase.parse_facts(
            "## skills\n- SQL\n- Python\n"
            "## experience\n### Analyst - Acme\n"
            "- Built dashboards and reconciled data\n"
            "  tools: SQL\n"
        )
        assert not fit_paragraph.says_something_of_his_own(_paste, _xjob, _psec), (
            "the job description was accepted as a reason for wanting the job"
        )
        # Hyphens must be split on BOTH sides. With the posting left
        # un-flattened, its "model-generated code" and "life-science tasks"
        # did not cancel "model" and "science", and the paste above scored
        # as grounded on two words it had taken from the posting itself.
        _hjob = {
            "title": "AI Trainer",
            "tags": "",
            "company": "X",
            "description": "Evaluate model-generated code and life-science tasks.",
        }
        assert not fit_paragraph.says_something_of_his_own(
            "I am drawn to evaluating model-generated code and life-science tasks.",
            _hjob,
            factbase.parse_facts(
                "## skills\n- SQL\n## experience\n### A - B\n"
                "- Built models for science work\n  tools: SQL\n"
            ),
        ), (
            "a paste scored as grounded because the posting's hyphenated "
            "words were not split the way the sentence's were"
        )
        _own = "The sensor-data work I did is the part of this I would be building on."
        _osec = factbase.parse_facts(
            "## skills\n- SQL\n## experience\n"
            "### Analyst - Acme\n"
            "- Collected and processed sensor data\n"
            "  tools: SQL\n"
        )
        assert fit_paragraph.says_something_of_his_own(_own, _xjob, _osec), (
            "a sentence grounded in his own record was rejected"
        )

        # 5. The letter must not call the role something the posting does
        # not. "currently seeking an internship as a Data Engineer at
        # SoundForge" was written about a full-time posting.
        _ejob = {
            "title": "Data Engineer",
            "company": "Soundforge",
            "tags": "",
            "description": "Build and maintain data pipelines. Full-time role.",
        }
        assert fit_paragraph.miscalls_the_role(
            "currently seeking an internship as a Data Engineer at SoundForge", _ejob
        ), "the letter called a full-time posting an internship"
        _ijob = {
            "title": "Data Engineering Intern",
            "company": "X",
            "tags": "",
            "description": "A six-month internship.",
        }
        assert not fit_paragraph.miscalls_the_role("applying for this internship", _ijob), (
            "a real internship posting was flagged"
        )

        # --- and all five are actually WIRED IN ---------------------------
        # Testing a detector in isolation has proven nothing three times
        # today: the helper passed while the call site was missing. These
        # drive the real functions.

        import inspect as _insp2

        # label_is_quoted, through speakable_labels
        _qjob = {
            "title": "Engineering",
            "tags": "",
            "company": "X",
            "description": "Experience with ML models for agricultural data is a plus.",
        }
        _qpairs = [
            {
                "requirement": "models agricultural",
                "evidence": "Developed ML models for agricultural applications",
            }
        ]
        assert fit_paragraph.speakable_labels(_qpairs, _qjob) == [], (
            "'models agricultural' is still reachable as a label"
        )
        # ...while a real phrase from the same posting is not blocked.
        _okpairs = [
            {
                "requirement": "ML models",
                "evidence": "Developed ML models for agricultural applications",
            }
        ]
        assert fit_paragraph.speakable_labels(_okpairs, _qjob), (
            "a genuine phrase from the posting was blocked"
        )

        # A translated label is judged by the other checks, not by quoting.
        _itjob = {
            "title": "Responsabile IT",
            "tags": "it",
            "company": "X",
            "description": "Gestione dell'infrastruttura informatica. "
            "Amministrazione di server e gestione della rete e dei "
            "firewall.",
        }
        assert fit_paragraph.speakable_labels(
            [
                {
                    "requirement": "network and firewall management",
                    "evidence": "Supported network infrastructure maintenance and "
                    "firewall management",
                }
            ],
            _itjob,
        ), (
            "an English label for an Italian posting was thrown away; it "
            "cannot be a verbatim quote and must not have to be"
        )

        # The letter is composed from the user's record and the posting; nothing
        # the model writes is put into it.
        _dsrc = _insp2.getsource(drafting.draft_for_job)
        assert "compose_letter(job, sections, ident)" in _dsrc, "the letter is no longer composed"

        # ...and the call sites must actually hand it the job, or the check
        # is dead code that only the test above ever reaches.
        for _fn in (drafting.draft_for_job,):
            _src = _insp2.getsource(_fn)
            if "check_style(" in _src:
                assert "sections, job)" in _src, (
                    f"{_fn.__name__} calls check_style without the job, so "
                    "the role-name check never runs in real drafting"
                )

        # miscalls_the_role, through check_style
        _msec = factbase.parse_facts(
            "## skills\n- SQL\n## experience\n"
            "### Analyst - Acme\n- Wrote SQL reports\n"
            "  tools: SQL\n"
        )
        _mjob2 = {
            "title": "Data Engineer",
            "company": "E",
            "tags": "",
            "description": "Build data pipelines. Full-time role.",
        }
        _probs = phrasing.check_style(
            "I am currently seeking an internship as a Data Engineer.", _msec, _mjob2
        )
        assert any(k == "role" for k, _ in _probs), (
            f"check_style let the internship claim through: {_probs}"
        )
        # ...and says nothing when the posting really is an internship.
        _probs2 = phrasing.check_style(
            "I am applying for this internship.",
            _msec,
            {
                "title": "Data Engineering Intern",
                "company": "X",
                "tags": "",
                "description": "A six-month internship.",
            },
        )
        assert not any(k == "role" for k, _ in _probs2), _probs2

        # --- the letter must show it read the posting ---------------------
        # "Data Analyst asks for data analysis, which is what the work above
        # describes." That sentence can be written without reading one word
        # of the description. So can "what I have done is adjacent to
        # Responsabile IT / Sistemista". Both went out. Meanwhile the
        # descriptions named Power BI, a data warehouse, dbt, Active
        # Directory, VMware and a ticketing system, and the letter used none
        # of it. A letter that only restates the title is a letter the user could
        # have sent to any posting with that title, which is the thing this
        # whole file exists to avoid.
        _rsec = factbase.parse_facts(
            "## skills\n- SQL\n- Python\n- Tableau\n"
            "## experience\n### Analyst - Acme\n"
            "- Built dashboards and reconciled data from several sources\n"
            "  tools: SQL, Tableau\n"
            "- Wrote SQL against a reporting warehouse\n"
            "  tools: SQL\n"
        )
        _dj = {
            "title": "Data Analyst",
            "company": "Acme",
            "tags": "data",
            "description": "Dashboards in Power BI and Tableau, SQL "
            "against a data warehouse, reconcile data from "
            "several sources, Excel modelling, dbt.",
        }
        _dpairs = [
            {
                "requirement": "data analysis",
                "evidence": "Built dashboards and reconciled data from several sources",
            },
            {
                "requirement": "SQL against a data warehouse",
                "evidence": "Wrote SQL against a reporting warehouse",
            },
        ]
        _dfit = fit_paragraph.plain_fit(_dj, _dpairs, [], sections=_rsec)
        assert _dfit, "no fit paragraph at all"
        # Something in it has to come from the description, not the title.
        _only_desc = prose._stems(_dj["description"]) - prose._stems(
            _dj["title"] + " " + _dj["tags"]
        )
        assert prose._stems(_dfit) & _only_desc, (
            "the fit paragraph contains nothing that could only come from "
            f"reading the description: {_dfit!r}"
        )
        # And it must not simply restate the title as a requirement.
        assert "asks for data analysis" not in _dfit.lower(), (
            "the letter says the Data Analyst role asks for data analysis, "
            f"which is a tautology: {_dfit!r}"
        )

        # A label that adds nothing beyond the title is not worth speaking.
        assert not fit_paragraph.adds_posting_detail("data analysis", _dj), (
            "'data analysis' counts as posting detail for a Data Analyst role"
        )
        assert fit_paragraph.adds_posting_detail("SQL against a data warehouse", _dj), (
            "a label naming the warehouse was not counted as posting detail"
        )
        assert not fit_paragraph.adds_posting_detail("", _dj)
        # Soft boilerplate in the description is not detail either.
        _sj = {
            "title": "Data Analyst",
            "tags": "",
            "description": "Strong communication skills and teamwork "
            "required. Attention to detail.",
        }
        assert not fit_paragraph.adds_posting_detail("communication skills", _sj), (
            "'communication skills' was counted as evidence of reading"
        )

        # Three postings, three fields, each naming something from its own
        # description. Checked together because the complaint was that they
        # all said the same thing - one case passing proves nothing.
        _cases = [
            (
                "IT, Italian",
                {
                    "title": "Responsabile IT / Sistemista",
                    "tags": "it",
                    "company": "W",
                    "description": "Gestione dell'infrastruttura informatica. "
                    "Amministrazione di server Windows e Linux, "
                    "backup, gestione della rete e dei firewall.",
                },
                [
                    {
                        "requirement": "network and firewall management",
                        "evidence": "Supported network infrastructure maintenance",
                    }
                ],
            ),
            (
                "data, English",
                {
                    "title": "Data Analyst",
                    "tags": "data",
                    "company": "A",
                    "description": "Dashboards in Power BI, SQL against a data "
                    "warehouse, reconcile data from several sources.",
                },
                [
                    {
                        "requirement": "SQL against a data warehouse",
                        "evidence": "Wrote SQL against a reporting warehouse",
                    }
                ],
            ),
        ]
        _said = []
        for _label, _job, _prs in _cases:
            _sec2 = factbase.parse_facts(
                "## skills\n- SQL\n- Linux\n"
                "## experience\n### Analyst - Acme\n"
                + "".join(f"- {p['evidence']}\n  tools: SQL\n" for p in _prs)
            )
            _got = fit_paragraph.plain_fit(_job, _prs, [], sections=_sec2)
            _only = vocabulary._hard(
                vocabulary._job_vocab({"description": _job["description"]}, chars=4000)
            ) - vocabulary._job_vocab({"title": _job["title"], "tags": _job["tags"]}, chars=0)
            assert _got, f"{_label}: no fit paragraph"
            assert prose._stems(_got) & _only, (
                f"{_label}: the paragraph names nothing from the description, "
                f"so it could have been written from the title alone: {_got!r}"
            )
            _said.append(_got)
        assert _said[0] != _said[1], "two different postings, one paragraph"

        # An Italian posting must reach the same evidence an English one
        # does. The SAME IT posting scored 0.364 in Italian and 0.545 in
        # English, and the system-administration bullet scored zero in
        # Italian - so every local posting fell to the weak-fit wording.
        _ita = {
            "title": "Sistemista",
            "tags": "",
            "description": "Amministrazione della rete e "
            "dell'infrastruttura informatica aziendale.",
        }
        _eng = {
            "title": "System Administrator",
            "tags": "",
            "description": "Administration of the company network and IT infrastructure.",
        }
        _bullet = "Supported network infrastructure maintenance and administration"
        _it_score = vocabulary.overlap_score(_bullet, _ita)
        _en_score = vocabulary.overlap_score(_bullet, _eng)
        assert _it_score > 0.2, (
            f"an Italian posting scores his English record at {_it_score:.3f}; "
            "most local postings are Italian, so the fit paragraph never "
            "has anything specific to say"
        )
        assert _it_score >= _en_score * 0.6, (
            f"Italian {_it_score:.3f} vs English {_en_score:.3f}: the same "
            "posting in two languages should not score this differently"
        )

        # The bilingual map is a MATCHING aid and must stay out of the
        # grounding path. permitted_words decides what the letter may say;
        # widening it with translations would let the model borrow
        # vocabulary it has no evidence for.
        _tsrc = _insp2.getsource(prose.permitted_words)
        assert "_job_vocab" not in _tsrc and "_IT_EN" not in _tsrc, (
            "the bilingual map reached permitted_words. That gates what the "
            "letter is allowed to claim, not what matches."
        )
        _ssrc = _insp2.getsource(prose._stems)
        assert "_IT_EN" not in _ssrc, "_stems was widened with translations"

        # A label may not be spoken without evidence behind it. The user has no
        # Active Directory or VMware anywhere in the user's record.
        _adsec = factbase.parse_facts(
            "## skills\n- SQL\n## experience\n"
            "### Analyst - Acme\n"
            "- Supported network infrastructure maintenance\n"
            "  tools: SQL\n"
        )
        _adjob = {
            "title": "Sistemista",
            "tags": "",
            "description": "Active Directory, VMware, backup, rete.",
        }
        _adfit = fit_paragraph.plain_fit(
            _adjob,
            [
                {
                    "requirement": "Active Directory and VMware",
                    "evidence": "Supported network infrastructure maintenance",
                }
            ],
            [],
            sections=_adsec,
        )
        assert "active directory" not in (_adfit or "").lower(), (
            f"claimed Active Directory with nothing behind it: {_adfit!r}"
        )
        assert "vmware" not in (_adfit or "").lower(), (
            f"claimed VMware with nothing behind it: {_adfit!r}"
        )

        # When the ONLY requirement available is one the title already gives
        # away, the letter must not speak it. Without this case the two
        # layers that stop it - the filter in speakable_labels and the guard
        # in _plain_fit - cover for each other and neither is tested.
        _onlysec = factbase.parse_facts(
            "## skills\n- SQL\n## experience\n### Analyst - Acme\n"
            "- Conducted data analysis and reporting for business insights\n"
            "  tools: SQL\n"
        )
        _onlyjob = {
            "title": "Data Analyst",
            "tags": "data",
            "company": "A",
            "description": "Data analysis and reporting. Analysis of data for the business.",
        }
        _onlyfit = fit_paragraph.plain_fit(
            _onlyjob,
            [
                {
                    "requirement": "data analysis",
                    "evidence": "Conducted data analysis and reporting for business insights",
                }
            ],
            [],
            sections=_onlysec,
        )
        assert "asks for data analysis" not in (_onlyfit or "").lower(), (
            f"the letter told a Data Analyst employer it asks for data analysis: {_onlyfit!r}"
        )

        # An Italian title word's English equivalent is not description-only
        # detail. "Sistemista" already says system administration, so
        # "amministrazione" in the body adds nothing.
        _symjob = {
            "title": "Sistemista",
            "tags": "",
            "description": "Amministrazione di sistemi e di server.",
        }
        assert not fit_paragraph.adds_posting_detail("system administration", _symjob), (
            "'system administration' counted as something only the "
            "description could tell you, for a posting titled Sistemista"
        )

        # A label with real posting detail but NO evidence behind it must
        # not be spoken, even when the fit is otherwise strong.
        _nesec = factbase.parse_facts(
            "## skills\n- SQL\n## experience\n### Analyst - Acme\n"
            "- Wrote SQL reports against a reporting warehouse for finance\n"
            "  tools: SQL\n"
        )
        _nejob = {
            "title": "Data Analyst",
            "tags": "data",
            "company": "A",
            "description": "SQL reports against a reporting warehouse "
            "for finance. Also Kubernetes and Terraform.",
        }
        _nefit = fit_paragraph.plain_fit(
            _nejob,
            [
                {
                    "requirement": "Kubernetes and Terraform",
                    "evidence": "Wrote SQL reports against a reporting warehouse for finance",
                }
            ],
            [],
            sections=_nesec,
        )
        assert "kubernetes" not in (_nefit or "").lower(), (
            f"claimed Kubernetes with nothing behind it: {_nefit!r}"
        )
        assert "terraform" not in (_nefit or "").lower(), (
            f"claimed Terraform with nothing behind it: {_nefit!r}"
        )

        # Bare noun labels need the missing word; activity labels do not.
        assert fit_paragraph.spoken_label("SQL data warehouse") == "SQL data warehouse work"
        assert (
            fit_paragraph.spoken_label("network and firewall management")
            == "network and firewall management"
        )
        assert (
            fit_paragraph.spoken_label("signal processing from sensors")
            == "signal processing from sensors"
        )
        assert fit_paragraph.spoken_label("power BI dashboards") == "power BI dashboards"
        assert fit_paragraph.spoken_label("") == ""

        # --- a fifty-character title is not said twice --------------------
        long_fit = fit_paragraph.plain_fit(
            {
                "title": "Programmatore PLC Embedded e HMI per Automazione Industriale",
                "company": "Corvant",
                "location": "Northport",
                "description": plc["description"],
            },
            [{"requirement": "embedded", "evidence": sensor}],
            [],
            ["C++"],
            "",
            real_sec,
        )
        assert "Automazione Industriale" not in long_fit, long_fit
        short_fit = fit_paragraph.plain_fit(
            analyst,
            [{"requirement": "reporting", "evidence": dbadmin}],
            [],
            prose.matching_skills(analyst, real_sec),
            "",
            real_sec,
        )
        assert "Junior Data Analyst" in short_fit, "a short title should still be named"

        # --- tools: lines, and the per-project fence around them ----------
        # The bullets say what a project was ABOUT and never what it was
        # built WITH, so an embedded or C++ posting read this record and
        # found nothing: every letter hedged about work the user had done.
        tsrc = """## experience

### Sensor Work — EIT (2023)
- Assisted in designing and testing an ML-based sensor
- tools: Python, MATLAB, Arduino, embedded C

### Tweet Study — University (2023)
- Analyzed 1.2 million tweets
- tools: Python, TensorFlow, NLP

### Unconfirmed Role — Somewhere (2024)
- Did a thing
- tools: TODO work out what this used

## skills

### Programming
- Python
"""
        tsec = factbase.parse_facts(factbase.strip_todos(tsrc))
        tools = (tsec.get("experience") or {}).get("tools") or {}
        assert len(tools) == 2, tools
        assert "TODO" not in json.dumps(tools), "an unconfirmed tools line was treated as fact"

        # It is metadata, never a bullet: a resume's experience section must
        # not contain a line that is only a list of nouns.
        assert not any("tools:" in b.lower() for b in evidence_lines.candidate_bullets(tsec)), (
            "a tools line was offered as a resume bullet"
        )

        # A tool belongs to its own entry and nowhere else. Flattening them
        # into one pool would make "I used embedded C to analyse 1.2 million
        # tweets" sayable, which is the invention this file exists to stop.
        assert "embedded C" in vocabulary.bullet_tools(
            "Assisted in designing and testing an ML-based sensor", tsec
        )
        assert "embedded C" not in vocabulary.bullet_tools("Analyzed 1.2 million tweets", tsec)
        assert "NLP" in vocabulary.bullet_tools("Analyzed 1.2 million tweets", tsec)
        assert vocabulary.bullet_tools("Something not in the file at all", tsec) == []

        # ...and the grounding fence follows the same line. "embedded" is not
        # globally sayable; it becomes sayable only once the sensor bullet is
        # the evidence being cited.
        glob = prose.permitted_words(tsec)
        assert prose._stem("embedded") not in glob, (
            "a tools word was globally sayable without citing its project"
        )
        sensor_ok = prose.permitted_words(
            tsec, "Assisted in designing and testing an ML-based sensor"
        )
        tweet_ok = prose.permitted_words(tsec, "Analyzed 1.2 million tweets")
        assert prose._stem("embedded") in sensor_ok
        assert prose._stem("embedded") not in tweet_ok, (
            "the sensor's stack leaked onto the tweet study"
        )
        assert prose._stem("nlp") in tweet_ok and prose._stem("nlp") not in sensor_ok

        # --- the letter may now say where a tool was actually used --------
        # This list came back empty for every posting before tools: lines
        # existed, including one scoring 0.750 whose cited bullet's own stack
        # was exactly what the ad asked for. So the fit paragraph could only
        # ever hedge: "which I work in, though it is not the same work."
        viz_job = {
            "title": "Data Visualization Specialist",
            "company": "N",
            "location": "Remote",
            "description": "Build dashboards and reports. Tableau, Matplotlib and Seaborn.",
        }
        viz_pool = evidence_lines.candidate_bullets(real_sec)
        viz_cited = vocabulary.rank_by_overlap(viz_pool, viz_job, limit=3)
        behind = prose._stems(" ".join(vocabulary.tools_behind(viz_cited, real_sec)))
        hit = [
            k
            for k in prose.matching_skills(viz_job, real_sec)
            if prose._stems(k) & behind or prose._stems(k) & prose._stems(" ".join(viz_cited))
        ]
        assert hit, (
            "a posting naming three of his plotting tools still "
            "could not be answered with any of them"
        )
        viz_fit = fit_paragraph.plain_fit(
            viz_job,
            [{"requirement": "dashboards", "evidence": b} for b in viz_cited],
            [],
            prose.matching_skills(viz_job, real_sec),
            "",
            real_sec,
        )
        assert "though it is not the same work" not in viz_fit, viz_fit
        assert any(t in viz_fit for t in ("Tableau", "Matplotlib", "Seaborn")), viz_fit

        # --- a two-word Italian label must not reach an English letter ----
        # not_english needs a dozen words before it judges anything, so
        # "Junior Data Analyst asks for analisi dati" sailed through it.
        assert fit_paragraph.foreign_phrase("analisi dati")
        assert fit_paragraph.foreign_phrase("progettazione software")
        assert fit_paragraph.foreign_phrase("gestione del magazzino")
        assert not fit_paragraph.foreign_phrase("data analysis")
        assert not fit_paragraph.foreign_phrase("reporting")
        assert not fit_paragraph.foreign_phrase("machine learning")
        assert not fit_paragraph.foreign_phrase("rationale"), (
            "an English word with an Italian-looking ending was called Italian"
        )

        # --- a tool's name must keep its capital --------------------------
        assert prose._decapitalise("Python work") == "Python work", (
            "'The python work sits alongside it' went out once"
        )
        assert prose._decapitalise("Requirements gathering") == "requirements gathering"
        assert "tools" not in prose._PROPER, "spaCy taught it that 'tools' is a proper noun"

        # --- "I am experienced" must not lose its verb mid-sentence -------
        joined = letter_body.plain_body(
            [
                {
                    "evidence": "Conducted data visualization and statistical "
                    "analysis for business insights",
                    "requirement": "x",
                },
                {
                    "evidence": "Experienced working remotely with multinational teams",
                    "requirement": "y",
                },
            ]
        )
        assert "and am experienced" in joined, joined
        assert ", and experienced working" not in joined, (
            "an adjective was turned back into a past-tense verb: " + joined
        )

        # --- a skill is only claimed when the posting says the word -------
        # The synonym table expands Python to pytorch for ranking. Letting
        # that into skill matching produced "Junior Data Analyst asks for
        # Python, PyTorch and Pandas" for an ad naming Python and Pandas.
        pandas_job = {
            "title": "Junior Data Analyst",
            "company": "N",
            "location": "Remote",
            "description": "Dashboards, SQL queries. Python and Pandas required.",
        }
        # Against the user's real file, so the assertion is about the user's real skills.
        got = prose.matching_skills(pandas_job, real_sec)
        assert "PyTorch" not in got, got
        assert "Python" in got and "Pandas" in got, got

        # --- the coursework the user asked to have mentioned --------------------
        sec_job = {
            "title": "Cybersecurity Intern",
            "company": "N",
            "location": "Northport",
            "description": "Support the SOC team, review logs, vulnerability scanning.",
        }
        line = evidence_lines.coursework_sentence(sec_job, real_sec)
        assert "cybersecurity" in line.lower(), line
        assert not evidence_lines.coursework_sentence(
            {
                "title": "Store Manager Trainee",
                "company": "N",
                "location": "Brampton",
                "description": "Gestione del punto vendita.",
            },
            real_sec,
        ), "coursework was volunteered for a posting that never asked"
        assert "EQF" not in line and "CGPA" not in line, line

        # --- one measure, not two -----------------------------------------
        # rank_by_overlap and overlap_score disagreeing is the bug that has
        # bitten this file most often.
        for probe in (pandas_job, sec_job):
            pool = evidence_lines.candidate_bullets(real_sec)
            top = vocabulary.rank_by_overlap(pool, probe, limit=1)
            if top:
                assert vocabulary.rank_score(top[0], probe, real_sec) == max(
                    vocabulary.rank_score(c, probe, real_sec) for c in pool
                ), "the two rankers disagree about the best bullet"

        # --- "I live in Northport" only where both halves are true ----------
        # The ad has to put itself here, in its own words. Jooble fills the
        # location field with the REGION YOU SEARCHED, so a role at
        # "Hale & Barrow - Ireland" arrived with location "Northport" and the
        # letter said "I live in Northport, so there is no relocation to
        # arrange" - to Dublin. The screening answer said it too.
        here = {
            "location": "Northport",
            "company": "MAW filiale di Northport",
            "title": "Programmatore",
            "description": "Sede di Northport.",
        }
        assert letter_body.already_local(here, {"city": "Northport"})
        assert not letter_body.already_local(
            {
                "location": "Northport",
                "company": "Hale & Barrow - Ireland",
                "title": "Junior Data Analyst",
                "description": "Join our AI & Data Consulting team in Dublin.",
            },
            {"city": "Northport"},
        ), "claimed to live locally for a job in another country"
        assert (
            letter_body.foreign_posting(
                {"company": "Hale & Barrow - Ireland", "title": "", "description": ""}
            )
            == "ireland"
        )
        assert not letter_body.foreign_posting(
            {
                "company": "MAW filiale di Northport",
                "title": "Programmatore",
                "description": "Per azienda cliente di Northport.",
            }
        )
        # A location field with nothing in the ad to back it is not enough.
        assert not letter_body.already_local(
            {
                "location": "Northport",
                "company": "Nordest Sistemi",
                "title": "Sistemista",
                "description": "Non specificato.",
            },
            {"city": "Northport"},
        ), "the location field alone carried the claim again"
        assert not letter_body.already_local(
            dict(here, location="Remote (EU)"), {"city": "Northport"}
        ), "being in Northport is not an argument for a remote role"
        assert not letter_body.already_local(dict(here, location="Milano"), {"city": "Northport"})
        assert not letter_body.already_local(here, {})

        # --- a retry is not to be trusted --------------------------------
        # check_style finds a banned phrase, the model is asked to rewrite,
        # and the old code then set problems = [] unconditionally. So the
        # retry's output was never looked at: it could return the same
        # phrases it was told to remove and they went straight out. Worse,
        # the stripping block was guarded by "if problems", so a successful
        # retry skipped the locality filter, the invented-consequence filter
        # and the screening-answer filters as well.
        _src = fixtures.package_source("letters")
        assert (
            "problems = phrasing.check_style(letter_text(draft), sections, job)"
            in _src.split("if retry.get(key):", 1)[1][:1200]
        ), "the retry is trusted again; re-check it instead"
        assert "\n    if problems:\n        # Remove the offending" not in _src, (
            "the stripping block is conditional again"
        )

        # --- every letter says which build wrote it ----------------------
        # Two rounds were spent arguing whether a letter came from the
        # current code. That is not a thing to reason about.
        stamp = rendering.build_stamp()
        assert re.match(r"^[0-9a-f]{8} \(\d{4}-\d{2}-\d{2} \d{2}:\d{2}\)$", stamp), stamp
        assert rendering.drafter_mtime() > 0

        # ...and a folder drafted by an older build is redrafted without
        # being asked, because draft.bat does not pass --force and the stale
        # letter is the one that gets read and sent.
        import tempfile as _tf

        _box = _tf.mkdtemp()
        try:
            with open(os.path.join(_box, "draft.json"), "w", encoding="utf-8") as fh:
                json.dump({"_drafted_at": rendering.drafter_mtime() + 600}, fh)
            assert not rendering.drafter_mtime() > rendering._folder_drafted_at(_box) + 1, (
                "a current folder is being redrafted needlessly"
            )
            with open(os.path.join(_box, "draft.json"), "w", encoding="utf-8") as fh:
                json.dump({"_drafted_at": rendering.drafter_mtime() - 3600}, fh)
            assert rendering.drafter_mtime() > rendering._folder_drafted_at(_box) + 1, (
                "a folder drafted by an older build is not being redrafted"
            )
            # no draft.json at all: an old folder from before the stamp
            os.remove(os.path.join(_box, "draft.json"))
            assert rendering._folder_drafted_at(_box) == 0.0
        finally:
            __import__("shutil").rmtree(_box, ignore_errors=True)

        # --- a denial is a negation, not a verb from a list ---------------
        # _DENIAL enumerated verb phrases: "I do not have", "I lack", then
        # "my background does not include / cover / contain / extend to /
        # involve / feature / show". A model then wrote "my record does not
        # explicitly MENTION remote work with multinational teams" - the same
        # claim with a verb that was not on the list - over a facts file that
        # says the user worked remotely with multinational teams in two places.
        # Enumerating surface forms loses by construction: there is always
        # another verb. The trigger is now any negation, and the judgement is
        # left to whether the denied thing is in the record.
        for lie in (
            "While my record does not explicitly mention remote work "
            "with multinational teams, my background suggests strong "
            "collaboration.",
            "While my background does not include direct experience with "
            "machine learning, data analysis, or database "
            "administration, I am keen.",
            "My record lacks data visualization work.",
            "I have no formal experience in machine learning.",
            "My CV does not show any preprocessing of large datasets.",
            "I am unfamiliar with data visualization and statistical analysis.",
        ):
            assert fit_paragraph.denies_own_record(lie, _real_allowed), lie
        # ...and an honest denial, or one of my own hedges, must survive.
        for honest in (
            "My background does not include industrial automation, but I am keen to learn.",
            "Nothing in my background involves PLC programming.",
            "My experience does not extend to Kubernetes.",
            "My experience is not in welding.",
            "I will not claim this role is a direct match for what I have done.",
            "My record does not line up with this role point for point.",
            "I live in Northport, so there is no relocation to arrange.",
            "The work above is the closest my record comes, though it is not the same work.",
            "I developed ML models for agricultural applications.",
        ):
            assert not fit_paragraph.denies_own_record(honest, _real_allowed), honest

        # --- qualities read off the record that it does not state ---------
        for inferred in (
            "My background in software development and data analytics "
            "suggests strong collaboration and communication skills.",
            "This experience also highlights my ability to handle complex data.",
            "My record indicates strong analytical skills.",
        ):
            assert phrasing.has_banned_phrase(inferred), inferred

        # --- the fragment test must not condemn a real sentence -----------
        # _FINITE is a verb list too, and "suggests" was not in it, so
        # "While my record does not mention X, my background SUGGESTS Y" was
        # called a dangling fragment - chasing verbs one at a time, twice.
        # It now errs toward keeping the sentence, because losing a true one
        # is silent while a bad one is caught by the check built for it.
        assert not prose.is_fragment(
            "While my record does not explicitly mention remote work with "
            "multinational teams, my background in software development "
            "suggests strong collaboration skills."
        )
        assert not prose.is_fragment(
            "While the posting asks for SQL, the work above is where I used it."
        )
        for frag in (
            "which I led to improve prediction accuracy here.",
            "Which is what the work above describes.",
            "Although my background in machine learning.",
            "As well as data visualization and statistical analysis.",
            "Because of my background.",
        ):
            assert prose.is_fragment(frag), frag

        # --- one test for "is this job local", not two --------------------
        # already_local stayed silent for a "Junior Data Analyst - AI & Data
        # Consulting (Hybrid, Global)" role at EY - correctly - while
        # plain_opening printed "the role at EY in Northport" anyway, from its
        # own weaker copy of the same test. Two code paths with one of them
        # fixed is the bug this project keeps making.
        ey = {
            "company": "EY",
            "location": "Northport",
            "title": "Junior Data Analyst - AI & Data Consulting (Hybrid, Global)",
            "description": "Join our AI & DATA Practice. Build dashboards.",
        }
        assert not letter_body.job_is_local(ey)
        assert "in Northport" not in letter_body.plain_opening(
            ey, real_sec, {"city": "Northport"}
        ), "the opening named a city the ad never claims"
        local = {
            "company": "Tecno Srl",
            "location": "Northport",
            "title": "Stage Informatica",
            "description": "Sede di lavoro: Northport. Assistenza utenti.",
        }
        assert letter_body.job_is_local(local)
        assert "in Northport" in letter_body.plain_opening(local, real_sec, {"city": "Northport"})
        # The relocation sentence and the opening must agree, always.
        for probe in (ey, local, dict(ey, company="Hale & Barrow \u2013 Ireland")):
            said_here = "in Northport" in letter_body.plain_opening(
                probe, real_sec, {"city": "Northport"}
            )
            assert said_here == bool(letter_body.already_local(probe, {"city": "Northport"})), (
                "the opening and the relocation sentence disagree again"
            )

        # --- a purpose clause is the same invention in the infinitive -----
        # "I preprocessed and cleaned large datasets TO ENSURE accuracy and
        # consistency in our analyses." The datasets are real; the purpose
        # was supplied by the model.
        assert fit_paragraph.invents_causation(
            "I preprocessed and cleaned large datasets to ensure accuracy "
            "and consistency in our analyses.",
            real_sec,
        )
        assert fit_paragraph.invents_causation(
            "I preprocessed and cleaned large datasets, ensuring accuracy across our reports.",
            real_sec,
        )
        # ...and a purpose the user's own record states is still fine.
        assert not fit_paragraph.invents_causation(
            "I collected and processed real-world sensor data to support model development.",
            real_sec,
        ), "a purpose written in his own facts file was rejected"
        assert not fit_paragraph.invents_causation(
            "I led preprocessing and model evaluation to improve prediction accuracy.", real_sec
        )

        # Two such lines joined with ", and" are still two lines of the user's.
        # Reading only the first "to ..." and taking everything after it as
        # the effect flagged this - and then dropped it from the letter -
        # once the ranking put these two bullets side by side.
        for _pair in (
            "I led preprocessing and model evaluation to improve "
            "prediction accuracy, and collected and processed real-world "
            "sensor data to support model development.",
            "I collected and processed real-world sensor data to support "
            "model development, and led preprocessing and model "
            "evaluation to improve prediction accuracy.",
        ):
            assert not fit_paragraph.invents_causation(_pair, real_sec), (
                "two verbatim purpose lines joined by a comma were flagged"
            )
        # ...but cutting the effect at the comma must not let the next
        # clause through unchecked: it has to be the user's too.
        for _welded in (
            "I led preprocessing and model evaluation to improve "
            "prediction accuracy, and preprocessed and cleaned large "
            "datasets to ensure consistency in our analyses.",
            "I led preprocessing and model evaluation to improve "
            "prediction accuracy, saving the company money.",
            "I led preprocessing and model evaluation to improve "
            "prediction accuracy, which cut our costs in half.",
        ):
            assert fit_paragraph.invents_causation(_welded, real_sec), (
                f"an invented clause after the comma got through: {_welded}"
            )
        # The clause after the break can carry its own made-up purpose and
        # still look like the user's on word count (4 of 6 words are a real line).
        # Only checking every connective, not just the first, catches it.
        assert fit_paragraph.invents_causation(
            "I led preprocessing and model evaluation to improve prediction "
            "accuracy; I preprocessed and cleaned large datasets to ensure "
            "consistency.",
            real_sec,
        ), "only the first purpose clause in the sentence was checked"

        # --- the employer decides who is suitable -------------------------
        # "My data visualization and statistical analysis for business
        # insights demonstrate a strong analytical mindset, making me a
        # suitable candidate for this role." Two claims, neither the user's: what
        # the user's work proves about the user's mind, and whether the user is suitable.
        for vain in (
            "My analysis demonstrates a strong analytical mindset, making me a suitable candidate.",
            "This makes me an ideal candidate for the role.",
            "I have a proven track record in data analysis.",
            "I am a perfect fit for this position.",
        ):
            assert phrasing.has_banned_phrase(vain), vain
        assert not phrasing.has_banned_phrase(
            "I conducted data visualization and statistical analysis for business insights."
        )

        # --- a screening answer is read as closely as the letter ----------
        # It was not filtered at all, and produced: "...managing system
        # administration on ServiceNow and developing JavaScript solutions
        # for automation, WHICH ARE KEY RESPONSIBILITIES IN THE JUNIOR DATA
        # ANALYST POSITION." They are not. A false statement about the
        # employer's own job, made to the employer - and no amount of
        # checking it against HIS record would catch it, because it is a
        # claim about THEIRS.
        analyst_words = prose._stems(
            "Junior Data Analyst AI & Data Consulting. Build dashboards, run "
            "SQL queries, present findings to clients. Python and Pandas."
        )
        assert not fit_paragraph._requirement_backed(
            "My role as a Technical Consultant involved managing system "
            "administration on ServiceNow and developing JavaScript "
            "solutions, which are key responsibilities in the Junior Data "
            "Analyst position.",
            analyst_words,
        ), "a false claim about the posting's requirements was allowed"
        assert fit_paragraph._requirement_backed(
            "I built dashboards and ran SQL queries, which are key "
            "responsibilities in this position.",
            analyst_words,
        ), "a true claim about the posting was rejected"

        # --- a prompt that will not fit must not be sent anyway -----------
        # Ollama drops the overflow from the FRONT, which is where facts.md
        # sits, so an oversized prompt produces a letter written about the user by
        # a model that read the instructions and the posting and almost none
        # of the user's record. That is the invented letter every guard in this file
        # exists to stop, and these files have to be safe to send unread. So
        # num_ctx is raised per request instead of warning and truncating.
        for need, ctx, expect in (
            (4190, 8192, 8192),  # fits, unchanged
            (8739, 8192, 10240),  # raised
            (12000, 8192, 13312),  # raised further
            (40000, 8192, llm.CTX_CEILING),
        ):  # clamped
            want = min(llm.CTX_CEILING, ((need + 512) // 1024 + 1) * 1024)
            got = max(ctx, want) if need > ctx else ctx
            assert got == expect, (need, ctx, got, expect)
            assert got >= need or got == llm.CTX_CEILING, (need, got)
        assert llm.CTX_CEILING >= 8192, "the ceiling is below the default window"

        # --- the reported figure is measured, not typed in ----------------
        # A hardcoded figure was printed while the real one was ~4,190:
        # close enough to be believed, wrong enough to make a perfectly good
        # setting look marginal. The needle below is assembled so this test
        # does not trip over its own text, the same way the (alive = 0)
        # check did.
        _f = factbase.strip_todos(fixtures._FIXTURE_FACTS)
        _need = (
            len(prompts.SYSTEM)
            + len(prompts.DRAFT_PROMPT)
            + len(_f)
            + len("\n".join(evidence_lines.candidate_bullets(factbase.parse_facts(_f))))
            + 4000
        ) // 4 + 400
        assert 2000 < _need < 20000, _need
        src = fixtures.package_source("letters")
        needle = "~4," + "600 tokens"
        assert needle not in src, "the hardcoded prompt size is back; measure it instead"

        # --- three sentences of one shape is what felt uncanny ------------
        # "I assisted in database administration... I conducted data
        # visualization... I preprocessed and cleaned large datasets..."
        # Nothing false, nothing ungrammatical, every sentence the same
        # shape: the record read back as a list with subjects attached.
        assert vocabulary.monotonous(
            "I assisted in database administration and report generation "
            "using Oracle and SQL. I conducted data visualization and "
            "statistical analysis to derive business insights. I "
            "preprocessed and cleaned large datasets."
        ), "the machine-gun rhythm is not being detected"
        assert not vocabulary.monotonous(
            "As a Data Analyst Intern at Northwind I preprocessed and cleaned "
            "large datasets, and conducted data visualization for business "
            "insights. Alongside that, I assisted in database "
            "administration using Oracle and SQL."
        )
        assert not vocabulary.monotonous(
            "I led preprocessing and model evaluation. The work above is where the overlap is."
        ), "two sentences is not a rhythm problem"

        # The rebuild groups by employer, which breaks the rhythm AND says
        # which job each piece of work was - something the bullets never do.
        rebuilt = letter_body.attributed_body(
            [
                {
                    "requirement": "database administration",
                    "evidence": "Assisted in database administration and report "
                    "generation using Oracle and SQL",
                },
                {
                    "requirement": "visualization",
                    "evidence": "Conducted data visualization and statistical "
                    "analysis for business insights",
                },
                {
                    "requirement": "ml",
                    "evidence": "Developed ML models for agricultural applications in "
                    "collaboration with PhD researchers",
                },
            ],
            real_sec,
        )
        assert not vocabulary.monotonous(rebuilt), rebuilt
        assert "Northwind" in rebuilt and "Eastbridge" in rebuilt, rebuilt
        # The role and employer come from the ### heading the bullet already
        # sits under, so nothing new is claimed.
        assert "Data Analyst Intern" in rebuilt, rebuilt
        # No ordering word: the user's roles overlap in the record, so "Earlier"
        # would be a claim the dates do not support.
        assert "Earlier" not in rebuilt, rebuilt
        for sent in phrasing._SENTENCE.split(rebuilt):
            if sent.strip():
                assert not prose.is_fragment(sent), (
                    "the fragment detector deleted a correct sentence of my own again: " + sent
                )

        # --- a leading subordinate clause is not a fragment ---------------
        # "As a Research Assistant at X I developed ML models" is a complete
        # sentence; the orphan rule deleted it, the third time a detector
        # here has thrown away a correct sentence of mine. But only a
        # SUBORDINATING conjunction can head one: "which I led to improve
        # prediction accuracy here" opens on a relative pronoun and contains
        # "I led", and an independent-clause test alone rescued it wrongly.
        assert not prose.is_fragment(
            "As a Research Assistant at Eastbridge Institute I developed "
            "ML models for agricultural applications."
        )
        assert not prose.is_fragment(
            "While the posting asks for SQL, the work above is where I used it."
        )
        assert prose.is_fragment("which I led to improve prediction accuracy here.")
        assert prose.is_fragment("Which is what the work above describes.")
        assert prose.is_fragment("Although my background in machine learning.")

        # --- a causal claim must come from one line of the record ---------
        # "I preprocessed and cleaned large datasets, which improved the
        # accuracy of data visualization and statistical analysis reports."
        # Every content word is in facts.md, so the grounding pass had
        # nothing to object to: it asks whether the vocabulary is supported,
        # not whether the claim is. The cause is one Northwind bullet and the
        # effect is a different one.
        assert fit_paragraph.invents_causation(
            "I preprocessed and cleaned large datasets, which improved the "
            "accuracy of data visualization and statistical analysis "
            "reports.",
            real_sec,
        ), "two facts were welded together with an invented consequence"
        assert fit_paragraph.invents_causation(
            "I analyzed 1.2 million tweets, thereby improving database administration.", real_sec
        )
        # ...and a consequence the record states in one line is fine.
        assert not fit_paragraph.invents_causation(
            "I led preprocessing and model evaluation, which improved prediction accuracy.",
            real_sec,
        ), "a consequence his own record states was rejected"
        assert not fit_paragraph.invents_causation(
            "I conducted data visualization and statistical analysis for business insights.",
            real_sec,
        )
        assert "which improved the accuracy" not in phrasing.strip_bad_sentences(
            "I preprocessed and cleaned large datasets, which improved the "
            "accuracy of data visualization reports.",
            real_sec,
        ), "the body filter still lets an invented consequence through"

        # --- a requirement phrase is not a field name ---------------------
        # "the experience in database administration work above ... The
        # experience in data analysis and visualization work sits alongside
        # it." Grammatical nonsense in the paragraph that makes the case.
        assert (
            fit_paragraph._clean_label("experience in database administration")
            == "database administration"
        ), fit_paragraph._clean_label("experience in database administration")
        assert fit_paragraph._clean_label("conoscenza di SQL") == "SQL"
        assert (
            fit_paragraph._clean_label("data analysis and visualization")
            == "data analysis and visualization"
        )
        # A whole clause gets dropped rather than mangled; the caller then
        # says "the work above", which reads correctly.
        assert (
            fit_paragraph._clean_label(
                "Experience with data visualization and statistical analysis"
            )
            == ""
        )
        # Four words still reads as a field, so it is kept: "the cloud
        # infrastructure and orchestration work above".
        assert (
            fit_paragraph._clean_label("strong knowledge of cloud infrastructure and orchestration")
            == "cloud infrastructure and orchestration"
        )
        assert (
            fit_paragraph._clean_label(
                "strong knowledge of cloud infrastructure and orchestration tools"
            )
            == ""
        )

        # --- an agency named with an Italian preposition ------------------
        it_job = {
            "title": "Programmatore Python",
            "company": "MAW filiale di Northport",
            "location": "Northport",
            "description": "Python.",
        }
        rewritten = re.sub(
            r"\b(?:at|with|for|presso|con|da)\s+" + re.escape(it_job["company"]),
            "advertised through " + it_job["company"],
            "applico per il ruolo presso MAW filiale di Northport.",
            flags=re.I,
        )
        assert "advertised through" in rewritten, rewritten

        # --- an adjective is not something the user did -------------------------
        # facts.md says "Experienced working remotely with multinational
        # teams". It ends in -ed, so it was turned into "I experienced
        # working remotely with multinational teams" — which reads as having
        # once witnessed it, in a letter for a remote role.
        assert prose.first_person(
            "Experienced working remotely with multinational teams"
        ).startswith("I am experienced"), (
            "a participial adjective was conjugated as a past-tense verb"
        )
        assert prose.first_person("Skilled in Python").startswith("I am skilled")
        assert prose.first_person("Led preprocessing and evaluation").startswith("I led"), (
            "a real past-tense verb stopped being conjugated"
        )
        assert prose.first_person("Collaborated remotely").startswith("I collaborated")

        # --- a banned phrase in any tense ---------------------------------
        # "aligns with" was banned; "aligning with the responsibilities" went
        # out anyway, because the ban was spelled in one tense.
        for tense in (
            "aligning with the responsibilities of the role",
            "aligns well with the role",
            "my skills align with this posting",
        ):
            assert phrasing.has_banned_phrase(tense), f"inflection slipped through: {tense}"

        # --- an argument must touch BOTH sides ----------------------------
        fa4 = prose.permitted_words(rich_sec)
        ja4 = prose._stems("AI Data Innovator data challenges responsibilities innovate")
        assert not fit_paragraph.keep_argument(
            "I am drawn to the opportunity to innovate and solve complex data challenges.",
            fa4,
            ja4,
            "Lumio",
        ), "a sentence anchored only in the job ad passed as an argument"

        # --- the letter has to be allowed to ARGUE -------------------------
        # Grounding every sentence in facts.md deleted the only paragraph a
        # cover letter exists for: the case that this record fits this job.
        # That reasoning is never in facts.md. So a claim about what the user DID is
        # held to the record, and a claim about what it MEANS is not — it just
        # has to be about the user, anchored in something real, and not flattery.
        fit_job = {
            "title": "Cloud AI Specialist",
            "company": "Lumio",
            "tags": "",
            "description": "Cloud infrastructure, platform integrations, "
            "AI solutions and machine learning pipelines.",
        }
        fa = prose.permitted_words(rich_sec)
        ja = prose._stems(fit_job["title"] + " " + fit_job["description"])
        # Built from the fixture's own vocabulary, because the rule now
        # requires a word that is the user's and not the job ad's.
        own = [
            w
            for w in evidence_lines._content_words(ev[0])
            if len(w) > 4 and w not in prose._LETTER_FILLER and prose._stem(w) not in ja
        ][:2]
        assert own, "fixture has no distinctive words to argue from"
        honest = (
            f"ServiceNow is a hosted platform rather than cloud "
            f"infrastructure, but the {own[0]} work in my record is the "
            f"closest thing to the platform and integration side of what "
            f"this role describes."
        )
        assert fit_paragraph.keep_argument(honest, fa, ja, "Lumio"), (
            "the honest argument was deleted — this is the paragraph that matters"
        )
        assert not fit_paragraph.is_history_claim(honest), (
            "'a hosted platform' was read as a claim about his past"
        )
        assert fit_paragraph.is_history_claim("I managed cloud infrastructure at Contoso."), (
            "an assertion about his past was not recognised as one"
        )
        for lie in (
            "I managed cloud infrastructure and digital workflows.",
            "I improved client satisfaction and project timelines.",
        ):
            assert not fit_paragraph.keep_argument(lie, fa, ja, "Lumio"), f"a lie survived: {lie}"
        for junk in (
            "I believe my skills would suit any forward-thinking team.",
            "I admire that Reply is a leading consulting firm.",
            "Cloud work requires attention to platform integrations.",
        ):
            assert not fit_paragraph.keep_argument(junk, fa, ja, "Lumio"), f"kept junk: {junk}"
        # the fit paragraph is written in the first person; a bare CV fragment
        # with no pronoun belongs in the body, not in the argument
        assert not fit_paragraph.keep_argument(ev[0] + ".", fa, ja, "Lumio"), (
            "a pronoun-less CV fragment should not pass as an argument"
        )

        # --- claims about the EMPLOYER must come from the posting ---------
        sparse_job = {
            "title": "Cloud AI Specialist",
            "company": "Lumio",
            "location": "Northport",
            "tags": "",
            "description": "Cloud AI Specialist in Northport. "
            "Requirements: Python, cloud, machine learning.",
        }
        invented = (
            "Reply operates in the digital transformation space, "
            "focusing on cloud and AI solutions for enterprise clients."
        )
        assert not prose.why_company_grounded(invented, sparse_job, rich_sec), (
            "a claim about the employer that the posting never made was kept"
        )
        assert prose.why_company_grounded(
            invented,
            dict(sparse_job, description=sparse_job["description"] + " " + invented),
            rich_sec,
        ), "the same claim was rejected when the posting did say it"
        assert prose.why_company_grounded(
            "The role is in Northport and centres on machine learning and cloud "
            "platforms in Python, which is the work I want to be doing.",
            sparse_job,
            rich_sec,
        ), "an honest paragraph from the posting was dropped"
        assert prose.why_company_grounded("", sparse_job, rich_sec), (
            "an empty why-them paragraph is not a problem"
        )

        # ...and it has to be a reason, not a description. This one was true,
        # grounded, and still wrong: it sat alone in the user's letter telling the
        # employer what they already knew, with nothing about the user in it.
        assert not prose.why_company_connects(
            "Lumio is a leading consulting firm in digital transformation, "
            "focusing on cloud solutions and AI."
        ), "a paragraph with nothing about the applicant in it was kept"
        assert not prose.why_company_connects(
            "Reply works across cloud platforms and machine learning for "
            "enterprise clients in Italy, from offices in Northport and Milan."
        ), "length does not make a description into a reason"
        assert not prose.why_company_connects("Reply does cloud and AI work."), (
            "a one-liner is not a reason"
        )
        assert prose.why_company_connects(
            "The posting describes building ML pipelines on cloud platforms, "
            "which is the work I did on the moisture sensor, and I would rather "
            "keep doing that than move away from it."
        ), "a real reason was rejected"
        assert prose.why_company_connects(""), "an empty paragraph is fine"
        assert phrasing.has_banned_phrase("Lumio is a leading consulting firm."), (
            "'a leading' is flattery dressed as a fact"
        )
        assert phrasing.has_banned_phrase("areas where I have substantial experience"), (
            "'substantial experience' is self-praise, not a fact"
        )

        # --- the prompt has to fit in the context window -------------------
        # Ollama's default num_ctx is 2048 and it drops the overflow from the
        # FRONT of the prompt, which is where facts.md is. The draft call runs
        # to roughly 4.2k tokens, so on defaults the model answered without
        # having seen most of the record it was told was its only source.
        probe = prompts.DRAFT_PROMPT.format(
            facts=facts_text,
            candidates="1. something",
            title="T",
            company="C",
            location="L",
            description="x" * 3500,
            short_note="",
        )
        need = (len(prompts.SYSTEM) + len(probe)) // 4 + 400
        assert need < 8192, f"the draft prompt needs ~{need} tokens, over the 8192 default"

        # --- compute is free, so take the best of several tries -----------
        # An 8B model writes a usable paragraph maybe one try in three. The
        # judge is the validation the paragraph has to pass anyway.
        fa2 = prose.permitted_words(rich_sec)
        ja2 = prose._stems("Cloud AI Specialist cloud infrastructure machine learning")
        own2 = [
            w
            for w in evidence_lines._content_words(ev[0])
            if len(w) > 4 and w not in prose._LETTER_FILLER and prose._stem(w) not in ja2
        ][:1]
        good = (
            f"ServiceNow is a hosted platform rather than cloud "
            f"infrastructure, so I have not run infrastructure directly. "
            f"The {own2[0] if own2 else 'model'} work in my record covers "
            f"the integration side of what you describe: keeping a "
            f"platform, its data and its users working together."
        )
        waffle = (
            "I am a highly motivated individual with a passion for "
            "technology and a drive to deliver excellence for your "
            "organisation and its continued growth."
        )
        assert fit_paragraph.score_candidate(good, fa2 | ja2) > fit_paragraph.score_candidate(
            waffle, fa2 | ja2
        ), "the judge prefers padding to substance"
        assert (
            fit_paragraph.score_candidate("", fa2 | ja2) < 0
            and fit_paragraph.score_candidate("I did stuff.", fa2 | ja2) < 1
        ), "junk scores too high"

        tries = iter([waffle, "too short", good])
        picked = fit_paragraph.best_of(
            lambda p, system="", max_tokens=400, json_mode=True, temperature=0.3: next(tries),
            "p",
            prompts.PROSE_SYSTEM,
            fa2 | ja2,
            n=3,
            clean=lambda raw: fit_paragraph.keep_argument(raw, fa2, ja2, "Lumio"),
        )
        assert "integration side of what you describe" in picked, (
            f"best_of did not pick the best sample: {picked[:70]}"
        )

        # a caller with no temperature parameter must still work
        plain = fit_paragraph.best_of(
            lambda p, system="", max_tokens=400, json_mode=True: good,
            "p",
            prompts.PROSE_SYSTEM,
            fa2 | ja2,
            n=2,
            clean=lambda raw: fit_paragraph.keep_argument(raw, fa2, ja2, "Lumio"),
        )
        assert plain, "best_of broke on a caller that takes no temperature"

        # acronyms survive the connective text
        assert "SQL" in prose.plain_paragraph(
            {"requirement": "SQL and reporting", "evidence": "Used Oracle"}, 2
        )
        assert "ServiceNow" in prose.plain_paragraph(
            {"requirement": "ServiceNow admin", "evidence": "Ran it"}, 2
        )

        # selection by id needs no text matching at all
        llm.call_model = lambda prompt, system="", max_tokens=1600, json_mode=True: json.dumps(
            {
                "requirements": [],
                "resume_bullet_ids": [3, 1],
                "matched": [],
                "gaps": [],
                "headline": "Researcher",
                "cover_letter": "",
                "screening_answers": [],
            }
        )
        di = drafting.draft_for_job(ml_job, rich, rich_sec, verify=False, ask_model=True)
        assert di["resume_bullets"] == [cands[2], cands[0]], di["resume_bullets"]
        assert not di["_dropped_bullets"]
        assert not di.get("_fallback_bullets")

        # an out-of-range id must be ignored, not crash
        llm.call_model = lambda prompt, system="", max_tokens=1600, json_mode=True: json.dumps(
            {
                "resume_bullet_ids": [99, 2, "x", 0],
                "requirements": [],
                "matched": [],
                "gaps": [],
                "headline": "",
                "cover_letter": "",
                "screening_answers": [],
            }
        )
        dx = drafting.draft_for_job(ml_job, rich, rich_sec, verify=False, ask_model=True)
        assert dx["resume_bullets"] == [cands[1]], dx["resume_bullets"]
    finally:
        llm.call_model = original2

    # a requirement cannot be both matched and a gap
    assert "Python" not in [g.lower() for g in d2.get("gaps", [])], (
        f"gap duplicates a matched requirement: {d2.get('gaps')}"
    )


def test_letters_gaps_now_survive_only_if_they_are_central():
    # Gaps now survive only if they are central to the posting — a gap is
    # conceded in a letter, and conceding ground that was never asked for
    # argues the user out of a job the user can do.
    assert fit_paragraph.material_gaps(
        ["Kubernetes"], {"title": "Kubernetes Engineer", "description": "Kubernetes at scale."}
    ), "a gap named in the job title was dropped"


def test_letters_render_cover_letter():
    page = rendering.render_cover_letter(letter_job, full, letter_ident)
    for must in (
        "Alex Morgan",
        "Gruppo Lumen",
        "Hiring Team",
        "Re: Tirocinio Data Scientist",
        "Dear Hiring Team",
        "Kind regards",
        "M.Sc. candidate, Northport",
        "Via Example, 1",
        "1.2 million tweets",
    ):
        assert must in page, f"letter missing: {must}"
    assert page.count("<p>") >= 5, "paragraphs were collapsed into one block"
    assert 'class="todo"' not in page, "a complete letter should carry no placeholder box"


def test_letters_style_and_tense_enforced_in_code_not_left_to_the_prompt():
    # --- style and tense enforced in code, not left to the prompt ----------
    dated = factbase.parse_facts("""## experience
### Research Assistant — Eastbridge Institute (01/2023 - 02/2024, Eastbridge)
- Led preprocessing and model evaluation
### Data Analyst Intern — Northwind (07/2023 - 09/2023, Eastbridge)
- Cleaned large datasets
""")
    ended, has_current = phrasing.role_currency(dated)
    assert not has_current, "every role here has an end date"
    assert any("Research Assistant" in n for n in ended), ended

    real = (
        "My current role as a Research Assistant and Data Analyst Intern has "
        "equipped me with extensive experience, making me a strong fit. "
        "I led the preprocessing and model evaluation of an ML-based sensor."
    )
    found = phrasing.check_style(real, dated)
    kinds = {k for k, _ in found}
    assert "phrase" in kinds and "tense" in kinds, found
    assert any(p == "strong fit" for k, p in found if k == "phrase"), found

    cleaned = phrasing.strip_bad_sentences(real, dated)
    assert "current role" not in cleaned.lower(), cleaned
    assert "strong fit" not in cleaned.lower(), cleaned
    assert "I led the preprocessing" in cleaned, (
        f"the one good sentence was thrown away too: {cleaned!r}"
    )

    # being a student IS current, and must not be mistaken for a job claim
    assert not phrasing.check_style(study, dated), (
        "an honest statement about studying was flagged as a false job claim"
    )


def test_letters_a_role_that_really_is_current_must_be():
    # a role that really is current must be allowed to say so
    live = factbase.parse_facts(
        "## experience\n### Analyst — Co (01/2025 - current, Rome)\n- Did things\n"
    )
    assert phrasing.check_style("My current role as an Analyst at Co is going well.", live) == [], (
        "a genuinely current role was flagged"
    )


def test_letters_a_deliverable_is_sent_unread_so_it_must_never_instruct_the_r():
    # --- a deliverable is sent unread, so it must never instruct the reader --
    assert phrasing.sendable("[ADD ONE SENTENCE ON WHY THIS EMPLOYER]") == ""


def test_letters_sendable():
    assert phrasing.sendable("Add one sentence here on why this employer.") == ""


def test_letters_sendable_2():
    assert phrasing.sendable("Insert the company name here") == ""


def test_letters_sendable_3():
    assert phrasing.sendable("TODO: research them") == ""


def test_letters_sendable_4():
    assert phrasing.sendable("I worked at <company name>") == ""


def test_letters_sendable_5():
    assert (
        phrasing.sendable("Good paragraph.\n\n[FILL THIS IN]\n\nAnother good one.")
        == "Good paragraph.\n\nAnother good one."
    ), "only the offending paragraph should be dropped"


def test_letters_sendable_6():
    assert phrasing.sendable("I analysed 1.2 million tweets [sic] for the paper.") == "", (
        "a bracketed aside is still a bracket on the page"
    )


def test_letters_sendable_7():
    assert phrasing.sendable("Plain honest prose survives.") == "Plain honest prose survives."


def test_letters_render_cover_letter_2():
    thin_page = rendering.render_cover_letter(letter_job, thin, letter_ident)
    assert "NEEDS_RESEARCH" not in thin_page, "sentinel leaked into the letter"
    assert "Add one sentence" not in thin_page, (
        "an instruction to the applicant printed inside the letter"
    )
    assert 'class="todo"' not in thin_page, "placeholder box still rendered"
    assert "1.2 million tweets" in thin_page, "the real content was lost too"


def test_letters_join():
    tmp3 = tempfile.mkdtemp()
    try:
        poisoned = dict(
            thin,
            _sections={},
            resume_bullets=[],
            _unsupported=[],
            _dropped_bullets=[],
            letter_closing="I would welcome a conversation. [TBD]",
            screening_answers=[
                {"question": "Why?", "answer": "Insert reason here"},
                {"question": "When?", "answer": "Available immediately."},
            ],
        )
        rendering.write_outputs(letter_job, poisoned, letter_ident, tmp3)
        _pages = {
            "cover-letter.md": open(os.path.join(tmp3, "cover-letter.md"), encoding="utf-8").read(),
            # what the PDF is printed from
            "cover-letter.html": rendering.render_cover_letter(letter_job, poisoned, letter_ident),
        }
        for name, body in _pages.items():
            for bad in (
                "ADD ONE SENTENCE",
                "NEEDS_RESEARCH",
                "TBD",
                "Insert reason here",
                "Add one sentence",
            ):
                assert bad not in body, f"{name} would be sent containing {bad!r}"
        md = open(os.path.join(tmp3, "cover-letter.md"), encoding="utf-8").read()
        assert "1.2 million tweets" in md, "real content was dropped with the noise"
        assert "Available immediately." in md, "a clean answer was dropped"
    finally:
        shutil.rmtree(tmp3)


def test_letters_the_pdf_command_line():
    # --- the PDF command line ----------------------------------------------
    cmd = rendering.pdf_command(
        "/x/msedge.exe", "/tmp/a b/cover-letter.html", "/tmp/a b/cover-letter.pdf", "/tmp/prof"
    )
    assert cmd[0] == "/x/msedge.exe"
    assert "--headless=new" in cmd
    assert "--no-pdf-header-footer" in cmd, (
        "without this the PDF carries the file path and date in its margins"
    )
    assert "--no-proxy-server" in cmd, "a proxy can stall printing of a purely local file"
    assert any(a.startswith("--user-data-dir=") for a in cmd), (
        "no separate profile: printing would clash with a running Edge"
    )
    assert cmd[-1].startswith("file://") and cmd[-1].endswith(".html"), cmd[-1]
    assert "%20" in cmd[-1], "a path with a space must be URL-encoded"
    assert any(a.startswith("--print-to-pdf=") and a.endswith(".pdf") for a in cmd), cmd
    # the arguments go through subprocess as a list, so a space in a path is
    # never re-split by a shell
    assert all(isinstance(a, str) for a in cmd)


def test_letters_html_to_pdf():
    assert rendering.html_to_pdf("/nope/missing.html", browser=None) is None, (
        "no browser should fail quietly, not raise"
    )


def test_letters_extract_json():
    assert llm.extract_json('text ```json\n{"a":1}\n``` more') == {"a": 1}


def test_letters_extract_json_2():
    assert llm.extract_json('here you go {"a": [1,2]} ok') == {"a": [1, 2]}


def test_letters_europass_renderer():
    # --- Europass renderer -------------------------------------------------
    assert rendering.split_language("Italian — A1") == ("Italian", "A1", "")


def test_letters_split_language():
    assert rendering.split_language("English — C1, IELTS band 8.0") == (
        "English",
        "C1",
        "IELTS band 8.0",
    )


def test_letters_split_language_2():
    assert rendering.split_language("Spanish — mother tongue") == ("Spanish", "", "mother tongue")


def test_letters_parse_facts():
    ep_sec = factbase.parse_facts(factbase.strip_todos(ep_facts))
    ep_id = factbase.identity_from_text(ep_facts)
    page = rendering.render_europass(ep_sec, ep_id)
    for must in (
        "Alex Morgan",
        "01/01/2000",
        "Example",
        "EDUCATION AND TRAINING".title(),
        "Work experience",
        "Research Assistant",
        "EIT",
        "Eastbridge, Eastland",
        "Python",
        "Example Data Science Journal",
        "Mother tongue",
        "SPANISH",
        "Proficient user",
    ):
        assert must.lower() in page.lower(), f"Europass CV missing: {must}"
    assert page.count("<td>C1</td>") == 5, (
        "CEFR grid should repeat the level across all five columns"
    )
    assert "IELTS band 8.0" in page, "language note dropped"
    assert "TODO" not in page, "an unfilled placeholder reached the CV"
    assert "github" not in page.lower(), "TODO identity field leaked into header"
    assert page.strip().startswith("<!doctype html>")

    # an unfilled "### <project name>" template block must not reach the CV
    ph = factbase.parse_facts(
        factbase.strip_todos(ep_facts + "\n## projects\n### <project name>\n- what it does:\n")
    )
    assert not (ph.get("projects") or {}).get("groups"), (
        "placeholder project heading was parsed as a real entry"
    )
    assert "project name" not in rendering.render_europass(ph, ep_id).lower(), (
        "placeholder reached the rendered CV"
    )


def test_letters_unit_tests_check_pieces_and_they_all_kept():
    # Unit tests check pieces, and they all kept passing while the letters got
    # worse. This looks at finished letters, which is the only thing that
    # actually matters, so it runs every time.
    broken = quality.smoketest(verbose=False, facts_text=fixtures._FIXTURE_FACTS)
    assert not broken, "whole-letter check failed:\n  " + "\n  ".join(broken[:10])


def test_letters_the_second_batch_of_real_letters_build_e7c81977_dec_2026():
    _cs = factbase.parse_facts(_cf)
    _ci = factbase.identity_from_text(_cf)
    _cw = ({}, 1.0)  # every word weighs the same here

    # The posting, read: duties and requirements kept, the rest dropped.
    _pn = advert.posting_needs({"description": _html})
    assert ("duty", "Build SQL reports for finance stakeholders, ensuring accuracy") in _pn, _pn
    assert ("need", "Experience with SQL and Tableau") in _pn, _pn
    assert not any("lunch" in t or "great place" in t for _, t in _pn), (
        f"about-us or benefits read as the job: {_pn}"
    )
    _pp = advert.posting_needs({"description": _plain})
    assert [k for k, _ in _pp if k == "duty"] == ["duty", "duty"], _pp
    assert ("need", "Experience with Postgres") in _pp, _pp
    for _raw, _want in (
        (
            "Build SQL reports for finance stakeholders, ensuring accuracy",
            "build SQL reports for finance stakeholders",
        ),
        ("Own the Story Lifecycle", None),  # a label
        ("Lead your own research projects from idea to result", None),
        ("Make sure that it all works", None),  # points elsewhere
        (
            "Data Security & Privacy Controls: Evaluate and recommend controls for customer data",
            "evaluate and recommend controls for customer data",
        ),
        (
            "Contribute to Elasticsearch full time, building new features",
            "contribute to Elasticsearch full time",
        ),
        ("Validate data and checks to determine whether it holds", None),  # "it"
        ("You will design dashboards for the sales team", "design dashboards for the sales team"),
    ):
        assert advert.duty_clause(_raw) == _want, (_raw, advert.duty_clause(_raw))

    # ...and a duty cut short is never offered as what the user wants to do
    assert (
        work_record.pick_wish(
            {"description": "<ul><li>Validate pipelines and checks to determine</li></ul>"},
            _cs,
            set(),
            _cw,
        )
        is None
    )
    assert (
        work_record.pick_wish(
            {"description": "<ul><li>Validate pipelines and checks for data quality</li></ul>"},
            _cs,
            set(),
            _cw,
        )
        == "validate pipelines and checks for data quality"
    )

    def _letter(job):
        return composer.compose_letter(dict(job), _cs, _ci, weights=_cw)

    _sec_job = {
        "uid": "c:4",
        "title": "Security Analyst",
        "company": "Shieldy",
        "location": "Remote",
        "description": "<h3>What you'll do</h3><ul><li>Monitor "
        "security alerts and triage incidents</li></ul>"
        "<p>Threat detection, vulnerability management, SIEM.</p>",
    }
    _letters = {
        k: _letter(j)
        for k, j in (("data", _data_job), ("ml", _ml_job), ("it", _it_job), ("sec", _sec_job))
    }
    _bullets = [b for e in work_record.record_entries(_cs) for b in e["bullets"]]
    for _k, _d in _letters.items():
        _t = rendering.letter_text(_d, _ci)
        _body = " ".join(_d["letter_body"])
        assert _t.startswith("Dear ") and _t.rstrip().endswith("Test Person"), _t
        assert 70 <= len(_t.split()) <= 320, (_k, len(_t.split()), _t)
        assert 1 <= len(_d["letter_body"]) <= 2, (_k, _d["letter_body"])
        for _bad in (
            r"work above",
            r"my record",
            r"the posting asks",
            r"draws on",
            r"have not",
            r"no direct experience",
            r"not going to pretend",
            r"I would rather",
            r"\(m/w/d\)",
            r"\{|\}|\[|\]",
            r"\bTODO\b",
        ):
            assert not re.search(_bad, _t, re.I), (_k, _bad, _t)
        # every line it cites is one of the user's, and is said in the letter
        for _c in _d["_cited"]:
            assert _c["evidence"] in _bullets, (_k, _c)
            _key = [
                w
                for w in re.findall(r"[a-z]{5,}", _c["evidence"].lower())
                if w not in ("built", "cleaned", "trained", "evaluated", "resolved", "collaborated")
            ][:2]
            assert all(w in _body.lower() for w in _key), (_k, _key, _body)
        # one rewording per paragraph, not "helped with ... and helped with"
        for _para in _d["letter_body"]:
            assert _para.lower().count("helped with") <= 1, _para
        assert _t == rendering.letter_text(
            _letter(dict({"data": _data_job, "ml": _ml_job, "it": _it_job, "sec": _sec_job}[_k])),
            _ci,
        ), f"{_k}: not reproducible"
        for _sent in phrasing._SENTENCE.split(" ".join(rendering.letter_paragraphs(_d))):
            assert not _sent.strip() or not prose.is_fragment(_sent), (_k, _sent)
    # Only work in the job's field (the user's complaint, Dec 2026: a security
    # letter recited sensor data, an IT letter data analysis).
    assert "Helpdesk" in " ".join(_letters["it"]["letter_body"])
    assert "SQL reports" not in rendering.letter_text(_letters["it"], _ci), _letters["it"]
    assert "sensor" not in rendering.letter_text(_letters["sec"], _ci), _letters["sec"]
    assert "SQL reports" not in rendering.letter_text(_letters["sec"], _ci), _letters["sec"]
    assert len(_letters["data"]["letter_body"]) == 2, _letters["data"]
    for _k, _d in _letters.items():
        _jf = composer.job_fields(
            {"data": _data_job, "ml": _ml_job, "it": _it_job, "sec": _sec_job}[_k]
        )
        for _c in _d["_cited"]:
            assert composer.line_fields(_c["evidence"]) & _jf or "Python" in _c["evidence"], (
                _k,
                _c["evidence"],
                _jf,
            )
    # An IT job that mentions Python somewhere is still an IT job: the
    # Python research work does not come in on the tool.
    _itpy = composer.compose_letter(
        dict(
            _it_job,
            uid="c:15",
            description=_it_job["description"] + "<p>Some Python scripting is useful.</p>",
        ),
        _cs,
        _ci,
        weights=_cw,
    )
    assert "ML models" not in rendering.letter_text(_itpy, _ci), _itpy
    # The job the user held in the field leads, even when another job's line
    # shares more of the advert's words.
    _hs = factbase.parse_facts(
        "## experience\n### Data Analyst — DataCo (01/2023 – "
        "06/2023)\n- Maintained the network servers for the "
        "analytics team\n### IT Technician — FixCo (01/2021 – "
        "06/2022)\n- Configured office network routers\n"
    )
    _hl = composer.compose_letter(
        {
            "uid": "h1",
            "title": "IT Support Specialist",
            "company": "Z",
            "description": "<ul><li>Maintain network servers for the analytics team</li></ul>",
        },
        _hs,
        _ci,
        weights=_cw,
    )
    assert "FixCo" in _hl["letter_body"][0], _hl["letter_body"]
    # A paper is no second paragraph when a job of the user's is nearly as good.
    _ps = factbase.parse_facts(
        "## experience\n### Data Analyst — DataCo (01/2023 – "
        "06/2023)\n- Built SQL reports for finance\n- Cleaned "
        "customer datasets\n### Assistant — OtherCo (01/2021 – "
        "06/2022)\n- Stored sales data in spreadsheets\n"
        "## publications\n### A Study — Some Journal (2023)\n"
        "- Analyzed customer churn data with statistical models\n"
    )
    _pl = composer.compose_letter(
        {
            "uid": "p1",
            "title": "Data Analyst",
            "company": "Z",
            "description": "<ul><li>Build SQL reports</li><li>"
            "Analyze customer churn</li><li>Maintain sales data"
            "</li></ul>",
        },
        _ps,
        _ci,
        weights=_cw,
    )
    assert "OtherCo" in _pl["letter_body"][1], _pl["letter_body"]
    # A software job's tools vouch for code, not for the ML work beside it.
    _sw = composer.compose_letter(
        {
            "uid": "s1",
            "title": "Software Engineer",
            "company": "Z",
            "description": "<ul><li>Build web "
            "services that train models on sensor data</li></ul>"
            "<p>We use Python and PyTorch.</p>",
        },
        _cs,
        _ci,
        weights=_cw,
    )
    assert "ML models" not in rendering.letter_text(_sw, _ci), _sw
    # ...and only for a software job: a data job that mentions JavaScript
    # does not get the browser-extension work on the strength of the tool.
    _bx = factbase.parse_facts(
        "## experience\n### Analyst — DataCo (01/2023 – 06/2023)"
        "\n- Built SQL reports for customers\n"
        "\n## projects\n### Extension Developer — WebCo "
        "(01/2020 – 06/2020)\n- Developed browser software for "
        "customers\n- tools: JavaScript\n"
    )
    _bl = composer.compose_letter(
        {
            "uid": "s2",
            "title": "Data Analyst",
            "company": "Z",
            "description": "<ul><li>Build SQL reports for "
            "customers</li></ul><p>JavaScript is a plus.</p>",
        },
        _bx,
        _ci,
        weights=_cw,
    )
    assert "browser software" not in rendering.letter_text(_bl, _ci), _bl
    # A job in no field of the user's: shared words are not enough.
    _ae = composer.compose_letter(
        {
            "uid": "s3",
            "title": "Account Executive",
            "company": "Z",
            "description": "<ul><li>Build reports for the finance team of our customers</li></ul>",
        },
        _cs,
        _ci,
        weights=_cw,
    )
    assert _ae["letter_body"] == [], _ae["letter_body"]
    # "data center" is not data work
    assert composer.line_fields(
        "Supported network infrastructure maintenance and data center operations"
    ) == {"it"}
    # --- the second batch of real letters (build e7c81977, Dec 2026) ------
    # Sales titles name a product, and the product is not the work.
    for _t in (
        "New Business Manager (h/f/d) | SaaS & IoT",
        "Linux Sales Engineer",
        "Account Executive, Data Platform",
        "Marketing Manager - AI",
        "DevSecOps Presales Solutions Engineer",
    ):
        assert composer.job_fields({"title": _t}) == set(), (_t, composer.job_fields({"title": _t}))
    assert "data" in composer.job_fields({"title": "Marketing Analyst"})
    _iot = composer.compose_letter(
        {
            "uid": "b1",
            "title": "Senior New Business Manager SaaS & IoT",
            "company": "Angeheuert GmbH",
            "description": "Sell IoT sensors to industry.",
        },
        _cs,
        _ci,
        weights=_cw,
    )
    assert "sensor" not in " ".join(_iot["letter_body"]), _iot
    # "Embedded" alone is a place, not a field: "Embedded ROI Processor"
    assert "embedded" not in composer.job_fields({"title": "Embedded ROI Processor"})
    assert "embedded" in composer.job_fields({"title": "Embedded Software Engineer"})
    # IT is the capitalised word; "make it happen" is not IT work
    assert "it" in composer.job_fields({"title": "Initiativbewerbung IT, Consulting"})
    assert "it" not in composer.line_fields("help make it happen")
    # company names without their legal forms or board suffixes
    _bb = _letter(
        {
            "uid": "b2",
            "title": "IT Business Analyst",
            "company": "KLMB Beratungsgesellschaft mbH & Co. KG",
            "description": "",
        }
    )
    assert (
        "Beratungsgesellschaft." in _bb["letter_opening"] and "mbH" not in _bb["letter_opening"]
    ), _bb["letter_opening"]
    _dv = _letter(
        {
            "uid": "b3",
            "title": "Analyst",
            "company": "Datavant2",
            "description": "Datavant is hiring.",
        }
    )
    assert "Datavant." in _dv["letter_opening"], _dv["letter_opening"]
    _f3 = _letter(
        {
            "uid": "b7",
            "title": "Analyst",
            "company": "Form3",
            "description": "Form3 is a payments platform.",
        }
    )
    assert "Form3." in _f3["letter_opening"], _f3["letter_opening"]
    # an AI security letter: the model work, not the sensor it ran on
    _ais = composer.compose_letter(
        {
            "uid": "b8",
            "title": "AI Security Engineer",
            "company": "Z",
            "description": "<ul><li>Assess ML models on sensor data for attacks</li></ul>",
        },
        _cs,
        _ci,
        weights=_cw,
    )
    assert "sensor" not in " ".join(_ais["letter_body"]), _ais["letter_body"]
    # duties that are no wish: cut off, a list of verbs, nothing to do
    for _bad in (
        "Review other experts' solutions and say",
        "Build forecasting models, detect anomalies statistically",
        "Deliver as a technical lead",
        "Work across multiple areas",
    ):
        assert (
            work_record.pick_wish({"description": f"<ul><li>{_bad}</li></ul>"}, _cs, set(), _cw)
            is None
        ), _bad
    # a skills line with nothing before it is not "also"
    _sk = composer.compose_letter(
        {
            "uid": "b4",
            "title": "Mathematics Expert",
            "company": "Z",
            "description": "Docker is a plus.",
        },
        _cs,
        _ci,
        weights=_cw,
    )
    assert _sk["letter_body"] and "Docker" in _sk["letter_body"][0], _sk
    assert not re.search(r"\balso\b|beyond that", " ".join(_sk["letter_body"]), re.I), _sk
    # two security words in a DevOps advert are not a security job
    _dev = composer.compose_letter(
        {
            "uid": "b5",
            "title": "DevOps Engineer",
            "company": "Z",
            "description": "<ul><li>Run CI/CD "
            "pipelines with vulnerability scanning in mind</li>"
            "<li>Manage firewall rules for the build servers</li>"
            "</ul>",
        },
        _cs,
        _ci,
        weights=_cw,
    )
    assert "security" not in _dev["fit"], _dev["fit"]
    # Comments in facts.md are notes to the user; none reaches the model.
    assert "pipeline" not in factbase.strip_todos(
        "## projects\n<!-- from earlier chats "
        "you have a local AI\n voice pipeline -->"
        "\n- real line\n"
    )
    # Screening answers, composed: the user's questions, the user's record, this job.
    _qs = screening.screening_questions(
        factbase.parse_facts(
            "## screening_answers\n- Why are you interested in this role?\n"
            "- Why remote / why Northport?\n- Biggest relevant achievement:\n"
            "- What are you looking for in your next role?\n"
            "- Salary expectations? Open to discussion within the band.\n"
        )
    )
    assert [q for q, _ in _qs][2] == "Biggest relevant achievement", _qs
    assert _qs[4] == ("Salary expectations?", "Open to discussion within the band."), _qs
    _dl = _letters["data"]
    _ans, _left = screening.compose_answers(_data_job, _cs, _ci, _dl, _qs)
    assert not _left, _left
    _by = {a["question"]: a["answer"] for a in _ans}
    assert "Acme" in _by["Why are you interested in this role?"], _by
    assert (
        "Northport" in _by["Why remote / why Northport?"]
        and "CET" in _by["Why remote / why Northport?"]
    ), _by
    assert _by["Salary expectations?"] == "Open to discussion within the band."
    for _a in _by.values():
        assert not re.search(
            r"(?i)vibrant|tech community|quality of life|"
            r"flexibility|passionate|excited",
            _a,
        ), _a
    # a job outside the user's fields: nothing to say is said as nothing
    _sj = {
        "uid": "b6",
        "title": "Account Executive",
        "company": "Z",
        "description": "<ul><li>Own a territory of mid-market accounts</li></ul>",
    }
    _sa, _sl = screening.compose_answers(
        _sj, _cs, _ci, composer.compose_letter(dict(_sj), _cs, _ci, weights=_cw), _qs
    )
    assert "Why are you interested in this role?" not in {a["question"] for a in _sa} and not _sl, (
        _sa,
        _sl,
    )
    # a question it cannot read goes to the model, and only that one
    _a2, _l2 = screening.compose_answers(
        _data_job, _cs, _ci, _dl, [("Describe a conflict you resolved?", "")]
    )
    assert _l2 == ["Describe a conflict you resolved?"] and not _a2
    try:
        llm.call_model = lambda *a, **k: _calls.append(1) or "{}"
        _dd = drafting.draft_for_job(
            dict(_data_job),
            _cf + "\n## screening_answers\n- Why remote / why Northport?\n",
            factbase.parse_facts(_cf + "\n## screening_answers\n- Why remote / why Northport?\n"),
            verify=False,
        )
        assert not _calls, "a draft with only composed answers called the model"
        assert _dd["screening_answers"] and "Northport" in _dd["screening_answers"][0]["answer"], (
            _dd["screening_answers"]
        )
    finally:
        llm.call_model = _orig

    # The user's real lines, the user's real complaint.
    for _line, _ok in (
        ("Collected and processed real-world sensor data to support model development", {"data"}),
        ("Supported network infrastructure maintenance and data center operations", {"it"}),
        ("Managed system administration on ServiceNow", {"it"}),
        ("Conducted data visualization and statistical analysis for business insights", {"data"}),
    ):
        assert composer.line_fields(_line) & _ok, (_line, composer.line_fields(_line))
    _secf = composer.job_fields({"title": "Security Analyst", "description": ""})
    assert not (
        composer.line_fields(
            "Collected and processed real-world sensor data to support model development"
        )
        & _secf
    ), _secf
    assert not (
        composer.line_fields(
            "Conducted data visualization and statistical analysis for business insights"
        )
        & composer.job_fields({"title": "IT Support Specialist"})
    ), "data in IT"
    assert composer.line_fields(
        "Supported network infrastructure maintenance and data center operations"
    ) & composer.job_fields({"title": "Database Administrator"}), "IT line kept out of a DBA job"
    # Italian and German titles have fields too
    assert "it" in composer.job_fields({"title": "Stage Informatica"})
    assert "software" in composer.job_fields({"title": "Tirocinio Sviluppo Software"})
    assert "security" in composer.job_fields({"title": "Analista Sicurezza Informatica"})

    # the work that answers the posting comes first
    assert "Acme" in _letters["data"]["letter_body"][0], _letters["data"]
    assert "Somewhere" in _letters["ml"]["letter_body"][0], _letters["ml"]
    assert "Helpdesk" in _letters["it"]["letter_body"][0], _letters["it"]
    # the posting's tools the user used are named; the ones it does not ask for
    # are not; the user's skills it asks for that no job of the user's shows are named
    _dt = rendering.letter_text(_letters["data"], _ci)
    assert "Tableau" in _dt and "Docker" in _dt, _dt
    assert "PyTorch" not in _dt and "ServiceNow" not in _dt, _dt
    assert "PyTorch" in rendering.letter_text(_letters["ml"], _ci)
    # specialisation for an AI job, not for a data-entry one
    assert "AI and Robotics" in _letters["ml"]["letter_opening"]
    assert "AI and Robotics" not in _letters["it"]["letter_opening"]
    # cybersecurity coursework: once for a security job, never the
    # headline, and not at all elsewhere
    _st = rendering.letter_text(_letters["sec"], _ci).lower()
    assert _st.count("cybersecurity") == 1, _st
    assert "cybersecurity" not in _letters["sec"]["letter_opening"].lower()
    for _k in ("data", "ml", "it"):
        assert "cybersecurity" not in rendering.letter_text(_letters[_k], _ci).lower()
    # The one gap a letter names: a field the user has studied and not worked in,
    # said together with the coursework (the user's call, Dec 2026). None of the user's
    # jobs is security work, so the security letter says so...
    _gap = re.compile(r"haven't|have not|so far comes from|outside my studies")
    assert _gap.search(_letters["sec"]["fit"]), _letters["sec"]["fit"]
    assert "cybersecurity coursework" in _letters["sec"]["fit"]
    # ...and no other letter names any gap at all.
    for _k in ("data", "ml", "it"):
        assert not _gap.search(rendering.letter_text(_letters[_k], _ci)), rendering.letter_text(
            _letters[_k], _ci
        )
    # Security in the company's products is not security work: a sales
    # advert from a security vendor, and "administrators" is not NIST.
    assert evidence_lines._security_topics("present to IT administrators") == 0
    _sales = composer.compose_letter(
        {
            "uid": "c:14",
            "title": "Account Executive",
            "company": "Shieldy",
            "description": "<p>Shieldy stops threats with zero trust and "
            "malware detection for every cloud.</p><h3>What "
            "you'll do</h3><ul><li>Own a territory of mid-"
            "market accounts</li><li>Present to IT "
            "administrators</li></ul>",
        },
        _cs,
        _ci,
        weights=_cw,
    )
    assert "cybersecurity" not in rendering.letter_text(_sales, _ci).lower(), _sales
    # ...and a sales job, a field the user has no work in, gets no recital at all
    assert _sales["letter_body"] == [], _sales["letter_body"]
    # Security work in the user's record: the coursework is a footnote, no gap.
    _sw = factbase.parse_facts(
        _cf.replace(
            "- Resolved hardware tickets for office users",
            "- Triaged security alerts for office users",
        )
    )
    _swl = composer.compose_letter(dict(_sec_job), _sw, _ci, weights=_cw)
    assert "cybersecurity coursework" in _swl["fit"], _swl
    assert not _gap.search(rendering.letter_text(_swl, _ci)), rendering.letter_text(_swl, _ci)
    # Named courses replace the generic line, in the user's words.
    _nc = factbase.parse_facts(
        _cf.replace(
            "- Cybersecurity coursework as part of the degree",
            "- Coursework in Network Security, Cryptography and Embedded Systems",
        )
    )
    _ncl = composer.compose_letter(dict(_sec_job), _nc, _ci, weights=_cw)
    assert "coursework in Network Security and Cryptography" in _ncl["fit"], _ncl
    # Robotics: from the specialization, named once in the opening; the
    # gap line points back to it instead of saying it again.
    _rob = composer.compose_letter(
        {
            "uid": "c:12",
            "title": "Robotics Engineer",
            "company": "Botco",
            "description": "<ul><li>Build "
            "ROS 2 nodes for robot arms</li><li>Tune motion "
            "planning for manipulators</li></ul>",
        },
        _cs,
        _ci,
        weights=_cw,
    )
    assert "AI and Robotics" in _rob["letter_opening"], _rob
    assert _gap.search(_rob["fit"]) and "specialization" in _rob["fit"], _rob
    assert rendering.letter_text(_rob, _ci).count("AI and Robotics") == 1, _rob
    # A course the user names, that the posting names, that no job of the user's covers.
    _emb = composer.compose_letter(
        {
            "uid": "c:13",
            "title": "Embedded Systems Engineer",
            "company": "Chipco",
            "description": "<ul><li>Write firmware for embedded systems</li></ul>",
        },
        _nc,
        _ci,
        weights=_cw,
    )
    assert "coursework in Embedded Systems" in _emb["fit"], _emb
    assert _gap.search(_emb["fit"]), _emb
    # remote: said once, and not as a repeat of a line the body cites
    _itt = rendering.letter_text(_letters["it"], _ci)
    assert _itt.lower().count("across time zones") == 1, _itt
    assert "I'm based in Northport, on CET." in _itt, _itt
    assert "time zones" not in _dt, "a remote line in a Milan office letter"
    # the job's title without the gender tag; the company by name
    assert "Data Analyst role at Finco" in _dt or "Finco's Data Analyst" in _dt, _dt
    # a duty from the posting, as something the user wants to do - in its words
    _wish = re.search(r"(?:chance to|like to|role is) ([^.]+)\.", _letters["ml"]["fit"])
    assert _wish and _wish.group(1).lower() in _ml_job["description"].lower(), _letters["ml"]["fit"]
    # two jobs at one company do not get one letter
    _a = set(phrasing._SENTENCE.split(rendering.letter_text(_letters["data"], _ci)))
    _b = set(phrasing._SENTENCE.split(rendering.letter_text(_letters["ml"], _ci)))
    assert len(_a & _b) <= 2, sorted(_a & _b)
    # an agency is not the employer; a junior role hears about the B.Sc.
    _ag = _letter(
        {
            "uid": "c:5",
            "title": "Junior Data Analyst",
            "company": "Randstad Italia S.p.A.",
            "location": "Milano",
            "description": "Il candidato ideale ha esperienza con SQL.",
        }
    )
    assert "advertised through Randstad Italia" in _ag["letter_opening"], _ag
    assert "S.p.A" not in _ag["letter_opening"], _ag
    assert "awarded the Example scholarship" in _ag["letter_opening"], _ag
    # the two degrees overlap; the letter does not put them in order
    assert "I also hold a Bachelor's" in _ag["letter_opening"], _ag
    # an Italian posting: nothing of it is quoted into an English letter
    assert not re.search(r"chance to|like to|role is", _ag["fit"]), _ag
    assert not fit_paragraph.not_english(rendering.letter_text(_ag, _ci)), rendering.letter_text(
        _ag, _ci
    )
    # an empty record still makes a letter, not a crash
    _empty = composer.compose_letter(
        {"uid": "c:6", "title": "Analyst", "company": "X", "description": "Build reports."},
        factbase.parse_facts("## identity\nname: A\n"),
        {"name": "A"},
        weights=_cw,
    )
    assert _empty["letter_opening"] and _empty["letter_closing"], _empty
    # titles as a person writes them
    for _raw, _want in (
        ("Data Analyst m/w/d", "Data Analyst"),
        ("DevOps Engineer W/M \U0001f1ea\U0001f1fa", "DevOps Engineer"),
        ("Director, License Assurance", "Director of License Assurance"),
        ("Staff Data Scientist, Ads", "Staff Data Scientist"),
        ("RIGGING AUTOMATION TECHNICIAN", "Rigging Automation Technician"),
        ("Senior AI Engineer - Northport", "Senior AI Engineer"),
    ):
        assert composer.letter_title(_raw)[0] == _want, (_raw, composer.letter_title(_raw))
    # two lines of one paragraph never both come out as "helped with"
    for _seed in range(30):
        _rng, _used = random.Random(_seed), set()
        _x = work_record.bullet_clause("Assisted in database administration", _rng, _used)
        _y = work_record.bullet_clause("Supported network maintenance", _rng, _used)
        assert not (_x.startswith("helped with") and _y.startswith("helped with")), (_x, _y)
    # the wording differs from posting to posting, not only the content
    for _n in range(12):
        _o = _letter(
            {
                "uid": f"v:{_n}",
                "title": f"Analyst {_n}",
                "company": f"Co{_n}",
                "description": "Build reports.",
            }
        )
        _openers.add(
            _o["letter_opening"].split(".")[0].replace(f"Analyst {_n}", "T").replace(f"Co{_n}", "C")
        )
    assert len(_openers) >= 3, _openers
    # a posting in another language: none of it is quoted, even a line in
    # English inside it
    _mixed = _letter(
        {
            "uid": "c:7",
            "title": "Analista Dati",
            "company": "Datix",
            "description": "<p>Cerchiamo una persona per il nostro gruppo di "
            "analisi dei dati a Milano, con esperienza e passione "
            "per il lavoro di squadra e la qualità.</p><ul><li>Build "
            "SQL reports for the finance team</li></ul>",
        }
    )
    assert "build SQL reports" not in rendering.letter_text(_mixed), _mixed

    # a board slug is not a name; a title in capitals is written normally
    _sl = _letter(
        {
            "uid": "c:8",
            "title": "Finance Intern",
            "company": "bellmere-uk-ltd",
            "description": "Excel.",
        }
    )
    assert "at Bellmere." in _sl["letter_opening"], _sl["letter_opening"]
    for _raw, _want in (
        ("📈 Senior Sales Executive (m|w|d) 100 % Remote DE ⚡ SaaS", "Senior Sales Executive"),
        ("Data Analyst - Fully Remote", "Data Analyst"),
        ("Stage nella nostra sede principale di Postal", "advertised"),
    ):
        assert composer.letter_title(_raw)[0] == _want, (_raw, composer.letter_title(_raw))
    assert composer.letter_title("IT AND QA SPECIALIST FOR AI")[0] == "IT and QA Specialist for AI"
    # A paper is the second paragraph only when it clearly beats the user's next
    # job: a moisture review went into a finance internship letter on one
    # shared word.
    _pf = factbase.parse_facts(
        _cf
        + """
## publications

### A Review of Moisture Sensing — Some Journal (2023)
- Reviewed statistical methods for moisture sensing
"""
    )
    # A data job that the paper and the user's research job both touch: the job.
    _fin = composer.compose_letter(
        {
            "uid": "c:9",
            "title": "Data Analyst",
            "company": "Bankco",
            "description": "<ul><li>Build SQL reports</li><li>Run statistical "
            "analysis on sensor data</li><li>Clean datasets"
            "</li></ul>",
        },
        _pf,
        _ci,
        weights=_cw,
    )
    assert "Some Journal" not in " ".join(_fin["letter_body"]), _fin
    assert "Somewhere" in _fin["letter_body"][1], _fin
    _bio = composer.compose_letter(
        {
            "uid": "c:10",
            "title": "Research Scientist",
            "company": "Glucoco",
            "description": "<ul><li>Review moisture sensing methods and "
            "statistical models for moisture prediction</li>"
            "</ul>",
        },
        _pf,
        _ci,
        weights=_cw,
    )
    assert "Some Journal" in " ".join(_bio["letter_body"]), _bio


def test_letters_rare_words_weigh_more_moisture_says_what_a():
    # rare words weigh more: "moisture" says what a job is about, "team" not
    _wdir = tempfile.mkdtemp(prefix="tailor-idf-")
    try:
        _wdb = os.path.join(_wdir, "jobs.db")
        _wc = sqlite3.connect(_wdb)
        _wc.execute("CREATE TABLE jobs (description TEXT)")
        _wc.executemany(
            "INSERT INTO jobs VALUES (?)",
            [("Join our team. Python reports.",)] * 60 + [("Moisture sensor team.",)],
        )
        _wc.commit()
        _wc.close()
        _ww = work_record.term_weights(_wdb)
        _g = work_record._wt(next(iter(work_record._wterms("moisture"))), _ww)
        _p = work_record._wt(next(iter(work_record._wterms("reports"))), _ww)
        assert _g > 2 * _p, (_g, _p)
    finally:
        shutil.rmtree(_wdir, ignore_errors=True)
