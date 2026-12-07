"""Banned phrases, placeholders and other unsendable text."""

import html
import re

from jobhunt.letters import fit_paragraph

# Anything that reads as a note-to-self rather than a letter. These are what a
# model emits when it has nothing to say, and they must never be printed:
# the PDF is sent without being read.
_PLACEHOLDER = re.compile(
    r"\[[^\]]{0,120}\]"  # [ADD SOMETHING HERE]
    r"|\{\{[^}]{0,80}\}\}"  # {{placeholder}}
    r"|<[A-Za-z _-]{2,40}>"  # <company name>
    r"|\b(?:TODO|TBD|FIXME|XXX|NEEDS_RESEARCH|INSERT|PLACEHOLDER)\b"
    r"|\b(?:lorem ipsum)\b"
    r"|\b(?:add|insert|fill in|mention|replace)\s+(?:one\s+)?"
    r"(?:a\s+|the\s+|your\s+)?(?:sentence|paragraph|detail|name|here)\b",
    re.I,
)


# Telling a small local model "do not write X" fails often enough that it
# cannot be the only defence. These are checked in code after drafting.
BANNED = [
    "aligns perfectly",
    "aligns with",
    "align with",
    "cutting-edge",
    "cutting edge",
    "eager to",
    "leverage my",
    "leveraging my",
    "innovative solution",
    "passionate about",
    "my passion",
    "dynamic environment",
    "hit the ground running",
    "wealth of experience",
    "strong fit",
    "perfect fit",
    "ideal candidate",
    "necessary skills",
    "extensive experience",
    "proven track record",
    "team player",
    "think outside the box",
    "fast-paced environment",
    "valuable insights into",
    "robust and efficient",
    "i am writing to apply",
    "i am writing to express",
    "well-suited",
    "well suited",
    "uniquely positioned",
    "makes me an excellent",
    # The Italian equivalents, because an Italian-speaking model writes the
    # same cliches in the other language and the ban never saw them.
    "si allinea con",
    "si allineano con",
    "in linea con le esigenze",
    "sono entusiasta",
    "forte passione",
    "ottime capacita",
    "ottime doti",
    "perfettamente in linea",
    "candidato ideale",
    "profilo ideale",
    # Claims about the envelope, not the record. "Please find my resume
    # attached" is false when the letter is being pasted into a textarea,
    # which is most of the time, and these files have to be safe to send
    # without reading them first. The letter cannot know how it is delivered,
    # so it does not get to say.
    "resume attached",
    "cv attached",
    "attached resume",
    "attached cv",
    "attached my resume",
    "attached my cv",
    "find my resume",
    "find my cv",
    "as you can see from my attached",
    "enclosed resume",
    "enclosed cv",
    "please find attached",
    "i have attached",
    # Overclaims about what the user's own record proves. "This experience is
    # crucial for a Programmatore PLC Embedded e HMI role" was written about
    # a blood-moisture sensor and a JavaScript bullet: the employer decides
    # what is crucial, and asserting it invites the opposite judgement.
    # Self-assessment, and traits read off the user's own work. "My data
    # visualization and statistical analysis for business insights
    # demonstrate a strong analytical mindset, making me a suitable candidate
    # for this role." Two claims in one sentence, neither the user's to make: what
    # the user's work demonstrates about the user's mind, and whether the user is suitable.
    "making me a suitable",
    "making me an ideal",
    "making me a strong",
    "making me the ideal",
    "makes me a suitable",
    "makes me an ideal",
    "makes me a strong",
    "a suitable candidate",
    "an ideal candidate",
    "a strong candidate",
    "a perfect fit",
    "well suited to this role",
    "demonstrate a strong",
    "demonstrates a strong",
    "demonstrating a strong",
    # Traits read off the user's own work. "my background in software development
    # and data analytics SUGGESTS STRONG collaboration and communication
    # skills" - nothing in the record says that, and a reader who wanted an
    # inference drawn from a CV would draw it themselves.
    "suggests strong",
    "suggest strong",
    "indicates strong",
    "indicate strong",
    "reflects strong",
    "points to strong",
    "highlights my",
    "highlight my",
    "underscores my",
    "showcases my",
    "demonstrates my ability",
    "highlights my ability",
    "speaks to my",
    "is a testament to",
    "analytical mindset",
    "proven track record",
    "strong analytical skills",
    "is crucial for",
    "are crucial for",
    "is crucial to",
    "crucial for the role",
    "is essential for",
    "makes me the",
    "this experience is invaluable",
    "foundational understanding of how",
    "will be valuable in contributing",
    "excited about",
    "excited to",
    "thrilled",
    "positions me well",
    "position me well",
    "bring tremendous",
    "great addition",
    "industry leader",
    "market leader",
    "leading provider",
    "world-class",
    "exciting company",
    "exciting opportunity",
    "renowned for",
    "a leading",
    "substantial experience",
    "significant experience",
    "deep experience",
    "solid experience",
    "at the forefront",
    "household name",
]


