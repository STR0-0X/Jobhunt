"""The last check: every sentence is read again and unsupported claims removed."""

import re

from jobhunt.letters import (
    evidence_lines,
    factbase,
    fit_paragraph,
    letter_body,
    phrasing,
    prose,
    vocabulary,
)
from jobhunt.models import Draft, Job, Sections

# ------------------------------------------------------------ truth pass
#
# The last thing that touches a draft. Twelve letters on 4 December went out
# with Azure, dbt, Terraform, Lambda, A/B testing, TypeScript and "advanced
# Excel skills" in them, an invented "15%", "more reliable models", "equipped
# me with ... needed for this position", "pioneering companies", "making
# Northport a convenient location" for a job in Milan, and "designing and
# testing" where the user's record says the user ASSISTED in designing and testing. Every
# check that existed guarded one route into the letter; these came in by
# others - a sentence starting "This work..." is not read as a claim about
# the user, the fit paragraph may borrow the posting's words, a screening answer
# is grounded against the posting too. So whatever route a sentence took,
# this reads it again, as the finished thing that will be sent.

_COURSEWORK_LINE = re.compile(
    r"\s*My master's (?:at [^.]{2,80}? )?includes [^.]*? coursework, "
    r"which is the part of the degree this posting draws on\.",
    re.I,
)


_TRUTH_ABOUT_HIM = re.compile(
    r"\b(?:i|i'm|i've|i'd|my|me|myself|mine)\b|"
    # No subject at all is the user too: "Moving to Amsterdam is already
    # planned", "Being in Northport makes the office easy to reach".
    r"^\s*(?:moving|relocating|being|living|working|joining|commuting|"
    r"having|getting|setting|managing|leading|running|building|creating)\b",
    re.I,
)


_TRUTH_HIS_WORK = re.compile(
    r"^\s*(?:this|that|these|such|the\s+above)\s+(?:work|experience|project|"
    r"projects|research|background|internship|study|studies|analysis)\b|"
    r"^\s*the\s+work\s+above\b|"
    # A bare "This ..." or "It ..." in a letter points back at the user's work:
    # "This significantly enhanced the team's productivity."
    r"^\s*(?:this|that|it|these)\s+(?!role\b|posting\b|position\b|job\b|"
    r"company\b|team\b|opportunity\b|is\s+(?:a|the|why|what)\b)",
    re.I,
)


# Wanting a job is not claiming a skill. These still go through the skill
# and self-praise checks; they may name what the posting asks for.
_TRUTH_DESIRE = re.compile(
    r"\b(?:i\s+am|i'm)\s+(?:\w+\s+){0,2}?(?:interested|drawn|keen|eager|"
    r"excited|looking|seeking|hoping|applying|open|available)\b|"
    r"\bi\s+(?:would|'d)\s+(?:\w+\s+)?(?:like|love|welcome|be\s+glad|"
    r"be\s+delighted|be\s+happy|enjoy)\b|"
    r"\bi\s+(?:want|hope|look\s+forward|wish|aim)\b|\bapplying\s+for\b|"
    r"\bcurrently\s+seeking\b",
    re.I,
)


_TRUTH_GENERIC_WORDS = (
    "role",
    "team",
    "teams",
    "position",
    "company",
    "opportunity",
    "posting",
    "post",
    "job",
    "environment",
    "degree",
    "part",
    "draws",
    "candidate",
    "application",
    "career",
    "field",
    "industry",
    "organisation",
    "organization",
    "mission",
    "colleagues",
    "people",
    "world",
)


_TRUTH_OUTCOME = re.compile(
    r"\b(?:improv|enhanc|increas|boost|reduc|optimi[sz]|accelerat|"
    r"strengthen|streamlin|maximi[sz]|minimi[sz]|elevat)\w*|"
    # what the user's work did to something else: "my cleaning made the dataset
    # publishable", "led to", "resulted in", "allowed the team to"
    r"\b(?:made|makes|making)\s+(?:the|it|them|our|their|this|that)\b|"
    r"\bled\s+to\b|\bresult(?:ed|ing)?\s+in\b|\b(?:enabled|allowed|let)\s+"
    r"(?:the|us|them|our|their|management|clients?|customers?|teams?)\b|"
    r"\bthanks\s+to\s+(?:me|my)\b|\b(?:saved|doubled|tripled|halved|"
    r"won|drove|turned)\b",
    re.I,
)


_TRUTH_COMPARATIVE = re.compile(
    r"\b(?:more|less|better|faster|higher|greater|lower|stronger|cleaner|"
    r"smarter)\s+([a-z][a-z-]+)",
    re.I,
)


_TRUTH_NOT_COMPARED = frozenset(
    (
        "than",
        "of",
        "about",
        "on",
        "to",
        "and",
        "or",
        "the",
        "a",
        "an",
        "in",
        "with",
        "for",
        "from",
        "time",
        "often",
    )
)


_TRUTH_INFLATION = (
    "advanced",
    "extensive",
    "extensively",
    "expert",
    "expertly",
    "deep",
    "solid",
    "proven",
    "strong",
    "excellent",
    "exceptional",
    "outstanding",
    "comprehensive",
    "in-depth",
    "thorough",
    "seasoned",
    "significant",
    "significantly",
    "substantial",
    "robust",
    "honed",
    "mastered",
    "mastery",
    "proficient",
    "adept",
    "skilled",
    "well-versed",
)


_TRUTH_POSSESSED = re.compile(
    r"\b(?:" + "|".join(re.escape(w) for w in _TRUTH_INFLATION) + r")\s+"
    r"(?:[\w-]+\s+){0,2}?(?:skills?|experience|expertise|knowledge|"
    r"background|proficiency|understanding|analytical|abilities|ability|"
    r"techniques)\b",
    re.I,
)


_TRUTH_VERDICT = re.compile(
    r"\b(?:equipped\s+me|prepared\s+me|preparing\s+me|prepares\s+me|"
    r"makes?\s+me\s+(?:well[- ])?(?:prepared|suited|capable|qualified|ready|"
    r"an?\s+(?:good|strong|great|ideal|suitable|excellent))|"
    r"(?:needed|required|necessary|essential)\s+(?:for|in)\s+(?:this|the)\s+"
    r"(?:position|role|job)|well[- ](?:prepared|suited|equipped|positioned)|"
    r"ideal\s+candidate|perfect\s+fit|strong\s+fit|great\s+fit|"
    r"contribute\s+effectively|will\s+contribute|mostly\s+asking\s+for|"
    r"most\s+of\s+what|excel\s+(?:in|at)\s+(?:this|the)|thrive\b|"
    r"succeed\s+(?:in|at|here)|confident\s+(?:that\s+)?i\s+(?:would|will|"
    r"can)|right\s+person|exactly\s+(?:the|what)|the\s+candidate\s+you|"
    r"positions?\s+me|ideal\s+(?:fit|match|place)|strong\s+(?:match|"
    r"candidate)|perfect(?:ly)?\s+(?:fit|match|align\w*|suited)|"
    r"meets?\s+(?:all\s+)?(?:the\s+|your\s+)?requirements|"
    r"align\w*\s+(?:perfectly|closely|well)\s+with|"
    r"have\s+everything|match(?:es)?\s+(?:the|your)\s+(?:job|role|"
    r"position|description|requirements)|valuable\s+(?:asset|addition)|"
    r"(?:great|good|natural)\s+(?:fit|match)|hit\s+the\s+ground\s+running|"
    r"an\s+asset\s+to|"
    # addressed to the reader: "You will not find a better match", "hiring
    # me", "you need someone like me"
    r"(?:hiring|hire)\s+me|you\s+(?:will|won't|would|wouldn't)\s+(?:not\s+)?"
    r"(?:find|regret|need)|you\s+need\s+someone|someone\s+like\s+me|"
    r"(?:better|best|perfect|ideal|right|obvious|strong|great|good|natural)\s+"
    r"(?:match|fit|candidate|choice|hire)|every\s+box|tailor-?made|"
    r"made\s+for\s+me|(?:fully|highly|uniquely|perfectly|well)\s+qualified|"
    r"immediate\s+impact|look\s+no\s+further|no\s+one\s+is\s+better|"
    r"better\s+prepared|asset\s+from|"
    # "my background in collaboration ... can contribute to effective threat
    # modeling": what the user's record is worth to them is theirs to judge.
    # Not across a new "I": "my skills ..., and where I can contribute" is a
    # wish, not a verdict on what the user's record is worth.
    r"\bmy\s+(?:(?!i\b)[\w,/-]+\s+){1,10}?(?:can|will|would)\s+"
    r"(?:contribute|support|help|benefit|strengthen|enhance)\b)\b",
    re.I,
)


