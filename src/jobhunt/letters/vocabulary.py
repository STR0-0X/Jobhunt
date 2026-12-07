"""Stems, synonyms and word families used for matching."""

import re

from jobhunt.letters import evidence_lines, phrasing, prose


# A tool is only claimed for the entry that used it. Flattening every
# tools: line into one pool would make "I used C++ to analyse 1.2 million
# tweets" sayable, which is the invention this whole file exists to stop.
def bullet_entry(bullet, sections):
    """The ### heading this bullet sits under, or ""."""
    return bullet_entry_section(bullet, sections)[0]


def bullet_entry_section(bullet, sections):
    """(heading, section) for the entry this bullet sits under.

    The section matters. Under ## experience a heading is "role - employer"
    and can be read as one. Under ## publications it is a paper title and a
    journal, and reading it the same way introduced the user as a person called
    Spanish-speaking Reactions Towards The energy-price War, employed by EDSJ Data
    Science. Under ## projects it is a project name.
    """
    target = (bullet or "").strip()
    if not target:
        return "", ""
    for key, sec in (sections or {}).items():
        if key not in evidence_lines.ACHIEVEMENT_SECTIONS:
            continue
        for heading, bullets in ((sec or {}).get("groups") or {}).items():
            if any(str(b).strip() == target for b in bullets):
                return heading, key
    return "", ""


def _article(word):
    """ "a" or "an", by the sound of the next word as written."""
    return "an" if str(word or "")[:1].lower() in "aeiou" else "a"


def bullet_tools(bullet, sections):
    """The tools listed on the ### entry this bullet came from."""
    heading = bullet_entry(bullet, sections)
    for _, sec in (sections or {}).items():
        tools = (sec or {}).get("tools") or {}
        if heading and heading in tools:
            return list(tools[heading])
    return []


# "Data Analyst Intern — Northwind Analytics Ltd (07/2023 – 09/2023,
# Eastbridge, Eastland)" -> ("Data Analyst Intern", "Northwind Software Development
# Ltd"). Used to open a sentence with where the work happened, which both
# varies the rhythm and tells the reader something the bullet does not.
def entry_role_company(heading):
    head = re.split(r"\s*\(", str(heading or ""))[0]
    parts = re.split(r"\s+[\u2014\u2013-]\s+", head, maxsplit=1)
    role = parts[0].strip(" .,")
    company = parts[1].strip(" .,") if len(parts) > 1 else ""
    return role, company


_PAST_I = re.compile(
    r"^I\s+(?:also\s+|then\s+)?[a-z]+(?:ed|ied|ped|led|ted|ran|led|built|"
    r"wrote|led|made|took|held|won|grew|drove|set)\b",
    re.I,
)


def monotonous(text):
    """Three or more sentences in a row, all shaped "I <did> <thing>".

    This is what made the letters feel uncanny. Nothing in them was false and
    nothing was ungrammatical - every sentence simply had the same shape:
    "I assisted in database administration... I conducted data visualization
    ... I preprocessed and cleaned large datasets..." A person writing about
    their own work varies the shape without thinking about it. A list of CV
    bullets each given a subject does not.
    """
    sents = [x.strip() for x in phrasing._SENTENCE.split(str(text or "")) if x.strip()]
    if len(sents) < 3:
        return False
    same = sum(1 for x in sents if _PAST_I.match(x))
    return same >= 3 and same / len(sents) >= 0.66


def tools_behind(evidence, sections):
    """Every tool legitimately behind this set of cited bullets."""
    out = []
    for line in evidence:
        for t in bullet_tools(line, sections):
            if t not in out:
                out.append(t)
    return out


def rank_by_overlap(candidates, job, limit=6):
    """Deterministic fallback ranking: how much of the job's vocabulary each
    bullet shares. Used when the model returns nothing usable, so the resume
    is never empty."""
    # One measure, not two. This used to score bullets its own way while
    # overlap_score scored them another, and the harness then failed a letter
    # for "leaving out its best evidence" that the letter's own ranker did not
    # consider best. Two matchers disagreeing is the bug that has bitten this
    # file most often, so this now calls the same function.
    scored = []
    for i, b in enumerate(candidates):
        if not _stems_wide(b):
            continue
        scored.append((rank_score(b, job), -i, b))
    scored.sort(reverse=True)
    return [b for _, _, b in scored[:limit]]


