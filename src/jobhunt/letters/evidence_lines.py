"""Which lines of the user's record are evidence for a posting."""

import re

from jobhunt.letters import factbase, factcheck, prose, work_record

# ---------------------------------------------------------------- drafting


def slugify(text):
    text = re.sub(r"[^\w\s-]", "", (text or "").lower()).strip()
    return re.sub(r"[\s_-]+", "-", text)[:60] or "job"


_STOP = {
    "a",
    "an",
    "the",
    "and",
    "or",
    "of",
    "to",
    "in",
    "on",
    "for",
    "with",
    "at",
    "by",
    "from",
    "as",
    "that",
    "this",
    "it",
    "is",
    "was",
    "were",
    "be",
    "been",
    "i",
    "my",
    "we",
    "our",
}


def _content_words(text):
    words = re.findall(r"[a-z0-9$%+.&/-]+", (text or "").lower())
    out = []
    for w in words:
        # keep internal punctuation ("node.js", "60+", "$4m"), drop edge marks
        w = w.strip(".-/&")
        if w and w not in _STOP:
            out.append(w)
    return out


def match_fact(bullet, permitted):
    """Return the canonical fact this bullet came from, or None.

    Models truncate and re-punctuate even when told not to, so exact matching
    throws away good bullets. The rule that actually matters is that the bullet
    may not ADD anything: every content word in it must already appear in the
    source fact. A bullet that passes is snapped back to the fact's own wording,
    so what reaches the resume is always the text written in facts.md.
    """
    btokens = _content_words(bullet)
    if not btokens:
        return None
    best, best_score = None, 0.0
    for fact in permitted:
        ftokens = set(_content_words(fact))
        if not ftokens:
            continue
        if any(t not in ftokens for t in btokens):
            continue  # introduces new content ⇒ reject
        score = len(set(btokens)) / len(ftokens)
        if score > best_score:
            best, best_score = fact, score
    # must cover a real share of the fact, not just echo one word from it
    return best if best_score >= 0.5 else None


ACHIEVEMENT_SECTIONS = ("experience", "projects", "publications", "summary")


def candidate_bullets(sections):
    """The achievement-type facts a resume's experience section can draw on.

    Skills, languages and education are rendered verbatim elsewhere, so they
    are not offered here — otherwise the model fills the experience section
    with the word "Python".
    """
    out = []
    for key in ACHIEVEMENT_SECTIONS:
        sec = sections.get(key) or {}
        for b in sec.get("bullets", []):
            if b not in out:
                out.append(b)
        for _, bullets in (sec.get("groups") or {}).items():
            for b in bullets:
                if b not in out:
                    out.append(b)
    return out


# The user asked for this specifically: "I need you to point out that I took
# cybersecurity courses in my master program. Otherwise, my application seems
# very out of place in these jobs." Coursework is deliberately kept out of
# candidate_bullets, because a resume's experience section should not fill up
# with course names — but in a cover letter for a security posting it is the
# whole reason the application is not out of place, and a letter that
# concedes a weak fit without mentioning it is throwing away the one relevant
# thing the user has.
# Short subject names that are also ordinary words in another language.
# "ai" is Italian for "to the", so "supporto ai clienti" on a retail advert
# read as artificial intelligence and the letter announced that AI coursework
# was "the part of the degree this posting draws on". The scorer in
# jobhunt.py has carried guarded_terms for exactly this since the OVS advert
# scored +13 on "ai"; this file never got the same protection.
#
# A guarded term counts only on real evidence: the term capitalised in the
# posting (AI, ML, IT), or a corroborating word nearby.
_GUARDED_SUBJECTS = {
    "ai": (
        "artificial",
        "intelligen",
        "machine learning",
        "apprendimento",
        "deep learning",
        "neural",
        "data scien",
        "generative",
        "llm",
        "modelli",
        "pytorch",
        "tensorflow",
        "scikit",
        "ml",
        "computer vision",
        "nlp",
    ),
    "ml": (
        "machine learning",
        "apprendimento",
        "data scien",
        "artificial",
        "intelligen",
        "pytorch",
        "tensorflow",
        "scikit",
        "neural",
        "model training",
        "modelli",
    ),
    "it": ("informatic", "sistemi", "helpdesk", "infrastructur", "network", "software", "hardware"),
    "ir": ("information retrieval", "search engine"),
}