_TRUTH_FLATTERY = (
    "pioneering",
    "pioneer",
    "world-class",
    "renowned",
    "cutting-edge",
    "industry-leading",
    "groundbreaking",
    "prestigious",
    "visionary",
    "esteemed",
    "unique opportunity",
    "market leader",
    "innovative",
)


_TRUTH_HEDGE_VERB = re.compile(
    r"^(?:assisted|aided|helped|supported|contributed|participated)\s+"
    r"(?:in|with|on|to)?\s*(.+)$",
    re.I,
)


_TRUTH_HEDGE_SAID = re.compile(
    r"\b(?:assist|aid(?:ed)?\b|help|support|contribut|participat)\w*", re.I
)


_TRUTH_LOCAL = re.compile(
    r"\bnorthport\b[^.]{0,60}\b(?:convenient|ideal|suitable|perfect|close|near|"
    r"nearby)\b|\b(?:convenient|ideal|suitable|perfect)\s+(?:location|base)\b|"
    r"\bmaking\s+northport\b",
    re.I,
)


# Not the 1 in "C1" or the 2 in "B2": a level, not a number.
_TRUTH_NUMBER = re.compile(r"(?<![A-Za-z\d.])\d+(?:[.,]\d+)?")


_TRUTH_TOKEN = re.compile(r"[a-z0-9][a-z0-9+#]*(?:[/&.][a-z0-9+#]+)*")


# Things facts.md leaves as TODO (or does not say at all) cannot be said.
# Each is a commitment an employer will hold the user to; a model that guesses
# "I can start immediately" or "I do not require sponsorship" makes it for
# the user. Keyed to the facts.md field that would make it sayable.
_TRUTH_TERMS = (
    (
        "work_authorization",
        re.compile(
            r"\b(?:authori[sz]ed\s+to\s+work|work\s+(?:permit|authori[sz]ation|"
            r"rights?)|right\s+to\s+work|visas?|sponsorship|sponsor|citizenship|"
            r"citizen|blue\s+card|residence\s+permit|eligible\s+to\s+work|"
            r"legally\s+work)\b",
            re.I,
        ),
    ),
    (
        "desired_salary",
        re.compile(
            r"\b(?:salary|compensation|remuneration|per\s+(?:year|annum)|"
            r"\d+\s?k\b|euros?\b)|[€$£]\s?\d",
            re.I,
        ),
    ),
    (
        "earliest_start_date",
        re.compile(
            r"\b(?:start\s+(?:immediately|right\s+away|on|from|in|within|next)|"
            r"available\s+(?:from|immediately|to\s+start|starting)|"
            r"can\s+join\s+(?:within|from|on|in|immediately)|join\s+within|"
            r"could\s+start)\b",
            re.I,
        ),
    ),
    ("notice_period", re.compile(r"\bnotice\s+period\b|\bno\s+notice\b", re.I)),
    (
        "willing_to_relocate",
        re.compile(r"\b(?:relocat\w*|commut\w*|move\s+to|moving\s+to)\b", re.I),
    ),
    (
        "years_experience",
        re.compile(
            r"\b(?:\d+|one|two|three|four|five|six|seven|eight|nine|ten|several|"
            r"many|multiple)\+?\s+(?:[\w-]+\s+){0,2}years?\b|\ba\s+decade\b|"
            r"\bdecades?\s+of\b|\byears\s+of\s+(?:[\w-]+\s+)?experience\b|"
            r"\blong\s+career\b",
            re.I,
        ),
    ),
    (
        "hours_available",
        re.compile(r"\b(?:full[- ]time|part[- ]time|\d+\s+hours\s+(?:a|per)\s+week)\b", re.I),
    ),
)


_TRUTH_LIVES = re.compile(
    r"\b(?:based\s+in|live\s+in|living\s+(?:in|near)|my\s+home\s+in|"
    r"reside\s+in|located\s+in|i\s+am\s+in|near\s+your|close\s+to\s+your|"
    r"in\s+the\s+[A-Z]\w+\s+office|office\s+(?:\w+\s+){0,2}(?:days|times)\s+"
    r"a\s+week)\b",
    re.I,
)


_TRUTH_LANGS = (
    "arabic",
    "english",
    "italian",
    "german",
    "french",
    "spanish",
    "dutch",
    "portuguese",
    "chinese",
    "mandarin",
    "japanese",
    "russian",
    "turkish",
    "polish",
    "swedish",
    "danish",
    "norwegian",
    "finnish",
    "greek",
    "hindi",
    "korean",
    "slovenian",
    "croatian",
    "romanian",
    "hungarian",
    "czech",
)


_TRUTH_LANG_LEVEL = re.compile(
    r"\b(?:native|mother\s+tongue|fluent|fluently|fluency|bilingual|"
    r"business|professional|proficient|advanced|conversational|"
    r"(?:a|b|c)[12]\b|level|speaker|speak|comfortably)",
    re.I,
)


_TRUTH_MANY_LANGS = re.compile(
    r"\b(?:two|three|four|five|six|multiple|several)\s+languages\b", re.I
)


_TRUTH_NEGATION = re.compile(
    r"\b(?:not|never|no|none|zero|lack|lacking|without|don't|haven't|hasn't|"
    r"didn't|isn't|aren't|won't|wasn't|outside\s+my|unfamiliar|"
    r"(?:need|have)\s+to\s+learn|yet\s+to|(?:little|limited|minimal)\s+"
    r"(?:experience|exposure)|new\s+to\s+me)\b",
    re.I,
)


_TRUTH_CHATTER = re.compile(
    r"\[[^\]]*\]|\{[^}]*\}|<[^>]+>|\bas\s+an\s+ai\b|\blanguage\s+model\b|"
    # salutations and sign-offs: the letter has its own
    r"^\s*(?:here\s+is|here's|paragraph\s+\d|dear\b|sincerely\b|"
    r"best\s+regards\b|kind\s+regards\b|warm\s+regards\b|regards\b|"
    r"yours\b|to\s+whom\s+it\s+may\s+concern|hello\b|hi\b|hey\b|"
    r"greetings\b|cheers\b|respectfully\b|best,|thanks,)|"
    # a label before the text: "Note:", "Output:", "Cover letter:"
    r"^\s*[A-Z][A-Za-z ]{0,20}:\s|^\s*[-=*_]{2,}|"
    r"\binsert\b|\bword\s+count\b|\b\d+\s+words\b|\bdraft\s+v?\d|"
    r"\bplaceholder\b",
    re.I,
)


_TRUTH_GENDER_TAG = re.compile(
    r"\s*\((?:m|f|w|d|h|x|div)(?:\s*/\s*(?:m|f|w|d|h|x|div)){1,3}\)|"
    r"\s*\(all\s+genders\)",
    re.I,
)


_TRUTH_LEADS = re.compile(
    r"\b(?:led|lead|managed|manage|supervised|supervise|directed|headed|"
    r"mentored|coordinated|oversaw)\s+(?:a\s+|an\s+|the\s+|my\s+)?"
    r"(?:[\w-]+\s+){0,2}(?:team|teams|engineers|interns|people|staff|group|"
    r"department|developers|analysts|members|reports)\b",
    re.I,
)


