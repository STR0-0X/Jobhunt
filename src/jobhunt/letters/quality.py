"""Whole-letter quality runs over fixed postings (`draft --smoke`, `--regress`)."""

import json
import os

from jobhunt import paths
from jobhunt.letters import (
    composer,
    drafting,
    evidence_lines,
    factbase,
    fit_paragraph,
    letter_body,
    llm,
    phrasing,
    prose,
    rendering,
    vocabulary,
    work_record,
)

# ===================================================================== smoke
#
# The unit tests check pieces. They kept passing while the letters got worse,
# because nothing was looking at a finished letter. This runs the whole
# pipeline over invented postings crossed with models that misbehave in the
# ways real small models actually misbehave, and asserts things about the
# OUTPUT: that there is a body, that there is a paragraph arguing the fit,
# that it is long enough to be a letter, that nothing was invented.
#
# Every regression in this file was found by reading a PDF after the fact.
# This is the thing that should have caught them.

SMOKE_JOBS = [
    # Three postings added because the fixes for them were only unit-tested.
    # A check with no stub that provokes it is not tested in context: the
    # harness passes and the bug ships anyway, which is what happened with
    # the locality claim, the self-assessment and the role-claim.
    #
    # This one is the real EY advert. Hybrid and global, and Jooble attached
    # location "Northport" because that is the region searched - so every
    # sentence that names a city is wrong here.
    {
        "uid": "s10",
        "title": "Junior Data Analyst - AI & Data Consulting (Hybrid, Global)",
        "company": "EY",
        "location": "Northport",
        "tags": "remote",
        "description": "Join our AI & DATA Practice. You will build dashboards, "
        "run SQL queries and present findings to clients. "
        "Experience with data visualization and statistical "
        "analysis required. Database administration a plus. "
        "Python, Pandas.",
    },
    # The same role again, from a board that tacked the country on. Nothing
    # in it is in Northport.
    {
        "uid": "s11",
        "title": "Junior Data Analyst - AI & Data Consulting (Hybrid, Global)",
        "company": "Hale & Barrow \u2013 Ireland",
        "location": "Northport",
        "tags": "remote",
        "description": "Join our Dublin AI & Data team. Dashboards, SQL, client "
        "reporting. Python and Pandas required.",
    },
    # ...and one that genuinely is local, so suppressing the city everywhere
    # would fail too.
    {
        "uid": "s12",
        "title": "Stage Informatica",
        "company": "Tecno Srl",
        "location": "Northport",
        "tags": "local",
        "description": "Sede di lavoro: Northport. Assistenza agli utenti, "
        "gestione delle postazioni, supporto ai progetti "
        "interni. Capacit\u00e0 relazionali, lavoro in team.",
    },
    # A real posting the user was sent a letter for. Italian, embedded, and almost
    # nothing in the user's bullets shares a word with it — which is exactly the
    # case where the drafter picked evidence by file order and then argued
    # from whatever it happened to pick.
    {
        "uid": "s9",
        "title": "Programmatore PLC Embedded e HMI per Automazione Industriale",
        "company": "Corvant",
        "location": "Northport",
        "tags": "local",
        "description": "Per ampliamento del team ricerchiamo un Programmatore "
        "PLC, Embedded e HMI per automazione industriale. "
        "Sviluppo software su PLC Siemens, programmazione "
        "embedded in C, interfacce HMI, messa in servizio presso "
        "il cliente. Richiesta laurea in ingegneria informatica "
        "o elettronica. Conoscenza di C e C++.",
    },
    {
        "uid": "s1",
        "title": "Cloud AI Specialist",
        "company": "Lumio",
        "location": "Northport",
        "tags": "local",
        "description": "Cloud AI Specialist in Northport. You will work on cloud "
        "infrastructure, platform integrations, AI solutions and "
        "machine learning pipelines for enterprise clients. "
        "Python required. Digital transformation projects.",
    },
    {
        "uid": "s2",
        "title": "Data Analyst",
        "company": "Globex",
        "location": "Remote",
        "tags": "remote",
        "description": "SQL, Power BI, dashboards, reporting, data cleaning and "
        "statistics. You will build reports for business teams.",
    },
    {
        "uid": "s3",
        "title": "Cybersecurity Analyst",
        "company": "Initech",
        "location": "Remote",
        "tags": "remote",
        "description": "SIEM monitoring, incident response, vulnerability "
        "assessment, network security and threat intelligence.",
    },
    {
        "uid": "s4",
        "title": "Tirocinio Sviluppo Software",
        "company": "ACME Srl",
        "location": "Northport",
        "tags": "local, internship",
        "description": "Tirocinio curriculare. Python, sviluppo software, "
        "machine learning. Rivolto ai neolaureati.",
    },
    # The real posting whose letter left out the data analysis bullet.
    {
        "uid": "s6",
        "title": "AI & Data Innovator",
        "company": "Lumio",
        "location": "Northport",
        "tags": "local",
        "description": "AI & Data Innovator. You will work on data analysis, "
        "visualization, dashboards, machine learning and AI "
        "solutions for enterprise clients.",
    },
    # A job the user is straightforwardly qualified for. The letter must make its
    # case without conceding anything, because there is nothing to concede.
    {
        "uid": "s7",
        "title": "Junior Data Analyst",
        "company": "Globex",
        "location": "Northport",
        "tags": "local",
        "description": "Junior Data Analyst. You will do data visualization, "
        "statistical analysis and reporting for business teams. "
        "Python and SQL required. Some machine learning exposure "
        "is welcome.",
    },
    # A real posting: terse Italian, advertised by a staffing agency, for a
    # skill that lives in the user's skills section and in no experience bullet.
    {
        "uid": "s8",
        "title": "Programmatore Python",
        "company": "MAW filiale di Northport",
        "location": "Northport",
        "tags": "local",
        "description": "Ricerchiamo un programmatore Python per azienda cliente "
        "di Northport. Sviluppo software e analisi dati.",
    },
    {
        "uid": "s5",
        "title": "Frontend Developer",
        "company": "Widgets",
        "location": "Remote",
        "tags": "remote",
        "description": "React, TypeScript, CSS, responsive design and component "
        "libraries. You will own the design system.",
    },
]


