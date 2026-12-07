"""Sentence-level cleaning: fragments, grounding, first person."""

import json
import re

from jobhunt.letters import evidence_lines, factbase, fit_paragraph, llm, phrasing, vocabulary

# --------------------------------------------------------- letter body
#
# Every letter read the same: "my job A, my job B", whatever the posting.
# The cause was structural, not a bad prompt. letter_body was free prose from
# a small local model given a seventy-line instruction with eight keys, and
# nothing in the code required the result to mention the job at all. So it
# fell back to the shape it knew: a recital of the same two roles.
#
# The one genuinely job-specific thing in the draft is "matched" — the
# posting's own requirements, each paired with evidence copied from facts.md.
# The letter is now built from those, one short model call per requirement.
# A small model can write one grounded paragraph; it cannot write a whole
# tailored letter. And because the requirements come from the posting, two
# different jobs cannot produce the same letter.

PARAGRAPH_PROMPT = """This employer asks for: {requirement}

What the applicant actually did. This is the ONLY material you may use; do
not add a tool, a number, a place or an outcome that is not written here:
{evidence}

Write ONE paragraph of 55 to 85 words, first person, past tense.
Say what the work was, what he did, and what came of it.
{ending}

Do not describe him with adjectives. Do not use the words: aligns, passionate,
eager, leverage, cutting-edge, dynamic, robust, seamless, excited, well-suited.
Do not mention the company's name.

Write the paragraph itself and nothing else. Plain prose: no JSON, no braces,
no key names, no quotation marks around it, no heading, no "Here is"."""


# Three paragraphs that all end "This experience demonstrates X, crucial for a
# Y role" read as a form letter even when each one is true. Only the last
# paragraph draws the line to the job; the others just tell what happened.
_ENDINGS = (
    "Stop when the story is told. Do not add a sentence about what it "
    "demonstrates or why it suits the role — that comes later in the letter.",
    "Stop when the story is told. Do not add a sentence about what it "
    "demonstrates or why it suits the role.",
    "Finish with ONE short clause naming what that work means for a {title} "
    "role. One clause, not a sentence of praise.",
)


def usable_matches(draft, sections):
    """Requirement/evidence pairs whose evidence really is in facts.md.

    The model is asked to copy evidence word for word. When it paraphrases
    instead, match_fact snaps it back to the real sentence; when it invented
    the evidence outright, the pair is dropped rather than written up.
    """
    permitted = factbase.all_fact_strings(sections)
    out, seen = [], set()
    for m in draft.get("matched") or []:
        req = str(m.get("requirement", "")).strip()
        eva = str(m.get("evidence", "")).strip()
        if not req or not eva:
            continue
        canonical = evidence_lines.match_fact(eva, permitted)
        if not canonical or canonical in seen:
            continue  # invented, or already used for another point
        seen.add(canonical)
        out.append({"requirement": req, "evidence": canonical})
    # A profile line ("Master's student in Computer Engineering with
    # experience across...") is a description, not something the user did. It read
    # badly as the first sentence of the evidence paragraph, right under an
    # opening that had just said the same thing. Concrete achievements first.
    out.sort(key=lambda p: is_fragment(first_person(p["evidence"])))
    return out


def matching_skills(job, sections, limit=4):
    """Skills the user has that this posting names.

    "Programmatore Python" matched nothing, because Python is in the user's skills
    section and the matcher only ever looked at experience bullets. Every
    bullet scored 0.000, the ranking fell back to file order, and the letter
    argued a Python job from two remote-work bullets. A named skill is a real,
    checkable match and the letter should be allowed to say so.
    """
    sec = sections.get("skills") or {}
    skills = list(sec.get("bullets") or [])
    for _, group in (sec.get("groups") or {}).items():
        skills += list(group)
    # _stems, not _stems_wide. The synonym table exists to rank bullets, and
    # letting it in here produced "Junior Data Analyst asks for Python,
    # PyTorch and Pandas" for a posting that named Python and Pandas only:
    # Python expands to pytorch for ranking, and the sentence then claimed
    # the employer had asked for something it never mentioned. A named skill
    # is only claimed when the posting actually says the word.
    wanted = _stems(
        " ".join(
            [job.get("title", ""), job.get("tags", "") or "", (job.get("description") or "")[:3000]]
        )
    )
    out = []
    for raw in skills:
        for piece in re.split(r"[,;/]| and ", str(raw)):
            piece = piece.strip(" .·-")
            # Only a specific, named skill: "programming" matching "programmer"
            # is not evidence of anything.
            if len(piece) < 2 or len(piece.split()) > 3:
                continue
            if _stems(piece) & wanted and piece not in out:
                out.append(piece)
    return out[:limit]