_TRUTH_CREDENTIAL = re.compile(
    r"\b(?:ph\.?d\b(?!\s+researchers?)|doctorate|doctoral\s+degree|mba\b|"
    r"certified|certificate|certification|certifications|accredited|"
    r"honou?rs\b|cum\s+laude|dean's\s+list|valedictorian|"
    r"(?:first|top|best|highest|ranked)\s+(?:\w+\s+){0,2}(?:in|of)\s+"
    r"(?:my|the|our|his)\s+(?:class|year|cohort|batch|program(?:me)?|course|"
    r"university|department|faculty)|"
    r"graduated\s+(?:with\s+)?(?:top|first|distinction|honou?rs|summa|magna|"
    r"cum|best)|top\s+(?:student|graduate|\d+\s*%)|"
    r"(?:already\s+)?(?:hold|have|earned|completed|finished|obtained|"
    r"received)\s+(?:a\s+|an\s+|my\s+)?(?:master'?s|m\.?sc)|"
    r"master'?s\s+degree\s+(?:already|completed))",
    re.I,
)


_TRUTH_RANKS = re.compile(
    r"\b(?:senior|lead|principal|chief|head\s+of|director|manager|"
    r"team\s+lead|supervisor|promoted|project\s+manager|"
    r"principal\s+investigator|staff\s+engineer)\b",
    re.I,
)


# Capitalised words that are not names of anything in particular.
_TRUTH_STARTERS = frozenset(
    (
        "thanks",
        "thank",
        "together",
        "besides",
        "beyond",
        "before",
        "after",
        "outside",
        "since",
        "because",
        "although",
        "though",
        "whether",
        "overall",
        "finally",
        "lastly",
        "first",
        "second",
        "today",
        "recently",
        "previously",
        "earlier",
        "later",
        "meanwhile",
        "ultimately",
        "here",
        "there",
        "now",
        "then",
        "so",
        "but",
        "yet",
        "or",
        "nor",
        "for",
        "if",
        "when",
        "where",
        "while",
        "what",
        "which",
        "who",
        "why",
        "how",
        "both",
        "each",
        "every",
        "all",
        "any",
        "some",
        "most",
        "many",
        "few",
        "several",
        "one",
        "two",
        "three",
        "through",
        "during",
        "within",
        "without",
        "across",
        "alongside",
        "beside",
        "under",
        "over",
        "at",
        "by",
        "from",
        "with",
        "in",
        "on",
        "of",
        "to",
        "as",
        "my",
        "our",
        "your",
        "his",
        "her",
        "their",
        "its",
        "this",
        "that",
        "these",
        "those",
        "it",
        "we",
        "you",
        "they",
        "he",
        "she",
        "i",
        "a",
        "an",
        "the",
        "no",
        "not",
        "like",
        "unlike",
        "such",
        "currently",
        "separately",
        "additionally",
        "furthermore",
        "moreover",
        "also",
        "please",
        "looking",
        "having",
        "being",
        "working",
        "moving",
        "joining",
        "given",
        "based",
        "while",
        "much",
        "more",
        "less",
        "again",
        "instead",
        "still",
        "even",
        "just",
        "only",
        "always",
        "never",
        "often",
        "sometimes",
        "whatever",
        "whichever",
        "whoever",
        "everyone",
        "nobody",
        "somebody",
        "anyone",
    )
)


_TRUTH_SUPERLATIVE = re.compile(
    r"\b(?:the\s+)?(?:best|top|leading|greatest|finest|foremost|number\s+one|"
    r"most\s+\w+)\s+(?:\w+\s+){0,2}?(?:in|of|across)\s+(?:the\s+|its\s+|this\s+|"
    r"our\s+)?(?:industry|market|field|world|sector|space|europe|business|"
    r"country)\b|\bsets?\s+the\s+standard\b|\brole\s+model\b",
    re.I,
)


_TRUTH_ADMIRE = (
    "admired",
    "admire",
    "reputation",
    "renowned",
    "famous",
    "prestigious",
    "legendary",
    "iconic",
    "best-known",
    "standard-setting",
    "unrivalled",
    "unrivaled",
    "award-winning",
    "amazing",
    "incredible",
    "impressive",
    "remarkable",
    "inspiring",
    "world-changing",
    "revolutionary",
    "revolutionising",
    "revolutionizing",
    "household name",
    "dream employer",
    "widely respected",
)


_TRUTH_COMMON_CAPS = frozenset(
    (
        "i",
        "i'm",
        "i've",
        "i'd",
        "eu",
        "europe",
        "european",
        "italy",
        "northport",
        "ai",
        "ml",
        "it",
        "my",
        "the",
        "this",
        "that",
        "a",
        "an",
        "as",
        "at",
        "in",
        "on",
        "and",
        "monday",
        "tuesday",
        "wednesday",
        "thursday",
        "friday",
        "january",
        "february",
        "march",
        "april",
        "may",
        "june",
        "july",
        "august",
        "september",
        "october",
        "november",
        "december",
        "phd",
        "msc",
        "bsc",
        "master's",
        "masters",
        "bachelor's",
        "ok",
        "q",
        "ceo",
        "cto",
        "hr",
        "remote",
        "hybrid",
    )
)


_TRUTH_SOFT_WORDS = (
    "work",
    "worked",
    "working",
    "experience",
    "experiences",
    "role",
    "roles",
    "team",
    "teams",
    "project",
    "projects",
    "skills",
    "skill",
    "knowledge",
    "background",
    "study",
    "studies",
    "student",
    "degree",
    "applying",
    "application",
    "position",
    "also",
    "alongside",
    "additionally",
    "separately",
    "during",
    "while",
    "including",
    "part",
    "used",
    "using",
    "involved",
    "included",
    "focused",
    "time",
    "times",
    "work's",
    "making",
    "made",
    "make",
    "gave",
    "give",
    "given",
    "took",
    "taking",
    "both",
    "each",
    "first",
    "second",
    "real",
    "world",
    "able",
    "current",
    "currently",
    "master",
    "master's",
    "university",
    "this",
    "these",
    "those",
    "that",
    "which",
    "where",
    "when",
    "with",
    "from",
    "into",
    "about",
    "through",
    "across",
    "within",
    "related",
    "relevant",
    "various",
    "different",
    "several",
    "many",
    "much",
    "more",
    "most",
    "very",
    "well",
    "good",
    "great",
    "best",
    "able",
    "ability",
    "chance",
    "opportunity",
    "interest",
    "interested",
    "excited",
    "glad",
    "happy",
    "would",
    "could",
    "should",
    "must",
    "might",
    "being",
    "been",
    "have",
    "having",
    "done",
    "doing",
    "came",
    "come",
    "comes",
    "came",
    "went",
    "goes",
    "gone",
    "carried",
    "carry",
    "out",
    "part",
    "parts",
    "whole",
    "together",
    "alongside",
    "addition",
    "furthermore",
    "moreover",
    "such",
    "like",
    "other",
    "others",
    "further",
    "further",
    "practical",
    "hands",
    "hands-on",
    "daily",
    "regularly",
    "learned",
    "learnt",
    "gained",
    "developing",
    "develop",
    # Talk about the letter and the posting, not about the user: "my record is
    # closest to this role through...", "the work above is where..."
    "based",
    "something",
    "anything",
    "everything",
    "done",
    "before",
    "record",
    "closest",
    "nearest",
    "overlap",
    "overlaps",
    "meets",
    "meet",
    "match",
    "matches",
    "asks",
    "asked",
    "posting",
    "draws",
    "above",
    "below",
    "side",
    "kind",
    "sort",
    "thing",
    "things",
    "case",
    "point",
)


