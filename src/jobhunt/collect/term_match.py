"""Whole-word, negation-aware term matching."""

import re

# ---------------------------------------------------------------- scoring

_TERM_RE_CACHE = {}


# "no remote", "not remote", "non-remote", "never remote" — a keyword sitting
# behind one of these means the opposite of what a plain substring match thinks.
_NEGATORS = r"(?:no|not|non[- ]?|never|without|aside from|other than)\s*"


# Cheap pre-check: if none of these words appear at all, nothing can be negated.
_NEG_HINT = re.compile(r"(?<!\w)(?:no|not|non|never|without|aside|other)(?!\w)")


def _term_re(term):
    """Whole-word matcher. Without word boundaries 'esl' matches 'diesel'
    and 'sdr' matches random IDs, which quietly wrecks the ranking."""
    if term not in _TERM_RE_CACHE:
        _TERM_RE_CACHE[term] = re.compile(r"(?<!\w)" + re.escape(term.lower()) + r"(?!\w)")
    return _TERM_RE_CACHE[term]


def _negated_re(term):
    key = "!" + term
    if key not in _TERM_RE_CACHE:
        _TERM_RE_CACHE[key] = re.compile(
            r"(?<!\w)" + _NEGATORS + re.escape(term.lower()) + r"(?!\w)"
        )
    return _TERM_RE_CACHE[key]


def has_term(text: str, term: str) -> bool:
    """True if the term appears as a real word and isn't negated right before it."""
    term = term.lower()
    # Plain substring first: it is a necessary condition for the word-boundary
    # regex and runs at C speed. With ~90 terms across thousands of jobs this
    # skips almost all of the regex work.
    if term not in text:
        return False
    if not _term_re(term).search(text):
        return False
    if not _NEG_HINT.search(text):
        return True  # nothing negating anything; skip the second scan
    hits = len(_term_re(term).findall(text))
    negated = len(_negated_re(term).findall(text))
    return hits > negated  # every mention negated ⇒ treat as absent


# ------------------------------------------------------- ambiguous acronyms
#
# "ai" is the Italian for "to the": ai clienti, ai candidati, ai sensi di,
# rivolto ai laureati. Scored as a word it handed EVERY Italian posting a free
# +13, which is above the relevance bar, so a retail store-manager trainee
# scored 61 on "ai +13" and nothing else. Word boundaries do not help — it is
# a real word, just not the one meant.
#
# So a term listed in guarded_terms has to show evidence:
#   * it appears in capitals in the original text ("AI", not "ai") — Italian
#     prepositions are not capitalised mid-sentence and acronyms are, which
#     settles almost every case on its own; or
#   * one of its context words sits within GUARD_WINDOW characters of it.
GUARD_WINDOW = 45


_WORD_RE = re.compile(r"[^\W\d_]+", re.UNICODE)


