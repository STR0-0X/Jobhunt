"""Opening, closing and body paragraphs; location claims."""

import re

from jobhunt.letters import fit_paragraph, llm, prompts, prose, vocabulary


def article(phrase):
    """a / an. "a M.Sc." is wrong: the letter M is said "em"."""
    first = (phrase or "").lstrip().split(" ")[0]
    if not first:
        return "a"
    if first[0].isupper() and (len(first) < 3 or first[1] in ".ABCDEFGHIJKLMNOPQRSTUVWXYZ"):
        return "an" if first[0].upper() in "AEFHILMNORSX" else "a"
    return "an" if first[0].lower() in "aeiou" else "a"


# Italy's job market runs through staffing agencies, and Jooble reports the
# agency in the company field. "Applying for the Programmatore Python role at
# MAW filiale di Northport" is wrong — the role is at an unnamed client, posted
# THROUGH MAW — and it tells the reader the applicant did not understand the
# ad. The employer's real name is usually not in the posting at all.
_AGENCY_NAMES = {
    "adecco",
    "randstad",
    "gi group",
    "gigroup",
    "manpower",
    "manpowergroup",
    "synergie",
    "umana",
    "openjobmetis",
    "articolo1",
    "etjca",
    "tempor",
    "lavoropiu",
    "maw",
    "archimede",
    "orienta",
    "generazione vincente",
    "kelly services",
    "hays",
    "michael page",
    "page personnel",
    "experis",
    "in job",
    "job italia",
    "quanta",
    "start people",
    "trenkwalder",
    "obiettivo lavoro",
    "adhr",
    "nexus",
    "eurointerim",
    "ali spa",
    "wyser",
    "hunters group",
    "antal",
    "gruppo scai",
    "risorse spa",
    "temporary",
}


_AGENCY_MARKERS = re.compile(
    r"\b(?:filiale(?:\s+di)?|agenzia\s+per\s+il\s+lavoro|agenzia|"
    r"somministrazione|ricerca\s+e\s+selezione|per\s+conto\s+di|"
    r"divisione|staffing|recruit(?:ment|ing)?|interim|talent\s+acquisition)\b",
    re.I,
)


def is_agency(company):
    name = " ".join(str(company or "").lower().split())
    if not name:
        return False
    if _AGENCY_MARKERS.search(name):
        return True
    return any(a in name for a in _AGENCY_NAMES)


def plain_opening(job, sections, ident=None):
    """A first line, when the model's was empty or got rejected.

    Letters were starting mid-stride on "I conducted data visualization...",
    with no statement of who is writing or what they are applying for.
    """
    ident = ident or {}
    who = (ident.get("credential") or ident.get("headline_tag") or "").strip()
    if not who:
        edu = (sections.get("education") or {}).get("groups") or {}
        who = next((k.split("—")[0].strip() for k in edu), "")
    where = (job.get("location") or "").strip()
    title = (job.get("title") or "the role").strip()
    company = (job.get("company") or "").strip()
    # An agency advertises a role; it does not employ for it.
    at = (
        (f" advertised through {company}" if is_agency(company) else f" at {company}")
        if company
        else ""
    )
    # "advertised through MAW filiale di Northport in Northport" — the city is
    # already in the agency's own name.
    # ...and not at all when the ad names another country. Jooble fills the
    # location field with the region YOU searched, so this produced "the
    # Junior Data Analyst role at Hale & Barrow - Ireland in Northport."
    # Same test as the relocation sentence, not a weaker copy of it.
    here = (
        f" in {where}"
        if where and where.lower() not in company.lower() and job_is_local(job)
        else ""
    )
    if who:
        # "M.Sc. Computer Engineering candidate, Northport University" reads
        # as a comma splice in a sentence; the institution wants "at".
        bits = [b.strip() for b in who.split(",") if b.strip()]
        if len(bits) > 1:
            who = bits[0] + " at " + ", ".join(bits[1:])
        return (
            f"I am {article(who)} {prose._decapitalise(who)}, applying for the "
            f"{title} role{at}{here}."
        )
    return f"I am applying for the {title} role{at}{here}."