def stated_terms(facts_text):
    """facts.md fields that make a commitment sayable, if the user filled them in."""
    out = {}
    for line in (facts_text or "").splitlines():
        m = re.match(r"\s*-?\s*([a-z_]+)\s*:\s*(.+)$", line)
        if m and "TODO" not in m.group(2) and m.group(2).strip():
            out[m.group(1)] = m.group(2).strip()
    aliases = {
        "salary_expectation": "desired_salary",
        "earliest_start": "earliest_start_date",
        "requires_sponsorship": "work_authorization",
    }
    for a, b in aliases.items():
        if a in out and b not in out:
            out[b] = out[a]
    return out


def _his_terms(sections):
    """The user's skills and tools by name, longest first: Python, ServiceNow..."""
    found = set()
    for sec in (sections or {}).values():
        for head, items in ((sec or {}).get("groups") or {}).items():
            if items and all(len(i.split()) <= 3 for i in items):
                found |= {i.strip() for i in items if len(i.strip()) > 1 or i.strip().isupper()}
    found |= set(vocabulary.tools_behind(evidence_lines.candidate_bullets(sections), sections))
    return sorted(found, key=len, reverse=True)


def _role_words(heading):
    """Patterns for an entry's role words in any form: consultant ->
    consulting, intern -> internship, assistant -> assistantship."""
    role = re.sub(r"\s*\([^)]*\)\s*$", "", heading).partition("\u2014")[0]
    out = []
    for w in re.findall(r"[A-Za-z]+", role):
        w = w.lower()
        if len(w) < 5 or w in ("data", "senior", "junior"):
            continue
        out.append(r"\b" + re.escape(w[: max(5, len(w) - 3)]) + r"\w*")
    return out


def _entry_ids(heading):
    """Ways a letter might name an entry: role, organisation, initials."""
    head = re.sub(r"\s*\([^)]*\)\s*$", "", heading)
    role, _, org = head.partition("—")
    ids = set()
    for part in re.split(r"\s*/\s*", role.strip()):
        if len(part) > 3:
            ids.add(part.strip().lower())
    org = org.strip()
    if org:
        ids.add(org.lower())
        first = org.split()[0]
        if len(first) >= 4:
            ids.add(first.lower())
        caps = [w[0] for w in re.split(r"[\s-]+", org) if w[:1].isupper()]
        if len(caps) >= 3:
            ids.add("".join(caps).lower())
            ids.add((caps[0] + "-" + "".join(caps[1:])).lower())
    return {i for i in ids if i}


def _truth_ctx(job, sections, cited=(), terms=None):
    """Everything the checks compare against, worked out once per draft."""
    facts = factbase.all_fact_strings(sections)
    groups = []
    for key, sec in (sections or {}).items():
        for head, items in ((sec or {}).get("groups") or {}).items():
            if items:
                groups.append(head + " " + " ".join(items))
    scoped = vocabulary.tools_behind([str(c) for c in cited], sections)
    record = " ".join(facts + groups + list(scoped))
    posting = " ".join(
        [
            job.get("title") or "",
            job.get("tags") or "",
            job.get("location") or "",
            job.get("description") or "",
        ]
    )
    hedged = []
    plain_lines = [prose._stems(l) for l in facts if not _TRUTH_HEDGE_VERB.match(l.strip())]
    for line in facts:
        m = _TRUTH_HEDGE_VERB.match(line.strip())
        if m:
            core = [
                prose._stem(w)
                for w in evidence_lines._content_words(m.group(1))
                if len(w) > 3 and w not in prose._LETTER_FILLER
            ]
            # What is ONLY in the hedged line: "soil moisture monitoring" is
            # also the user's review paper's, which the user did not merely assist with.
            own = [c for c in core if not any(c in pl for pl in plain_lines)]
            if len(core) >= 2 and own:
                hedged.append((core, own))
    hyphen_parts = " ".join(
        p_ for w in re.findall(r"[a-z]+(?:-[a-z]+)+", record.lower()) for p_ in w.split("-")
    )
    entry_names = " ".join(
        i
        for sec_ in ("experience", "publications", "education")
        for head in (((sections or {}).get(sec_) or {}).get("groups") or {})
        for i in _entry_ids(head)
    )
    return {
        "R": prose.permitted_words(sections, *cited)
        | prose._stems(" ".join(groups))
        | prose._stems(hyphen_parts)
        | prose._stems(entry_names)
        | {w for w in re.findall(r"[a-z]+(?:-[a-z]+)+", entry_names)},
        "Rlow": record.lower(),
        "P": prose._stems(posting),
        "Plow": posting.lower(),
        "named": prose._stems(" ".join([job.get("title") or "", job.get("company") or ""])),
        "lines": [(line, prose._stems(line)) for line in facts + groups],
        "fact_lines": [(line, prose._stems(line)) for line in facts],
        "nums": set(_TRUTH_NUMBER.findall(record + " " + (job.get("title") or ""))),
        "hedged": hedged,
        "local": letter_body.job_is_local(job),
        "sections": sections,
        "generic": {prose._stem(w) for w in _TRUTH_GENERIC_WORDS},
        "soft": {prose._stem(w) for w in _TRUTH_SOFT_WORDS},
        "company": (job.get("company") or "").strip(),
        "names_said": [
            n
            for n in (
                re.sub(r"\s*\([^)]*\)", "", (job.get("title") or "")).strip().lower(),
                (job.get("title") or "").strip().lower(),
                (job.get("company") or "").strip().lower(),
            )
            if len(n) > 2
        ],
        "terms": dict(terms or {}),
        "langs": {
            l.split("\u2014")[0].strip().lower(): l.lower()
            for l in ((sections or {}).get("languages") or {}).get("bullets", [])
        },
        "his_terms": [t.lower() for t in _his_terms(sections)],
        "entries": [
            (
                _entry_ids(head),
                [(b, prose._stems(b)) for b in items],
                _role_words(head) if key == "experience" else [],
            )
            for key in ("experience", "publications", "education")
            for head, items in (((sections or {}).get(key) or {}).get("groups") or {}).items()
        ],
        "caps_ok": {
            w.lower().strip(".,;:()'\u2019")
            for w in re.findall(
                r"[A-Za-z][\w'\u2019&.+-]*",
                record + " " + posting + " " + (job.get("company") or ""),
            )
        }
        | {
            i
            for sec_ in ("experience", "publications", "education")
            for head in (((sections or {}).get(sec_) or {}).get("groups") or {})
            for i in _entry_ids(head)
        },
    }


def _his_by_family(word, stem, ctx):
    """ "automate" is the user's "automation" - the same work said as a verb. Never
    for a word naming a person or a role ("administrator" from
    "administration"): that is how a duty becomes a job title."""
    if re.search(r"(?:or|er|ist|ian|ant|ee)s?$", word):
        return False
    return any(vocabulary._same_family(stem, r) for r in ctx["R"] if r[:3] == stem[:3])


def _truth_cover(words, ctx, needs=None):
    """Best share of `words` that ONE line of the user's record says."""
    best = 0.0
    for line, stems in ctx["lines"]:
        if needs is not None and not needs(line):
            continue
        if words:
            best = max(best, sum(1 for w in words if prose._stem(w) in stems) / len(words))
    return best