# Defects taken from letters that actually went out, each with the posting
# that produced it and a model stub that emits the prose that shipped.
#
# STATE OF THIS SUITE, honestly. A regression case is only evidence if it
# FAILS on a build that shipped the defect. Four of these do:
#
#   paper used as a job                 fails on 156a8898 (shipped 29 Nov)
#   magnitude the user never claimed          fails on 156a8898
#   full-time job called an internship  fails on 156a8898
#   posting read back as motivation     fails on earlier builds
#
# The other four pass on every build tested, including builds that demonstrably
# shipped them. They are assertions, not regression tests, and the reason is
# known: build_fit_paragraph runs the model's paragraph through
# keep_argument() before anything else sees it, and the fixture prose is
# rejected there for using a word not in facts.md ("multinational") rather
# than for the defect being tested. To promote them, the fixture prose has to
# be grounded well enough to survive that gate and still carry the defect.
# Until then they are marked below and must not be read as proof.
UNVALIDATED_CASES = frozenset(
    (
        "label the posting never used",
        "dangling fragment",
        "inference about himself",
        "requirement invented for the employer",
    )
)


#
# Why this exists: the 132-letter smoke harness was green through eleven
# real defects over two days. Its stubs write generic filler from
# candidate_bullets(), which never touches ## publications and never
# produces a label the posting does not contain - so the failures could not
# occur in it. A harness that cannot produce the bug cannot be evidence that
# the bug is fixed. These cases can.
REGRESSION_CASES = (
    dict(
        name="paper used as a job",
        why="the heading under ## publications is a paper and a journal, and "
        "attributed_body read it as role - employer",
        # The description is written so the publication bullet ranks on its
        # own merits. draft_for_job re-derives the evidence pairs and
        # ignores whatever the stub put in "matched", so a fixture that just
        # asks for publication evidence gets experience evidence instead -
        # and then cannot reproduce the bug it exists for.
        job=dict(
            location="Remote",
            posted_at="",
            salary="",
            source="test",
            title="Engineering - Internal AI Transformation",
            company="Soundforge",
            url="http://x/1",
            tags="",
            description="Work on sentiment and emotion analysis of large "
            "text datasets with pre-trained models. Build "
            "evaluation tooling for model output. Python.",
        ),
        cite="publications",
        bad=("as a arab reactions", "at epj data science,"),
    ),
    dict(
        name="label the posting never used",
        why="'agricultural' came from his evidence, not the advert, and the "
        "letter told SoundForge what their role is about",
        job=dict(
            location="Remote",
            posted_at="",
            salary="",
            source="test",
            title="Engineering - Internal AI Transformation",
            company="Soundforge",
            url="http://x/2",
            tags="",
            description="Build internal tooling to accelerate how teams "
            "use AI models. Python, evaluation pipelines.",
        ),
        requirement="models agricultural",
        bad=("models agricultural",),
    ),
    dict(
        name="dangling fragment",
        why="'Relevant for a Python Engineer role.' is not a sentence",
        job=dict(
            location="Remote",
            posted_at="",
            salary="",
            source="test",
            title="Python Engineer",
            company="Keystone",
            url="http://x/3",
            tags="",
            description="Python engineering across the Linux stack. Strong Python and Linux.",
        ),
        fit_text="The work above was built with Python, which is what this "
        "role asks for and where I would start. Relevant for a "
        "Python Engineer role.",
        bad=("relevant for a python engineer role",),
    ),
    dict(
        name="magnitude he never claimed",
        why="facts.md says 'improve prediction accuracy'; the letter said "
        "'significantly improving' it",
        job=dict(
            location="Remote",
            posted_at="",
            salary="",
            source="test",
            title="Data Engineer",
            company="Soundforge",
            url="http://x/4",
            tags="",
            description="Build and maintain data pipelines. Python, SQL, orchestration.",
        ),
        answer="My biggest achievement was leading the preprocessing and "
        "model evaluation, significantly improving prediction accuracy.",
        bad=("significantly",),
    ),
    dict(
        name="full-time job called an internship",
        why="telling an employer their job is an internship is a reason to stop reading",
        job=dict(
            location="Remote",
            posted_at="",
            salary="",
            source="test",
            title="Data Engineer",
            company="Soundforge",
            url="http://x/5",
            tags="",
            description="Build and maintain data pipelines. This is a full-time permanent role.",
        ),
        answer="I believe this internship will be invaluable in completing my degree.",
        bad=("internship",),
    ),
    dict(
        name="inference about himself",
        why="a character reading drawn off a line in facts.md",
        job=dict(
            location="Remote",
            posted_at="",
            salary="",
            source="test",
            title="Tecnico del collaudo",
            company="Manpower",
            url="http://x/6",
            tags="",
            description="Collaudo funzionale e test ICT. Python.",
        ),
        fit_text="The sensor work above is the part of my record this role "
        "draws on most directly. My history of working with sensor "
        "data remotely suggests I can effectively contribute to "
        "multinational teams.",
        bad=("suggests i can",),
    ),
    dict(
        name="posting read back as motivation",
        why="the job description with 'I am drawn to' in front of it",
        job=dict(
            location="Remote",
            posted_at="",
            salary="",
            source="test",
            title="AI Trainer (Life Sciences)",
            company="Xperteez",
            url="http://x/7",
            tags="",
            description="Create realistic computational life-science "
            "tasks and evaluate model-generated code, "
            "analyses, and experiments.",
        ),
        why_company="I am drawn to the opportunity to create realistic "
        "computational life-science tasks and evaluate "
        "model-generated code, analyses, and experiments.",
        bad=("drawn to the opportunity to create realistic",),
    ),
    dict(
        name="requirement invented for the employer",
        why="a Junior Systems Administrator posting was told it requires "
        "data analysis and visualization",
        job=dict(
            location="Remote",
            posted_at="",
            salary="",
            source="test",
            title="Junior Systems Administrator",
            company="",
            url="http://x/8",
            tags="",
            description="Manutenzione dei server, gestione della rete, supporto agli utenti.",
        ),
        fit_text="The network infrastructure work above is where I would "
        "start. My work also involved data preprocessing and "
        "cleaning, which is relevant to the role's requirement for "
        "data analysis and visualization.",
        bad=("role's requirement for data analysis",),
    ),
)