def _subject_supported(term, raw_text):
    """Is this short subject really named by the posting?"""
    key = term.strip().lower()
    if key not in _GUARDED_SUBJECTS:
        return True
    # Capitalised and standing alone: "AI & Data Consulting", "ML Engineer".
    # Italian "ai" is lowercase mid-sentence, and a capital at the start of a
    # sentence is not evidence, so require the letters to be upper case
    # without the word being the first thing in a sentence.
    for m in re.finditer(r"(?<![\w])" + re.escape(key) + r"(?![\w])", raw_text, re.I):
        token = raw_text[m.start() : m.end()]
        if token.isupper():
            before = raw_text[: m.start()].rstrip()
            if before and not before.endswith((".", "!", "?", "\n")):
                return True
            if not before:
                return True
    low = raw_text.lower()
    for c in _GUARDED_SUBJECTS[key]:
        # Word boundaries for the short ones. A plain substring test lets a
        # context term like "ml" match inside "html", which would corroborate
        # AI coursework off a front-end posting.
        if len(c) <= 4 and " " not in c:
            if re.search(r"(?<![\w])" + re.escape(c) + r"(?![\w])", low):
                return True
        elif c in low:
            return True
    return False


# "Cybersecurity" never meets an advert stem for stem: postings say
# "security", "threat modeling", "vulnerability response", "SIEM". But one
# "security" proves nothing - "security clearance", "Social Security",
# "data security awareness is a plus", a building's security guard. So the
# subject counts when the TITLE is a security job, or when the advert names
# at least two distinct security topics.
_SECURITY_SUBJECTS = {
    "cybersecurity",
    "cyber security",
    "cyber-security",
    "information security",
    "network security",
    "security",
}


_SECURITY_TITLE = re.compile(
    r"\b(?:cyber|infosec|soc|siem|vulnerabilit\w*|penetration|pentest\w*|"
    r"threat|malware|forensic\w*|(?:ai|application|appsec|cloud|data|"
    r"information|it|network|offensive|product|security)\s+security|"
    r"security\s+(?:engineer|analyst|architect|specialist|consultant|"
    r"operations|researcher|administrator|tester)|sicurezza\s+informatica)",
    re.I,
)


_SECURITY_TOPICS = (
    "cyber",
    "infosec",
    "information security",
    "network security",
    "application security",
    "cloud security",
    "ai security",
    "security operations",
    "security architecture",
    "security assessment",
    "vulnerab",
    "threat",
    "siem",
    "incident response",
    "penetration",
    "pentest",
    "malware",
    "intrusion",
    "firewall",
    "encryption",
    "cryptograph",
    "zero trust",
    "identity and access",
    "secure ",
    "sicurezza informatica",
    "minacce",
    "incidenti di sicurezza",
    "iso 27001",
    "nist",
    "owasp",
)


def _security_topics(text):
    """How many distinct security topics the text names, each at the start
    of a word: "nist" inside "administrators" is not NIST."""
    low = (text or "").lower() + " "
    return sum(1 for t in _SECURITY_TOPICS if re.search(r"(?<![a-z])" + re.escape(t), low))


def _security_job(job):
    """Is this posting actually about security work?"""
    title = job.get("title", "") or ""
    if _SECURITY_TITLE.search(title):
        return True
    low = (
        " ".join([title, job.get("tags", "") or "", (job.get("description") or "")[:3000]]).lower()
        + " "
    )
    return _security_topics(low) >= 2