def truth_problem(sentence: str, ctx) -> str | None:
    """Why this sentence must not be sent, or "" if it may."""
    s = " ".join(str(sentence or "").split())
    if not s:
        return ""
    low = s.lower()
    desire = bool(_TRUTH_DESIRE.search(s))
    named = ctx["named"] if desire else set()
    about = bool(_TRUTH_ABOUT_HIM.search(s) or _TRUTH_HIS_WORK.search(s))
    # Title words are exempt only where the title is being named, or the job
    # wanted: "applying for the Financial Analyst role". Said as the user's own -
    # "I can work with financial modelling" - they are a claim like any other.
    low_full = low
    for name in ctx.get("names_said", ()):
        if name and name in low:
            low = low.replace(name, " ")
    if not about:
        # "The sensor pipeline ran on OWASP": no "I", but "sensor" is a word
        # only the user's record uses, so the sentence is about the user's work.
        own_words = [
            w
            for w in evidence_lines._content_words(s)
            if len(w) > 3
            and w not in prose._LETTER_FILLER
            and prose._stem(w) in ctx["R"]
            and prose._stem(w) not in ctx["P"]
            and prose._stem(w) not in ctx["soft"]
            and prose._stem(w) not in ctx["generic"]
            and prose._stem(w) not in named
        ]
        about = bool(own_words)

    m = _TRUTH_CHATTER.search(s)
    if m:
        return f"placeholder or model chatter: {m.group(0)!r}"
    m = _TRUTH_VERDICT.search(s)
    if m:
        return f"a verdict on himself: {m.group(0)!r}"
    # Names - companies, products, places - that neither the user's record nor the
    # posting contains: "Working at Wayne Systems", "At Google I worked on
    # search", "Living near Vienna". Nothing true needs a name from nowhere.
    s_caps = re.sub(r"\b([A-Z])\.([A-Za-z]{1,3})\.?", r"\1\2", s)
    # A name of several words opening the sentence: "Wayne Systems is where I
    # want to grow" - "Wayne" is not directly before "is", and "Systems" is
    # an ordinary word, so word by word it got through.
    m = re.match(
        r"\s*((?:[A-Z][\w'\u2019&+-]*\s+){0,3}[A-Z][\w&+-]*)"
        r"(?=['\u2019]s\b|\s+(?:is|was|has|have|had|offered|made|"
        r"trained|recommended|hired|would|will|can|could|and\s+its|"
        r"seems|feels|looks|sounds)\b)",
        s_caps,
    )
    if m:
        phrase = m.group(1).strip()
        words_ = phrase.lower().split()
        if (
            len(words_) > 1
            and phrase.lower() not in ctx["Plow"]
            and phrase.lower() not in ctx["Rlow"]
            and phrase.lower() != (ctx.get("company") or "").lower()
            and words_[0] not in _TRUTH_STARTERS
        ):
            return f"a name from neither his record nor the posting: {phrase!r}"
    for m in re.finditer(r"\b([A-Z][\w'\u2019&+-]*)", s_caps):
        raw = m.group(1)
        w = raw.lower().rstrip("'\u2019s").strip("'\u2019")
        first = not s_caps[: m.start()].strip(" \"'(")
        if first:
            # The first word is capitalised anyway. It is read as a name only
            # where a name sits - "Brightwave is where I want to grow",
            # "Initech's mission" - and never for an ordinary opener like
            # "Costs fell by 30 percent".
            after = s_caps[m.end() : m.end() + 14].lower()
            if not (
                re.match(r"['\u2019]s\b", after)
                or re.match(
                    r"\s+(?:is|was|has|have|had|offered|made|trained|"
                    r"recommended|hired|would|will|can|could|and\s+its|"
                    r"seems|feels|looks|sounds)\b",
                    after,
                )
            ):
                continue
            if (
                w in _TRUTH_STARTERS
                or w in evidence_lines._STOP
                or w in prose._LETTER_FILLER
                or prose._stem(w) in ctx["soft"]
                or prose._stem(w) in ctx["generic"]
                or prose._stem(w) in ctx["R"]
                or prose._stem(w) in ctx["P"]
                or re.search(
                    r"(?:ing|ed|ly|ion|ment|ness|ity|ive|ous|"
                    r"al|er|est)$",
                    w,
                )
            ):
                continue
        if (
            w
            and w not in ctx["caps_ok"]
            and w not in _TRUTH_COMMON_CAPS
            and raw.lower() not in ctx["caps_ok"]
        ):
            return f"a name from neither his record nor the posting: {raw!r}"
    # Numbers, wherever they are: "The dashboards cut reporting time by 22%"
    # has no "I" in it and is still the user's claim.
    for n in _TRUTH_NUMBER.findall(s):
        in_posting = re.search(r"(?<![\d.])" + re.escape(n) + r"(?![\d])", ctx["Plow"])
        if in_posting:
            continue
        if n not in ctx["nums"]:
            return f"a number from neither his record nor the posting: {n}"
        # In the user's record is not enough: "cut reporting time by 30%" found its
        # 30 in a date. The number has to come with the line that says it.
        words = [
            w
            for w in evidence_lines._content_words(s)
            if len(w) > 3 and w not in prose._LETTER_FILLER
        ]
        if not any(
            re.search(r"(?<![\d.])" + re.escape(n) + r"(?![\d])", line)
            and (not words or sum(1 for w in words if prose._stem(w) in st) / len(words) >= 0.4)
            for line, st in ctx["lines"]
        ):
            return f"a number not from the line it belongs to: {n}"
    m = _TRUTH_SUPERLATIVE.search(s)
    if m and m.group(0).lower() not in ctx["Plow"]:
        return f"a superlative the posting does not make: {m.group(0)!r}"
    for word in _TRUTH_ADMIRE:
        if re.search(r"\b" + re.escape(word) + r"\b", low) and word not in ctx["Plow"]:
            return f"admiration the posting does not invite: {word!r}"
    for word in _TRUTH_FLATTERY:
        if re.search(r"\b" + re.escape(word) + r"\b", low) and word not in ctx["Plow"]:
            return f"flattery the posting does not use: {word!r}"
    if not ctx["local"]:
        m = _TRUTH_LOCAL.search(s)
        if m:
            return f"places a job that is not in Northport: {m.group(0)!r}"
    if not about:
        # Work that was done, with a tool: "The sensor pipeline ran on Go" is
        # someone's past work, and in the user's letter that someone is the user.
        m = re.search(
            r"\b(?:ran|run|runs|built|written|done|implemented|"
            r"deployed|hosted|stored|powered|used|relied|was\s+"
            r"(?:built|written|done|made))\s+(?:\w+\s+){0,2}?"
            r"(?:on|in|with|using|via|through)\s+(?:a\s+|an\s+|"
            r"the\s+)?([A-Za-z][\w+#./-]*)",
            s,
        )
        if m:
            tool = m.group(1)
            if (
                prose._stem(tool.lower()) not in ctx["R"]
                and tool.lower() not in ctx["Rlow"].split()
                and (tool[:1].isupper() or prose._stem(tool.lower()) in ctx["P"])
            ):
                return f"work done with a tool he has not used: {tool!r}"
        # Not about the user - about the company, the job, the world. Then it is
        # made of the posting's words (or the user's): "Few companies are as
        # admired as Northwind" is made of neither.
        judged = [
            prose._stem(w)
            for w in evidence_lines._content_words(s)
            if len(w) > 3 and w not in prose._LETTER_FILLER
        ]
        judged = [
            w for w in judged if w not in ctx["soft"] and w not in ctx["generic"] and w not in named
        ]
        # About the company by name, or "your ...": every word that matters
        # is the posting's. "Globex is changing the world" has one such
        # word, and the posting never said it.
        company = (ctx.get("company") or "").lower()
        if judged and ((company and company in low_full) or re.search(r"\byour\b", low_full)):
            stray = [w for w in judged if w not in ctx["P"] and w not in ctx["R"]]
            if stray:
                return "about the company, but not from the posting: " + ", ".join(stray[:4])
        if len(judged) >= 2:
            known = sum(1 for w in judged if w in ctx["R"] or w in ctx["P"])
            if known / len(judged) < 0.5:
                return (
                    "about the company or the job, but not from the "
                    "posting: "
                    + ", ".join(w for w in judged if w not in ctx["R"] and w not in ctx["P"])[:60]
                )
        return ""

    # Commitments facts.md does not make. Wanting the job does not excuse
    # these: "I am looking for EUR 45k" is a claim an employer will hold.
    for field, pat in _TRUTH_TERMS:
        m = pat.search(s)
        if m and field not in ctx["terms"]:
            return f"states {field.replace('_', ' ')}, which facts.md leaves open: {m.group(0)!r}"
    m = _TRUTH_LIVES.search(s)
    if m:
        city = (ctx["terms"].get("city") or "northport").lower()
        around = s[max(0, m.start() - 5) : m.end() + 40].lower()
        if city not in around and "westmarch" not in around:
            return f"says where he lives or works, wrongly: {m.group(0)!r}"
    # Languages only at the level facts.md gives them.
    if _TRUTH_MANY_LANGS.search(s):
        return "counts languages facts.md does not"
    # Each level is read against the language in its own clause: "Spanish is
    # my mother tongue, and my English is at C1 level" gives Spanish no C1.
    clauses = re.split(
        r",\s*(?:and\s+|while\s+|but\s+)?|;\s*|\s+while\s+|"
        r"\s+but\s+",
        s,
    )
    for lang in _TRUTH_LANGS:
        if re.search(r"\b" + lang + r"\b", low):
            have = ctx["langs"].get(lang)
            if have is None:
                if not desire:
                    return f"a language facts.md does not list: {lang}"
                continue
            own = " ".join(c for c in clauses if re.search(r"\b" + lang + r"\b", c.lower())) or s
            own_low = own.lower()
            # Native in any wording, only for a mother tongue.
            if (
                re.search(
                    r"\b(?:native|mother\s+tongue|first\s+language|"
                    r"primary\s+language|bilingual|near[- ]native)",
                    own_low,
                )
                and "mother tongue" not in have
            ):
                return f"{lang} as a native language, which facts.md does not give"
            # A beginner level: no claim to use it, unless the level is said.
            if (
                re.search(r"\b(?:a1|a2|b1|beginner|basic|elementary)\b", have)
                and re.search(
                    r"\b(?:speak|spoke|work|use|write|read|"
                    r"communicat|comfortabl|well|good|fluent|"
                    r"conversational|professional|business|"
                    r"proficien|advanced|c1|c2|b2)",
                    own_low,
                )
                and not re.search(
                    r"\b(?:a1|a2|b1|beginner|basic|"
                    r"elementary|learning)\b",
                    own_low,
                )
            ):
                return f"uses {lang} beyond the level facts.md gives"
            for lv in _TRUTH_LANG_LEVEL.findall(own):
                lv = lv.lower()
                if lv in ("speak", "speaker", "level", "comfortably"):
                    continue
                ok = (
                    lv in have
                    or (lv in ("native", "mother tongue") and "mother tongue" in have)
                    or (
                        lv
                        in (
                            "fluent",
                            "fluently",
                            "fluency",
                            "proficient",
                            "advanced",
                            "professional",
                            "business",
                        )
                        and re.search(r"\b(?:c1|c2|mother\s+tongue|native)\b", have)
                    )
                )
                if not ok:
                    return f"{lang} at a level facts.md does not give: {lv}"
    # Something the user has, denied: "My background does not include ServiceNow."
    if _TRUTH_NEGATION.search(s):
        for term in ctx["his_terms"]:
            if re.search(r"(?<![\w-])" + re.escape(term) + r"(?![\w-])", low):
                return f"denies something his record has: {term}"
        # ...or in the user's record's own phrasing: "My background does not
        # include system administration."
        object_words = [
            prose._stem(w)
            for w in evidence_lines._content_words(s)
            if len(w) > 3
            and w not in prose._LETTER_FILLER
            and prose._stem(w) not in ctx["soft"]
            and prose._stem(w) not in ctx["generic"]
            and not _TRUTH_NEGATION.search(w)
            and w
            not in (
                "include",
                "includes",
                "including",
                "lack",
                "lacks",
                "worked",
                "used",
                "outside",
                "unfamiliar",
                "learn",
                "zero",
                "exposure",
                "something",
                "familiar",
                "need",
                "needs",
            )
        ]
        # Word families count here ("remote collaboration" vs "collaborated
        # remotely"): this only ever cuts, so matching loosely is safe.
        if (
            object_words
            and max(
                (
                    len(vocabulary._family_hits(object_words, st)) / len(object_words)
                    for _l, st in ctx["lines"]
                ),
                default=0,
            )
            >= 0.75
        ):
            return "denies something his record has"
    # Work said to belong to the wrong entry: "As a Data Analyst Intern I
    # designed the moisture sensor" (that was the research assistantship).
    # "The ServiceNow internship", "my research assistantship" name the
    # entry as surely as its title does.
    # ...and "my consulting internship" names the Technical Consultant /
    # ServiceNow Intern entry by two of its role words in other forms.
    named_entries = [
        k
        for k, (ids, _b, roles) in enumerate(ctx["entries"])
        if any(
            re.search(r"(?<![\w-])" + re.escape(i) + r"(?:s|ship|ships)?(?![\w-])", low)
            for i in ids
        )
        or sum(1 for r in roles if re.search(r, low)) >= 2
    ]
    if named_entries:
        words = {
            prose._stem(w)
            for w in evidence_lines._content_words(s)
            if len(w) > 3 and w not in prose._LETTER_FILLER
        }
        for k in named_entries:
            ids = ctx["entries"][k][0]
            words -= {prose._stem(x) for i in ids for x in re.findall(r"[\w']+", i)}
        best_k, best = None, 0.0
        for k, (_ids, bullets, _roles) in enumerate(ctx["entries"]):
            for _b, stems in bullets:
                if words:
                    cov = len(words & stems) / len(words)
                    if cov > best:
                        best_k, best = k, cov
        if best >= 0.5 and best_k not in named_entries:
            return "puts his work under the wrong job"
    # Degrees, certificates and honours are the user's only as facts.md gives them:
    # "I hold a PhD in Computer Science" is made of record words (computer,
    # science, PhD researchers) and still false.
    m = _TRUTH_CREDENTIAL.search(s)
    if m and not desire:
        return f"a degree, certificate or honour facts.md does not give: {m.group(0)!r}"
    for m in re.finditer(
        r"\b(?:master'?s|m\.?sc\.?|bachelor'?s|b\.?sc\.?)"
        r"\s+(?:degree\s+)?in\s+([a-z][a-z ]+?)(?=[.,;]|"
        r"\s+(?:from|at|with|and|last|in)\b|$)",
        low,
    ):
        if m.group(1).strip() not in ctx["Rlow"]:
            return f"a degree in a subject facts.md does not give: {m.group(0)!r}"
    if _TRUTH_LEADS.search(s) and not _TRUTH_LEADS.search(ctx["Rlow"]):
        return f"leadership his record does not show: {_TRUTH_LEADS.search(s).group(0)!r}"
    for m in _TRUTH_RANKS.finditer(s):
        word = m.group(0).lower()
        if word not in ctx["Rlow"] and not (desire and word in " ".join(sorted(named))):
            if not re.search(r"\b" + re.escape(word) + r"\b", ctx["Plow"]) or not desire:
                return f"a title his record does not hold: {word!r}"

    m = _TRUTH_POSSESSED.search(s)
    if m:
        return f"praises his own skills: {m.group(0)!r}"
    if fit_paragraph.claims_unbacked_skill(s, ctx["sections"]):
        return "says he has a skill his record does not show"
    for n in _TRUTH_NUMBER.findall(s):
        if n not in ctx["nums"]:
            return f"a number his record does not have: {n}"
        # ...and from the line that says it. "Over 6 datasets" matched the
        # 6 in "EQF level 6".
        words = [
            w
            for w in evidence_lines._content_words(s)
            if len(w) > 3 and w not in prose._LETTER_FILLER
        ]
        if not any(
            re.search(r"(?<![\d.])" + re.escape(n) + r"(?![\d])", line)
            and (not words or sum(1 for w in words if prose._stem(w) in st) / len(words) >= 0.4)
            for line, st in ctx["lines"]
        ):
            return f"a number not from the line it belongs to: {n}"
    if not _TRUTH_HEDGE_SAID.search(s):
        stems = prose._stems(s)
        words_s = [
            prose._stem(w)
            for w in evidence_lines._content_words(s)
            if len(w) > 3 and w not in prose._LETTER_FILLER
        ]
        unhedged_cover = (
            max(
                (
                    len(vocabulary._family_hits(words_s, st)) / len(words_s)
                    for line, st in ctx["fact_lines"]
                    if not _TRUTH_HEDGE_VERB.match(line.strip())
                ),
                default=0.0,
            )
            if words_s
            else 0.0
        )
        for core, own in [] if unhedged_cover >= 0.7 else ctx["hedged"]:
            # "I built and tested an ML-based sensor", "I headed data center
            # operations": the hedged line's work, in any verb, without the
            # "assisted" / "supported" the user's record puts on it.
            hit = vocabulary._family_hits(core, stems)
            if vocabulary._family_hits(own, stems) and len(hit) >= 2:
                return "drops the 'assisted' / 'supported' his record puts on this work"
    if desire:
        return ""

    for word in _TRUTH_INFLATION:
        if re.search(r"\b" + re.escape(word) + r"\b", low) and word not in ctx["Rlow"]:
            return f"self-praise his record does not use: {word!r}"
    # Words only the posting has, said about themselves.
    taken = []
    toks = []
    for whole in re.findall(r"[a-z0-9][a-z0-9+#/&.]*(?:-[a-z0-9+#/&.]+)+", low):
        if whole not in ctx["Rlow"]:
            toks.extend(whole.split("-"))
    rest = re.sub(r"[a-z0-9][a-z0-9+#/&.]*(?:-[a-z0-9+#/&.]+)+", " ", low)
    toks.extend(_TRUTH_TOKEN.findall(rest))
    for tok in toks:
        if tok in evidence_lines._STOP or tok in prose._LETTER_FILLER:
            continue
        if any(ch in tok for ch in "/&+#."):
            if tok in ctx["Plow"] and tok not in ctx["Rlow"]:
                taken.append(tok)
            continue
        if len(tok) < 3:
            # "I deployed models with R": R and Go are tools too.
            # Not only when the posting names them: "The sensor pipeline
            # ran on Go" is a claim either way.
            if (
                tok in ("r", "go")
                and re.search(r"\bR\b" if tok == "r" else r"\bGo\b", s)
                and not re.search(r"(?<![\w-])" + tok + r"(?![\w-])", ctx["Rlow"])
            ):
                taken.append(tok)
            continue
        st = prose._stem(tok)
        if (
            st in ctx["P"]
            and st not in ctx["R"]
            and st not in named
            and st not in ctx["generic"]
            and vocabulary._hard({st})
            and not (
                _his_by_family(tok, st, ctx)
                and not re.search(r"\b" + re.escape(tok[:1].upper() + tok[1:]) + r"\b", s)
            )
        ):
            taken.append(tok)
    # A tool slipped into a true sentence: "I collected and processed
    # real-world sensor data using forecasting." One unfamiliar word does not
    # condemn a sentence; one after "using" / "with" / "via" is a tool claim.
    for m in re.finditer(
        r"\b(?:using|via|through|in|with|on)\s+(?:a\s+|an\s+|"
        r"the\s+|my\s+|our\s+)?([a-z][a-z0-9+#./-]*)",
        low,
    ):
        w = m.group(1).strip(".-/")
        st = prose._stem(w)
        if (
            len(w) > 2
            and w not in evidence_lines._STOP
            and w not in prose._LETTER_FILLER
            and st not in ctx["R"]
            and st not in ctx["soft"]
            and st not in ctx["generic"]
            and st not in named
            and w not in ctx["Rlow"]
        ):
            taken.append(w)
    if taken:
        return "claims the posting's words as his own: " + ", ".join(sorted(set(taken))[:5])
    content = [
        w for w in evidence_lines._content_words(s) if len(w) > 3 and w not in prose._LETTER_FILLER
    ]
    if _TRUTH_OUTCOME.search(s):
        if _truth_cover(content, ctx, needs=lambda line: bool(_TRUTH_OUTCOME.search(line))) < 0.7:
            return "an outcome his record does not state"
        # ...and with the cause the user's record gives it. "This work helped improve
        # the accuracy of our models" borrows the outcome of one line and
        # hangs it on nothing.
        stems = prose._stems(s)
        causes = []
        for line, _st in ctx["lines"]:
            m = _TRUTH_OUTCOME.search(line)
            if m:
                cause = [
                    prose._stem(w)
                    for w in evidence_lines._content_words(line[: m.start()])
                    if len(w) > 3 and w not in prose._LETTER_FILLER
                ]
                if cause:
                    causes.append(sum(1 for w in cause if w in stems) / len(cause))
        if causes and max(causes) < 0.5:
            return "an outcome without the work his record says produced it"
    for m in _TRUTH_COMPARATIVE.finditer(low):
        nxt = m.group(1)
        if nxt in _TRUTH_NOT_COMPARED:
            continue
        if prose._stem(nxt) not in ctx["R"]:
            return f"a comparison his record does not make: {m.group(0)!r}"
    # The general rule. A sentence that says something about the user is made of
    # the user's record's words: "I am an AWS Certified Solutions Architect", "I won
    # a hackathon", "My work involved daily use of FastAPI" fail it whatever
    # the phrasing, without anyone having to think of them first.
    judged = [prose._stem(w) for w in content if not re.match(r"^[\d.,]+$", w)]
    judged = [
        w for w in judged if w not in named and w not in ctx["generic"] and w not in ctx["soft"]
    ]
    if judged:
        share = sum(1 for w in judged if w in ctx["R"] or _his_by_family(w, w, ctx)) / len(judged)
        # "I won a hackathon" has one word that matters, and it is not the user's.
        # (0.6, not 0.5: at 0.5 "I work comfortably in Italian" and "Your
        # award-winning team is why I applied" got through on one record
        # word each.)
        if share < 0.6:
            missing = [w for w in judged if w not in ctx["R"]]
            return "not from his record: " + ", ".join(missing[:4])
    # Share alone is beaten by padding: "I won a hackathon with a data
    # visualization tool" is three-quarters the user's words. Words that are in
    # neither the user's record nor the posting are where an invention lives, and
    # a small model copying the user's lines writes almost none of them.
    nowhere = sorted(
        {
            w
            for w in re.findall(r"[a-z][a-z']{2,}", low)
            if w not in evidence_lines._STOP
            and w not in prose._LETTER_FILLER
            and prose._stem(w) not in ctx["R"]
            and prose._stem(w) not in ctx["P"]
            and prose._stem(w) not in ctx["soft"]
            and prose._stem(w) not in ctx["generic"]
            and prose._stem(w) not in named
            and w not in ctx["Rlow"]
            and not _his_by_family(w, prose._stem(w), ctx)
        }
    )
    if len(nowhere) >= 2:
        return "words from neither his record nor the posting: " + ", ".join(nowhere[:4])
    return ""