# A CV says "ML models"; a posting says "machine learning". To a word matcher
# those share nothing, so the ML bullet scored 0.00 against an AI posting.
# Used for RANKING relevance only — never for grounding, where a claim still
# has to be backed by the words actually written in the record.
_SYNONYMS = {
    "ml": ("machine", "learn"),
    "ai": ("artificial", "intelligence"),
    "nlp": ("natural", "language", "text"),
    "bi": ("business", "intelligence"),
    "viz": ("visual",),
    "dataviz": ("data", "visual"),
    "ocr": ("text", "recognition"),
    "cv": ("vision",),
    "sql": ("database", "query"),
    "etl": ("pipeline", "data"),
    "devop": ("deployment", "infrastructure"),
    "llm": ("language", "model", "ai"),
    "statistic": ("analysi", "analytic"),
    "analysi": ("analytic",),
    "analytic": ("analysi",),
    "visual": ("dashboard", "report"),
    "dashboard": ("visual", "report"),
    "model": ("machine", "learn"),
    "machine": ("ml", "python"),
    "learn": ("ml", "python"),
    "intelligence": ("ai",),
    # AI and ML work IS Python work. A posting that says "Python" was ranking
    # an old JavaScript line above every ML bullet in the record, because no
    # bullet contains the literal word. Ranking only — nothing here lets the
    # letter claim anything it could not claim before.
    "python": (
        "ml",
        "machine",
        "learn",
        "model",
        "data",
        "analysi",
        "preprocess",
        "script",
        "pandas",
        "pytorch",
    ),
    "pytorch": ("python", "ml"),
    "pandas": ("python", "data"),
    "research": ("analysi",),
    "preprocess": ("data", "pipeline"),
    # Italian. Most of the user's local market advertises in Italian while the user's record
    # is in English, so without these a Northport posting matches nothing at
    # all and the letter picks bullets more or less at random.
    "programmator": ("develop", "program", "software", "engineer"),
    "sviluppator": ("develop", "software", "engineer"),
    "sviluppo": ("develop", "software"),
    "analista": ("analyst", "analysi"),
    "analisi": ("analysi", "analytic"),
    "dati": ("data",),
    "ingegner": ("engineer",),
    "informatica": ("computer", "software", "it"),
    "apprendimento": ("learn", "machine", "ml"),
    # --- the soft-skill and IT-support vocabulary -----------------------
    # A typical Italian stage ad is thin on tools and heavy on "lavoro in
    # team", "capacità relazionali", "assistenza agli utenti". The user's record
    # answers a lot of that in writing - "Collaborated remotely with
    # multinational teams across time zones", "Supported network
    # infrastructure maintenance", "in collaboration with PhD researchers" -
    # but it answers it in English, and none of these words were linked. So
    # every experience bullet scored 0.000 on such a posting and the letter
    # was argued from the generic summary line instead of from the three
    # bullets that actually spoke to the ad.
    #
    # Ranking only, like everything in this table. It lets the user's written
    # evidence SURFACE on an Italian posting. It does not let the letter
    # claim a trait the user has no line for - that is permitted_words' job, and
    # nothing here touches it.
    "collaborat": (
        "team",
        "squadra",
        "gruppo",
        "colleghi",
        "relazional",
        "comunicazion",
        "interpersonal",
        "collaborazion",
    ),
    "collaborazion": ("collaborat", "team", "squadra", "gruppo"),
    "team": ("collaborat", "squadra", "gruppo", "relazional", "collaborazion"),
    "squadra": ("team", "collaborat", "gruppo"),
    "gruppo": ("team", "collaborat", "squadra"),
    "relazional": ("collaborat", "team", "comunicazion", "interpersonal"),
    "comunicazion": ("communicat", "collaborat", "team", "relazional"),
    "communicat": ("comunicazion", "collaborat", "team"),
    "multinational": ("internazional", "multinazional", "team"),
    "internazional": ("multinational", "multinazional", "international"),
    "remoto": ("remote", "distanza", "autonom"),
    "remote": ("remoto", "distanza", "autonom"),
    "autonomia": ("autonom", "independent", "remote", "remoto"),
    "autonom": ("autonomia", "independent", "remote"),
    # Help-desk and sysadmin work, which is what most "stage informatica"
    # actually is. "Supported network infrastructure maintenance and data
    # center operations" shared ZERO words with "assistenza agli utenti,
    # gestione delle postazioni, supporto".
    # Note what is NOT here: an English "support" key. Expanding it put
    # "Implemented an LSTM-based stance detection system" at the top of
    # a help-desk posting, because that paper's "stance detection" means
    # political support. It is the same pun that once offered a microwave
    # paper as evidence for a cybersecurity job. The Italian words are
    # unambiguous, so the link runs one way: an Italian ad reaches the user's
    # English record through the concrete nouns below, and the bare English
    # word "support" stays generic and carries no weight at all.
    "supporto": ("assistenza", "helpdesk", "utenti", "manutenzion"),
    "assistenza": ("supporto", "helpdesk", "utenti", "infrastructur"),
    "utenti": ("user", "assistenza", "supporto", "helpdesk"),
    "user": ("utenti", "assistenza", "supporto"),
    "helpdesk": ("assistenza", "supporto", "utenti"),
    "manutenzion": ("maintenance", "support", "assistenza"),
    "maintenance": ("manutenzion", "support", "assistenza"),
    "postazion": ("workstation", "desktop", "hardware", "support"),
    "manag": ("gestion", "administr", "amministrazion"),
    "administr": ("gestion", "manag", "amministrazion", "sistemistic"),
    "amministrazion": ("administr", "gestion", "manag"),
    "sistemistic": ("sysadmin", "administr", "infrastructur", "network"),
    "network": ("reti", "rete", "infrastructur"),
    "report": ("reportistica", "dashboard", "visual"),
    "banche": ("database", "data"),
    "intern": ("stage", "tirocinio", "internship"),
    "automatico": ("machine", "learn"),
    "intelligenza": ("intelligence", "ai"),
    "artificiale": ("artificial", "ai"),
    "ricerca": ("research",),
    "progett": ("design", "project"),
    "gestion": ("manage",),
    "sviluppare": ("develop",),
    "visualizzazion": ("visual", "dashboard"),
    "statistica": ("statistic", "analysi"),
    "reportistica": ("report", "reporting"),
    "banca": ("database",),
    "database": ("sql", "data"),
    "tirocinio": ("internship",),
    "stage": ("internship",),
    "sicurezza": ("security",),
    "rete": ("network",),
    "reti": ("network",),
}