_SOFT_BULLET = re.compile(
    r"\b(?:remotely|remote|multinational|time\s+zones|teams?|collaborat\w*|"
    r"communicat\w*|interpersonal|cross-cultural|stakeholders?)\b",
    re.I,
)


_TECHNICAL = re.compile(
    r"\b(?:python|java|javascript|sql|c\+\+|rust|developer|programmer|"
    r"programmator\w*|sviluppator\w*|engineer|ingegner\w*|machine|learning|"
    r"data|analyst|analista|software|cloud|security|devops)\b",
    re.I,
)


def soft_skill_only(bullet):
    """A bullet about working with people rather than about doing the work."""
    return bool(_SOFT_BULLET.search(bullet or "")) and not _TECHNICAL.search(bullet or "")


def trim_to_relevant(pairs, job):
    """Drop evidence that does not belong in THIS letter.

    Three bullets regardless of fit is how "I reviewed microwave techniques
    and their limitations for non-invasive soil moisture monitoring" ended up
    in a cybersecurity application — worse than silence, because it reads as
    never having opened the job ad. When nothing matches well, one piece of
    nearly-relevant evidence beats three pieces of noise.
    """
    if not pairs:
        return pairs
    technical = bool(
        _TECHNICAL.search(" ".join([job.get("title", ""), (job.get("description") or "")[:1500]]))
    )
    scored = sorted(
        pairs,
        key=lambda p: (
            technical and soft_skill_only(p["evidence"]),  # soft skills last
            -vocabulary.rank_score(p["evidence"], job),
        ),
    )
    # Two bullets that say the same thing read as one sentence stuttering:
    # "I am experienced working remotely with multinational teams, and
    # collaborated remotely with multinational teams across time zones."
    # Exact-match dedup never saw it; they are different strings.
    deduped = []
    for pair in scored:
        words = _stems(pair["evidence"])
        if any(
            words
            and len(words & _stems(k["evidence"])) / min(len(words), len(_stems(k["evidence"])))
            >= 0.6
            for k in deduped
        ):
            continue
        deduped.append(pair)
    scored = deduped
    best = vocabulary.rank_score(scored[0]["evidence"], job)
    if best < 0.2:
        return scored[:2]  # weak fit: say less, not more
    keep = [scored[0]] + [
        p for p in scored[1:] if vocabulary.rank_score(p["evidence"], job) >= max(0.1, best * 0.35)
    ]
    # A floor of two, when a second piece of evidence has any relevance at
    # all. The relative bar is taken from the best bullet, and on an Italian
    # stage advert the best was the summary line at 0.404 - which is then
    # dropped as an echo of the opening, because the opening already says the user
    # is a Computer Engineering master's student. That left the bar at 0.141
    # with nothing above it, one bullet in the letter and 51 words on the
    # page. Padding with zero-scoring bullets is the opposite error, so only
    # evidence that scores at all is used.
    if len(keep) < 2:
        for pair in scored[1:]:
            if pair in keep:
                continue
            if vocabulary.rank_score(pair["evidence"], job) > 0:
                keep.append(pair)
            if len(keep) >= 2:
                break
    return keep[:3]