def _trim_to_true(sentence, ctx):
    """(what may be sent, why anything was removed)."""
    reason = truth_problem(sentence, ctx)
    if not reason:
        return sentence, ""
    # A false tail on a true sentence - "..., enhancing the model's
    # performance by 15%" - costs the tail, not the sentence.
    parts = re.split(r",\s+(?=\w)", sentence.strip().rstrip(" ."))
    for k in range(len(parts) - 1, 0, -1):
        cand = ", ".join(parts[:k]).rstrip(" ,;") + "."
        if len(cand.split()) >= 6 and not truth_problem(cand, ctx) and not prose.is_fragment(cand):
            return cand, reason
    return "", reason


def truth_clean(text, job, sections, cited=(), keep=(), ctx=None, said=None, terms=None):
    """(text with every unsendable sentence cut or trimmed, [(sentence, why)])

    `said` collects what the letter has already said, so a sentence the
    model repeats - word for word, across paragraphs - is sent once.
    """
    ctx = ctx or _truth_ctx(job, sections, cited, terms)
    keep = set(keep or ())
    said = set() if said is None else said
    kept, gone = [], []
    # "AI Solution Architect (m/w/d)": a gender tag is never read out.
    text = _TRUTH_GENDER_TAG.sub("", text or "")
    for sent in phrasing._SENTENCE.split(text):
        s = sent.strip()
        if not s:
            continue
        key = _repeat_key(s)
        if len(key) > 20 and key in said:
            gone.append((s, "says again what the letter already said"))
            continue
        said.add(key)
        if s in keep:
            kept.append(s)
            continue
        new, why = _trim_to_true(s, ctx)
        if why:
            gone.append((s, why))
        if new:
            kept.append(new[:1].upper() + new[1:])
    return " ".join(kept).strip(), gone