def relevant_coursework(job, sections, limit=2):
    """Education lines whose subject the posting actually names."""
    sec = sections.get("education") or {}
    lines = list(sec.get("bullets") or [])
    for _, group in (sec.get("groups") or {}).items():
        lines += list(group)
    raw = " ".join(
        [job.get("title", ""), job.get("tags", "") or "", (job.get("description") or "")[:3000]]
    )
    wanted = prose._stems(raw)
    out = []
    for line in lines:
        low = str(line).lower()
        # Only lines that are actually about studying a subject. "EQF level 7"
        # and "Graduated with CGPA 3.40/4.00" match nothing worth saying.
        if not re.search(r"coursework|courses?|specialis|specializ|module", low):
            continue
        subject = re.sub(r"\s*(?:coursework|courses?|module)\s*", " ", str(line), flags=re.I)
        subject = re.sub(r"\s*as part of the degree\s*", "", subject, flags=re.I)
        subject = re.sub(r"\s+specialis\w*|\s+specializ\w*", "", subject, flags=re.I).strip(" .,")
        # Name only the part that matched.
        #
        # "AI and Robotics specialization" was being quoted WHOLE whenever
        # either half matched, so a Junior Data Analyst posting at an AI
        # consultancy was told "my master's includes AI and Robotics
        # coursework, which is the part of the degree this posting draws on".
        # Robotics is not the part of the degree a data analyst job draws on,
        # and claiming it is tells the reader the letter was not written for
        # them. One sentence meant to show the application is not out of
        # place did the exact opposite.
        parts = [p.strip(" .,") for p in re.split(r",|\band\b|&|/", subject) if p.strip(" .,")]
        # For a guarded subject the guard REPLACES the stem match rather
        # than adding to it. Requiring both meant a Data Scientist posting
        # full of machine learning got no AI coursework sentence, because the
        # two letters "AI" appear nowhere in it - while a retail advert
        # saying "supporto ai clienti" sailed through on the stem alone. The
        # guard is the better test in both directions: capitalised, or
        # corroborated by what the posting is actually about.
        hit = []
        for part in parts:
            key = part.strip().lower()
            if key in _SECURITY_SUBJECTS:
                if _security_job(job):
                    hit.append(part)
            elif key in _GUARDED_SUBJECTS:
                if _subject_supported(part, raw):
                    hit.append(part)
            elif prose._stems(part) & wanted:
                hit.append(part)
        # Keep the original order, and fall back to the whole subject only
        # when it does not decompose at all.
        subject = _join_and(hit) if hit else (subject if not parts else "")
        if subject and subject not in out:
            out.append(subject)
    return out[:limit]


def _join_and(items):
    items = list(items)
    if len(items) <= 1:
        return items[0] if items else ""
    return ", ".join(items[:-1]) + " and " + items[-1]


# Board feeds give the company as its URL slug: "basewell", "keystone",
# "wardlinesecurity". Letters said "the team at basewell".
def display_company(job):
    """The company's name as the posting writes it, not as its URL does."""
    name = str(job.get("company") or "").strip()
    if not name or name != name.lower() or " " in name:
        return name
    letters = [c for c in name if c.isalnum()]
    if not letters:
        return name
    pat = r"(?<![A-Za-z0-9])" + r"[\s\-]?".join(re.escape(c) for c in letters) + r"(?![A-Za-z0-9])"
    text = " ".join([job.get("title") or "", job.get("description") or ""])
    # Every spelling the posting uses, most common first; a banner in
    # capitals ("SUPABASE") loses to the name in running text ("Basewell").
    seen = {}
    for m in re.finditer(pat, text, re.I):
        found = m.group(0).strip()
        if found != found.lower():
            seen[found] = seen.get(found, 0) + 1
    if seen:
        mixed = {k: v for k, v in seen.items() if not k.isupper()} or seen
        return max(mixed, key=lambda k: (mixed[k], -list(seen).index(k)))
    return name[:1].upper() + name[1:]


# A gap is something the posting asks for that the user's record does not have.
_GAP_GENERIC = frozenset(
    (
        "experience",
        "experienced",
        "familiarity",
        "familiar",
        "knowledge",
        "proficiency",
        "proficient",
        "understanding",
        "skills",
        "skill",
        "strong",
        "solid",
        "good",
        "excellent",
        "working",
        "hands-on",
        "ability",
        "professional",
        "relevant",
        "practical",
        "proven",
        "demonstrated",
        "tools",
        "tool",
        "techniques",
        "technique",
        "specific",
        "including",
        "such",
        "using",
        "similar",
        "equivalent",
        "preferred",
        "required",
        "minimum",
        "least",
        "like",
    )
)


_GAP_YEARS_PHRASE = re.compile(
    r"\b(?:at\s+least\s+|minimum\s+(?:of\s+)?)?\d+\s*\+?\s*"
    r"(?:(?:-|to|\u2013)\s*\d+\s*\+?\s*)?years?\s+(?:of\s+)?"
    r"(?:(?:professional|relevant|hands-on|practical|proven|working|"
    r"industry|commercial)\s+)*(?:experience\s+)?(?:in|with|of|on|as)?\s*",
    re.I,
)