# Scoring vocabulary shipped with the code, merged UNDER config.json.
#
# config.json is yours and is never overwritten, so a word missing from it can
# only be fixed here. "Responsabile IT" in Northport at 60k was disqualified with
# "scored 0 on skills" while its description named sistemistico, infrastruttura
# informatica, help desk, sistemi informativi, amministrazione dei server, reti,
# Windows and Linux - eight phrases describing work that is in the user's record. The
# vocabulary was built around AI, data and security and had nothing for IT
# operations at all.
#
# Any weight here is overridden by the same key in config.json, so tuning still
# belongs to you.
DEFAULT_SCORE_TERMS = {
    # --- the mathematics of an engineering degree -----------------------
    # None of this was here. "statistics" and "statistica" were the only
    # maths terms in the whole vocabulary, so an "AI Tutor, Math" posting
    # scored 36 on the word "ai" and nothing on mathematics, and a quant or
    # ML-research posting had no way to score at all.
    #
    # Weights are moderate rather than high: these are courses in a degree,
    # not a job the user has held, and the record is what the letter has to argue
    # from. Scoring them changes which jobs the user SEES - what the letter can
    # SAY still depends on facts.md, which does not mention mathematics.
    "mathematics": 11,
    "math": 10,
    "maths": 10,
    "matematica": 11,
    "applied mathematics": 12,
    "matematica applicata": 12,
    "linear algebra": 12,
    "algebra lineare": 12,
    "calculus": 11,
    "analisi matematica": 11,
    "differential equations": 12,
    "equazioni differenziali": 12,
    "probability": 10,
    "probability theory": 11,
    "probabilita": 10,
    "discrete mathematics": 10,
    "matematica discreta": 10,
    "numerical methods": 11,
    "metodi numerici": 11,
    "optimization": 10,
    "optimisation": 10,
    "ottimizzazione": 10,
    "convex optimization": 11,
    "quantitative": 9,
    "quantitative analysis": 10,
    "matrix": 8,
    "matrices": 8,
    "matrici": 8,
    # sysadmin and infrastructure - the Contoso and Northwind side of the record
    "sistemista": 10,
    "sistemistico": 9,
    "sistemistica": 9,
    "amministratore di sistema": 10,
    "system administrator": 10,
    "sysadmin": 10,
    "network administration": 9,
    "amministrazione server": 9,
    "amministrazione dei server": 9,
    "infrastruttura informatica": 9,
    "infrastruttura it": 9,
    "sistemi informativi": 8,
    "gestione sistemi": 7,
    "virtualizzazione": 7,
    "vmware": 7,
    "active directory": 8,
    "windows server": 8,
    "linux": 8,
    "networking": 7,
    "rete aziendale": 6,
    "reti informatiche": 7,
    "data center": 7,
    "datacenter": 7,
    # the IT-manager and support titles
    "responsabile it": 10,
    "it manager": 9,
    "ict manager": 9,
    "responsabile sistemi": 9,
    "tecnico informatico": 8,
    "tecnico it": 8,
    "it specialist": 8,
    "help desk": 7,
    "helpdesk": 7,
    "service desk": 7,
    "assistenza informatica": 7,
    "supporto it": 7,
    "it support": 7,
    "ict": 7,
}


GUARD_DEFAULTS = {
    # "it" is the commonest word in English and appears constantly in Italian
    # ad copy too, so it scores only in capitals ("Responsabile IT") or beside
    # something that makes it the department rather than the pronoun.
    "it": [
        "responsabile",
        "manager",
        "support",
        "supporto",
        "specialist",
        "tecnico",
        "infrastruttura",
        "infrastructure",
        "sistemi",
        "systems",
        "sistemista",
        "helpdesk",
        "help",
        "desk",
        "service",
        "reparto",
        "ufficio",
        "aziendale",
        "security",
        "sicurezza",
        "consultant",
        "consulente",
        "analyst",
        "analista",
        "project",
        "department",
        "dipartimento",
        "operations",
        "admin",
    ],
    "ai": [
        "engineer",
        "engineering",
        "ml",
        "machine",
        "deep",
        "learning",
        "model",
        "models",
        "modelli",
        "developer",
        "development",
        "research",
        "scientist",
        "generative",
        "generativa",
        "generativi",
        "applied",
        "agent",
        "agents",
        "llm",
        "llms",
        "solutions",
        "powered",
        "driven",
        "based",
        "tools",
        "applications",
        "systems",
        "specialist",
        "conversational",
        "python",
        "intelligence",
        "intelligenza",
        "artificiale",
        "apprendimento",
        "automatico",
        "nlp",
        "vision",
        "chatbot",
        "copilot",
        "openai",
        "genai",
    ],
    "a.i.": [
        "engineer",
        "machine",
        "learning",
        "model",
        "models",
        "research",
        "generative",
        "intelligenza",
        "artificiale",
        "python",
        "nlp",
    ],
    "ml": [
        "ai",
        "engineer",
        "engineering",
        "model",
        "models",
        "pipeline",
        "pipelines",
        "mlops",
        "ops",
        "machine",
        "learning",
        "deep",
        "python",
        "pytorch",
        "tensorflow",
        "deployment",
        "training",
        "inference",
        "feature",
        "features",
        "dataset",
        "datasets",
    ],
    "rag": [
        "llm",
        "llms",
        "retrieval",
        "embedding",
        "embeddings",
        "vector",
        "pipeline",
        "chatbot",
        "generation",
        "ai",
        "langchain",
        "context",
        "augmented",
    ],
    "ros": [
        "robot",
        "robots",
        "robotics",
        "robotica",
        "gazebo",
        "slam",
        "navigation",
        "node",
        "nodes",
        "ros2",
        "autonomous",
        "lidar",
    ],
}


