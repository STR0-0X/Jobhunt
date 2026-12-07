"""The fit paragraph and the guards on what it may claim."""

import os
import re

from jobhunt.letters import evidence_lines, factbase, llm, phrasing, prompts, prose, vocabulary

# ------------------------------------------------------------- the fit
#
# Everything above enforces that a sentence states a fact from facts.md. That
# is the wrong test for the one paragraph a cover letter actually exists for:
# the argument that this record fits this job. The reasoning is never in
# facts.md — by definition, it is about the posting — so the grounding rule
# deleted exactly the sentences that made the case, and left a list.
#
# ServiceNow is the example. It is SaaS, not cloud infrastructure. Claiming the user
# ran cloud infrastructure is a lie. Saying "administering a hosted platform
# is the nearest thing in my record to the infrastructure work you describe"
# is an argument, and a good one — it names the distance instead of hiding it,
# which is more credible than the inflated version, not less.
#
# So sentences are judged by what kind of sentence they are. A claim about
# what the user DID must be grounded in the record. A claim about what the user's record
# MEANS for this job may use the posting's language, as long as it is about
# the user, anchored in something real, and not flattery.

# ------------------------------------------------------- best of several
#
# A local model is free; only time costs anything. So rather than take the
# first paragraph it produces, ask several times at a higher temperature and
# keep the best one — judged by the checks that already exist. An 8B model
# writes a usable paragraph perhaps one try in three; this is how you get
# that try without paying anyone.
#
# The judge is deliberately the same validation the paragraph must pass
# anyway: how much of it survives grounding, whether it is the right length,
# whether it says anything anchored in the record or the posting.

SAMPLES = int(os.environ.get("DRAFT_SAMPLES", "3"))  # 1 disables, and is faster


def score_candidate(text, allowed, want_words=70):
    """How good is this paragraph, by the standards we can actually measure."""
    if not text:
        return -1.0
    words = text.split()
    if not words:
        return -1.0
    content = [
        w
        for w in evidence_lines._content_words(text)
        if len(w) > 3 and w not in prose._LETTER_FILLER
    ]
    if not content:
        return -1.0
    # grounded: the share of its substance that is real
    grounded = sum(1 for w in content if prose._stem(w) in allowed) / len(content)
    # specific: how much substance there is per word, so padding scores lower
    density = min(1.0, len(content) / max(12, len(words) * 0.45))
    # near the target length, in either direction
    length = 1.0 - min(1.0, abs(len(words) - want_words) / want_words)
    penalty = 0.5 * len(phrasing.has_banned_phrase(text))
    return grounded * 2.0 + density + length - penalty


def best_of(caller, prompt, system, allowed, n=None, want_words=70, max_tokens=400, clean=None):
    """Draft the same paragraph n times and keep the best survivor."""
    n = SAMPLES if n is None else n
    best, best_score = "", -2.0
    for i in range(max(1, n)):
        try:
            # The first pass is the steady one; later passes vary more, which
            # is the point — there is nothing to choose between identical
            # samples.
            raw = caller(
                prompt,
                system=system,
                max_tokens=max_tokens,
                json_mode=False,
                temperature=0.3 if i == 0 else 0.75,
            )
        except (llm.ModelError, RuntimeError):
            continue
        except TypeError:  # a caller that takes no temperature
            try:
                raw = caller(prompt, system=system, max_tokens=max_tokens, json_mode=False)
            except (llm.ModelError, RuntimeError):
                continue
        text = clean(raw) if clean else raw
        score = score_candidate(text, allowed, want_words)
        if score > best_score:
            best, best_score = text, score
    return best