def plain_closing(job, ident=None):
    """The last paragraph when the model did not supply a usable one.

    This used to be a single short line, which read as a letter breaking off
    rather than ending. The one thing worth adding is already in the facts
    file and matters to an employer reading from Northport: the user is here, so
    there is nothing to arrange. It is only added when the posting is
    actually in the user's area, and only when the facts file says so.
    """
    company = (job.get("company") or "").strip()
    if not company or is_agency(company):
        # Nothing is known about the actual employer, so do not invent a
        # relationship with the agency that posted the ad.
        line = "I would be glad to talk it through."
    else:
        line = f"I would be glad to talk it through with the team at {company}."

    here = already_local(job, ident)
    return (here + " " + line) if here else line


# Towns within commuting distance of Northport, which is what "no relocation"
# has to mean before the sentence is allowed to claim it.
_LOCAL_PLACES = (
    "northport",
    "nprt",
    "harlow",
    "dunmore",
    "kelby",
    "ashford",
    "selby",
    "arden",
    "oakley",
)


# Jooble sets a posting's location to the REGION YOU SEARCHED, not to where
# the job is. So a Junior Data Analyst role at "Hale & Barrow - Ireland"
# arrived with location "Northport", and the letter told them "I live in
# Northport, so there is no relocation to arrange." Worse, the screening answer
# said the same thing. The location field alone cannot carry this claim.
_COUNTRIES = """
ireland irlanda uk united kingdom regno unito england scotland wales
germany germania deutschland france francia spain spagna portugal portogallo
netherlands olanda paesi bassi belgium belgio austria osterreich switzerland
svizzera poland polonia romania romania czech cechia slovakia slovacchia
hungary ungheria croatia croazia slovenia slovenia greece grecia sweden
svezia norway norvegia denmark danimarca finland finlandia estonia latvia
lithuania bulgaria serbia albania turkey turchia usa united states
canada mexico brazil india china japan australia singapore dubai
emirates qatar israel egypt morocco tunisia south africa
"""


_COUNTRY_WORDS = frozenset(_COUNTRIES.split())


def foreign_posting(job):
    """A country named in the ad that is not Italy.

    Checked on the company, title, tags and description - never on the
    location field, which is the one field Jooble fills with your own search
    region rather than the employer's address.
    """
    text = " ".join(
        [
            job.get("company") or "",
            job.get("title") or "",
            job.get("tags") or "",
            (job.get("description") or "")[:2000],
        ]
    ).lower()
    for word in re.findall(r"[a-z]{3,}", text):
        if word in _COUNTRY_WORDS:
            return word
    return ""


# A claim that the JOB is here, as against a true remark about where the user
# lives. "I am a Computer Engineering master's student in Northport" is fine;
# "the Junior Data Analyst role at EY in Northport" is not. The first version
# of this check flagged both, because it looked for any mention of the city.
_PLACE_ALT = "|".join(_LOCAL_PLACES)


_PLACES_CLAIM = re.compile(
    r"\b(?:role|position|job|opportunity|vacancy|posizione|ruolo)\b"
    r"[^.]{0,60}?\bin\s+(?:" + _PLACE_ALT + r")\b|"
    r"\b(?:based|located|situated|sede)\b[^.]{0,30}?\bin\s+(?:" + _PLACE_ALT + r")\b",
    re.I,
)


_RELOCATION_CLAIM = re.compile(
    r"relocat|no need to move|already (?:in|liv|based)|currently based in|"
    r"eliminates the need",
    re.I,
)


def already_local(job, ident=None):
    """ "I am already in Northport" — only where both halves are true.

    A remote posting gets nothing: being in Northport is not an argument for a
    remote role, and saying it anyway is the kind of filler that made these
    letters read like a template.
    """
    home = ((ident or {}).get("city") or "").strip()
    if not home:
        return ""
    where = (job.get("location") or "").lower()
    if not where or "remote" in where:
        return ""
    if home.lower() not in _LOCAL_PLACES:
        return ""
    if not any(p in where for p in _LOCAL_PLACES):
        return ""
    if not job_is_local(job):
        return ""
    return f"I live in {home}, so there is no relocation to arrange."