def _stems_wide(text):
    """Stems plus their close synonyms, for relevance ranking."""
    out = set(prose._stems(text))
    for word in list(out):
        out.update(_SYNONYMS.get(word, ()))
    return out


# Words that appear in almost every posting and almost every CV line, so
# matching on them is not evidence of anything. "Implemented an LSTM-based
# stance detection system" kept being offered as the second-best
# evidence for a ServiceNow administrator posting, because that posting says
# "support users" and this one says "stance detection" — two unrelated
# senses of the same word, counted as a match.
_GENERIC = frozenset(
    (
        "support",
        "supported",
        "system",
        "systems",
        "work",
        "working",
        "use",
        "using",
        "used",
        "new",
        "team",
        "teams",
        "role",
        "project",
        "projects",
        "experience",
        "year",
        "years",
        "level",
        "based",
        "part",
        "time",
        "well",
        "manage",
        "managed",
        "management",
        "develop",
        "developed",
        "development",
    )
)


# The same, for words that frame a requirement without being one. "strong
# knowledge of Power BI" carries exactly one piece of information.
_GENERIC = frozenset(
    set(_GENERIC)
    | {
        "skill",
        "skills",
        "required",
        "requirement",
        "requirements",
        "requisiti",
        "strong",
        "good",
        "solid",
        "excellent",
        "proven",
        "ability",
        "able",
        "knowledge",
        "understanding",
        "familiarity",
        "familiar",
        "plus",
        "nice",
        "must",
        "preferred",
        "desirable",
        "conoscenza",
        "esperienza",
        "gradita",
        "richiesta",
        "richieste",
    }
)