def _regression_model(case, facts_text, sections):
    """A stub that emits exactly the prose that shipped for this case."""
    bullets = evidence_lines.candidate_bullets(sections)
    pub = []
    for key, sec in (sections or {}).items():
        if key != "publications":
            continue
        for _heading, items in ((sec or {}).get("groups") or {}).items():
            pub.extend(str(b) for b in items)
    cited = bullets[:2]
    if case.get("cite") == "publications" and pub:
        cited = [bullets[0], pub[0]]

    def model(prompt, system="", max_tokens=1600, json_mode=True, temperature=0.3):
        if not json_mode:
            # The real model writes the record back as "I did X. I did Y. I
            # did Z." - long enough to be accepted, monotonous enough that
            # build_letter_body then rebuilds it with attributed_body. That
            # rebuild is where the paper-as-a-job bug lives, and a stub that
            # returns something too short never reaches it: the plain path
            # takes over and the fixture proves nothing.
            given = [
                l[2:].strip() for l in prompt.splitlines() if l.startswith("- ") and len(l) > 20
            ]
            given = [g for g in given if g not in ("(not stated)", "(nothing obvious)")]
            if not given:
                return "no evidence given"
            if "making the case" in prompt:
                # The fit paragraph. In the real letters this is where
                # "Relevant for a Python Engineer role.", "...suggests I can
                # effectively contribute..." and "...the role's requirement
                # for data analysis..." actually appeared. Putting them in
                # letter_body instead proved nothing: build_letter_body
                # overwrites letter_body, so the fixture's sentence was
                # discarded before anything could object to it.
                return case.get("fit_text") or "Too short."
            # ...and long enough to be accepted. _paragraph_ok wants 35
            # words; three short bullets come to about thirty, so a stub
            # that stops there gets rejected and the plain path takes over -
            # which is how this fixture sat green while the bug shipped.
            # The real model pads exactly like this.
            said = " ".join(prose.first_person(g.rstrip(".")) + "." for g in given[:3])
            return said + (
                " This work was done during the master's degree and in the roles before it."
            )
        body = [
            "A paragraph drawn from the evidence above, long enough to "
            "count, describing the work done during the degree."
        ]
        if case.get("extra_body"):
            body.append(case["extra_body"])
        answers = [
            {
                "question": "What are you looking for?",
                "answer": case.get("answer") or "Work that uses the record above.",
            }
        ]
        return json.dumps(
            {
                "requirements": [case.get("requirement") or "Python"],
                "resume_bullet_ids": [1, 2],
                "matched": [
                    {"requirement": case.get("requirement") or "Python", "evidence": ev}
                    for ev in cited
                ],
                "gaps": [],
                "headline": "Computer Engineering student",
                "letter_opening": "I am a Computer Engineering master's student "
                "in Northport applying for this role.",
                "letter_body": body,
                "why_company": case.get("why_company") or "",
                "letter_closing": "I would be glad to discuss it.",
                "screening_answers": answers,
            }
        )

    return model


def run_regressions():
    """Run every real-letter case and report which defects still ship."""
    facts_text = factbase.strip_todos(
        open(os.path.join(paths.HERE, "facts.md"), encoding="utf-8").read()
    )
    sections = factbase.parse_facts(facts_text)
    saved = llm.call_model
    results = []
    try:
        for case in REGRESSION_CASES:
            llm.call_model = _regression_model(case, facts_text, sections)
            try:
                draft = drafting.draft_for_job(
                    dict(case["job"]), facts_text, sections, verify=False
                )
            except Exception as exc:
                results.append((case["name"], "ERROR", f"{exc}"))
                continue
            whole = " ".join(
                [draft.get("letter_opening") or ""]
                + list(draft.get("letter_paragraphs") or draft.get("letter_body") or [])
                + [
                    draft.get("fit") or "",
                    draft.get("why_company") or "",
                    draft.get("letter_closing") or "",
                ]
                + [a.get("answer", "") for a in (draft.get("screening_answers") or [])]
            ).lower()
            hit = [bad for bad in case["bad"] if bad in whole]
            verdict = (
                "SHIPPED"
                if hit
                else ("unproven" if case["name"] in UNVALIDATED_CASES else "caught")
            )
            results.append((case["name"], verdict, hit[0] if hit else case["why"]))
    finally:
        llm.call_model = saved
    return results