# "aligns with" was banned and "aligns WELL with" sailed through into a letter
# that was sent. A literal substring test is beaten by one inserted adverb, so
# each phrase now tolerates one between its words.
_FILLER = (
    r"(?:well|very|really|quite|closely|perfectly|strongly|extremely|"
    r"highly|especially|particularly|\w+ly)"
)


def _inflect(word):
    """Let a banned verb be caught in any of its forms.

    "aligns with" was banned and "aligning with the responsibilities" went out
    anyway, because the ban was spelled in one tense.
    """
    w = re.escape(word)
    if word.endswith("s") and len(word) > 3 and not word.endswith("ss"):
        return re.escape(word[:-1]) + r"(?:s|es|ed|ing)?"
    return w


_BANNED_RE = [
    (
        phrase,
        re.compile((r"\s+" + _FILLER + r"?\s*").join(_inflect(w) for w in phrase.split()), re.I),
    )
    for phrase in BANNED
]


CURRENCY = (
    "current role",
    "current position",
    "current job",
    "currently work",
    "currently employed",
    "currently a research",
    "currently serving",
    "my current",
)


# "M.Sc. Computer Engineering" is one sentence, not two: a split on every
# period truncated the opening line to "I am a M.Sc." The lookbehind has to
# include the abbreviation's own full stop, since that is the character the
# split is standing on.
_ABBREV = (
    r"(?<!\bM\.Sc\.)(?<!\bB\.Sc\.)(?<!\bPh\.D\.)(?<!\bDr\.)"
    r"(?<!\bMr\.)(?<!\bMs\.)(?<!\bMrs\.)(?<!\bSt\.)(?<!\bvs\.)"
    r"(?<!\be\.g\.)(?<!\bi\.e\.)(?<!\bNo\.)(?<!\bInc\.)"
)


_SENTENCE = re.compile(_ABBREV + r"(?<=[.!?])\s+")


def role_currency(sections):
    """Which jobs in facts.md have ended, and is any of them still running?

    A letter that calls a finished job "my current role" is stating something
    a recruiter can disprove from the CV attached to the same email.
    """
    ended, current = [], False
    for head in (sections.get("experience") or {}).get("groups") or {}:
        meta = re.search(r"\(([^)]*)\)", head)
        window = (meta.group(1) if meta else "").lower()
        is_current = any(w in window for w in ("current", "present", "ongoing", "to date", "oggi"))
        title, _, rest = head.partition("—")
        company = rest.split("(")[0]
        names = [n.strip() for n in (title, company) if n.strip()]
        if is_current:
            current = True
        else:
            ended.extend(names)
    return ended, current


def check_style(text, sections, job=None):
    """Banned phrases and false 'current role' claims, found without a model."""
    problems = []
    ended, has_current = role_currency(sections)
    problems += [("phrase", p) for p in has_banned_phrase(text)]
    # Telling an employer their full-time job is an internship is a reason to
    # stop reading. "currently seeking an internship as a Data Engineer at
    # SoundForge" was written about a full-time posting.
    if job is not None:
        for sentence in _SENTENCE.split(text or ""):
            if fit_paragraph.miscalls_the_role(sentence, job):
                problems.append(("role", sentence.strip()))
    if not has_current:
        for sentence in _SENTENCE.split(text or ""):
            s = sentence.lower()
            if any(c in s for c in CURRENCY) and any(n.lower() in s for n in ended if len(n) > 3):
                problems.append(("tense", sentence.strip()))
    return problems


def has_banned_phrase(text):
    # An inference verb with themselves as the object, whatever the wording.
    if fit_paragraph.infers_about_himself(text):
        return ["inference about himself"]
    """One matcher for both the checker and the stripper.

    There used to be two: check_style was taught that "aligns WELL with"
    counts and strip_bad_sentences was not, so the checker flagged the
    sentence, the retry failed, and the stripper then could not find it.
    The sentence went out in a letter.
    """
    low = (text or "").lower()
    return [phrase for phrase, pattern in _BANNED_RE if pattern.search(low)]


def strip_bad_sentences(text, sections):
    """Drop only the sentences that break a rule, keeping the rest intact."""
    if not text:
        return ""
    ended, has_current = role_currency(sections)
    kept = []
    for sentence in _SENTENCE.split(text):
        s = sentence.lower()
        if has_banned_phrase(s):
            continue
        if (
            not has_current
            and any(c in s for c in CURRENCY)
            and any(n.lower() in s for n in ended if len(n) > 3)
        ):
            continue
        # Two true facts welded together with a consequence of its own.
        # Every content word is in the record, so the grounding pass had
        # nothing to object to.
        if fit_paragraph.invents_causation(sentence, sections):
            continue
        kept.append(sentence.strip())
    return " ".join(k for k in kept if k).strip()


def sendable(text):
    """Strip anything that is an instruction rather than part of the letter."""
    if not text:
        return ""
    cleaned = []
    for para in re.split(r"\n{2,}", str(text)):
        if _PLACEHOLDER.search(para):
            continue  # drop the whole paragraph
        cleaned.append(para)
    return "\n\n".join(p for p in cleaned if p.strip()).strip()


def _p(text):
    text = sendable(text)
    return f"<p>{html.escape(text)}</p>" if text else ""