def label_for(bullet, requirements, job):
    """Which of the posting's requirements this bullet actually answers.

    Labels were assigned by position, so the data-visualisation bullet came
    out as "the python work described above" — the first label in the list,
    not the one it matches.
    """
    words = vocabulary._stems_wide(bullet)
    best, score = None, 0.0
    for req in requirements:
        rw = vocabulary._stems_wide(req)
        if not rw:
            continue
        hit = len(rw & words) / len(rw)
        if hit > score:
            best, score = req, hit
    if best:
        return best
    # Nothing in the posting's own words matches, so name the work from the
    # bullet itself — "the data visualization work above" beats "the work
    # above", and beats repeating the job title back at them.
    own = [
        w
        for w in evidence_lines._content_words(bullet)
        if len(w) > 3 and w not in _LETTER_FILLER and w not in _CV_VERBS
    ][:2]
    return " ".join(own) if own else (job.get("title") or "this role")


def evidence_pairs(job, draft, sections):
    """Requirement/evidence pairs, with a floor under them.

    When the model returns no matches — or invents all of them, which comes to
    the same thing after validation — the letter used to collapse to an
    opening and a sign-off. Twenty words. The posting still has words in it
    and the record still has bullets in it, so the pairing can be made
    without the model at all: rank the user's bullets by overlap with the posting
    and use the posting's own requirements as the labels.
    """
    candidates = evidence_lines.candidate_bullets(sections)
    pairs = usable_matches(draft, sections)

    if pairs and candidates:
        # The model picks the evidence, and it picks badly: for a posting
        # called "AI & Data Innovator" it chose ML models and remote work and
        # left out the data analysis bullet entirely. Its choices are a
        # suggestion, not the final word.
        #
        # Selected in ONE pass. Trimming and topping up in sequence fought
        # each other — topping up filled the slots with the model's weak
        # picks, the trim then removed them, and the letter came out at 53
        # words with one bullet in it.
        reqs = [str(r) for r in (draft.get("requirements") or []) if str(r).strip()]
        reqs += [
            str(m.get("requirement", ""))
            for m in (draft.get("matched") or [])
            if str(m.get("requirement", "")).strip()
        ]

        pool, seen = [], set()
        for bullet in [p["evidence"] for p in pairs] + vocabulary.rank_by_overlap(
            candidates, job, limit=8
        ):
            if bullet in seen or is_fragment(first_person(bullet)):
                continue
            seen.add(bullet)
            pool.append({"requirement": label_for(bullet, reqs, job), "evidence": bullet})
        pairs = trim_to_relevant(pool, job) or pairs

    if pairs:
        # Relabel everything, not just what was added here. Labels came
        # straight from the model and did not have to describe the bullet
        # they sat on: "the python work described above" over a paragraph
        # about data visualisation.
        reqs = [str(r) for r in (draft.get("requirements") or []) if str(r).strip()]
        reqs += [
            str(m.get("requirement", ""))
            for m in (draft.get("matched") or [])
            if str(m.get("requirement", "")).strip()
        ]
        if reqs:
            for p in pairs:
                p["requirement"] = label_for(p["evidence"], reqs, job)

        return trim_to_relevant(pairs, job)
    if not candidates:
        return []
    ranked = [
        b for b in vocabulary.rank_by_overlap(candidates, job) if not is_fragment(first_person(b))
    ][:3]
    if not ranked:
        ranked = vocabulary.rank_by_overlap(candidates, job)[:3]
    reqs = [str(r) for r in (draft.get("requirements") or []) if str(r).strip()]
    # By the posting term each bullet actually answers, not by position. The
    # positional version labelled an ML bullet "data analysis" because that
    # happened to be first in the list.
    pairs = [{"requirement": label_for(b, reqs, job), "evidence": b} for b in ranked]
    pairs = trim_to_relevant(pairs, job)
    draft["_pairs_fallback"] = True
    return pairs


_JSON_WRAP = re.compile(r'^\s*[\{\[]\s*"[\w ]+"\s*:\s*"(?P<body>.*)"\s*[\}\]]\s*$', re.S)