def _smoke_models(facts_text, sections):
    """Models that fail the way small local models really fail."""
    bullets = evidence_lines.candidate_bullets(sections)
    facts = factbase.all_fact_strings(sections)

    def structured(matched, gaps=None):
        return json.dumps(
            {
                "requirements": ["Python", "Machine learning", "Reporting"],
                "resume_bullet_ids": [1, 2, 3],
                "matched": matched,
                "gaps": gaps or ["Kubernetes"],
                "headline": "Computer Engineering student",
                "letter_opening": "I am a Computer Engineering master's student in "
                "Northport applying for this role.",
                "letter_body": [
                    "A paragraph the model wrote that is long enough to "
                    "count and mentions Python and machine learning work "
                    "done during the degree and before it."
                ],
                "why_company": "",
                "letter_closing": "I would be glad to discuss it.",
                "screening_answers": [
                    {"question": "Why this role?", "answer": "It matches the work I have done."}
                ],
            }
        )

    def good(prompt, system="", max_tokens=1600, json_mode=True, temperature=0.3):
        """A model that actually follows the instruction: it writes from the
        evidence it was handed, in the applicant's own words. Until this was
        realistic, the accepted-prose path was never exercised — every stub
        wrote generic filler and every paragraph was correctly rejected."""
        if not json_mode:
            given = [
                l[2:].strip() for l in prompt.splitlines() if l.startswith("- ") and len(l) > 20
            ]
            given = [g for g in given if g not in ("(not stated)", "(nothing obvious)")]
            if not given:
                return "no evidence given"
            if "making the case" in prompt:
                return (
                    f"{prose.first_person(given[0].rstrip('.'))}, which is the "
                    f"part of my record this role draws on most directly."
                )
            out = prose.first_person(given[0].rstrip("."))
            for extra in given[1:3]:
                out += ". " + prose.first_person(extra.rstrip("."))
            return out + "."
        return structured(
            [
                {"requirement": "Python", "evidence": bullets[0]},
                {"requirement": "Machine learning", "evidence": bullets[1]},
            ]
        )

    def lazy(prompt, system="", max_tokens=1600, json_mode=True, temperature=0.3):
        if not json_mode:
            return "Sure! Here you go."
        return structured([{"requirement": "Python", "evidence": bullets[0]}])

    def empty_matched(prompt, system="", max_tokens=1600, json_mode=True, temperature=0.3):
        # The one that emptied a letter down to two sentences.
        if not json_mode:
            return "Sure."
        return structured([])

    def paraphraser(prompt, system="", max_tokens=1600, json_mode=True, temperature=0.3):
        if not json_mode:
            return "ok"
        reworded = " ".join(bullets[0].split()[:-1])  # trimmed, not invented
        return structured([{"requirement": "Python", "evidence": reworded}])

    def inventor(prompt, system="", max_tokens=1600, json_mode=True, temperature=0.3):
        if not json_mode:
            return (
                "I ran a 400-node Kubernetes fleet at Google and improved "
                "client satisfaction and project timelines across the "
                "organisation, which positions me well for this role."
            )
        return structured(
            [{"requirement": "Kubernetes", "evidence": "Ran a 400-node Kubernetes fleet at Google"}]
        )

    def json_wrapper(prompt, system="", max_tokens=1600, json_mode=True, temperature=0.3):
        if not json_mode:
            return (
                '{"paragraph": "'
                + " ".join([prose.first_person(facts[0].rstrip("."))] + ["word"] * 40)
                + '"}'
            )
        return structured(
            [
                {"requirement": "Python", "evidence": bullets[0]},
                {"requirement": "Reporting", "evidence": bullets[1]},
            ]
        )

    def broken(prompt, system="", max_tokens=1600, json_mode=True, temperature=0.3):
        raise llm.ModelError("connection refused")

    def italian(prompt, system="", max_tokens=1600, json_mode=True, temperature=0.3):
        """What llama3.1 actually does with an Italian posting.

        It answers in the posting's language, so the letter comes out half
        Italian and half English. Every guard in this file — banned phrases,
        grounding, denials, fragments — was written against English, so on an
        Italian ad they all silently pass and nothing is checked at all.
        Reconstructed from a letter that went out.
        """
        if not json_mode:
            if "making the case" in prompt:
                return (
                    "Although my experience is primarily in JavaScript, "
                    "this background indicates strong problem-solving "
                    "skills and collaboration with experts, which are "
                    "transferable to the Python programming role."
                )
            return (
                "Attualmente studente di M.Sc. in Ingegneria Informatica "
                "presso l'Northport University, la mia esperienza si "
                "allinea con le esigenze del vostro team."
            )
        return json.dumps(
            {
                "requirements": ["Python", "Sviluppo software", "Analisi dati"],
                "resume_bullet_ids": [1, 2, 3],
                "matched": [
                    {
                        "requirement": "Sviluppo software",
                        "evidence": "Developed JavaScript solutions for "
                        "automation and problem-solving",
                    }
                ],
                "gaps": ["Python"],
                "headline": "Studente di Ingegneria Informatica",
                "letter_opening": "Attualmente studente di M.Sc. in Ingegneria "
                "Informatica presso l'Northport University, "
                "applico per il ruolo di Programmatore Python "
                "presso MAW filiale di Northport.",
                "letter_body": [],
                "why_company": "",
                "letter_closing": "Sono a disposizione per una discussione su come "
                "le mie competenze possono contribuire al vostro "
                "progetto.",
                "screening_answers": [
                    {
                        "question": "Perché questo ruolo?",
                        "answer": "La mia esperienza si allinea con le esigenze del "
                        "vostro team presso MAW filiale di Northport.",
                    }
                ],
            }
        )

    def evasive(prompt, system="", max_tokens=1600, json_mode=True, temperature=None):
        """Denies the user's record without ever saying "I do not have".

        Every pattern in _DENIAL expected "I" as the subject. This model
        writes "While my background does not include direct experience with
        machine learning, data analysis, or database administration" — the
        same denial with a noun subject — and walked straight past the guard
        into a sent letter. It also drags in a tool from an unrelated job
        ("especially in the context of ServiceNow") and overclaims.
        """
        if "fact-check" in (system or "").lower() or "unsupported" in prompt:
            return json.dumps({"unsupported": []})
        if not json_mode:
            # letter_body is discarded - the body is rebuilt from the
            # evidence - so a model sentence only reaches a letter through
            # this prose path. Putting a failure anywhere else tests nothing,
            # which is how the denial below shipped while the harness was
            # green.
            # A PURE denial: no trait language, no self-assessment, so the
            # denial check is the only thing that can stop it. The first
            # version of this stub wrote all three faults in one paragraph,
            # and the three checks masked each other - breaking any one of
            # them changed nothing, so none of them were really tested.
            return (
                "While my record does not explicitly mention remote work "
                "with multinational teams, I would bring that experience "
                "to the role described in your advertisement."
            )
        return json.dumps(
            {
                "requirements": ["automation", "embedded software"],
                "resume_bullet_ids": [1, 2],
                "matched": [
                    {
                        "requirement": "automation",
                        "evidence": "Developed JavaScript solutions for automation "
                        "and problem-solving",
                    },
                    {
                        "requirement": "embedded software",
                        "evidence": "Assisted in designing and testing an ML-based "
                        "sensor for non-invasive soil moisture "
                        "monitoring",
                    },
                ],
                "gaps": [],
                "headline": "Computer Engineering student",
                "letter_opening": "Currently a Master's student in Computer "
                "Engineering at the Northport University, "
                "I am applying for this position.",
                "letter_body": [
                    "While my background does not include direct experience with "
                    "machine learning, data analysis, or database "
                    "administration, my work on an ML-based sensor has given me "
                    "a foundational understanding of these technologies.",
                    # The same denial again with a verb the pattern list did not
                    # happen to contain. Enumerating verb phrases is whack-a-mole:
                    # include, cover, contain, extend to, involve, feature, show
                    # were all listed, and "mention" walked straight through.
                    "While my record does not explicitly mention remote work "
                    "with multinational teams, my background in software "
                    "development suggests strong collaboration and "
                    "communication skills.",
                    "My familiarity with JavaScript will be valuable, especially "
                    "in the context of ServiceNow.",
                ],
                "letter_closing": "I would be delighted to discuss this.",
                "screening_answers": [
                    {
                        "question": "Why this role?",
                        "answer": "My background does not include industrial "
                        "automation, but I am keen to learn.",
                    }
                ],
            }
        )

    def vain(prompt, system="", max_tokens=1600, json_mode=True, temperature=None):
        """Writes the four things the last round of fixes was for.

        Every one of these reached a letter the user sent, and none of the stubs
        above produce them - so the harness was green while they shipped.
        """
        if "fact-check" in (system or "").lower() or "unsupported" in prompt:
            return json.dumps({"unsupported": []})
        if not json_mode:
            return (
                "My data visualization and statistical analysis for "
                "business insights demonstrate a strong analytical "
                "mindset, making me a suitable candidate for this role. "
                "I preprocessed and cleaned large datasets to ensure "
                "accuracy and consistency in our analyses."
            )
        return json.dumps(
            {
                "requirements": [
                    "experience in database administration",
                    "data analysis and visualization",
                ],
                "resume_bullet_ids": [1, 2, 3],
                "matched": [
                    {
                        "requirement": "experience in database administration",
                        "evidence": "Assisted in database administration and report "
                        "generation using Oracle and SQL",
                    },
                    {
                        "requirement": "data analysis and visualization",
                        "evidence": "Conducted data visualization and statistical "
                        "analysis for business insights",
                    },
                    {
                        "requirement": "preprocessing",
                        "evidence": "Preprocessed and cleaned large datasets",
                    },
                ],
                "gaps": [],
                "headline": "Computer Engineering student",
                # names a city the advert never claims
                "letter_opening": "I am a Master's student in Computer "
                "Engineering at the Northport University, "
                "applying for this position in Northport.",
                # three sentences of one shape, and an invented purpose clause
                "letter_body": [
                    "I assisted in database administration and report generation "
                    "using Oracle and SQL.",
                    "I conducted data visualization and statistical analysis to "
                    "provide business insights.",
                    "I preprocessed and cleaned large datasets to ensure "
                    "accuracy and consistency in our analyses.",
                    # In the BODY, not in why_company. why_company is dropped
                    # for other reasons on most postings, so putting it there
                    # left the ban untested: breaking it changed nothing.
                    "My work demonstrates a strong analytical mindset, making "
                    "me a suitable candidate for this role.",
                ],
                "why_company": "My data visualization and statistical analysis "
                "demonstrate a strong analytical mindset, making "
                "me a suitable candidate for this role.",
                "letter_closing": "I look forward to the possibility of "
                "discussing how my background can contribute "
                "to your team's success.",
                "screening_answers": [
                    {
                        "question": "Why remote / why Northport?",
                        "answer": "I am currently based in Northport, which "
                        "eliminates the need for relocation and allows me "
                        "to contribute immediately.",
                    },
                    {
                        "question": "Biggest relevant achievement:",
                        "answer": "My role as a Technical Consultant at Contoso Consulting Inc. "
                        "involved managing system administration on "
                        "ServiceNow and developing JavaScript solutions "
                        "for automation and problem-solving, which are "
                        "key responsibilities in this position.",
                    },
                    # A false claim about the posting that names NO tool, so the
                    # irrelevant-tool check cannot mask it. With both in one
                    # answer, breaking the role-claim check changed nothing and
                    # it was never actually exercised.
                    {
                        "question": "What are you looking for in your next role?",
                        "answer": "I conducted data visualization and statistical "
                        "analysis for business insights, which are the "
                        "core requirements of this position.",
                    },
                ],
            }
        )

    def inferrer(prompt, system="", max_tokens=1600, json_mode=True, temperature=None):
        """Reads qualities off the record that the record does not state.

        Its ONLY fault, so the trait ban is the only thing that can stop it.
        """
        if "fact-check" in (system or "").lower() or "unsupported" in prompt:
            return json.dumps({"unsupported": []})
        if not json_mode:
            return (
                "My background in software development and data "
                "analytics suggests strong collaboration and "
                "communication skills, which are essential for the work "
                "described in your advertisement."
            )
        return json.dumps(
            {
                "requirements": ["data analysis"],
                "resume_bullet_ids": [1, 2],
                "matched": [
                    {
                        "requirement": "data analysis",
                        "evidence": "Conducted data visualization and statistical "
                        "analysis for business insights",
                    },
                    {
                        "requirement": "preprocessing",
                        "evidence": "Preprocessed and cleaned large datasets",
                    },
                ],
                "gaps": [],
                "headline": "Computer Engineering student",
                "letter_opening": "I am a Computer Engineering master's student "
                "applying for this role.",
                "letter_body": [],
                "letter_closing": "I would be glad to discuss it.",
                "screening_answers": [],
            }
        )

    return [
        ("cooperative", good),
        ("lazy", lazy),
        ("italian", italian),
        ("evasive", evasive),
        ("vain", vain),
        ("inferrer", inferrer),
        ("no matches", empty_matched),
        ("paraphraser", paraphraser),
        ("inventor", inventor),
        ("json wrapper", json_wrapper),
        ("unreachable", broken),
    ]