_GENERIC_STEMS = None


# Teamwork, communication, autonomy and remote working appear in very nearly
# every posting ever written. They are worth matching when deciding WHICH of
# the user's bullets to cite - the user's record evidences all four in writing - but they
# must not count toward whether the user fits the job at all. Letting them count
# took a retail management posting from 0.250 to 0.500, over the 0.35 bar, so
# an ML record started asserting a fit with "Gestione del punto vendita" on
# the strength of "coordinamento del team". That is the identical-letter
# problem coming back in through the soft skills.
#
# So: these are live in rank_score and stripped out of overlap_score. The
# task vocabulary of a job - assistenza, utenti, postazioni, reti,
# reportistica - is NOT in here, because answering what the work actually is
# does bear on fit.
_SOFT_WORDS = frozenset(
    (
        "collaborat",
        "collaborazion",
        "collaboration",
        "team",
        "teams",
        "squadra",
        "gruppo",
        "colleghi",
        "relazional",
        "comunicazion",
        "communicat",
        "communication",
        "interpersonal",
        "multinational",
        "multinazional",
        "internazional",
        "international",
        "remote",
        "remoto",
        "remotely",
        "distanza",
        "autonomia",
        "autonom",
        "autonomous",
        "independent",
        "flessibil",
        "flexible",
        "proattiv",
        "proactive",
        "motivat",
        "entusias",
        "problem",
        "solving",
    )
)


# Added after a letter counted "communication skills" as proof it had read
# the posting. "communication" was already here; "skills" was not in either
# list, so the two-word label matched the description's boilerplate and the
# letter claimed detail it had not used. These appear in essentially every
# advert ever written, in both languages, and matching them says nothing.
_SOFT_WORDS = frozenset(
    set(_SOFT_WORDS)
    | {
        "teamwork",
        "communicate",
        "communicative",
        "detail",
        "details",
        "oriented",
        "motivated",
        "motivation",
        "dynamic",
        "dinamico",
        "organised",
        "organized",
        "organisational",
        "organizational",
        "organizzato",
        "passionate",
        "passion",
        "enthusiastic",
        "enthusiasm",
        "reliable",
        "punctual",
        "puntuale",
        "preciso",
        "precisione",
        "friendly",
        "positive",
        "attitude",
        "mindset",
        "driven",
        "self-starter",
        "selfstarter",
        "adaptable",
        "adaptability",
        "curious",
        "curiosity",
        "eager",
        "willing",
        "willingness",
        "capacita",
        "competenze",
        "disponibilita",
        "attitudine",
        "serieta",
    }
)


_SOFT_STEMS = None


def _hard(stems):
    """Only the stems that say something about the WORK."""
    global _SOFT_STEMS
    if _SOFT_STEMS is None:
        _SOFT_STEMS = {prose._stem(w) for w in _SOFT_WORDS}
    return _specific(stems) - _SOFT_STEMS


def _specific(stems):
    """Drop the stems that every posting shares."""
    global _GENERIC_STEMS
    if _GENERIC_STEMS is None:
        _GENERIC_STEMS = {prose._stem(w) for w in _GENERIC}
    return stems - _GENERIC_STEMS


# Set per draft, so ranking can see the tools: lines without every caller
# having to thread sections through. Ranking only — grounding still goes
# through permitted_words, which fences each tool to its own entry.
_RANK_SECTIONS = None