def unwrap_prose(text):
    """Get the sentence out of {"paragraph": "..."} if a model wrapped it.

    A letter went out with the braces and the key name printed in it. The
    cause is fixed upstream, but nothing that reaches a PDF should depend on
    one fix holding: anything still shaped like JSON is unwrapped here, and
    if it cannot be unwrapped it is rejected rather than printed.
    """
    text = llm.strip_think(text).strip()
    if not text or text[0] not in "{[":
        return text
    try:
        data = json.loads(text)
    except (ValueError, TypeError):
        m = _JSON_WRAP.match(text)  # truncated or lightly malformed
        if m:
            return m.group("body").replace('\\"', '"').replace("\\n", " ").strip()
        return ""  # unusable: never print braces
    while isinstance(data, list) and data:
        data = data[0]
    if isinstance(data, str):
        return data.strip()
    if isinstance(data, dict):
        for value in data.values():
            if isinstance(value, str) and len(value.split()) >= 10:
                return value.strip()
    return ""


def _stem(word):
    """Crude stemmer, so a tense change is not read as a new claim.

    facts.md says "Developed ML models"; a letter saying "I worked on
    developing ML models" was being marked down for inventing the word
    "developing". Same for analysed/analyzed. This is not linguistics, it
    just has to stop the grounding check punishing honest paraphrase.
    """
    w = word.lower().replace("ise", "ize").replace("yse", "yze")
    for suffix, keep in (("ing", 5), ("ed", 4), ("es", 4), ("s", 3)):
        if len(w) > keep and w.endswith(suffix) and not w.endswith("ss"):
            return w[: -len(suffix)]
    return w


def _stems(text):
    return {_stem(w) for w in evidence_lines._content_words(text)}


# A sentence needs a subject and a finite verb. Small models emit trailing
# fragments — "Using tools like Tableau and Python." — which are true, and
# still not sentences. Everything here is about catching that cheaply, not
# about parsing English.
_FINITE = re.compile(
    r"(?<!\w)(?:i|we|it|that|which|there|they|he|she|this|who)\s+\w+"
    # "I'm applying", "I've worked", "you're looking": a contraction is a
    # subject and a verb in one word.
    r"|(?<!\w)(?:i|we|you|they|he|she|it|that|there|who)['’](?:m|re|ve|d|ll|s)(?!\w)"
    r"|(?<!\w)(?:is|are|was|were|has|have|had|can|could|will|would|may|might|"
    r"do|does|did|am)(?!\w)"
    # Present-tense verbs that carry a sentence with a noun-phrase subject:
    # "The same goes for machine learning." was being thrown out as a
    # fragment by a detector I wrote, in a paragraph I wrote.
    r"|(?<!\w)(?:goes|go|covers|cover|speaks|speak|means|mean|applies|apply|"
    r"includes|include|involves|involve|describes|describe|requires|require|"
    r"comes|come|remains|remain|sits|sit|matters|matter|counts|count|"
    r"shows|show|points|point|carries|carry|runs|run|needs|need|"
    r"gives|give|takes|take|makes|make|fits|fit|works|work)(?!\w)",
    re.I,
)


# A sentence that starts with one of these is the tail of a sentence whose
# head was removed: "which I led to improve prediction accuracy, as evidenced
# by..." went out in a screening answer exactly like that.
_ORPHAN_START = re.compile(
    r"^\s*(?:which|whom|whose|and|but|or|as|so|because|while|although|though|"
    r"where|when|thus|hence|also|then)\b",
    re.I,
)


# "That" opens a sentence legitimately as a subject — "That is the whole of my
# case" — and illegitimately as a relative pronoun whose head was trimmed off:
# "that I led to improve prediction accuracy". Only the second is an orphan.
_RELATIVE_START = re.compile(r"^\s*(?:that|this|these|those)\s+(?:i|we|he|she|they|it|you)\b", re.I)


# "It is crucial for an AI & Data Innovator role." — a relevance assertion
# whose subject was deleted with the sentence before it.
_STRANDED = re.compile(
    r"^\s*(?:it|this|that|these|those|they)\s+(?:is|are|was|were|would|will)\b", re.I
)