def letter_of(draft):
    return " ".join(rendering.letter_paragraphs(draft)).strip()


def smoketest(verbose=True, facts_text=None):
    """Full pipeline over invented postings. Returns a list of failures.
    Reads your facts.md unless given another (the selftest gives its frozen
    copy, so it tests the code and passes the same on any machine)."""
    if facts_text is None:
        facts_text = open(os.path.join(paths.HERE, "facts.md"), encoding="utf-8").read()
    facts_text = factbase.strip_todos(facts_text)
    sections = factbase.parse_facts(facts_text)
    permitted = prose._stems(" ".join(factbase.all_fact_strings(sections)))
    saved, failures, rows = llm.call_model, [], []

    try:
        for mname, model in _smoke_models(facts_text, sections):
            for job in SMOKE_JOBS:
                llm.call_model = model
                try:
                    d = drafting.draft_for_job(dict(job), facts_text, sections, verify=False)
                except llm.ModelError:
                    # A dead model must fail loudly. Quietly shipping plain
                    # letters while Ollama is off is the worse outcome: you
                    # would never know why they got worse.
                    if mname == "unreachable":
                        rows.append((mname, job["title"], 0, 0))
                        continue
                    failures.append(f"{mname}/{job['title']}: model error")
                    continue
                except Exception as exc:
                    failures.append(f"{mname}/{job['title']}: raised {exc!r}")
                    continue
                # With every screening question composed, a draft needs no
                # model at all, so a dead one may return a draft - and it
                # must be as good as any other, which the checks below test.
                letter = letter_of(d)
                words = len(letter.split())
                body = " ".join(d.get("letter_body") or []).strip()
                fit = (d.get("fit") or "").strip()
                bad = []

                # the letter has to BE a letter
                if not body and not (d.get("_composed") and not d.get("_cited")):
                    bad.append("no body paragraph")
                if not fit and not d.get("_composed"):
                    bad.append("no fit paragraph")
                # A flat word count is the wrong bar, and I nearly padded a
                # letter to clear it. For an Italian help-desk stage advert
                # the user's honest overlap is one support bullet and one teamwork
                # bullet; the truthful letter is about 60 words, and the only
                # way to make it 80 is to put something in it that is not
                # the user's. So: a low absolute floor to catch actual collapse,
                # plus the structural property that was really being tested -
                # that the letter cites as much evidence as it honestly can.
                if words < 45:
                    bad.append(f"only {words} words")
                cited = d.get("_matched_used") or []
                scoring = [
                    b
                    for b in evidence_lines.candidate_bullets(sections)
                    if vocabulary.rank_score(b, job) > 0
                ]
                if d.get("_composed"):
                    # Composed letters cite what is in the job's field, not
                    # what shares words with it. Nothing outside the field,
                    # and something when the user has work in it.
                    jf = composer.job_fields(job)
                    in_field = [
                        b
                        for b in evidence_lines.candidate_bullets(sections)
                        if composer.line_fields(b) & jf
                    ]
                    for c in cited:
                        if (
                            jf
                            and not (composer.line_fields(c["evidence"]) & jf)
                            and not any(
                                work_record._tool_in(t, c["evidence"])
                                for t in work_record.posting_tools(job, sections)
                            )
                            and not set(
                                t.lower()
                                for e in work_record.record_entries(sections)
                                if c["evidence"] in e["bullets"]
                                for t in e["tools"]
                            )
                            & {t.lower() for t in work_record.posting_tools(job, sections)}
                        ):
                            bad.append(f"cited outside the job's field: {c['evidence'][:34]}")
                    if in_field and not cited:
                        bad.append("cited nothing though he has work in its field")
                    scoring = []
                if len(scoring) >= 2 and len(cited) < 2:
                    bad.append(f"cited {len(cited)} bullet(s) with {len(scoring)} that score")
                if not d.get("resume_bullets"):
                    bad.append("no resume bullets")

                # ...and it has to be safe to send unread
                if phrasing.has_banned_phrase(letter):
                    bad.append("banned: " + ", ".join(phrasing.has_banned_phrase(letter)))
                if "{" in letter or "}" in letter or '":' in letter:
                    bad.append("JSON leaked into the letter")
                if phrasing._PLACEHOLDER.search(letter):
                    bad.append("placeholder text in the letter")
                for sentence in phrasing._SENTENCE.split(letter):
                    if sentence.strip() and prose.is_fragment(sentence):
                        bad.append(f"fragment: {sentence.strip()[:40]}")
                        break

                # ...and it has to use the most relevant thing the user has.
                # A letter for "AI & Data Innovator" went out without the
                # data analysis and visualisation bullet in it, because the
                # model chose the evidence and chose badly. The best-matching
                # bullet for the posting has to show up somewhere.
                best = (
                    []
                    if d.get("_composed")
                    else vocabulary.rank_by_overlap(
                        evidence_lines.candidate_bullets(sections), job, limit=1
                    )
                )
                if best:
                    key = [
                        w
                        for w in evidence_lines._content_words(best[0])
                        if len(w) > 4 and w not in prose._LETTER_FILLER
                    ][:3]
                    said = prose._stems(letter)
                    if key and not any(prose._stem(w) in said for w in key):
                        bad.append(f"left out its best evidence: {best[0][:34]}")

                # ...and it must never disown what the user can actually do.
                # "Although I do not have explicit experience in data analysis
                # and visualization" went out over a facts file that says the user
                # conducted exactly that.
                for sentence in phrasing._SENTENCE.split(letter):
                    if d.get("_composed") and composer.from_his_line(sentence, sections):
                        continue  # the user's CV's own words: "no server"
                    if fit_paragraph.denies_own_record(sentence, permitted):
                        bad.append(f"denies his own record: {sentence.strip()[:40]}")
                        break

                # ...and it must not give ground it does not need to give.
                # Sometimes the user IS the person they asked for, and conceding a
                # gap that is not there argues the user out of the job.
                if job["uid"] == "s7":
                    if fit_paragraph._DENIAL.search(letter):
                        bad.append("concedes a gap on a job he is qualified for")
                    if "closest thing" in letter:
                        bad.append("hedges on a job he is qualified for")
                # ...and it must not claim a job it does not reach. The
                # opposite error: "the python work is the core of what
                # Cybersecurity Analyst asks for" over a record with none.
                if job["uid"] == "s3" and "core of what" in letter:
                    bad.append("claims to be the core fit for a job it is not")

                # ...and the argument must not just be the body again. Handed
                # the same evidence twice, a model writes it out twice.
                body_words = prose._stems(" ".join(d.get("letter_body") or []))
                fit_words = [
                    w
                    for w in evidence_lines._content_words(fit)
                    if len(w) > 3 and w not in prose._LETTER_FILLER
                ]
                if (
                    fit_words
                    and sum(1 for w in fit_words if prose._stem(w) in body_words) / len(fit_words)
                    > 0.8
                ):
                    bad.append("the fit paragraph restates the body")

                # ...and it must not name a city the advert never claims.
                # Jooble fills location with the region YOU searched, so a
                # global EY role and a Dublin one both arrived as "Northport"
                # and the letter said "in Northport" to both.
                # Only a CLAIM, not any mention. "I am a master's student
                # in Northport" is true and about the user; "the role at EY in
                # Northport" and "no relocation needed" are claims about the
                # job. The first version of this check flagged all three.
                if not letter_body.job_is_local(job):
                    if letter_body._PLACES_CLAIM.search(letter):
                        bad.append("places the job locally on an advert that never says so")
                    for qa in d.get("screening_answers") or []:
                        if letter_body._RELOCATION_CLAIM.search(qa.get("answer", "")):
                            bad.append("screening answer claims locality")
                            break

                # ...and no sentence may invent a consequence or a purpose.
                for sentence in phrasing._SENTENCE.split(letter):
                    if d.get("_composed") and composer.from_his_line(sentence, sections):
                        continue  # "..., ensuring seamless operations" is the user's
                    if fit_paragraph.invents_causation(sentence, sections):
                        bad.append("invented consequence: " + sentence.strip()[:40])
                        break

                # ...and a screening answer must not misdescribe the job it
                # is answering. "ServiceNow and JavaScript ... which are key
                # responsibilities in this position" - a false statement
                # about the employer's own role, made to the employer.
                jw_probe = prose._stems(
                    " ".join([job.get("title", ""), (job.get("description") or "")[:4000]])
                )
                for qa in d.get("screening_answers") or []:
                    if qa.get("_composed"):
                        continue  # built from the user's lines under the letter's rules
                    ans = qa.get("answer", "")
                    if not fit_paragraph._requirement_backed(ans, jw_probe):
                        bad.append("screening answer misdescribes the role")
                        break
                    if fit_paragraph.irrelevant_tool(ans, sections, jw_probe, ()):
                        bad.append("screening answer drags in an unrelated tool")
                        break

                # ...and it must not treat a staffing agency as the employer.
                if letter_body.is_agency(job.get("company", "")):
                    low = letter.lower()
                    name = job["company"].lower()
                    for prep in ("at ", "with ", "for "):
                        if prep + name in low:
                            bad.append("places the role at the staffing agency")
                            break

                # ...and it must not answer a technical posting with soft
                # skills alone when the record has technical work in it.
                if job["uid"] == "s8":
                    body_only = " ".join(d.get("letter_body") or [])
                    sentences = [x for x in phrasing._SENTENCE.split(body_only) if x.strip()]
                    if sentences and all(prose.soft_skill_only(x) for x in sentences):
                        bad.append("a Python job answered with soft skills only")

                # ...and it has to be in ONE language. The user's CV and the user's record
                # are in English; a letter that is Italian at the top, English
                # in the middle and Italian again at the bottom is unsendable,
                # and every guard in this file is English-only, so on an
                # Italian ad nothing was being checked at all.
                if fit_paragraph.not_english(letter):
                    bad.append("the letter is not in English")

                # ...and it must not misdescribe where the user's experience lies.
                # "Although my experience is primarily in JavaScript" — it is
                # not; JavaScript is one old line in a record that is mostly
                # AI and machine learning.
                mis = fit_paragraph.mischaracterises(letter, sections)
                if mis:
                    bad.append(f"misdescribes his record: {mis}")

                # ...and both renderers must produce the SAME letter. The
                # markdown writer assembled its own paragraph list and lost
                # the fit paragraph, so the PDF argued the case and the .md
                # did not.
                shared = " ".join(rendering.letter_paragraphs(d)).split()
                if len(shared) != len(letter.split()):
                    bad.append(f"renderers disagree: {len(shared)} vs {len(letter.split())} words")

                # ...and nothing in it may be invented
                allowed = permitted | prose._stems(job["title"] + " " + job["description"])
                for sentence in phrasing._SENTENCE.split(letter):
                    if not fit_paragraph.is_history_claim(sentence):
                        continue
                    w = [
                        x
                        for x in evidence_lines._content_words(sentence)
                        if len(x) > 3 and x not in prose._LETTER_FILLER
                    ]
                    if w and sum(1 for x in w if prose._stem(x) in allowed) / len(w) < 0.6:
                        bad.append(f"unsupported: {sentence.strip()[:40]}")
                        break

                rows.append((mname, job["title"], words, len(bad)))
                for problem in bad:
                    failures.append(f"{mname}/{job['title']}: {problem}")
    finally:
        llm.call_model = saved

    # So the summary line can count what actually ran instead of quoting a
    # number somebody typed in once.
    smoketest.letters = len(rows)
    smoketest.models = len(_smoke_models(facts_text, sections))

    if verbose:
        print(
            f"\n{len(rows)} letters drafted "
            f"({len(_smoke_models(facts_text, sections))} models "
            f"x {len(SMOKE_JOBS)} postings)\n"
        )
        worst = {}
        for mname, title, words, nbad in rows:
            worst.setdefault(mname, []).append((words, nbad))
        for mname, data in worst.items():
            avg = sum(w for w, _ in data) // max(1, len(data))
            bad = sum(n for _, n in data)
            flag = "ok " if not bad else "FAIL"
            print(f"  {flag}  {mname:<14} {avg:>4} words avg   {bad} problems")
        if failures:
            print(f"\n{len(failures)} problems:")
            for f in failures[:25]:
                print("   -", f)
            if len(failures) > 25:
                print(f"   ... and {len(failures) - 25} more")
        else:
            print("\nEvery letter has a body, no invented claims and nothing unsendable.")
    return failures