_GAP_YEARS = re.compile(
    r"\b\d+\s*\+?\s*(?:(?:-|to|–)\s*\d+\s*\+?\s*)?years?\b|"
    r"\byears?\s+of\b|\bseniority\b",
    re.I,
)


def real_gaps(gaps, sections):
    """The gaps that are real, worded so they can be said.

    "data visualization tools (specific tool)" was conceded over a record
    with data visualization, Tableau, Matplotlib and Seaborn in it: "tools"
    and "specific" counted as things the user lacked. Years of experience are
    never conceded - the employer reads them off the CV, and a letter that
    volunteers "I have no direct experience" of "2 to 4 years" argues the user
    out of the job in the user's own voice.
    """
    lines = [prose._stems(f) for f in factbase.all_fact_strings(sections)]
    for sec in (sections or {}).values():
        for head, items in ((sec or {}).get("groups") or {}).items():
            if items:
                lines.append(prose._stems(head + " " + " ".join(items)))
    his_terms = [t.lower() for t in factcheck._his_terms(sections)]
    out = []
    for g in gaps or []:
        g = re.sub(r"\s*\([^)]*\)", "", str(g)).strip(" .,;")
        # The years go; the skill stays. "5+ years of experience with
        # Kubernetes" is a Kubernetes gap, and that is all a letter may say.
        g = _GAP_YEARS_PHRASE.sub("", g).strip(" .,;")
        if not g or _GAP_YEARS.search(g):
            continue
        words = [
            prose._stem(w)
            for w in _content_words(g)
            if len(w) > 2 and w not in prose._LETTER_FILLER and w not in _GAP_GENERIC
        ]
        if not words:
            continue
        covered = max(
            (sum(1 for w in words if w in line) / len(words) for line in lines), default=0.0
        )
        if covered >= 0.75:
            continue  # the user has this; it is not missing
        # "ServiceNow ITOM": conceding it reads as conceding ServiceNow.
        if any(
            re.search(r"(?<![\w-])" + re.escape(t) + r"(?![\w-])", g.lower()) for t in his_terms
        ):
            continue
        out.append(g)
    return out


def with_coursework(fit, job, draft, sections):
    """fit, plus the coursework sentence if the letter does not say it yet."""
    if not fit.strip():
        return fit
    said = " ".join(
        [
            draft.get("letter_opening") or "",
            " ".join(draft.get("letter_body") or []),
            fit,
            draft.get("why_company") or "",
            draft.get("letter_closing") or "",
        ]
    ).lower()
    if re.search(r"\bcourse(?:work|s)?\b", said):
        return fit
    # A subject the letter already names is not news. Short ones ("AI") are
    # everywhere in these letters for other reasons, so only longer names
    # count as already said.
    subjects = [
        c for c in relevant_coursework(job, sections) if not (len(c) >= 5 and c.lower() in said)
    ]
    if not subjects:
        return fit
    return (fit.rstrip() + " " + _coursework_line(subjects, sections)).strip()


def _current_school(sections):
    """The school of the user's current (or most recent) degree, from facts.md."""
    groups = list(((sections or {}).get("education") or {}).get("groups") or {})
    if not groups:
        return ""
    head = next(
        (g for g in groups if re.search(r"(?i)current|present|master|m\.?sc", g)), groups[0]
    )
    m = re.match(r"^(.*?)\s+[\u2014\u2013-]\s+(.*?)(?:\s*\(([^)]*)\))?\s*$", head)
    return m.group(2).strip() if m else ""


def _coursework_line(subjects, sections=None):
    school = _current_school(sections)
    return (
        f"My master's {('at ' + work_record.with_article(school) + ' ') if school else ''}includes "
        f"{prose._decapitalise(_join_and(subjects))} coursework, which is the "
        f"part of the degree this posting draws on."
    )


def coursework_sentence(job, sections):
    """One sentence, or nothing. Never invents a course name."""
    found = relevant_coursework(job, sections)
    if not found:
        return ""
    return _coursework_line(found, sections)