# Italian postings scored the user's English record a third lower than the SAME
# posting in English - 0.364 against 0.545 on an IT role - and the user's ServiceNow
# system-administration bullet, second-best in English, scored zero in
# Italian. Most local postings are in Italian, so the fit paragraph kept
# falling to the weak-fit wording and the letter said nothing specific.
#
# This is a scoring aid ONLY. It is deliberately not wired into _stems() or
# permitted_words(): those gate what the letter is allowed to SAY, and
# widening them would let the model borrow vocabulary it has no evidence
# for. Matching is a different question from permission.
_IT_EN = {
    "infrastruttura": "infrastructure",
    "infrastrutture": "infrastructure",
    "rete": "network",
    "reti": "network",
    "sistemista": "administrator",
    "sistemisti": "administrator",
    "amministrazione": "administration",
    "amministratore": "administrator",
    "gestione": "management",
    "supporto": "support",
    "assistenza": "support",
    "utenti": "users",
    "sicurezza": "security",
    "dati": "data",
    "banca": "database",
    "database": "database",
    "sviluppo": "development",
    "sviluppatore": "developer",
    "programmazione": "programming",
    "programmatore": "programmer",
    "analisi": "analysis",
    "analista": "analyst",
    "progettazione": "design",
    "collaudo": "testing",
    "manutenzione": "maintenance",
    "apprendimento": "learning",
    "automatico": "machine",
    "informatica": "computing",
    "informatici": "computing",
    "aziendale": "business",
    "azienda": "company",
    "magazzino": "warehouse",
    "cruscotti": "dashboards",
    "reportistica": "reporting",
    "visualizzazione": "visualization",
    "statistica": "statistics",
    "modelli": "models",
    "sensori": "sensors",
    "segnali": "signals",
    "immagini": "images",
    "incorporato": "embedded",
    "integrato": "embedded",
    "nuvola": "cloud",
    "virtualizzazione": "virtualization",
    "backup": "backup",
    "ticketing": "ticketing",
    "firewall": "firewall",
}


_IT_EN_STEMS = None


def _job_vocab(job, chars=3000):
    """The posting's work vocabulary, with Italian terms also counted under
    their English equivalents so the user's English record can match them."""
    global _IT_EN_STEMS
    text = " ".join(
        [
            job.get("title", "") or "",
            job.get("tags", "") or "",
            (job.get("description") or "")[:chars],
        ]
    )
    stems = _stems_wide(text)
    if _IT_EN_STEMS is None:
        _IT_EN_STEMS = {prose._stem(k): prose._stem(v) for k, v in _IT_EN.items()}
    extra = {_IT_EN_STEMS[st] for st in stems if st in _IT_EN_STEMS}
    return stems | extra


# Derivational endings, for MATCHING only. The stemmer leaves "administer",
# "administration" and "administrator" as three unrelated words, likewise
# manage/management/manager and develop/developer/development, so a posting
# for a Systems Administrator scored the user's "managed system administration"
# line at exactly 0 and the letter dropped it.
#
# Deliberately not applied in _stems() or permitted_words(). Those decide
# what a letter may CLAIM, and "managed system administration" is not
# permission to call themselves a system administrator. Same rule as the
# bilingual map: matching is a different question from permission.
_FAMILY_SUFFIXES = tuple(
    sorted(
        (
            "ization",
            "isation",
            "ations",
            "ation",
            "ators",
            "ator",
            "ments",
            "ment",
            "ings",
            "ing",
            "ers",
            "er",
            "ors",
            "or",
            "ists",
            "ist",
            "ions",
            "ion",
            "ity",
            "ive",
            "ed",
            "es",
            "si",
            "st",
            "tics",
            "tic",
            "e",
            # integrate/integration, automate/automation, optimise/optimisation:
            # without these the verb and the noun land one or two letters apart and
            # the tolerance is (on purpose) only one.
            "ate",
            "ize",
            "ise",
            # what the stemmer leaves of "collaborated" / "integrated" ("collaborat")
            # and of adverbs ("remotely"), so they meet "collaboration" and "remote"
            "at",
            "ly",
        ),
        key=len,
        reverse=True,
    )
)


_FAMILY_MIN_ROOT = 5


def _family_root(stem):
    """The stem with one derivational ending removed, if enough is left."""
    for suffix in _FAMILY_SUFFIXES:
        if stem.endswith(suffix) and len(stem) - len(suffix) >= _FAMILY_MIN_ROOT:
            return stem[: -len(suffix)]
    return stem


def _same_family(a, b):
    """True if two stems are one word to a reader.

    administer/administration/administrator, analysis/analyst/analytic,
    develop/developer/development: yes. internship/international,
    intern/internal, data/database: no - a shared opening is not a shared
    word, and a one-letter tolerance is as far as it goes.
    """
    if a == b:
        return True
    if len(a) < _FAMILY_MIN_ROOT or len(b) < _FAMILY_MIN_ROOT:
        return False
    ra, rb = _family_root(a), _family_root(b)
    if ra == rb:
        return True
    short, long_ = sorted((ra, rb), key=len)
    return (
        len(short) >= _FAMILY_MIN_ROOT and long_.startswith(short) and len(long_) - len(short) <= 1
    )