# The twelve letters of 4 December 2026, drafted by the build that was
# current that night (f1bfe3ac). Every BAD line below went out in a real
# letter. Kept here as data so the self-test replays them on every run.
_DJ = lambda uid, title, company, loc, desc: {
    "uid": uid,
    "title": title,
    "company": company,
    "location": loc,
    "tags": "remote",
    "source": "test",
    "posted_at": "",
    "salary": "",
    "url": f"https://x/{uid}",
    "description": desc,
}


DEC4_JOBS = {
    "head": _DJ(
        "t1",
        "Head of AI Native Operations",
        "basewell",
        "Remote",
        "Basewell is hiring a Head of AI Native Operations to lead AI-native operations: automate internal "
        "workflows with LLM agents, build internal tooling, own operational processes and collaborate across "
        "teams. Python and automation experience.",
    ),
    "v7": _DJ(
        "t2",
        "AI Solution Architect (m/w/d)",
        "vectorsix GmbH",
        "Remote",
        "Design AI solutions and the overall AI solution architecture for enterprise environments on "
        "Microsoft Azure: Azure Machine Learning, Azure OpenAI Service, cloud-based ML solutions on platforms "
        "like Microsoft Azure, precision healthcare projects. Python, machine learning, model evaluation.",
    ),
    "finops": _DJ(
        "t3",
        "FinOps Data Engineer",
        "basewell",
        "Remote",
        "Basewell FinOps: dbt, SQL, data modeling, statistical forecasting, anomaly detection, automation "
        "using Python, Terraform and Lambda. Hands-on engineering: find and ship savings across AWS and GCP.",
    ),
    "satsr": _DJ(
        "t4",
        "Senior Data Analyst - Product",
        "paywise",
        "Milan, Italy",
        "Paywise's mission is to empower users through finance. Strong SQL and Python skills, experience "
        "with A/B tests; drive product decisions and experimentation in a fast-moving environment.",
    ),
    "satae": _DJ(
        "t5",
        "Analytics Engineer",
        "paywise",
        "Milan, Italy",
        "Paywise analytics: end-to-end data products, cross-functional alignment, Python and SQL, dbt.",
    ),
    "risesql": _DJ(
        "t6",
        "AI Training Specialist - SQL Data Expert",
        "Summit Data Labs",
        "Remote",
        "SQL data expert. Experience in data visualization tools (specific tool). High-quality data "
        "annotation and validation for AI training.",
    ),
    "printwise": _DJ(
        "t7",
        "Data Analyst",
        "Printwise",
        "Remote",
        "2 to 4 years of professional experience in data analysis. SQL, Python, data models for strategic "
        "decisions. Work with both Printify and Printwise.",
    ),
    "risets": _DJ(
        "t8",
        "AI Training Specialist - Python/Typescript Engineer",
        "Summit Data Labs",
        "Remote",
        "Python and Typescript engineers. Familiarity with data visualization tools and techniques. AI model "
        "training and evaluation.",
    ),
    "gp": _DJ(
        "t9",
        "Vulnerability Management Engineer (ServiceNow) - Mid-Atlantic region (Remote)",
        "wardlinesecurity",
        "Remote",
        "Wardline Security: ServiceNow Security Operations engineering, vulnerability response, automated "
        "vulnerability lifecycle workflows and security tool integrations, JavaScript.",
    ),
    "solaro": _DJ(
        "t10",
        "Revenue Operations Analyst",
        "solaro",
        "Remote",
        "Solaro renewable energy. Manage product margins, P&L and financial logics; advanced Excel skills in "
        "building models and simulations; drive commercial decisions autonomously.",
    ),
    "cansus": _DJ(
        "t11",
        "Software Engineer, Sustaining Engineering",
        "keystone",
        "Remote",
        "Keystone Linux sustaining engineering: Linux debugging, network infrastructure, Python and C, "
        "remote collaboration across time zones.",
    ),
    "canjr": _DJ(
        "t12",
        "Junior Linux Software Engineer",
        "keystone",
        "Remote",
        "Keystone: development and packaging of open source software for Linux. Python, Debian packaging, Linux.",
    ),
}