def _cased_re(term):
    """Whole-word matcher that does NOT fold case, for acronym evidence."""
    key = "^" + term
    if key not in _TERM_RE_CACHE:
        _TERM_RE_CACHE[key] = re.compile(r"(?<!\w)" + re.escape(term) + r"(?!\w)")
    return _TERM_RE_CACHE[key]


def _in_caps_run(raw, start, end):
    """Is this match sitting inside a shouted line like RIVOLTO AI NEOLAUREATI?

    Judged by the words either side: a long all-capitals neighbour means the
    whole line is capitalised, so the capitals on the match prove nothing.
    Short all-caps neighbours are left alone — AI/ML and NLP are acronyms too.
    """
    before = _WORD_RE.findall(raw[max(0, start - 30) : start])
    after = _WORD_RE.findall(raw[end : end + 30])
    sides = (before[-1:] or []) + (after[:1] or [])
    return any(len(w) >= 5 and w.isupper() for w in sides)


def _caps_evidence(raw, term):
    """True if the term appears capitalised the way an acronym is written."""
    upper = term.upper()
    if upper == term:
        return False  # nothing to tell apart
    for m in _cased_re(upper).finditer(raw):
        if not _in_caps_run(raw, m.start(), m.end()):
            return True
    return False


def _context_re(term, context):
    """One alternation for a term's whole context list, built once.

    Forty separate searches per match was costing three seconds on a retag;
    this is a single scan.
    """
    key = "&" + term
    if key not in _TERM_RE_CACHE:
        alts = "|".join(re.escape(c.lower()) for c in sorted(context, key=len, reverse=True))
        _TERM_RE_CACHE[key] = re.compile(r"(?<!\w)(?:" + alts + r")(?!\w)") if alts else None
    return _TERM_RE_CACHE[key]


def _context_evidence(text, term, context):
    """True if any context word sits within GUARD_WINDOW characters of a match."""
    rx = _context_re(term, context)
    if rx is None or not rx.search(text):
        return False  # no context word anywhere; skip the windows
    for m in _term_re(term).finditer(text):
        if rx.search(text, max(0, m.start() - GUARD_WINDOW), m.end() + GUARD_WINDOW):
            return True
    return False


def has_guarded_term(text, raw, term, guards):
    """has_term, plus proof that a short ambiguous term means what you think."""
    if not has_term(text, term):
        return False
    context = guards.get(term.lower())
    if not context:
        return True  # not guarded: an ordinary keyword
    return _caps_evidence(raw, term) or _context_evidence(text, term, context)


def guard_map(cfg):
    # Merged with the defaults, not replaced by them. This was "if guards is
    # None: guards = GUARD_DEFAULTS", so any config with a guarded_terms key
    # ignored the built-in guards entirely - the same flaw that made adding
    # "world" to the remote scopes do nothing.
    guards = dict(GUARD_DEFAULTS)
    guards.update(
        {k: v for k, v in (cfg.get("guarded_terms") or {}).items() if not k.startswith("_")}
    )
    raw = {
        k.lower(): [str(c).lower() for c in v]
        for k, v in guards.items()
        if not k.startswith("_") and isinstance(v, (list, tuple))
    }
    # A guarded term may not vouch for another guarded term. "ai" lists "ml" and
    # "ml" lists "ai", so "supporto ai familiari. 500 ml" had each one proving
    # the other and a care-worker ad scored 48 on two words of Italian.
    return {term: [c for c in context if c not in raw] for term, context in raw.items()}