# A subject followed by a finite verb, which makes a clause that can stand
# on its own. Used only to rescue a sentence that opens on a subordinate
# clause; it is not a general grammar check.
# Deliberately no "which" or "that": a relative pronoun cannot head an
# independent clause, and including them rescued "Which is what the work
# above describes." - a fragment.
_SUBORDINATOR = re.compile(
    r"^\s*(?:as|while|although|though|because|when|whenever|where|if|since|"
    r"before|after|unless|whereas)\b",
    re.I,
)


def _completes_clause(s):
    """Does something after the subordinate clause stand on its own?

    A pronoun subject was the only thing accepted, so "While my record does
    not mention X, MY BACKGROUND suggests Y" - a noun-phrase subject - was
    called a dangling fragment. That both mislabels the real problem with
    that sentence and would delete a correctly built one of the same shape.
    """
    if _INDEPENDENT.search(s):
        return True
    # No verb list. _FINITE is an enumeration too, and "suggests" was not in
    # it, so "While my record does not mention X, my background SUGGESTS Y"
    # was still called a fragment. Chasing verbs one at a time is the same
    # mistake twice.
    #
    # So this errs toward keeping the sentence: a subordinate clause followed
    # by a comma and a substantial remainder is treated as complete. That is
    # the right direction for a fragment test - condemning a real sentence
    # loses true content silently, while a bad sentence that happens to be
    # grammatical is caught by the check built for what is actually wrong
    # with it. The sentence above is a false denial of the user's own record, and
    # the denial check is what should be stopping it.
    rest = s.split(",", 1)[1] if "," in s else ""
    return len(rest.split()) >= 4


_INDEPENDENT = re.compile(
    r"\b(?:I|we|they|he|she|it|this)\s+"
    r"(?:also\s+|then\s+|have\s+|had\s+|am\s+|was\s+|were\s+|are\s+|is\s+)?"
    r"[a-z]{2,}",
    re.I,
)


def is_fragment(sentence):
    """True if this is a dangling phrase rather than a sentence."""
    s = (sentence or "").strip()
    if not s:
        return True
    # Courtesy formulas are sentences in a letter, verb or no verb.
    if re.match(r"(?i)^(?:thank you|thanks|many thanks|please)\b", s):
        return False
    if len(s.split()) < 4:
        return True
    if _RELATIVE_START.search(s):
        return True
    # "which I led to improve prediction accuracy here" opens on a relative
    # pronoun and contains "I led", so an independent-clause test rescued it.
    # Only a SUBORDINATING conjunction can head a complete sentence; a
    # relative pronoun never can, whatever follows it.
    if _ORPHAN_START.search(s) and (not _SUBORDINATOR.match(s) or not _completes_clause(s)):
        # A leading subordinate conjunction is only a dangling phrase when
        # nothing follows it that could stand alone. "As a Research Assistant
        # at Eastbridge Institute I developed ML models" is a complete
        # sentence, and this rule deleted it - the third time a detector here
        # has thrown away a correct sentence of my own.
        return True
    if _STRANDED.search(s):
        # A pronoun subject is fine in a long sentence that explains itself,
        # but "It is crucial for an X role." refers to something no longer
        # on the page.
        content = [
            w for w in evidence_lines._content_words(s) if len(w) > 3 and w not in _LETTER_FILLER
        ]
        # A stranded sentence is short AND self-contained-free: no relative
        # clause carrying its own meaning. "It is crucial for an X role" is
        # stranded; "This is the part of my record that covers the work you
        # describe" is a sentence, and counting content words alone could not
        # tell them apart.
        has_clause = re.search(r"\s(?:that|which|who|where|because)\s", s, re.I)
        if len(content) < 4 and not has_clause and len(s.split()) < 14:
            return True
    return not _FINITE.search(s)