def material_gaps(gaps, job):
    """Which of these gaps are worth conceding in a letter.

    Sometimes the user IS the person they asked for, and a letter that opens by
    conceding ground does nothing but talk the user out of the job. A gap is worth
    naming only if it is central to the posting: in the title, or in the
    opening of the description where the real requirements live, or repeated.
    A nice-to-have mentioned once at the bottom is not something to apologise
    for in a letter.
    """
    title = prose._stems(job.get("title", ""))
    desc = " ".join(str(job.get("description") or "").split())
    head = prose._stems(desc[: len(desc) // 3 or 1])
    whole = evidence_lines._content_words(desc)
    counts = {}
    for w in whole:
        counts[prose._stem(w)] = counts.get(prose._stem(w), 0) + 1

    out = []
    for gap in gaps:
        words = [
            prose._stem(w)
            for w in evidence_lines._content_words(gap)
            if len(w) > 3 and w not in prose._LETTER_FILLER
        ]
        if not words:
            continue
        central = (
            any(w in title for w in words)
            or sum(1 for w in words if w in head) / len(words) >= 0.5
            or any(counts.get(w, 0) >= 2 for w in words)
        )
        if central:
            out.append(gap)
    return out


FIT_PROMPT_STRONG = """A candidate is applying for this job:
{title}{at_company}

What the posting asks for:
{requirements}

What he can evidence, word for word from his record:
{evidence}

His record covers what this posting asks for. Write ONE paragraph of 50 to 90
words saying so.

- Say what his record has in common with the work described, concretely.
- Do NOT concede anything. Do not say what he lacks, has not done, or would
  need to learn. There is nothing to concede here and saying otherwise argues
  him out of a job he can do.
- Write about what the experience MEANS for this role, not what it was; the
  letter above has already said what he did.
- First person. No adjectives about himself. Never say he is a strong fit, a
  good match, well-suited, passionate or excited.
- Never describe the company back to them.

Write the paragraph and nothing else. Plain prose, no JSON, no quotes."""


FIT_PROMPT = """A candidate is applying for this job:
{title}{at_company}

What the posting asks for:
{requirements}

What he can actually evidence, word for word from his record:
{evidence}

What the posting asks for that he CANNOT evidence:
{gaps}

Write ONE paragraph of 50 to 90 words making the case that his record fits
this job. Requirements:

- Name the closest thing in his record to what they asked for, and say what
  it has in common with the job.
- If the gap above is real and important, name it plainly in one clause and
  say what comes nearest to it. Do not claim he has it. Do not apologise for
  it either — state it and move on.
- Write about what his experience MEANS for this role. Do not restate what he
  did; that is already in the letter above.
- First person. No adjectives about himself. Never say he is a strong fit, a
  good match, well-suited, passionate, or excited.
- Never describe the company back to them.

Write the paragraph and nothing else. Plain prose, no JSON, no quotes."""


# The verb has to be HIS action, not an adjective. A bare "\w+ed" test called
# "ServiceNow is a hosted platform" a claim about the user's past, because "hosted"
# ends in -ed — and that sentence is the honest argument, the one worth
# keeping. So the pronoun has to be the subject of the verb.
_HISTORY = re.compile(
    r"(?<!\w)(?:i|we)\s+(?:\w+ly\s+)?(?:also\s+|then\s+|once\s+|have\s+|had\s+)?"
    r"(?:was|were|did|built|led|ran|wrote|managed|made|took|gave|saw|spent|"
    r"worked|developed|conducted|designed|analysed|analyzed|created|delivered|"
    r"implemented|supported|collected|maintained|\w{3,}ed)(?!\w)"
    r"|(?<!\w)my\s+(?:\w+\s+){0,3}(?:was|were|involved|included)(?!\w)",
    re.I,
)


def is_history_claim(sentence):
    """Does this sentence assert something the user DID? Those must be grounded.

    "I led preprocessing" is a claim about the past and has to be true.
    "administering a hosted platform is the nearest thing in my record to
    this" is an argument about relevance, and holding it to the vocabulary of
    facts.md is what turned the letters into a list of bullets.
    """
    return bool(_HISTORY.search(sentence or ""))


# "Although I do not have explicit experience in data analysis and
# visualization..." went out in a letter, over a facts file that says
# "Conducted data visualization and statistical analysis for business
# insights". Every check in this file asks whether a positive claim is true.
# Nothing asked whether a DENIAL was false — and a letter that disowns what
# you can actually do is worse than one that overclaims, because it argues
# you out of the job using your own voice.
# Every pattern here used to require "I" as the grammatical subject. A model
# wrote "While my background does not include direct experience with machine
# learning, data analysis, or database administration" — the same denial with
# a noun subject — and it went out in a letter, over a record whose single
# strongest asset is machine learning. Changing the subject is not a loophole
# a guard should have, so the noun-subject forms are now spelled out.
_MINE = (
    r"(?:my|the)\s+(?:own\s+)?(?:background|experience|record|cv|"
    r"r\u00e9sum\u00e9|resume|profile|history|work|training|expertise|skill\s?set)"
)


_DENIAL = re.compile(
    r"(?<!\w)(?:i\s+(?:do|does|did)\s+not\s+have|i\s+have\s+(?:no|not)\s|"
    r"i\s+lack|i\s+am\s+not\s+(?:experienced|familiar|proficient)|"
    r"without\s+(?:direct\s+)?experience|no\s+(?:direct\s+)?experience\s+in|"
    r"little\s+experience|limited\s+experience|"
    r"i\s+have\s+never|i\s+(?:has|have)n'?t|"
    # noun-subject denials
    + _MINE
    + r"\s+(?:does\s+not|do\s+not|doesn'?t|don'?t|did\s+not|"
    r"didn'?t)\s+(?:include|cover|contain|extend\s+to|involve|feature|show)|"
    + _MINE
    + r"\s+(?:lacks?|is\s+not\s+in|are\s+not\s+in|"
    r"is\s+limited\s+to|does\s+not\s+lie\s+in)|"
    r"nothing\s+in\s+" + _MINE + r"|"
    r"(?:i\s+have\s+)?no\s+(?:formal|direct|hands-on|practical|"
    r"professional)\s+(?:experience|exposure|background)"
    r")",
    re.I,
)


# Words that belong to the denial itself, not to the thing being denied.
_DENIAL_NOISE = {
    "explicit",
    "direct",
    "formal",
    "prior",
    "hands",
    "lack",
    "while",
    "although",
    "though",
    "experience",
    "background",
    "much",
    "real",
    "professional",
    "practical",
    "specific",
}


# Function words that are common in Italian and rare or absent in English.
# Cheap, and enough to tell which language a paragraph is in — the point is
# not linguistics, it is noticing that half the letter is in the wrong one.
_ITALIAN_MARKERS = re.compile(
    r"(?<!\w)(?:il|lo|la|gli|le|un|una|dei|delle|degli|che|non|per|con|"
    r"presso|della|dello|nella|nel|sono|essere|mia|mio|miei|mie|vostro|"
    r"vostra|questo|questa|come|più|anche|perché|quindi|dato|ruolo|lavoro|"
    r"esperienza|competenze|azienda|settore|ambito)(?!\w)",
    re.I,
)


_ENGLISH_MARKERS = re.compile(
    r"(?<!\w)(?:the|and|of|to|in|is|was|were|have|has|had|with|for|that|"
    r"this|my|your|their|would|could|which|from|been|are|not|but|at|on|it)"
    r"(?!\w)",
    re.I,
)


def not_english(text, floor=0.35):
    """True if a meaningful share of this text is not English.

    The user's record and the user's CV are in English. A small model answers in whatever
    language the posting is written in, so an Italian ad produced a letter
    that opened in Italian, listed evidence in English and closed in Italian.
    """
    words = len(re.findall(r"[^\W\d_]+", text or ""))
    if words < 12:
        return False
    italian = len(_ITALIAN_MARKERS.findall(text))
    english = len(_ENGLISH_MARKERS.findall(text))
    if italian < 3:
        return False
    return italian / max(1, italian + english) >= floor


# not_english needs a dozen words before it will judge anything, which is
# right for a paragraph and useless for a two-word phrase. Requirement labels
# and gaps are lifted straight out of the posting, so on an Italian ad they
# are Italian — "Junior Data Analyst asks for analisi dati" went out in an
# otherwise English letter, because two Italian words carry no article and no
# "che" for the paragraph test to count.
_IT_WORDS = frozenset(
    """
dati analisi sviluppo gestione progettazione manutenzione conoscenza laurea
esperienza competenze capacita capacità azienda aziendale settore ambito
ruolo lavoro linguaggio linguaggi programmazione informatica ingegneria
requisiti mansioni attivita attività stage tirocinio contratto assunzione
inserimento sede orario tempo determinato indeterminato cliente clienti
team squadra reparto ufficio visualizzazione elaborazione realizzazione
implementazione automazione sicurezza rete reti banca banche utente utenti
scrittura lettura supporto assistenza ricerca selezione titolo studio
studi diploma preferibile gradita richiesta richieste offerta offerte
""".split()
)


_IT_SUFFIX = re.compile(
    r"(?:zione|zioni|ità|itá|mento|menti|aggio|anza|"
    r"enza|ivo|iva|ivi|ive|ale|ali|oso|osa)$",
    re.I,
)


def foreign_phrase(text):
    """True for a short phrase that is not English.

    Deliberately strict: a label is decoration, so dropping a good one costs
    a slightly vaguer sentence, while keeping a bad one puts Italian in an
    English letter. Anything that survives also has to be a phrase the user's own
    record could have produced, which is checked by the caller.
    """
    words = [w.lower() for w in re.findall(r"[^\W\d_]{3,}", text or "")]
    if not words:
        return False
    if any(w in _IT_WORDS for w in words):
        return True
    # A suffix alone is weak evidence — "rationale" and "national" end in
    # -ale — so it only counts when the word is not also an English word we
    # know from the user's record.
    return any(_IT_SUFFIX.search(w) and w not in _ENGLISH_SAFE for w in words)


# English words with Italian-looking endings that appear in technical ads.
_ENGLISH_SAFE = frozenset(
    """
rationale national international scale sale male female whale tale
nominal minimal optimal normal analysis basis chassis
""".split()
)


# "Although my experience is primarily in JavaScript" — it is not. JavaScript
# is one line of a record that is mostly AI and machine learning, and for a
# Python role that sentence throws away the strongest thing the user has.
_CHARACTERISE = re.compile(
    r"(?:my\s+(?:experience|background|work)\s+(?:is|has\s+been|lies|remains)"
    r"\s+(?:primarily|mainly|mostly|largely|chiefly|principally)\s+(?:in|with)"
    r"|i\s+(?:am|have\s+been)\s+(?:primarily|mainly|mostly)\s+a[n]?)\s+"
    r"(?P<what>[A-Za-z0-9+#. ]{2,40})",
    re.I,
)


def mischaracterises(text, sections, share=0.25):
    """Does the letter claim the user's record is mostly something it is barely?

    Checked by counting: if the named thing appears in less than `share` of
    the user's achievement bullets, calling it the main thrust of the user's experience is
    false, however flatteringly the rest of the sentence is phrased.
    """
    bullets = evidence_lines.candidate_bullets(sections)
    if not bullets:
        return ""
    for match in _CHARACTERISE.finditer(text or ""):
        claimed = match.group("what").strip(" .,;")
        # "machine learning and data work" names several things; a bullet
        # about any one of them supports the claim. Requiring every word in
        # one bullet called a true statement false.
        parts = [p for p in re.split(r"\s+and\s+|,", claimed) if p.strip()]
        hits = 0
        for bullet in bullets:
            stems = vocabulary._stems_wide(bullet)
            for part in parts:
                words = [
                    w
                    for w in evidence_lines._content_words(part)
                    if len(w) > 1 and w not in prose._LETTER_FILLER
                ]
                if words and sum(1 for w in words if prose._stem(w) in stems) / len(words) >= 0.5:
                    hits += 1
                    break
        if hits / len(bullets) < share:
            return claimed
    return ""


# Any negation at all, instead of a list of the ways a model has phrased one
# so far.
#
# _DENIAL enumerates verb phrases: "I do not have", "I lack", and after the
# last round "my background does not include / cover / contain / extend to /
# involve / feature / show". A model then wrote "my record does not
# explicitly MENTION remote work with multinational teams" - the same claim,
# a verb that was not on the list - and it went out over a facts file that
# says the user worked remotely with multinational teams in two separate lines.
#
# Enumerating surface forms is losing by construction: there is always
# another verb. What makes the sentence wrong is not its verb but that it
# NEGATES something the user's record contains, so the trigger is the negation and
# the judgement is left to the scoring below, which asks whether the denied
# thing is in the record. An honest denial of something the user has not done
# scores low and is kept.
_NEGATION = re.compile(
    r"(?<!\w)(?:not|no|never|neither|nor|none|lacks?|lacking|without|"
    r"little|limited|minimal|absent|unfamiliar|inexperienced)(?!\w)|"
    r"n't(?!\w)",
    re.I,
)


def denies_own_record(sentence, facts_allowed):
    """True if this sentence disclaims something the record actually shows.

    Scored on the DENIED CLAUSE, not the whole sentence. "While I lack direct
    experience in AI and machine learning, my ability to collaborate
    effectively across time zones suggests a strong foundation for
    contributing to the development of AI and machine learning projects"
    came to 44% over the full sentence — the reassuring half diluted it below
    the bar — and went out to a Python job from someone whose master's
    specialisation is AI and Robotics. The denied clause alone is 100%.

    Short words count here too: "AI" is two letters and was the entire point
    of that sentence.
    """
    match = _DENIAL.search(sentence or "") or _NEGATION.search(sentence or "")
    if not match:
        return False
    # From the denial marker to the end of its clause.
    rest = sentence[match.start() :]
    # Stop at the turn, not at the first comma. "does not include direct
    # experience with machine learning, data analysis, or database
    # administration" is ONE denial of THREE things, and splitting on the
    # comma scored only the first of them — so a denial that happened to
    # name something the user genuinely lacks first would carry the rest through.
    clause = re.split(
        r";|:|\s+(?:but|though|although|however|yet|while|"
        r"whereas|nonetheless|nevertheless)\s+",
        rest,
    )[0]
    # Each item of a denied list is judged on its own. One true item does not
    # license the others, and one false item is enough to kill the sentence.
    items = [i for i in re.split(r",|\bor\b|\band\b", clause) if i.strip()]
    for item in items or [clause]:
        words = [
            w
            for w in evidence_lines._content_words(item)
            if len(w) > 1 and w not in prose._LETTER_FILLER and w not in _DENIAL_NOISE
        ]
        if not words:
            continue
        hits = sum(1 for w in words if prose._stem(w) in facts_allowed)
        if hits / len(words) >= 0.5:
            return True
    return False


_ARG_CITED = ()  # the evidence this argument is built on


_MIS_SECTIONS = None  # set per draft, so keep_argument can check the record


# Every tool name anywhere in the facts file: the skills section plus every
# entry's tools: line. Used to spot an argument sentence that drags in a tool
# the posting never asked for — "My familiarity with JavaScript will be
# valuable, especially in the context of ServiceNow", in a letter for a PLC
# and HMI automation job. Both names are genuinely the user's, so the grounding
# check passed it: grounding asks whether a claim is true, not whether it is
# relevant, and nothing was asking the second question.
def all_tool_names(sections):
    names = []
    sec = (sections or {}).get("skills") or {}
    for item in list(sec.get("bullets") or []):
        names.append(str(item))
    for _, group in (sec.get("groups") or {}).items():
        names += [str(i) for i in group]
    for _, bucket in (sections or {}).items():
        for _, tools in ((bucket or {}).get("tools") or {}).items():
            names += [str(t) for t in tools]
    out = []
    for n in names:
        n = n.split("—")[0].split(" - ")[0].strip(" .")
        # Only specific, named things. "programming" is not a tool.
        if n and len(n.split()) <= 3 and n.lower() not in out:
            out.append(n.lower())
    return out


def irrelevant_tool(sentence, sections, job_allowed, cited=()):
    """A tool named in an argument that this posting never mentioned.

    Allowed if the posting asks for it, or if it is behind the work the
    letter is citing. Otherwise it is a name dropped for its own sake, and
    on an unrelated posting it reads as not having read the ad.
    """
    if not sections or not job_allowed:
        return ""
    behind = prose._stems(" ".join(vocabulary.tools_behind(list(cited), sections)))
    low = " " + (sentence or "").lower() + " "
    for name in all_tool_names(sections):
        if not re.search(r"(?<!\w)" + re.escape(name) + r"(?!\w)", low):
            continue
        st = prose._stems(name)
        if st & job_allowed or st & behind:
            continue
        return name
    return ""


# Two true facts joined by a causal claim that is not in the record.
#
# "I preprocessed and cleaned large datasets, which improved the accuracy of
# data visualization and statistical analysis reports." Every content word is
# in facts.md, so the grounding check passed it - grounding asks whether the
# VOCABULARY is supported, and nothing was asking whether the CLAIM was. The
# cause is one Northwind bullet, the effect is a different Northwind bullet, and the
# link between them was invented by the model.
#
# The rule: a causal claim has to come from one line of the record, not be
# assembled out of two. "Led preprocessing and model evaluation to improve
# prediction accuracy" is a single bullet, so saying it is fine.
_CAUSAL = re.compile(
    r",?\s*(?:which|that|this)\s+(?:in\s+turn\s+)?"
    r"(?:improved|increased|reduced|raised|lowered|boosted|enabled|allowed|"
    r"led\s+to|resulted\s+in|drove|delivered|cut|saved|accelerated)|"
    r"\b(?:thereby|thus|resulting\s+in|leading\s+to|which\s+significantly)\b|"
    # A purpose clause is the same invention in the infinitive. "I
    # preprocessed and cleaned large datasets TO ENSURE accuracy and
    # consistency in our analyses" - the datasets are real, the purpose was
    # supplied by the model. Only the outcome verbs, so "to support model
    # development" (which is in the record) is matched against the record
    # like anything else, while plain infinitives of purpose that carry no
    # claim are left alone.
    r"\s+(?:in\s+order\s+)?to\s+(?:ensure|improve|increase|reduce|"
    r"guarantee|maximis|maximiz|optimis|optimiz|streamline|accelerate|"
    r"strengthen|enhance)\w*\b|"
    r",\s*(?:ensuring|improving|increasing|reducing|enabling|allowing|"
    r"guaranteeing|delivering|driving|strengthening|enhancing)\b",
    re.I,
)


def invents_causation(sentence, sections):
    """True when a sentence links two facts with a consequence of its own."""
    text = str(sentence or "")
    if not sections or not _CAUSAL.search(text):
        return False
    lines = [(line, prose._stems(line)) for line in factbase.all_fact_strings(sections)]
    # Every connective, not just the first. And the effect of one ends at
    # the next clause: "I led preprocessing and model evaluation to improve
    # prediction accuracy, and collected and processed real-world sensor
    # data to support model development" is two lines of the user's. Taking all of
    # it after "to improve" as one effect matched neither line, so it was
    # flagged and cut from the letter. The cut is only allowed when what
    # follows it is also the user's - otherwise ", saving the company money" would
    # ride through on the comma.
    for m in _CAUSAL.finditer(text):
        head, rest = text[: m.start()], text[m.end() :]
        if not _causal_claim_uncovered(head, rest, lines):
            continue
        cut = _CLAUSE_BREAK.search(rest)
        if (
            cut is None
            or _causal_claim_uncovered(head, rest[: cut.start()], lines)
            or not _on_record(rest[cut.end() :], lines)
        ):
            return True
    return False


_CLAUSE_BREAK = re.compile(r"\s*[,;]\s*(?:and\s+)?")


def _on_record(clause, lines):
    """True if one line of the record says this clause (or it says nothing)."""
    words = [
        w
        for w in evidence_lines._content_words(clause)
        if len(w) > 2 and w not in prose._LETTER_FILLER
    ]
    if not words:
        return True
    return any(
        sum(1 for w in words if prose._stem(w) in stems) / len(words) >= 0.6 for _, stems in lines
    )


def _causal_claim_uncovered(head, effect, lines):
    """True if no single line of the record says this cause AND this effect."""
    # The cause is the clause the connective is attached to, not everything
    # from the start of the sentence. attributed_body merges bullets from one
    # employer into a single sentence, and reading the whole span as the
    # cause flagged "I collected and processed real-world sensor data to
    # support model development, and led preprocessing and model evaluation
    # to improve prediction accuracy" - both halves verbatim from facts.md.
    # Two of my own features fighting each other.
    # Not one cause clause, but every suffix of the head. attributed_body
    # joins two bullets from one employer into a single sentence, sometimes
    # with a bare "and", so there is no single boundary to cut at:
    #   "...I collected and processed real-world sensor data to support model
    #    development and led preprocessing and model evaluation to improve
    #    prediction accuracy"
    # Both halves are verbatim facts.md lines. The claim is legitimate if ANY
    # single line of the record covers the effect together with SOME phrase
    # from the head - which is exactly what "this consequence is written
    # down somewhere in the user's record" means.
    chunks = [c for c in re.split(r",\s*|\s+and\s+", head) if c.strip()]
    causes = [" ".join(chunks[i:]) for i in range(len(chunks))] or [head]
    ew = [
        w
        for w in evidence_lines._content_words(effect)
        if len(w) > 2 and w not in prose._LETTER_FILLER
    ]
    if not ew:
        return False  # nothing concrete claimed; not checkable

    def covered(words, stems):
        if not words:
            return False
        hits = sum(1 for w in words if prose._stem(w) in stems)
        return hits / len(words) >= 0.6

    for cause in causes:
        cw = [
            w
            for w in evidence_lines._content_words(cause)
            if len(w) > 2 and w not in prose._LETTER_FILLER
        ]
        if not cw:
            continue
        for _, stems in lines:
            if covered(cw, stems) and covered(ew, stems):
                return False  # one line of the record says both halves
    return True


# "...which are key responsibilities in the Junior Data Analyst position."
# A claim about what the EMPLOYER's job involves, not about the user - so no
# amount of checking it against the user's record catches it. It has to be checked
# against the posting.
_ROLE_CLAIM = re.compile(
    r"\b(?:which|that)\s+(?:are|is|were|was)\s+"
    r"(?:a\s+|the\s+|among\s+the\s+)?"
    r"(?:key|core|central|main|primary|essential|required|important)\s*"
    r"(?:responsibilit|requirement|part|skill|duti|aspect|element)\w*|"
    r"\b(?:as|which\s+is)\s+required\s+(?:by|for|in)\s+(?:this|the)\s+role",
    re.I,
)


# "my expertise in X", "my skills in X", "I bring experience with X",
# "proficient in X": a statement that the user HAS X. Screening answers, openings
# and closings are grounded against the user's record plus the posting, so an X
# built from the posting's own words ("threat modeling", "ServiceNow
# Security Operations") passed. What the user possesses is checked against the user's
# record alone, and exactly - no word families, no posting vocabulary.
_POSSESSION = re.compile(
    r"(?:\b(?:my|his)\s+(?:(?:own|existing|current|strong|solid|technical|"
    r"proven|practical|hands-on|deep|relevant|prior)\s+)*"
    r"(?:expertise|skills?|skill\s?set|experience|knowledge|background|"
    r"proficiency|competenc[ey]|know-how)"
    r"|\bi\s+(?:have|bring|possess|offer|gained|acquired)\s+"
    r"(?:(?:a|an|some|strong|solid|proven|practical|hands-on|direct|"
    r"relevant|extensive|deep|technical)\s+)*"
    r"(?:expertise|skills?|experience|knowledge|background|proficiency)"
    r"|\b(?:skilled|proficient|experienced|versed|expert)"
    r")\s+(?:in|with|of|on|at)\s+",
    re.I,
)


# The object ends where the claim does: "to real-world challenges", "which
# ...", "where ...", or the next clause after a comma that is not a list.
_POSSESSION_END = re.compile(
    # where the claimed thing ends: "my knowledge of forecasting | comes from
    # my coursework and research" - the second half is true and was letting
    # the first through
    r"\s+(?:comes?|came)\s+from\b|\s+(?:from|through|during|via)\s|"
    r"\s+thanks\s+to\b|"
    r"\s+(?:to|which|that|where|while|so|because|for\s+(?:this|the|your))\s"
    r"|\s+with\s+opportunit|,\s+(?:and\s+)?(?:i|which|where|so|but)\s",
    re.I,
)


_POSSESSION_FILLER = frozenset(
    (
        "particularly",
        "especially",
        "areas",
        "area",
        "field",
        "fields",
        "including",
        "such",
        "like",
        "various",
        "related",
        "topics",
        "aspects",
        "processes",
        "process",
        "practices",
        "solutions",
        "tasks",
        "work",
    )
)


def claims_unbacked_skill(sentence, sections, share=0.5):
    """True if the sentence says the user has something the user's record does not show."""
    text = str(sentence or "")
    if not sections:
        return False
    own = None
    for m in _POSSESSION.finditer(text):
        # "I want to develop my knowledge of X" is the opposite of a claim.
        before = text[: m.start()].lower()
        if re.search(
            r"\b(?:develop|build|gain|grow|learn|acquire|expand|"
            r"deepen|improve)\s*$",
            before,
        ) and not re.search(r"\bfurther\s+\w+\s*$", before):
            continue
        # The object is read separately, not captured by the pattern: a
        # greedy capture swallowed the rest of the sentence, so "my
        # experience in technical consulting ... to further develop my
        # skills in ServiceNow Security Operations" was one match and the
        # second claim was never looked at.
        obj = re.split(r"[.;!?]", text[m.end() :], maxsplit=1)[0]
        cut = _POSSESSION_END.search(obj)
        if cut:
            obj = obj[: cut.start()]
        words = [
            w
            for w in evidence_lines._content_words(obj)
            if len(w) > 2 and w not in prose._LETTER_FILLER and w.lower() not in _POSSESSION_FILLER
        ]
        if not words:
            continue
        if own is None:
            own = prose.permitted_words(sections)
        hits = sum(1 for w in words if prose._stem(w) in own)
        if hits / len(words) < share:
            return True
    return False


def drop_unbacked_skills(text, sections):
    """text without the sentences that claim a skill the user's record lacks."""
    return " ".join(
        x.strip()
        for x in phrasing._SENTENCE.split(text or "")
        if x.strip() and not claims_unbacked_skill(x, sections)
    )


def _requirement_backed(sentence, job_allowed, share=0.5):
    """Does the posting actually ask for what this sentence says it asks for?

    Scored on the clause BEFORE the claim, which is the thing being called a
    key responsibility.
    """
    m = _ROLE_CLAIM.search(sentence or "")
    if not m or not job_allowed:
        return True
    before = sentence[: m.start()]
    words = [
        w
        for w in evidence_lines._content_words(before)
        if len(w) > 2 and w not in prose._LETTER_FILLER
    ]
    if not words:
        return True
    hits = sum(1 for w in words if prose._stem(w) in job_allowed)
    return hits / len(words) >= share


def keep_argument(text, facts_allowed, job_allowed, company=""):
    """Validate a paragraph of reasoning, sentence by sentence."""
    kept = []
    for sentence in phrasing._SENTENCE.split(text or ""):
        s = sentence.strip()
        words = [
            w
            for w in evidence_lines._content_words(s)
            if len(w) > 3 and w not in prose._LETTER_FILLER
        ]
        if not s or len(words) < 3:
            continue
        if phrasing.has_banned_phrase(s):
            continue
        if not_english(s):
            continue  # written in the posting's language, not the user's
        if denies_own_record(s, facts_allowed):
            continue  # it is arguing the user out of a job the user can do
        if _MIS_SECTIONS and mischaracterises(s, _MIS_SECTIONS):
            continue  # "my experience is primarily in JavaScript"
        if irrelevant_tool(s, _MIS_SECTIONS, job_allowed, _ARG_CITED):
            continue  # "especially in the context of ServiceNow"
        if _MIS_SECTIONS and invents_causation(s, _MIS_SECTIONS):
            continue  # "...which improved the accuracy of reports"
        # Words that are the user's and the user's alone — in the record but not in the job
        # ad. "data" appears in both and anchors nothing; "preprocessing" is
        # evidence that the sentence is actually about the user.
        distinctive = [
            w
            for w in words
            if prose._stem(w) in facts_allowed and prose._stem(w) not in job_allowed
        ]
        if is_history_claim(s):
            # An assertion about the user's past. A sentence here usually names real
            # work and then argues from it — "the preprocessing and model
            # evaluation I led is the nearest thing in my record to..." — so
            # the whole sentence cannot be held to the record's vocabulary
            # the way a plain history sentence is. It must still be anchored
            # in work that is genuinely the user's.
            hits = sum(1 for w in words if prose._stem(w) in facts_allowed)
            if not distinctive or hits / len(words) < 0.5:
                continue
        else:
            # reasoning: must be about the user, and anchored in something real
            if not prose._FIRST_PERSON.search(s):
                continue
            # It has to touch BOTH sides. "I am drawn to the opportunity to
            # innovate and solve complex data challenges, aligning with the
            # responsibilities of the AI & Data Innovator role" is anchored
            # entirely in the job ad and says nothing about the user — which is
            # how a sentence with no content passed a test for content.
            from_posting = sum(1 for w in words if prose._stem(w) in job_allowed)
            if not distinctive or (len(distinctive) + from_posting) < 2:
                continue  # a floating generality about nothing
            if company and company.lower() in s.lower():
                claims = sum(1 for w in words if prose._stem(w) in job_allowed)
                if claims / len(words) < 0.6:
                    continue  # describing the employer from memory
        kept.append(s)
    return " ".join(kept).strip()


def build_fit_paragraph(job, draft, sections, caller=None):
    """The paragraph that argues the job fits the user. Returns "" if it cannot."""
    global _MIS_SECTIONS, _ARG_CITED
    _MIS_SECTIONS = sections
    caller = caller or llm.call_model
    pairs = draft.get("_matched_used") or prose.evidence_pairs(job, draft, sections)
    if not pairs:
        return ""
    _ARG_CITED = tuple(p["evidence"] for p in pairs[:3])
    # A "gap" the model invented is worse than no fit paragraph at all. It
    # listed "Master's degree in Computer Engineering" as something the user lacks
    # while the user is enrolled in one, and the letter then opened by disclaiming
    # the user's own qualification. Anything already in the record is not a gap.
    # Matched against each line of the record separately, not against the
    # whole file as a bag of words. "Cloud infrastructure" looked like
    # something the user had because "cloud" is in the user's skills and "infrastructure"
    # is in a networking bullet — different lines, different jobs. A real
    # qualification shows up inside ONE line.
    gaps = evidence_lines.real_gaps(draft.get("gaps") or [], sections)
    draft["gaps"] = gaps
    reqs = [str(m.get("requirement", "")) for m in (draft.get("matched") or [])]
    facts_allowed = prose.permitted_words(sections)
    job_allowed = prose._stems(
        " ".join(
            [job.get("title", ""), job.get("tags", "") or "", (job.get("description") or "")[:4000]]
        )
    )
    company = job.get("company", "")

    def clean(raw):
        text = phrasing.sendable(" ".join(prose.unwrap_prose(raw).split()))
        if "{" in text or "}" in text:
            return ""
        return keep_argument(text, facts_allowed, job_allowed, company)

    # Concede only when there is something worth conceding. Sometimes the user IS
    # the person they asked for, and a paragraph that opens by giving ground
    # is just talking the user out of it.
    gaps = material_gaps(gaps, job)
    draft["gaps"] = gaps
    common = dict(
        title=job.get("title", "the role"),
        at_company=f" at {company}" if company else "",
        requirements="\n".join(f"- {r}" for r in reqs[:6]) or "- (not stated)",
        evidence="\n".join(f"- {p['evidence']}" for p in pairs[:4]),
    )
    reach = max((vocabulary.overlap_score(p["evidence"], job) for p in pairs), default=0.0)
    prompt = (
        FIT_PROMPT.format(gaps="\n".join(f"- {g}" for g in gaps[:3]), **common)
        if gaps or reach < REACH
        else FIT_PROMPT_STRONG.format(**common)
    )

    text = best_of(
        caller,
        prompt,
        prompts.PROSE_SYSTEM,
        facts_allowed | job_allowed,
        want_words=70,
        clean=clean,
    )
    if len(text.split()) >= 20:
        return text
    # This is the paragraph the letter exists for, so it does not get to be
    # missing. Three letters came back with no fit paragraph at all because
    # every sample failed validation, and what was left was a list of facts
    # and a sign-off. Built from the same material, without the model.
    return plain_fit(
        job,
        pairs,
        gaps,
        prose.matching_skills(job, sections),
        evidence_lines.coursework_sentence(job, sections),
        sections,
    )


# A requirement label gets dropped into "the {label} work above", so it has
# to read as a noun for a field of work. Models return whole requirement
# phrases, and "experience in database administration" came out as "the
# experience in database administration work above ... The experience in data
# analysis and visualization work sits alongside it." Grammatical nonsense in
# the one paragraph that is supposed to make the case.
_LABEL_PREFIX = re.compile(
    r"^(?:proven\s+|demonstrated\s+|strong\s+|solid\s+|good\s+|excellent\s+|"
    r"hands[- ]on\s+|practical\s+|relevant\s+|previous\s+|prior\s+)*"
    r"(?:experience|expertise|knowledge|familiarity|background|competence|"
    r"skills?|understanding|ability|esperienza|conoscenza|competenz\w*)"
    r"\s*(?:in|with|of|using|on|di|con|nell[ao']?|su)?\s+",
    re.I,
)


# Words that carry no field-name information, dropped when a requirement
# phrase is too long to use as a label. Kept deliberately short: anything
# that could be the distinctive part of a requirement stays.
# Dropped when shortening a long label: articles and the adjectives that
# frame a requirement without being part of it. Prepositions are NOT here -
# see the note in _clean_label.
_LABEL_FILLER = frozenset(
    (
        "a",
        "an",
        "the",
        "strong",
        "good",
        "solid",
        "proven",
        "excellent",
        "working",
        "hands-on",
        "experience",
        "knowledge",
        "skills",
        "skill",
        "ability",
        "able",
        "familiarity",
        "understanding",
        "demonstrable",
    )
)


_LABEL_STOPWORDS = frozenset(
    (
        "a",
        "an",
        "the",
        "and",
        "or",
        "of",
        "for",
        "with",
        "in",
        "on",
        "to",
        "from",
        "at",
        "by",
        "as",
        "into",
        "via",
        "using",
        "against",
        "across",
        "plus",
        "is",
        "are",
        "be",
        "strong",
        "good",
        "solid",
        "proven",
        "excellent",
        "working",
        "hands-on",
        "experience",
        "knowledge",
        "skills",
        "ability",
        "able",
        "familiarity",
        "understanding",
    )
)


def _clean_label(raw):
    """Turn a requirement phrase into something that reads as a field."""
    text = str(raw or "").strip().rstrip(".")
    text = _LABEL_PREFIX.sub("", text).strip()
    text = re.sub(r"^(?:a|an|the)\s+", "", text, flags=re.I).strip()
    if not text:
        return ""
    # Still a clause rather than a field name: no label is better than a
    # mangled one, and the caller falls back to "the work above".
    #
    # But the four-word cap was throwing away exactly the labels worth
    # saying. "SQL against a data warehouse" is five words and is the only
    # thing in that letter proving the posting was read; "data analysis" is
    # two and is free. So a long label is shortened to its content words
    # rather than discarded, and only then given up on.
    words = text.split()
    if len(words) > 4:
        # Articles and leading adjectives only. Stripping the prepositions
        # too turned "ML models for agricultural applications" into "models
        # agricultural", and "The models agricultural work above" went out in a
        # letter. A preposition is what makes a noun phrase readable.
        kept = [w for w in words if w.lower() not in _LABEL_FILLER and len(w) > 1]
        # Four is safe now that prepositions survive: "SQL against data
        # warehouse" reads, where the earlier stopword-stripped "SQL data
        # warehouse" needed a limit of three to stay sane. "Experience with
        # data visualization and statistical analysis" still shortens to
        # five and is still dropped.
        if 0 < len(kept) <= 4:
            text = " ".join(kept)
        else:
            return ""
    return prose._decapitalise(text)


def _cap(text):
    """Capitalise only if it is not already a proper name."""
    return text[0].upper() + text[1:] if text else text


# Measured against the user's own facts file over a spread of invented postings:
#
#   0.500  Programmatore Python / Junior Data Analyst / Research Intern NLP
#   0.455  Machine Learning Engineer / Tirocinio Data Science
#   0.286  Cybersecurity Intern
#   0.250  Store Manager Trainee / Frontend Developer / ServiceNow Admin
#   0.167  Barista
#   0.000  Addetto Vendite / Operaio Magazzino
#
# The old bar was 0.22, which let a retail management posting through as
# "the overlap with Store Manager Trainee is the work above" — answered with
# Spanish tweet sentiment analysis. 0.35 separates the technical postings
# from the retail ones cleanly. It is not the only gate: a skill the posting
# names in so many words counts on its own, which is what keeps a
# ServiceNow or frontend posting from being conceded at 0.250.
REACH = 0.35


def plain_fit(job, pairs, gaps, skills=None, coursework="", sections=None):
    """Wrapper so the coursework sentence lands on every branch.

    plain_fit has six return paths. Appending by hand at each one is how the
    fit paragraph and the markdown writer drifted apart in the first place.
    """
    body = _plain_fit(job, pairs, gaps, skills, sections)
    if body and coursework:
        return body + " " + coursework
    return body or coursework


def posting_detail_stems(job):
    """Stems the DESCRIPTION carries that the title and tags do not.

    This is the only part of a posting that proves it was read. A title
    gives away most of what a generic letter says: a Data Analyst role
    "asks for data analysis", an IT role wants "IT infrastructure
    management". Those sentences are free. Power BI, a data warehouse, dbt,
    Active Directory, VMware, a ticketing system - those cost a read.
    """
    # Both sides get the same vocabulary expansion. With the expansion on the
    # body only, "Sistemista" in the title would not cancel "amministrazione"
    # in the description, and a term the title already gave away would count
    # as something only the description could tell you.
    title = vocabulary._job_vocab(
        {"title": job.get("title") or "", "tags": job.get("tags") or ""}, chars=0
    )
    body = vocabulary._job_vocab({"description": job.get("description") or ""}, chars=4000)
    # Soft and generic vocabulary is in every posting ever written, so
    # matching it is not evidence of anything. _hard already removes both.
    detail = vocabulary._hard(body) - title
    # The stemmer treats "analysis" and "analyst" as unrelated words, so a
    # Data Analyst posting whose body says "data analysis" looked like it
    # was offering detail the title had not. It is the same word to a
    # reader. Anything sharing a long prefix with a title stem is title
    # vocabulary, whatever the stemmer thinks: analysis/analyst,
    # analytics/analyst, administration/administrator, develop/developer.
    if detail and title:
        near = set()
        for stem in detail:
            for head in title:
                shared = os.path.commonprefix([stem, head])
                if len(shared) >= 5:
                    near.add(stem)
                    break
        detail -= near
    return detail


def adds_posting_detail(label, job):
    """True if `label` carries something only the description could give.

    The old guard was `_stems(label) <= _stems(title)`, which drops a label
    that is a subset of the title. It let "data analysis" through for a
    "Data Analyst" posting, because "analysis" and "analyst" stem
    differently - so the letter went out claiming the Data Analyst role asks
    for data analysis. Subset-of-title is the wrong question. The right one
    is whether the label says anything the title did not.
    """
    text = str(label or "").strip()
    if not text:
        return False
    return bool(vocabulary._hard(prose._stems(text)) & posting_detail_stems(job))


_WORKISH_TAIL = (
    "work",
    "experience",
    "administration",
    "management",
    "analysis",
    "engineering",
    "development",
    "support",
    "design",
    "testing",
    "reporting",
    "processing",
    "maintenance",
    "operations",
    "modelling",
    "modeling",
    "automation",
    "visualization",
    "visualisation",
    # deliverables, which read as objects of "asks for" on their own
    "dashboard",
    "dashboards",
    "report",
    "reports",
    "pipeline",
    "pipelines",
    "query",
    "queries",
    "model",
    "models",
    "script",
    "scripts",
    "migration",
    "migrations",
)


_WORKISH_WORDS = frozenset(w.rstrip("s") for w in _WORKISH_TAIL)


def spoken_label(label):
    """A label as it reads mid-sentence.

    "Data Analyst asks for SQL data warehouse" is missing a word. Labels
    pulled out of a requirement are noun phrases naming a thing, not the
    activity, so a bare one needs "work" after it. Labels that already end
    in an activity noun do not: "asks for network and firewall management
    work" is worse than leaving it alone.
    """
    text = str(label or "").strip()
    if not text:
        return ""
    # Any word, not just the last. "signal processing from sensors" ends in
    # "sensors" but already names the activity, and "signal processing from
    # sensors work" is worse than leaving it alone. Deliverables count too:
    # "asks for Power BI dashboards" reads fine, "dashboards work" does not.
    words = {w.strip(",.;:").rstrip("s") for w in text.lower().split()}
    if words & _WORKISH_WORDS:
        return text
    return text + " work"


# An inference verb pointed at themselves. Three of eight real letters did
# this: "suggests I can effectively contribute to multinational teams",
# "demonstrates my capability to apply AI techniques", "further support my
# proficiency with computational methods and reproducible research". Each is
# a conclusion about the user's character drawn from a line in facts.md, written in
# a voice that is not the user's, and none of it was asked for. A phrase list could
# not keep up - this is the shape of the thing.
_SELF_INFERENCE = re.compile(
    r"\b(?:suggest|suggests|suggesting|demonstrate|demonstrates|"
    r"demonstrating|show|shows|showing|prove|proves|proving|indicate|"
    r"indicates|reflect|reflects|underscore|underscores|highlight|"
    r"highlights|confirm|confirms|support|supports|supporting|evidence|"
    r"evidences|speak|speaks|attest|attests)\b"
    r"(?:\s+\w+){0,3}?\s+\b(?:my|me|i|that\s+i|myself)\b",
    re.I,
)


def infers_about_himself(text):
    """True if the sentence reads a trait off the user's record.

    The verbs are fine about the work - "the model shows a seasonal
    pattern", "results demonstrate the method works". What is not fine is
    the same verb with the user as the object.
    """
    return bool(_SELF_INFERENCE.search(str(text or "")))


def label_in_posting_words(label, job):
    """True if EVERY word of the label appears literally in the posting.

    Which means the label is in the posting's own language, and the
    contiguity rule can be applied to it. A translated label - "network and
    firewall management" for "gestione della rete e dei firewall" - fails
    this and is judged by the other checks instead. One shared word is not
    enough: "firewall" survives translation, the rest does not.
    """
    words = [
        w
        for w in re.findall(r"[A-Za-z0-9+#.]+", str(label or "").lower())
        if w not in _LABEL_STOPWORDS and len(w) > 1
    ]
    if not words:
        return False
    literal = set(
        re.findall(
            r"[A-Za-z0-9+#.]+",
            " ".join(
                [
                    job.get("title") or "",
                    job.get("tags") or "",
                    (job.get("description") or "")[:4000],
                ]
            ).lower(),
        )
    )
    return all(w in literal for w in words)


def label_is_quoted(label, job):
    """True if the posting really uses this phrase.

    "The models agricultural work above" went out in a letter. Those two words
    are both in the user's evidence and both in the posting, reassembled into an
    order no one wrote. A label is a quote, not a construction: its words
    have to appear in the posting in the same order, allowing a couple of
    words in between for the articles and prepositions that got stripped.
    """
    # The label verbatim, stopwords and all. Filtering them here broke the
    # match: "SQL against data warehouse" became [sql, data, warehouse], and
    # the posting's "against" then looked like an unexpected word. Labels
    # keep their prepositions now, so the matcher can too - and that is also
    # what keeps "models agricultural" from matching "models FOR agricultural".
    words = re.findall(r"[A-Za-z0-9+#.]+", str(label or "").lower())
    if not words:
        return False
    hay = re.findall(
        r"[A-Za-z0-9+#.]+",
        " ".join(
            [job.get("title") or "", job.get("tags") or "", (job.get("description") or "")[:4000]]
        ).lower(),
    )
    if len(words) == 1:
        return words[0] in hay
    start = 0
    while True:
        try:
            at = hay.index(words[0], start)
        except ValueError:
            return False
        pos, ok = at, True
        for want in words[1:]:
            # Only an article may sit between two words of the label. Any
            # wider window and "models agricultural" matches "models FOR
            # agricultural", which is how that phrase reached a letter.
            step = pos + 1
            while step < len(hay) and hay[step] in ("a", "an", "the"):
                step += 1
            if step < len(hay) and hay[step] == want:
                pos = step
            else:
                ok = False
                break
        if ok:
            return True
        start = at + 1


def repeats_clause(text, earlier, words=5):
    """True if `text` repeats a run of `words` content words from `earlier`.

    Five, not six: the two real sentences shared exactly "collected
    processed real-world sensor data" and diverged on the sixth word, so a
    six-word run missed the duplication it was written for.

    drop_echo compares whole sentences, so it missed "I collected and
    processed real-world sensor data" appearing in the body and then again,
    one paragraph later, as "I have also collected and processed real-world
    sensor data". The sentences differ; the claim does not.
    """

    def runs(blob):
        toks = [prose._stem(w) for w in evidence_lines._content_words(str(blob or "").lower())]
        return {tuple(toks[i : i + words]) for i in range(max(0, len(toks) - words + 1))}

    if not earlier or not text:
        return False
    mine = runs(text)
    return bool(mine and (mine & runs(earlier)))


def says_something_of_his_own(text, job, sections):
    """True if the sentence contains anything from HIS record.

    "I am drawn to the opportunity to create realistic computational
    life-science tasks and evaluate model-generated code, analyses, and
    experiments" is the job description with four words in front of it. It
    passed every grounding check, because every word in it IS in the
    posting - which is exactly the problem. The test has to be for content
    that came from facts.md and NOT from the posting, or a paste scores as
    grounded on the posting's own vocabulary.
    """

    # Hyphens are split first: letters write "sensor-data work" where
    # facts.md says "sensor data", and as one token it matches neither the user's
    # record nor the posting. Local to this check - _stems itself gates what
    # the letter may claim and is left alone.
    def flatten(blob):
        return str(blob or "").replace("-", " ").replace("/", " ")

    said = vocabulary._hard(prose._stems(flatten(text)))
    if not said:
        return False
    # The POSTING is flattened too. With the hyphens split on one side only,
    # the posting's "model-generated code" and "life-science tasks" did not
    # cancel "model" and "science", so a paragraph that was nothing but the
    # job description scored as grounded on two words it had taken from it.
    # The same one-sided-normalisation mistake as the title/body expansion.
    posting = vocabulary._job_vocab(
        {
            "title": flatten(job.get("title")),
            "tags": flatten(job.get("tags")),
            "description": flatten(job.get("description")),
        },
        chars=4000,
    )
    his = prose.permitted_words(sections)
    return bool((said & his) - posting)


_INTERN_WORDS = (
    "intern",
    "internship",
    "stage",
    "tirocinio",
    "trainee",
    "apprentice",
    "apprendistato",
    "praktikum",
)


def miscalls_the_role(text, job):
    """True if the letter calls the posting something the posting does not.

    "currently seeking an internship as a Data Engineer at SoundForge" was
    written about a full-time role. Whatever the user is looking for, telling an
    employer their job is an internship is a reason to stop reading.
    """
    low = str(text or "").lower()
    if not any(w in low for w in _INTERN_WORDS):
        return False
    hay = " ".join(
        [job.get("title") or "", job.get("tags") or "", (job.get("description") or "")[:4000]]
    ).lower()
    return not any(w in hay for w in _INTERN_WORDS)


# Magnitude adverbs the user never wrote. facts.md says "improve prediction
# accuracy"; two letters said "SIGNIFICANTLY improving prediction accuracy"
# and "significantly improved model accuracy". Nothing measured anything
# significant, and an employer who asks about it gets an awkward answer. The
# word is only allowed if the user's record uses it.
_MAGNITUDE = re.compile(
    r"\b(?:significant|significantly|substantial|substantially|dramatic|"
    r"dramatically|greatly|considerably|considerable|markedly|marked|vastly|"
    r"drastically|hugely|massively|enormously|remarkably|exceptionally|"
    r"notevolmente|sensibilmente)\b",
    re.I,
)


def overstates_magnitude(text, sections):
    """True if the sentence sizes a result in words the user's record does not."""
    found = _MAGNITUDE.findall(str(text or ""))
    if not found:
        return False
    # permitted_words is the existing answer to "is this word the user's?", so the
    # magnitude check asks it rather than inventing a second notion of what
    # the facts file contains.
    allowed = prose.permitted_words(sections)
    return any(prose._stem(w.lower()) not in allowed for w in found)


def tidy_prose(text, sections, job=None):
    """Drop sentences the model should not have written.

    This runs over the model's OWN paragraphs. The deterministic builders
    were already checked for both of these; the model's prose was not, and
    it is the model's prose that ships. Two real examples:

      "Relevant for a Python Engineer role."    - not a sentence
      "...significantly improving prediction accuracy."  - not the user's claim
    """
    kept = []
    for sentence in phrasing._SENTENCE.split(str(text or "")):
        trimmed = sentence.strip()
        if not trimmed:
            continue
        if prose.is_fragment(trimmed if trimmed.endswith(".") else trimmed + "."):
            continue
        if overstates_magnitude(trimmed, sections):
            continue
        # check_style FLAGS this one, which puts it in REVIEW.md and leaves
        # it in the letter. A flag is not good enough: these files are meant
        # to go out without being read. The regression case caught it still
        # shipping in a screening answer after the check was "wired in".
        if job is not None and miscalls_the_role(trimmed, job):
            continue
        kept.append(trimmed)
    return " ".join(kept).strip()


def label_covered(label, evidence):
    """Is every word of a label in the line it would name? One in three may
    be the posting's own wording; a two-word label must be wholly the user's."""
    lab = vocabulary._hard(prose._stems(label))
    ev = vocabulary._hard(prose._stems(evidence))
    return bool(lab) and len(lab) - len(vocabulary._family_hits(lab, ev)) <= len(lab) // 3


def near_label(pairs, job, title=""):
    """A posting requirement the user's record comes near but does not cover.

    Said as what it is - "asks for X, and the work above is the nearest part
    of my record to it" - never as "the X work above". Without it, a
    posting whose labels only half-match got a paragraph that could have
    been written from the title alone.
    """
    for pair in pairs:
        label = _clean_label(pair.get("requirement", ""))
        if (
            not label
            or foreign_phrase(label)
            or prose._stems(label) <= prose._stems(title)
            or not adds_posting_detail(label, job)
            or not (
                vocabulary._hard(prose._stems(label))
                & vocabulary._hard(prose._stems(pair.get("evidence", "")))
            )
        ):
            continue
        if not label_in_posting_words(label, job) and not label_is_quoted(label, job):
            vocab = vocabulary._job_vocab(job, chars=4000)
            if not all(st in vocab for st in vocabulary._hard(prose._stems(label))):
                continue
        return label
    return ""


def speakable_labels(pairs, job, limit=2):
    """Which requirement labels are worth putting in the letter, best first.

    Ordered by how much of the posting's own detail each one carries, so the
    letter leads with the thing that could only have come from reading it.
    """
    scored = []
    for i, pair in enumerate(pairs):
        label = _clean_label(pair.get("requirement", ""))
        if not label or foreign_phrase(label):
            continue
        detail = vocabulary._hard(prose._stems(label)) & posting_detail_stems(job)
        if not detail:
            # Free to say, so it says nothing. NOTE: _plain_fit checks this
            # again with adds_posting_detail. The two are layered and either
            # alone catches the common case, so removing just one breaks no
            # test - only removing both does. Kept deliberately: this one
            # changes which label is CHOSEN, the other stops a bad one being
            # spoken, and they fail differently when the pairs are odd.
            continue
        # EVERY content word of the label has to be the posting's. "models
        # agricultural" survived every other check because "models" was in
        # the posting and that was enough to count as detail - while
        # "agricultural" came from HIS evidence, not from the advert. A
        # requirement the employer never stated is not a requirement, and
        # the letter then told SoundForge their AI role is about agricultural
        # models. _job_vocab, so a translated label still passes.
        vocab = vocabulary._job_vocab(job, chars=4000)
        if not all(st in vocab for st in vocabulary._hard(prose._stems(label))):
            continue
        # ...and, on an English posting, it has to be a phrase the posting
        # actually uses rather than two of its words reassembled. "The models
        # agricultural work above" went out that way.
        #
        # Only when the label is in the posting's own words. An English
        # label for an Italian advert cannot be a verbatim quote, and
        # requiring one threw away "network and firewall management" for
        # "gestione della rete e dei firewall" - a correct label, and the
        # only specific thing in that letter. Language detection is not
        # needed to tell the two apart: a same-language label has all of its
        # words in the posting, a translated one does not.
        if label_in_posting_words(label, job) and not label_is_quoted(label, job):
            continue
        # A label may only describe the evidence if it is in the evidence -
        # and on a CONTENT word. "Kubernetes and Terraform" against evidence
        # about SQL reporting shares the word "and", which was enough to let
        # "Data Analyst asks for kubernetes and Terraform work" through with
        # nothing behind it.
        # Every word of the label must be in the line it names, not just
        # one: "pricing analysis" was put on a sentiment-analysis paper
        # because both say "analysis", and the letter called that paper "the
        # pricing analysis work above".
        if not label_covered(label, pair.get("evidence", "")):
            continue
        scored.append((-len(detail), i, label, pair))
    scored.sort()
    return [(label, pair) for _, _, label, pair in scored[:limit]]


def _plain_fit(job, pairs, gaps, skills=None, sections=None):
    """The argument, in one or two sentences, with no commentary.

    The previous version was three sentences of fixed prose with the job
    title slotted in, and four letters for four different jobs came out with
    an identical middle paragraph — the exact complaint this whole thing
    started from, recreated in my own template. It also editorialised ("I
    would rather make it on the record than on adjectives"), which is a
    remark about letter-writing in a voice that is not the user's.

    What varies between letters now is the content — the gap, the label, the
    work — not a rotating template.
    """
    if not pairs:
        return ""
    # "AI Solution Architect (m/w/d) asks for Python": a bracket in a title
    # is a gender marker or a reference code, never something to read out.
    title = re.sub(r"\s*\([^)]*\)", "", (job.get("title") or "this role")).strip() or "this role"
    # "Programmatore PLC Embedded e HMI per Automazione Industriale asks for
    # C++, which I work in." The opening has already named the role in full;
    # repeating a fifty-character title inside a sentence reads like a mail
    # merge. Matching still uses the full title — only the prose is shortened.
    spoken = title if (len(title) <= 34 and len(title.split()) <= 5) else "this role"
    reach = max((vocabulary.overlap_score(p["evidence"], job) for p in pairs), default=0.0)
    # Prefer a requirement that carries the posting's own detail over
    # whichever one happened to be matched first. "data analysis" for a Data
    # Analyst role is free; "SQL against a data warehouse" is not, and it is
    # the second one that makes the letter look read rather than generated.
    spoken_pairs = speakable_labels(pairs, job, limit=2)
    if spoken_pairs:
        label = spoken_pairs[0][0]
        pairs = [spoken_pairs[0][1]] + [p for p in pairs if p is not spoken_pairs[0][1]]
    else:
        # No label passed, so no label is spoken. Falling back to the raw
        # requirement here is how "Data Analyst asks for kubernetes and
        # Terraform work" went out: the fallback skipped the two checks that
        # would have stopped it - is it in the evidence, does it tell the
        # reader anything the title did not. "The work above" is the honest
        # wording when nothing qualifies.
        label = ""
    if (
        not label
        or prose._stems(label) <= prose._stems(title)
        or reach < REACH
        or foreign_phrase(label)
        or not adds_posting_detail(label, job)
    ):
        # A weak fit must not be dressed in the posting's vocabulary, and an
        # Italian ad's vocabulary must not be dressed in an English letter.
        label = ""
    # "The Python work above is most of what Machine Learning Engineer asks
    # for" was pointing at two preprocessing bullets with no Python in them.
    # A label may only describe the evidence if it is in the evidence.
    # Same rule as choosing the label: "the network and firewall management
    # work above" named a network-maintenance line with no firewall in it.
    if label and not label_covered(label, pairs[0]["evidence"]):
        thing_label = ""
    else:
        thing_label = label
    thing = f"the {thing_label} work above" if thing_label else "the work above"

    # A second label, when there is genuinely a second relevant thing. The
    # paragraph the letter exists for should not be one sentence if there is
    # more to say — but it should not be padded either.
    second = ""
    if len(spoken_pairs) > 1:
        lab2 = spoken_pairs[1][0]
        # Same title check as the first label, or you get "the frontend
        # Developer work sits alongside it" in a Frontend Developer letter.
        if (
            lab2
            and lab2.lower() != label.lower()
            and reach >= REACH
            and not prose._stems(lab2) <= prose._stems(title)
            and not foreign_phrase(lab2)
            and adds_posting_detail(lab2, job)
        ):
            second = lab2

    # Which wording. Chosen from the job itself rather than rotated, so the
    # same posting always reads the same way and two different postings do
    # not come out word for word identical — which is what three letters for
    # three different jobs did, with only the title swapped.
    pick = sum(ord(c) for c in (title + str(job.get("company") or ""))) % 3

    # An Italian gap cannot be named in an English letter, but it is still a
    # gap. Dropping it silently flipped a retail posting from "I have not
    # done this" to "the work above is most of what it asks for", which is
    # the opposite claim.
    had_gaps = bool(gaps)
    gaps = [g for g in (gaps or []) if not foreign_phrase(str(g))]
    if gaps:
        gap = prose._decapitalise(str(gaps[0]).rstrip("."))
        bodies = [
            f"The posting asks for {gap}, which I have not done directly. "
            f"{thing[0].upper()}{thing[1:]} is the nearest thing to it in my "
            f"record, and I would rather say so than claim otherwise.",
            f"I have not worked on {gap}, and I am not going to pretend "
            f"otherwise. What I can point at is {thing}, which covers "
            f"neighbouring ground.",
            f"I have not worked with {gap} directly. {thing[0].upper()}"
            f"{thing[1:]} is what sits closest to it in my record.",
        ]
        out = bodies[pick]
        if second:
            out += f" The {second} work is the other half of what I would bring."
        return out

    named = [k for k in (skills or [])][:3]
    label_sub = ""

    def _list(items):
        items = list(items)
        return items[0] if len(items) == 1 else ", ".join(items[:-1]) + f" and {items[-1]}"

    listed = _list(named) if named else ""

    # A skill the posting names in so many words is a checkable match, so it
    # is worth saying even when the bullets do not line up and even when
    # there was a gap this letter could not name in English. The user asked not to
    # have the conceding paragraph applied indiscriminately: "sometimes I am
    # the user, I am qualified for the job."
    #
    # Two different situations hide behind one skill match, though. A
    # ServiceNow Administrator posting scored 0.250 on bullet overlap and got
    # "though it is not the same work" — while the user's record says in as many
    # words that the user managed system administration on ServiceNow. That is the
    # same work. The separator is whether the skill the posting named also
    # appears in the evidence this letter is citing.
    cited = " ".join(p["evidence"] for p in pairs[:3])
    # The bullet text alone was never enough: a bullet about a moisture sensor
    # does not contain the word "Python", so this list came back empty for
    # every posting, including one scoring 0.750 where the cited bullet's own
    # tools were exactly what the ad asked for. The entry's tools line closes
    # that gap without guessing.
    built_with = prose._stems(
        " ".join(vocabulary.tools_behind([p["evidence"] for p in pairs[:3]], sections or {}))
    )
    in_evidence = [
        k
        for k in named
        if (prose._stems(k) & prose._stems(cited)) or (prose._stems(k) & built_with)
    ]

    # Naming a tool the posting asked for, on work that was actually built
    # with it, is the strongest and most checkable sentence available — so it
    # wins at any reach, not only when the bullets match badly. Gating it on
    # a weak fit left a visualisation posting being answered with "the work
    # above is most of what it asks for" while Tableau, Matplotlib and
    # Seaborn sat unmentioned in the entry's own tools line.
    if in_evidence:
        shown = _list(in_evidence)
        them = "them" if len(in_evidence) > 1 else "it"
        # The second phrasing used to open with the list as its subject:
        # "Python, Pandas and SQL is what the posting asks for, and them is
        # what the work above was built with." A list is plural and "them"
        # is not a subject pronoun, so the sentence needed number agreement
        # it did not have. Leading with the posting instead makes the subject
        # singular whatever the list length, and "that" works for both.
        said = [
            f"{_cap(spoken)} asks for {shown}, and the work above is where I have used {them}.",
            # Not "that is what the work above was built with": cited over a
            # ServiceNow line, a networking line and an LSTM paper, only one
            # of the three was ServiceNow work. "Used it in" is true of one.
            f"The posting asks for {shown}, and I used {them} in the work above.",
            f"I used {shown} in the work above, and {spoken} asks for {them}.",
        ][pick]
        # The follow-on sentence names a second requirement; after a sentence
        # that has just listed the tools, it repeated itself.
        return said

    if named and (reach < REACH or had_gaps):
        # The posting names something the user has, but none of the work the user can
        # point at used it. "Programmatore Python" was being answered with
        # two remote-work bullets because Python lives in the skills section
        # and nothing looked there.
        return (
            f"{_cap(spoken)} asks for {listed}, which I work in. "
            f"{thing[0].upper()}{thing[1:]} is the closest my record comes "
            f"to the problem described, though it is not the same work."
        )

    if reach < REACH or had_gaps:
        bodies = [
            f"My record does not line up with {spoken} point for point. "
            f"{thing[0].upper()}{thing[1:]} is the part of it that comes "
            f"closest.",
            f"I will not claim {spoken} is a direct match for what I have "
            f"done. {thing[0].upper()}{thing[1:]} is the nearest part of my "
            f"record, and I would rather you judge the distance yourself.",
            f"What I have done is adjacent to {spoken} rather than the same "
            f"thing. {thing[0].upper()}{thing[1:]} is where the overlap is.",
        ]
        return bodies[pick]

    # No surviving label and nothing else to say produced "The work above is
    # what Programmatore Python is mostly asking for" — a sentence that
    # asserts a match without naming one thing, which is the weakest
    # paragraph in the letter and the one the letter exists for. A named
    # skill the posting actually asks for is specific and checkable, so when
    # the requirement label did not survive, say that instead.
    if not label and named:
        label_sub = listed

    near = "" if (label or named) else near_label(pairs, job, title)
    if near:
        return (
            f"{_cap(spoken)} asks for {prose._decapitalise(near)}, and the work "
            f"above is the nearest part of my record to it."
        )

    bodies = [
        # Never a verdict: "is most of what X asks for" and "is what X is
        # mostly asking for" went to a Head of AI Native Operations posting
        # over three lines of a student's record. How much of the job the user
        # covers is the employer's call; where the user's record touches it is not.
        f"{thing[0].upper()}{thing[1:]} is where my record meets what {spoken} asks for.",
        # A posting asks for a skill, not for "the work above".
        # No "I have spent..." here: it reads as a claim about the user's history
        # and gets held to the record's vocabulary, which it cannot meet.
        (
            f"{_cap(spoken)} asks for {spoken_label(label)}, which is what the "
            f"work above describes."
            if label
            # Reached only when none of the named skills is behind the cited
            # work (that case returned above), so it must not say the work used
            # them: "Revenue Operations Analyst asks for Excel, and the work
            # above is where I have used it" - over a sensor project and a
            # paper, neither of which used Excel. The user's skills list says the user
            # works in it, and that is all that may be said.
            else (
                f"{_cap(spoken)} asks for {label_sub}, which I work in. "
                f"{thing[0].upper()}{thing[1:]} is where my record meets the rest "
                f"of the posting."
                if named
                else f"{thing[0].upper()}{thing[1:]} is the part of my record closest "
                f"to what {spoken} asks for."
            )
        ),
        f"The overlap with {spoken} is {thing}, and that is the work I would "
        f"be carrying into the role.",
    ]
    out = bodies[pick]
    # "asks for Python, PyTorch and Pandas ... The Python work sits alongside
    # it" — the second label was already in the list the first sentence read
    # out, so the sentence added nothing but length.
    if second and not (label_sub and prose._stems(second) & prose._stems(label_sub)):
        out += f" The {second} work sits alongside it."
    return out


BODY_PROMPT = """A candidate is applying for this job: {title}

These are the things from his record that this employer asked for. They are
copied word for word from his file; do not add a tool, a number, a place or
an outcome that is not written here:

{evidence}

Write ONE paragraph of 85 to 120 words covering them. Not a list — a
paragraph. First person, past tense, saying what the work was and what came
of it.

Begin at most one sentence with "I": vary how the others open. Do not add a
sentence about what it all demonstrates, and do not mention the company.
Do not describe him with adjectives, and do not use the words: aligns,
passionate, eager, leverage, cutting-edge, dynamic, robust, seamless,
excited, well-suited.

Write the paragraph and nothing else. Plain prose, no JSON, no quotes."""


def drop_echo(text, already_said, overlap=0.7):
    """Remove sentences that repeat something the letter has just said."""
    said = {w for w in prose._stems(already_said) if len(w) > 3}
    if not said:
        return text
    head = [
        prose._stem(w)
        for w in evidence_lines._content_words(already_said)
        if len(w) > 3 and w not in prose._LETTER_FILLER
    ][:4]
    kept = []
    for sentence in phrasing._SENTENCE.split(text or ""):
        words = [
            prose._stem(w)
            for w in evidence_lines._content_words(sentence)
            if len(w) > 3 and w not in prose._LETTER_FILLER
        ]
        if len(words) >= 4 and sum(1 for w in words if w in said) / len(words) >= overlap:
            continue
        # Or it simply opens the same way: "I am a Master's student in
        # Computer Engineering..." twice in two sentences.
        if head and len(words) >= 4 and words[:4] == head:
            continue
        if sentence.strip():
            kept.append(sentence.strip())
    return " ".join(kept).strip()