def job_is_local(job):
    """Does the ad itself put this job in the user's area?

    One test, used by every sentence that names a city. It existed inside
    already_local while plain_opening kept its own weaker version, so a
    "Junior Data Analyst - AI & Data Consulting (Hybrid, Global)" role at EY
    produced no relocation sentence - correctly - and an opening that said
    "the role at EY in Northport" anyway. Two code paths, one of them fixed, is
    the bug this project keeps making.
    """
    where = (job.get("location") or "").lower()
    if not where or "remote" in where:
        return False
    if not any(p in where for p in _LOCAL_PLACES):
        return False
    # Another country named anywhere in the ad's own text beats the location
    # field, which is Jooble's echo of your search region.
    if foreign_posting(job):
        return False
    # And the ad has to put itself here. A posting that never mentions the
    # area, carrying a location field Jooble filled in from your search, is
    # not evidence that the job is local. Losing a true sentence costs
    # nothing; asserting a false one costs the application.
    own_text = " ".join(
        [
            job.get("company") or "",
            job.get("title") or "",
            job.get("tags") or "",
            (job.get("description") or "")[:2000],
        ]
    ).lower()
    return any(p in own_text for p in _LOCAL_PLACES)


def attributed_body(pairs, sections, limit=3):
    """Rebuild the body grouped by where the work happened.

    Two things at once. It breaks the "I did X. I did Y. I did Z." rhythm
    that made the letters read as a CV with subjects bolted on, and it tells
    the reader which job each piece of work was, which the bullets alone
    never say.

    Nothing new is claimed: the role and employer come from the ### heading
    in facts.md that the bullet already sits under.
    """
    order, grouped, origin = [], {}, {}
    for p in pairs[:limit]:
        ev = str(p.get("evidence") or "").strip()
        if not ev:
            continue
        head, where = vocabulary.bullet_entry_section(ev, sections)
        if head not in grouped:
            order.append(head)
            grouped[head] = []
            origin[head] = where
        if ev not in grouped[head]:
            grouped[head].append(ev)

    out = []
    for i, head in enumerate(order):
        items = [prose.first_person(e).rstrip(".") for e in grouped[head]]
        items = [re.sub(r"^I\s+", "", x) for x in items]
        # ", and" for two as well as for three. A bare "and" between two
        # long clauses reads as one run-on, and it also left the causation
        # check no boundary to cut the sentence at.
        joined = (
            items[0]
            if len(items) == 1
            else ", and ".join([", ".join(items[:-1]), items[-1]])
            if len(items) > 2
            else ", and ".join(items)
        )
        role, company = vocabulary.entry_role_company(head)
        where = origin.get(head, "")
        lead_in = ""
        if where == "experience" and role and company:
            # "Separately", not "Earlier". The user's roles overlap in the record
            # (EIT ran 01/2023-02/2024, Northwind 07/2023-09/2023), so an
            # ordering word would be a claim the dates do not support.
            lead_in = (
                f"As {vocabulary._article(role)} {role} at {company} I"
                if i == 0
                else f"Separately, as {vocabulary._article(role)} {role} at {company}, I"
            )
        elif where == "publications" and company:
            # The heading is a paper and a journal, so it is introduced as
            # one. The paper's title is not repeated: it is long, and the
            # work is the point.
            lead_in = (
                f"In work published in {company} I"
                if i == 0
                else f"Separately, in work published in {company}, I"
            )
        elif where == "projects" and role:
            lead_in = (
                f"On {vocabulary._article(role)} {role} project I"
                if i == 0
                else f"Separately, on {vocabulary._article(role)} {role} project, I"
            )
        if lead_in:
            out.append(f"{lead_in} {joined}.")
        else:
            out.append(f"I {joined}." if i == 0 else f"Alongside that, I {joined}.")
    return " ".join(out)


def plain_body(pairs):
    """The user's record as prose, with no model involved at all.

    Written as sentences that vary how they open. Three in a row beginning
    "I ..." is a list wearing a paragraph's clothes, which is what this used
    to produce.
    """
    lines, repaired = [], []
    for p in pairs:
        line = prose.first_person(p["evidence"].rstrip("."))
        # Not every line of a facts file is a sentence. A profile summary is
        # a description; give it a subject or leave it out when there is
        # something better.
        if prose.is_fragment(line + "."):
            fixed = "I am a " + prose._decapitalise(p["evidence"].rstrip("."))
            if not prose.is_fragment(fixed + "."):
                repaired.append(fixed)
            continue
        lines.append(line)
    lines = lines or repaired
    if not lines:
        return ""
    # Fold the second clause into the first sentence rather than starting a
    # new "I" sentence; lead the third with a connective.
    out = [lines[0]]
    if len(lines) > 1:
        tail = lines[1]
        # Strip the subject only. Stripping "am" as well turned "I am
        # experienced working remotely" into "and experienced working
        # remotely" — the adjective read as a past-tense verb again, which is
        # the exact bug first_person exists to prevent.
        out[0] += ", and " + prose._decapitalise(re.sub(r"^I\s+", "", tail))
    out[0] += "."
    for extra in lines[2:]:
        out.append("Alongside that, " + prose._decapitalise(re.sub(r"^I\s+", "I ", extra)) + ".")
    return " ".join(out)