def trim_clauses(sentence, allowed, floor=0.7):
    """Drop an invented clause without losing the true sentence around it.

    "...managed system administration on ServiceNow, overseeing cloud
    infrastructure and digital workflows" scored 78% as a whole sentence,
    because the true half carried the false half over the line. Scoring each
    comma-separated clause on its own catches it: the last clause is 0%.
    """
    parts = [p.strip() for p in re.split(r",\s*", sentence) if p.strip()]
    if len(parts) < 2:
        return sentence
    kept = []
    for part in parts:
        words = [
            w for w in evidence_lines._content_words(part) if len(w) > 3 and w not in _LETTER_FILLER
        ]
        if len(words) < 4:
            kept.append(part)  # too short to carry a claim alone
            continue
        if sum(1 for w in words if _stem(w) in allowed) / len(words) >= floor:
            kept.append(part)
    if not kept or len(kept) == len(parts):
        return sentence if len(kept) == len(parts) else ""
    # The head of the sentence carries its subject. Dropping it left "which I
    # led to improve prediction accuracy, as evidenced by..." in a screening
    # answer — a relative clause with nothing to relate to. If the first
    # clause has to go, the sentence goes.
    if kept[0] is not parts[0]:
        return ""
    out = ", ".join(kept)
    out = re.sub(r"[\s,]+(?:and|but|or|while|with)\s*$", "", out).strip(" ,;")
    return (out + ".") if out and not out.endswith((".", "!", "?")) else out


def keep_grounded(text, allowed, floor=0.7, job_allowed=None):
    """Drop sentences whose substance is not in the permitted source.

    What made the letters read like satire turned out to be the same thing
    that made them untrue. "contributing to more effective treatment plans",
    "improved project timelines and client satisfaction", "enhancing
    cross-cultural communication and problem-solving skills" — none of that
    is in facts.md. The model pads a thin sentence with invented outcomes,
    and padding is what makes prose sound like a form letter. Cutting the
    invention cuts the satire: what is left is shorter and true.
    """
    kept = []
    for sentence in phrasing._SENTENCE.split(text or ""):
        words = [
            w
            for w in evidence_lines._content_words(sentence)
            if len(w) > 3 and w not in _LETTER_FILLER
        ]
        if len(words) < 4:
            kept.append(sentence.strip())  # too short to carry a claim
            continue
        # A sentence about what the user DID is scored against the record alone.
        # Lending it the posting's vocabulary is how "I managed system
        # administration on ServiceNow, overseeing cloud infrastructure and
        # digital workflows" got through: "cloud" and "digital" came from the
        # job ad, not from anything the user did. Only a sentence about relevance
        # may borrow the posting's words.
        source = allowed
        if job_allowed is not None and not fit_paragraph.is_history_claim(sentence):
            source = allowed | job_allowed
        # Trim invented clauses BEFORE judging the sentence, so a true clause
        # is not thrown away with the false one it was sitting next to.
        candidate = sentence.strip()
        if fit_paragraph.is_history_claim(candidate):
            candidate = trim_clauses(candidate, source, floor)
            words = [
                w
                for w in evidence_lines._content_words(candidate)
                if len(w) > 3 and w not in _LETTER_FILLER
            ]
        if not candidate or len(words) < 3 or is_fragment(candidate):
            continue
        hits = sum(1 for w in words if _stem(w) in source)
        if hits / len(words) >= floor:
            kept.append(candidate)
    return " ".join(k for k in kept if k).strip()


def permitted_words(sections, *extra):
    """The vocabulary a claim may be built from.

    The tools: lines are deliberately NOT in all_fact_strings, so "embedded C"
    and "signal processing" are not globally sayable. They are added here only
    for the specific bullets being cited, which is what keeps a tool attached
    to the project that used it: cite the sensor work and embedded C becomes
    sayable, cite the tweet study and it does not.
    """
    scoped = vocabulary.tools_behind([str(e or "") for e in extra], sections)
    return _stems(
        " ".join(factbase.all_fact_strings(sections))
        + " "
        + " ".join(str(e or "") for e in extra)
        + " "
        + " ".join(scoped)
    )