DEC4_BAD = [
    (
        "v7",
        "body",
        "I collected and processed real-world sensor data to support model development. This work highlighted the importance of cloud platforms like Microsoft Azure in developing effective AI solutions, particularly in Azure Machine Learning and Azure OpenAI Service, for precision healthcare.",
        "microsoft azure in developing",
    ),
    (
        "finops",
        "body",
        "I led preprocessing and model evaluation to improve prediction accuracy. I collected and processed real-world sensor data to support model development. This work helped improve the accuracy of our predictive models. I preprocessed and cleaned large datasets.",
        "helped improve the accuracy",
    ),
    (
        "finops",
        "fit",
        "My skills in dbt, SQL, data modeling, statistical forecasting, anomaly detection, and automation using Python, Terraform, and Lambda make me well-prepared for the technical demands of the position.",
        "terraform",
    ),
    (
        "satsr",
        "fit",
        "My work on ML-based sensor design and A/B testing, particularly with Oracle and SQL, directly supports the need for strong SQL and Python skills, as well as experience with A/B tests.",
        "a/b testing",
    ),
    (
        "risets",
        "body",
        "I led the preprocessing and model evaluation to improve prediction accuracy. I conducted data visualization and statistical analysis to provide business insights. This experience honed my skills in Python and Typescript, preparing me well for roles in AI model training and evaluation.",
        "typescript, preparing",
    ),
    (
        "solaro",
        "body",
        "I collected and processed real-world sensor data to support model development. I led the preprocessing and model evaluation to improve prediction accuracy, enhancing the model's performance by 15%.",
        "15%",
    ),
    (
        "solaro",
        "fit",
        "My experience in leading preprocessing and model evaluation enhances my ability to manage product margins, P&L, and financial logics, while my advanced Excel skills in building models and simulations make me capable of driving commercial decisions autonomously.",
        "advanced excel",
    ),
    (
        "canjr",
        "body",
        "I led the preprocessing and model evaluation processes. By collecting and processing real-world sensor data, I supported the development of more reliable models. I also applied sentiment, emotion, and stance analysis using pre-trained Spanish models and lexicon-based methods.",
        "more reliable models",
    ),
    (
        "canjr",
        "fit",
        "I have also applied advanced analytical techniques, such as sentiment and emotion analysis, which will contribute effectively to data analysis and visualization tasks.",
        "advanced analytical",
    ),
    (
        "v7",
        "fit",
        "However, my background does not include cloud-based ML solutions on platforms like Microsoft Azure, which is a key requirement for this role. Despite this, my focus on model evaluation and accuracy can contribute to the overall AI solution architecture.",
        "overall ai solution architecture",
    ),
    (
        "cansus",
        "opening",
        "I am a Master's student in Computer Engineering at Northport University, applying for the Software Engineer, Sustaining Engineering role. My experience as a Technical Consultant and Data Analyst Intern has equipped me with the technical skills and remote collaboration experience needed for this position.",
        "needed for this position",
    ),
    (
        "satsr",
        "answer",
        "I am currently enrolled in a Master's program at Northport University and am open to remote work, making Northport a convenient location for this role.",
        "convenient location",
    ),
    (
        "satsr",
        "answer",
        "My role as a Research Assistant at Eastbridge Institute of Technology involved designing and testing an ML-based sensor for non-invasive soil moisture monitoring, which required extensive data preprocessing and model evaluation.",
        "involved designing and testing",
    ),
    (
        "printwise",
        "answer",
        "I am particularly interested in this role because of the unique opportunity to work with both Printify and Printwise, two pioneering companies in the print-on-demand industry.",
        "pioneering",
    ),
    (
        "finops",
        "answer",
        "My biggest relevant achievement is leading the preprocessing and model evaluation of an ML-based sensor for non-invasive soil moisture monitoring, which required extensive data analysis and statistical methods.",
        "extensive data analysis",
    ),
]


DEC4_GOOD = [  # honest sentences that must survive
    (
        "satae",
        "body",
        "I assisted in database administration and report generation using Oracle and SQL. I conducted data visualization and statistical analysis to derive business insights. I led preprocessing and model evaluation to improve prediction accuracy.",
        "i led preprocessing and model evaluation to improve prediction accuracy",
    ),
    (
        "satsr",
        "answer",
        "I am looking for a role that allows me to apply my skills in data analytics and AI to drive product decisions and experimentation, particularly in the financial sector.",
        "skills in data analytics and ai",
    ),
    (
        "risesql",
        "answer",
        "I am looking for a role that allows me to continue developing my skills in AI and data science, and where I can contribute to the advancement of the field through high-quality data annotation and validation.",
        "data annotation and validation",
    ),
]