def build_letter_body(job, draft, sections, caller=None):
    """Returns (paragraphs, how) where how is 'matched', 'model' or 'plain'."""
    caller = caller or llm.call_model
    pairs = prose.evidence_pairs(job, draft, sections)
    draft["_matched_used"] = pairs

    chosen = pairs[:3]
    # ONE paragraph, not one per point. Three single-sentence paragraphs is a
    # list wearing a letter's clothes, and that is what it read like.
    facts_allowed = prose.permitted_words(sections, *[p["evidence"] for p in chosen])
    job_allowed = prose._stems(
        " ".join([job.get("title", ""), (job.get("description") or "")[:4000]])
    )
    merged = fit_paragraph.best_of(
        caller,
        fit_paragraph.BODY_PROMPT.format(
            title=job.get("title", "the role") or "the role",
            evidence="\n".join(f"- {p['evidence']}" for p in chosen),
        ),
        prompts.PROSE_SYSTEM,
        facts_allowed,
        want_words=100,
        clean=lambda raw: prose._paragraph_ok(
            raw, sections, facts_allowed, minimum=35, job_allowed=job_allowed
        ),
    )
    if merged and not vocabulary.monotonous(merged):
        return [merged], "matched"
    if merged:
        # The model wrote the record back as a list with subjects attached:
        # "I assisted in... I conducted... I preprocessed..." Nothing false
        # and nothing ungrammatical, but three sentences of one shape is what
        # made these letters feel uncanny to read. Rebuilding it grouped by
        # employer breaks the rhythm and adds where each piece of work was
        # done, which the bullets alone never say.
        rebuilt = attributed_body(chosen, sections)
        if rebuilt and not vocabulary.monotonous(rebuilt):
            return [rebuilt], "matched"
        return [merged], "matched"

    # The merged attempt failed every time. Fall back to one short paragraph
    # per point, written plainly — still true, still about this posting.
    paragraphs, from_model = [], 0
    for n, pair in enumerate(chosen):
        ending = prose._ENDINGS[2 if n == len(chosen) - 1 else n % 2].format(
            title=job.get("title", "the") or "the"
        )
        allowed = prose.permitted_words(sections, pair["evidence"])
        good = fit_paragraph.best_of(
            caller,
            prose.PARAGRAPH_PROMPT.format(
                requirement=pair["requirement"],
                evidence=pair["evidence"],
                title=job.get("title", "the") or "the",
                ending=ending,
            ),
            prompts.PROSE_SYSTEM,
            allowed,
            want_words=65,
            clean=lambda raw: prose._paragraph_ok(raw, sections, allowed, job_allowed=job_allowed),
        )
        from_model += 1 if good else 0
        # When these get joined into one paragraph, a template connective
        # ("On experience in cloud and digital transformation: ...") lands in
        # the middle of the model's prose and reads like a seam. Beside real
        # sentences, the plain version is just the fact, stated.
        paragraphs.append(good or (prose.first_person(pair["evidence"].rstrip(".")) + "."))

    if from_model:
        return [" ".join(paragraphs)], "matched"
    # Nothing the model wrote survived. The per-point connectives ("You ask
    # for X. The closest thing I have done is this:") were written for
    # separate paragraphs and read like a form when run together, so the
    # all-plain case states the record and lets the next paragraph argue.
    return [plain_body(chosen)], "plain"

    # Too little matched to build from. Keep whatever the model wrote, if it
    # survives the usual checks, rather than shipping a one-line letter.
    fallback = [
        p
        for p in ((prose._paragraph_ok(b, sections)) for b in (draft.get("letter_body") or []))
        if p
    ]
    if len(fallback) >= 2:
        return fallback, "model"
    return (paragraphs + fallback)[:3] or fallback, "plain"