def _paragraph_ok(text, sections, allowed=None, minimum=11, job_allowed=None):
    """A paragraph has to stand on its own before it goes in the letter."""
    text = phrasing.sendable(" ".join(unwrap_prose(text).split()))
    if "{" in text or "}" in text or '":' in text:
        return ""  # still structured: do not print it
    if fit_paragraph.not_english(text):
        return ""  # answered in the posting's language, not the user's own
    if phrasing.check_style(text, sections):
        text = phrasing.strip_bad_sentences(text, sections)
    if allowed is not None:
        text = keep_grounded(text, allowed, job_allowed=job_allowed)
    # Short is fine. A true sentence of fourteen words beats a padded one of
    # ninety: the padding was the part that read like a form letter.
    if len(text.split()) < minimum:
        return ""  # what survived is not a sentence
    return text


_PLAIN_FORMS = (
    "{evidence}. That is the part of my record that speaks to {req}.",
    "You ask for {req}. The closest thing I have done is this: {evidence}.",
    "On {req}: {evidence}.",
)


# Proper nouns with no internal capital to give them away. Built from the
# facts file at parse time, so a skill the user adds is protected without my
# touching this list: "The python work sits alongside it" went out because
# Python looks exactly like an ordinary word to the rule below.
_PROPER = set()


# Ordinary words that turn up inside product names.
_NOT_PROPER = frozenset(
    (
        "tools",
        "tool",
        "studio",
        "server",
        "cloud",
        "data",
        "learn",
        "learning",
        "lab",
        "labs",
        "suite",
        "platform",
        "core",
        "base",
        "flow",
        "stack",
        "code",
        "script",
        "web",
        "net",
        "one",
        "pro",
        "plus",
        "open",
        "office",
    )
)


def _decapitalise(text):
    """Lower the first letter mid-sentence, unless it is a name.

    SQL and ServiceNow must survive, "Requirements gathering" should not
    shout, and Python must not become python.
    """
    first = text.split(" ", 1)[0] if text else ""
    # Any capital after the first letter means a name or an acronym:
    # ServiceNow, SQL, PyTorch, JavaScript. Leave those exactly as written.
    # And "I" is always "I" — "i managed system administration" went out once.
    if not text or first == "I" or any(c.isupper() for c in first[1:]):
        return text
    if first.strip(",.;:").lower() in _PROPER:
        return text
    return text[0].lower() + text[1:]


# Resume bullets are written as "Led X", "Assisted in Y". Dropped into a
# letter they read as a pasted CV line, so they are turned into sentences —
# but only when the first word is unmistakably a past-tense verb. "ML models
# for agricultural applications" must not become "I ML models".
_CV_VERBS = {
    "led",
    "built",
    "ran",
    "wrote",
    "managed",
    "developed",
    "conducted",
    "assisted",
    "collected",
    "designed",
    "implemented",
    "supported",
    "analysed",
    "analyzed",
    "created",
    "delivered",
    "maintained",
    "reviewed",
    "improved",
    "deployed",
    "automated",
    "published",
    "presented",
    "trained",
    "tested",
    "processed",
    "handled",
    "coordinated",
    "produced",
    "aided",
    "co-authored",
    "raised",
    "designed",
}


# These end in -ed but are adjectives, not things the user did. "Experienced
# working remotely with multinational teams" became "I experienced working
# remotely with multinational teams" — which reads as having once witnessed
# it rather than being good at it, and went out in a letter for a role whose
# whole point was remote work.
_CV_ADJECTIVES = {
    "experienced",
    "skilled",
    "proficient",
    "familiar",
    "versed",
    "qualified",
    "certified",
    "fluent",
    "comfortable",
    "knowledgeable",
    "accustomed",
    "interested",
    "motivated",
    "dedicated",
    "committed",
    "based",
    "educated",
    "trained",
    "specialised",
    "specialized",
    "focused",
}


def first_person(text):
    first = text.split(" ", 1)[0].rstrip(",").lower()
    if first in _CV_ADJECTIVES:
        return "I am " + text[0].lower() + text[1:]
    if first in _CV_VERBS or (first.endswith("ed") and first.isalpha() and len(first) > 4):
        return "I " + text[0].lower() + text[1:]
    return text