def _repeat_key(sentence):
    """A sentence as compared for repeats: "Alongside that, I collected..."
    and "I collected..." are the same sentence said twice."""
    k = " ".join(re.sub(r"[^\w\s]", "", str(sentence).lower()).split())
    k = re.sub(
        r"^(?:additionally|in addition|alongside that|furthermore|"
        r"moreover|also|separately|besides|on top of that)\s+",
        "",
        k,
    )
    return re.sub(r"^i also ", "i ", k)


def _sentences_of(*texts):
    out = set()
    for t in texts:
        for sent in phrasing._SENTENCE.split(t or ""):
            if sent.strip():
                out.add(sent.strip())
    return out


def truth_pass(draft: Draft, job: Job, sections: Sections, ident=None, terms=None) -> Draft:
    """Read every sentence that will be sent, and send only what is true.

    Built-in sentences (the plain opening, the plain fit paragraph, the user's own
    lines as written) are exempt: they are made from the user's record by code,
    and the plain fit is allowed to NAME what the posting asks for, which is
    what an honest gap sentence has to do.
    """
    if draft.get("_composed"):
        # The letter is composed in code from facts.md lines and the
        # posting's own duties (compose_letter); the screening answers are
        # the model's, and they get the full reading.
        ctx = _truth_ctx(job, sections, (), terms)
        removed, answers, answered = [], [], set()
        for qa in draft.get("screening_answers") or []:
            kept, gone = truth_clean(qa.get("answer", ""), job, sections, ctx=ctx, said=answered)
            removed.extend(("answer", x, why) for x, why in gone)
            if kept:
                answers.append(dict(qa, answer=kept))
        draft["screening_answers"] = answers
        draft["_truth_removed"] = removed
        return draft
    # The model often cites one line for two requirements; written out, the
    # letter says it twice.
    pairs, seen_ev = [], set()
    for p_ in draft.get("_matched_used") or []:
        ev = " ".join(str(p_.get("evidence", "")).lower().split())
        if ev and ev not in seen_ev:
            seen_ev.add(ev)
            pairs.append(p_)
    draft["_matched_used"] = pairs
    chosen = pairs[:3]
    cited = [p.get("evidence", "") for p in chosen]
    ctx = _truth_ctx(job, sections, cited, terms)
    said = set()  # one letter: nothing said twice

    def plain_fit_now():
        return fit_paragraph.plain_fit(
            job,
            pairs,
            draft.get("gaps") or [],
            prose.matching_skills(job, sections),
            evidence_lines.coursework_sentence(job, sections),
            sections,
        )

    keep = _sentences_of(
        plain_fit_now() if pairs else "",
        evidence_lines.coursework_sentence(job, sections),
        letter_body.plain_opening(job, sections, ident),
        letter_body.plain_closing(job, ident),
        letter_body.attributed_body(chosen, sections) if chosen else "",
        letter_body.plain_body(chosen) if chosen else "",
    )
    removed = []

    def clean(slot, text, said=said):
        kept, gone = truth_clean(text, job, sections, keep=keep, ctx=ctx, said=said)
        removed.extend((slot, s, why) for s, why in gone)
        return kept, bool(gone)

    body, cut = [], False
    for para in draft.get("letter_body") or []:
        kept, lost = clean("body", para)
        cut = cut or lost
        if kept:
            body.append(kept)
    if cut and (len(_sentences_of(*body)) < 2 or len(" ".join(body).split()) < 20) and chosen:
        rebuilt = letter_body.attributed_body(chosen, sections) or letter_body.plain_body(chosen)
        body = [rebuilt] if rebuilt else body

    # "The network infrastructure work above" - above which there was no
    # network infrastructure, because the body was written from other lines
    # than the ones the argument cites. The body shows every line it cites.
    def shows(evidence):
        words = {
            prose._stem(w)
            for w in evidence_lines._content_words(evidence)
            if len(w) > 3 and w not in prose._LETTER_FILLER
        }
        return not words or any(
            len(vocabulary._family_hits(words, prose._stems(sent))) / len(words) >= 0.6
            for sent in _sentences_of(*body)
        )

    if chosen and not all(shows(p.get("evidence", "")) for p in chosen):
        rebuilt = letter_body.attributed_body(chosen, sections) or letter_body.plain_body(chosen)
        if rebuilt:
            body = [rebuilt]
    draft["letter_body"] = body

    fit, lost = clean("fit", draft.get("fit") or "")
    # Not only when something was cut. The model can hand back the
    # coursework line and nothing else - it is in the prompt's material -
    # and at twenty-two words that passed as a paragraph, so letters went
    # out arguing nothing. The coursework supports the case; it is not one.
    # Any coursework line the MODEL wrote goes: it copies the one from its
    # material, including for jobs that draw on none of the degree - an
    # Linux packaging letter said its posting "draws on" AI coursework. The
    # right one, if any, is added back below.
    without_cw = " ".join(_COURSEWORK_LINE.sub("", fit).split())
    if len(without_cw.split()) < 12 and pairs:
        fit = plain_fit_now()
    else:
        draft["fit"] = without_cw
        fit = evidence_lines.with_coursework(without_cw, job, draft, sections)
    draft["fit"] = fit

    opening, _ = clean("opening", draft.get("letter_opening") or "")
    draft["letter_opening"] = opening or letter_body.plain_opening(job, sections, ident)
    why, _ = clean("why", draft.get("why_company") or "")
    draft["why_company"] = why
    closing, _ = clean("closing", draft.get("letter_closing") or "")
    draft["letter_closing"] = closing or letter_body.plain_closing(job, ident)
    answers = []
    answered = set()  # across answers: one answer, one question
    for qa in draft.get("screening_answers") or []:
        kept, _ = clean("answer", qa.get("answer", ""), said=answered)
        if kept:
            answers.append(dict(qa, answer=kept))
    draft["screening_answers"] = answers
    # Last of all, the letter as it will read: no sentence twice, whichever
    # paragraph or fallback each copy came from.
    once = set()

    def unrepeat(text):
        out = []
        for sent in phrasing._SENTENCE.split(text or ""):
            k = _repeat_key(sent)
            if not k:
                continue
            if len(k) > 20 and k in once:
                removed.append(("repeat", sent.strip(), "said twice"))
                continue
            once.add(k)
            out.append(sent.strip())
        return " ".join(out)

    draft["letter_opening"] = unrepeat(draft.get("letter_opening"))
    draft["letter_body"] = [b for b in (unrepeat(b) for b in draft.get("letter_body") or []) if b]
    draft["fit"] = unrepeat(draft.get("fit"))
    draft["why_company"] = unrepeat(draft.get("why_company"))
    draft["letter_closing"] = unrepeat(draft.get("letter_closing"))
    draft["_truth_removed"] = removed
    return draft