def _family_hits(words, vocab):
    """The words that appear in vocab, counting word families as one."""
    vocab = set(vocab)
    return {w for w in words if w in vocab or any(_same_family(w, v) for v in vocab)}


def overlap_score(bullet, job):
    """The same measure, for one bullet, so sets can be re-ordered by it.

    The bullet's own words are not the whole of what it evidences. An
    embedded PLC posting scored EVERY bullet at 0.000 — including the sensor
    work, whose tools line says "embedded C" in as many words — because the
    sentence itself is about soil moisture monitoring. Ranking then fell back
    to file order, the letter argued from a JavaScript bullet it picked
    blind, and the one genuinely relevant project went unmentioned.
    """
    jobwords = _hard(_job_vocab(job))
    bw = _hard(_stems_wide(bullet))
    # Exact words count from anywhere in the posting; a word family only
    # from what the posting describes, not from its title. "Analyst" alone
    # says nothing about which kind of analysis the job wants.
    described = _hard(_job_vocab({**job, "title": ""}))
    hits = (bw & jobwords) | _family_hits(bw - jobwords, described)
    return (len(hits) / len(bw)) if bw else 0.0


# Two different questions, which three failed attempts at one formula showed
# are not the same question:
#
#   "How well does my record fit this job?"  -> overlap_score, above.
#        Decides whether the letter asserts a fit or concedes one, against
#        the REACH bar measured on real postings. Must stay comparable
#        across jobs, so it reads the bullets and nothing else.
#
#   "Which of my bullets should this letter cite?"  -> rank_score, below.
#        A within-job ordering. Here the entry's tools line matters: an
#        embedded PLC posting scored every bullet at 0.000 and fell back to
#        file order, even though the sensor entry's stack says "embedded C".
#
# Folding the tools into overlap_score broke it three ways: pooling the sets
# diluted (a six-tool line scored below a two-tool one for the same match);
# taking the better of the two inflated (a microwave paper became the top
# evidence for a data analyst job off one tool word); and adding tool hits
# over the text length let a four-word bullet reach 1.000. The tools belong
# to the ordering question only.
def rank_score(bullet, job, sections=None):
    """Within-job relevance: the stack and the soft skills may both inform it.

    Three signals. The two weak ones are halved, so neither can outrank a
    bullet the posting genuinely describes - but they decide the order when
    the strong signal is 0, which on an Italian stage ad it is for every
    bullet in the file.
    """
    base = overlap_score(bullet, job)  # work vocabulary, soft stripped
    sec = sections if sections is not None else (_RANK_SECTIONS or {})
    jobwords = _specific(_job_vocab(job))
    best = base

    # Soft skills break ties. They do not compete.
    #
    # They are stripped from overlap_score so they cannot decide whether the user
    # fits a job at all, and they were first added here as another max()
    # term - which immediately put "Experienced working remotely with
    # multinational teams" above the sensor work on an embedded PLC posting.
    # That ad says "Per ampliamento del team" once, as boilerplate, and that
    # single word expanded into five team synonyms for a 0.5 share. One
    # throwaway phrase outscored the only genuinely relevant project.
    #
    # Additive and tiny, so it can only order bullets that are otherwise
    # equal - which on an Italian stage ad is all of them, and that is
    # exactly where the user's written teamwork and help-desk lines should surface.
    soft = _specific(_stems_wide(bullet))
    if soft:
        best += 0.05 * len(soft & jobwords) / len(soft)

    # _stems, not _stems_wide. A tool is a concrete name, and expanding it
    # through the synonym table inflates the denominator rather than the
    # match: "Python" alone became ten stems, so an exact hit on "embedded C"
    # scored 2/18 instead of 2/7 and the bonus vanished.
    tools = _specific(prose._stems(" ".join(bullet_tools(bullet, sec))))
    if tools:
        best = max(best, 0.5 * len(tools & jobwords) / len(tools) + (best - base))
    return best