def plain_paragraph(pair, n=0):
    """No model, still about this posting. Used when a call fails or the
    paragraph comes back unusable — a letter that is plain and specific beats
    one that is fluent and generic. The wording rotates so three fallbacks in
    one letter do not read as a form."""
    return _PLAIN_FORMS[n % len(_PLAIN_FORMS)].format(
        evidence=first_person(pair["evidence"].rstrip(".")),
        req=_decapitalise(pair["requirement"].rstrip(".")),
    )


# Ordinary letter vocabulary. These carry no claim about the employer, so
# holding them against the paragraph would reject honest writing.
_LETTER_FILLER = {
    "role",
    "roles",
    "work",
    "working",
    "works",
    "want",
    "wants",
    "doing",
    "done",
    "which",
    "what",
    "where",
    "would",
    "could",
    "should",
    "team",
    "teams",
    "company",
    "job",
    "position",
    "experience",
    "background",
    "areas",
    "area",
    "particularly",
    "especially",
    "also",
    "both",
    "these",
    "those",
    "there",
    "their",
    "them",
    "they",
    "your",
    "you",
    "me",
    "myself",
    "have",
    "has",
    "had",
    "do",
    "does",
    "did",
    "can",
    "will",
    "shall",
    "may",
    "about",
    "into",
    "over",
    "under",
    "than",
    "then",
    "when",
    "while",
    "because",
    "since",
    "after",
    "before",
    "same",
    "kind",
    "sort",
    "thing",
    "things",
    "part",
    "parts",
    "side",
    "most",
    "more",
    "much",
    "many",
    "some",
    "any",
    "all",
    "one",
    "two",
    "three",
    "first",
    "second",
    "last",
    "next",
    "new",
    "good",
    "well",
    "best",
    "like",
    "such",
    "very",
    "really",
    "quite",
    "centres",
    "centers",
    "focus",
    "focused",
    "focuses",
    "interested",
    "interest",
    "looking",
    "apply",
    "applying",
    "application",
    "letter",
    "years",
    "year",
    "time",
    "times",
    "here",
    "being",
    "am",
    "are",
    "not",
}


_FIRST_PERSON = re.compile(r"(?<!\w)(?:i|i'?m|i'?ve|my|me|myself)(?!\w)", re.I)


def why_company_connects(text):
    """Does the why-them paragraph say anything about HIM?

    "Lumio is a leading consulting firm in digital transformation, focusing on
    cloud solutions and AI." — true, grounded, and pointless. It sits in the user's
    letter telling the employer what they already know about themselves, with
    no first-person clause anywhere in it, which is why it reads as a foreign
    body between the user's experience and the user's closing. A reason for applying has to
    have the user in it; a description of the company does not belong in the user's
    letter at all.
    """
    text = (text or "").strip()
    if not text:
        return True  # nothing there is not a problem
    if len(text.split()) < 12:
        return False  # a one-liner is not a reason
    return bool(_FIRST_PERSON.search(text))


def why_company_grounded(text, job, sections, floor=0.6):
    """Is the why-this-employer paragraph actually from the posting?

    "Reply operates in the digital transformation space, focusing on cloud and
    AI solutions" was in a letter that went out. The posting never said that;
    the model knew it, or thought it did. A claim about an employer that comes
    from a model's memory is the same failure as an invented job, so the test
    is the same one used on experience: every distinctive word has to appear
    in the posting or in facts.md.
    """
    words = [
        w
        for w in evidence_lines._content_words(text or "")
        if len(w) > 3 and w not in _LETTER_FILLER
    ]
    if len(words) < 4:
        return True  # nothing distinctive claimed
    source = _stems(
        " ".join(
            [
                job.get("title", ""),
                job.get("company", ""),
                job.get("location", ""),
                job.get("tags", "") or "",
                (job.get("description") or "")[:8000],
                " ".join(factbase.all_fact_strings(sections)),
            ]
        )
    )
    hits = sum(1 for w in words if _stem(w) in source)
    return hits / len(words) >= floor
