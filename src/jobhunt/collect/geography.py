"""Remote vs local, and who a posting is open to."""

import html
import re

from jobhunt.collect import scorer, term_match
from jobhunt.models import Config, Job

# Phrases in a LOCATION field that place no restriction on where you are.
#
# "worldwide" and "global" were here but "world", "globally" and "earth" were
# not, so "Remote, Anywhere in the World" left the word "world" behind and was
# read as a job tied to a place called World. The most open postings on the
# board were the ones being thrown away - the exact opposite of what this
# rule is for, which is catching "Remote (US only)" and "Remote - Paris".
DEFAULT_SCOPES = [
    "remote",
    "anywhere",
    "worldwide",
    "world",
    "global",
    "globally",
    "globe",
    "earth",
    "planet",
    "europe",
    "emea",
    "eu",
    "international",
    "internationally",
    "distributed",
    "home",
    "homeoffice",
    "work from home",
    "wfh",
    "nomad",
    "nomadic",
    "remotely",
    "wherever",
    "telework",
    "telecommute",
    "smart working",
    "lavoro agile",
    "da remoto",
]


# Words that carry no place information, so they don't count as a restriction.
_SCOPE_FILLER = {
    # Adverbs and qualifiers. "Fully Remote, Global" left "fully" behind and
    # was rejected as a place.
    # "Remote / Distributed team" left "team" behind.
    "team",
    "teams",
    "agile",
    "smart",
    "working",
    "worker",
    "workers",
    "fully",
    "entirely",
    "completely",
    "truly",
    "mostly",
    "primarily",
    "permanently",
    "async",
    "asynchronous",
    "anywhere",
    "worldwide",
    "only",
    "based",
    "timezone",
    "timezones",
    "tz",
    "friendly",
    "first",
    "work",
    "from",
    "office",
    "full",
    "part",
    "time",
    "position",
    "role",
    "any",
    "all",
    "within",
    "preferred",
    "optional",
    "100",
    "hybrid",
    "onsite",
    "on",
    "site",
    "flexible",
    "various",
    "multiple",
    "locations",
    "location",
    "country",
    "countries",
    "region",
    "n/a",
    "na",
    "none",
    "other",
    "contract",
    "permanent",
    "hq",
    "headquarters",
    "near",
    "around",
    "up",
    "to",
    "days",
    "week",
    "per",
    "or",
    "and",
    "the",
    "a",
    "of",
    "in",
    "at",
    "is",
    "be",
}


# Scope words that name a REGION, as opposed to "remote", "home", "wfh" and
# the like, which say how the work is done rather than where from. Only these
# can make a list of eligible places reachable.
_OPEN_REGIONS = (
    "anywhere",
    "worldwide",
    "world",
    "global",
    "globally",
    "globe",
    "earth",
    "planet",
    "international",
    "internationally",
    "wherever",
    "europe",
    "european",
    "emea",
    "eu",
    "european union",
)


# Enough of a gazetteer to tell "United States, United Kingdom, Canada" from
# "but please overlap a few hours with CET". A captured phrase only counts as
# a restriction if it names at least one of these; otherwise it is a
# parenthetical about something else and is left alone.
_PLACE_WORDS = (
    "united states",
    "usa",
    "u.s.",
    "us",
    "america",
    "north america",
    "south america",
    "latin america",
    "latam",
    "americas",
    "canada",
    "mexico",
    "brazil",
    "argentina",
    "colombia",
    "chile",
    "peru",
    "united kingdom",
    "uk",
    "england",
    "scotland",
    "ireland",
    "germany",
    "france",
    "spain",
    "portugal",
    "italy",
    "italia",
    "netherlands",
    "belgium",
    "switzerland",
    "austria",
    "poland",
    "sweden",
    "norway",
    "denmark",
    "finland",
    "czech",
    "romania",
    "greece",
    "turkey",
    "europe",
    "emea",
    "eu",
    "india",
    "pakistan",
    "bangladesh",
    "philippines",
    "indonesia",
    "vietnam",
    "thailand",
    "malaysia",
    "singapore",
    "japan",
    "korea",
    "china",
    "taiwan",
    "hong kong",
    "australia",
    "new zealand",
    "apac",
    "asia",
    "africa",
    "nigeria",
    "kenya",
    "south africa",
    "egypt",
    "israel",
    "uae",
    "saudi arabia",
    "middle east",
    "worldwide",
    "anywhere",
    "global",
    "international",
)


# Statements about THIS job's eligible locations, never culture. Each one
# captures the list of places that follows.
_DESC_LOCATION = (
    # "LOCATION: Remote (United States, United Kingdom, ...)"
    re.compile(
        r"(?im)^\W{0,4}(?:job\s+|work\s+)?locations?\s*[:\-\u2013]"
        r"\s*(.{2,200})$"
    ),
    # "Remote (United States, United Kingdom, Canada, Australia, and India)"
    re.compile(r"(?i)\bremote\s*\(([^)]{2,200})\)"),
    # "must be based in", "need to be located in", "should reside in"
    re.compile(
        r"(?i)\b(?:must|need\s+to|needs\s+to|should|required\s+to)"
        r"\s+(?:be\s+)?(?:based|located|living|residing|resident|"
        r"reside|live)\s+in\s+(?:the\s+)?([^.;\n]{2,150})"
    ),
    # "open only to candidates based in"
    re.compile(
        r"(?i)\bopen\s+(?:only\s+)?to\s+(?:candidates|applicants|"
        r"residents|people)\s+(?:who\s+are\s+)?(?:based|located|"
        r"living|residing)?\s*in\s+(?:the\s+)?([^.;\n]{2,150})"
    ),
    # "only able to hire candidates located in"
    re.compile(
        r"(?i)\b(?:only|exclusively)\s+(?:able\s+to\s+)?(?:hire|"
        r"hiring|accept|accepting|consider|considering)\s+(?:candidates|"
        r"applicants|people)?\s*(?:who\s+are\s+)?(?:based|located|"
        r"living|residing)?\s*(?:in|from)\s+(?:the\s+)?"
        r"([^.;\n]{2,150})"
    ),
)


def _has_place(text, places):
    low = f" {text.lower()} "
    return any(re.search(r"(?<![a-z])" + re.escape(p) + r"(?![a-z])", low) for p in places)


def description_location_limit(job: Job, cfg: Config) -> str:
    """A place list the DESCRIPTION states for this job, if the user is outside it.

    Returns the list as written when the posting restricts eligibility to
    places the user cannot work from, else "". Only explicit statements count -
    a "Location:" line, a "Remote (country, country)" list, "must be based
    in ..." - never offices, history or culture, which is why the location
    field alone was trusted until now.
    """
    desc = str(job.get("description") or "")[:6000]
    if not desc:
        return ""
    mine = [m.lower() for m in cfg.get("locations", [])]
    reachable = list(_OPEN_REGIONS) + mine
    for pattern in _DESC_LOCATION:
        for found in pattern.finditer(desc):
            # A negated statement is the opposite statement. "No need to be
            # based in the US" must not drop a job open to anyone.
            if not phrase_is_asserted(desc, found.group(0)):
                continue
            listed = found.group(1).strip()
            # Must name a real place, or it is a parenthetical about
            # something else ("Remote (but overlap with CET)").
            if not _has_place(listed, _PLACE_WORDS):
                continue
            # An allow-list: open if ANY item is somewhere the user can work from.
            # "Remote (Europe, United States)" includes Europe, so it is open.
            if _has_place(listed, reachable):
                return ""
            return listed.rstrip(" ;,.")
    return ""


# US states, for "Remote in VA, MD, PA, NC, DE, NJ, or DC" and "Remote
# (Texas or Florida)". Names count anywhere a place list is read; the
# two-letter codes only when two or more stand together, because "IN",
# "ME", "OR" and "DE" are words or other countries on their own.
_US_STATES = (
    "alabama",
    "alaska",
    "arizona",
    "arkansas",
    "california",
    "colorado",
    "connecticut",
    "delaware",
    "florida",
    "hawaii",
    "idaho",
    "illinois",
    "indiana",
    "iowa",
    "kansas",
    "kentucky",
    "louisiana",
    "maine",
    "maryland",
    "massachusetts",
    "michigan",
    "minnesota",
    "mississippi",
    "missouri",
    "montana",
    "nebraska",
    "nevada",
    "new hampshire",
    "new jersey",
    "new mexico",
    "new york",
    "north carolina",
    "north dakota",
    "ohio",
    "oklahoma",
    "oregon",
    "pennsylvania",
    "rhode island",
    "south carolina",
    "south dakota",
    "tennessee",
    "texas",
    "utah",
    "vermont",
    "virginia",
    "washington dc",
    "west virginia",
    "wisconsin",
    "wyoming",
    "district of columbia",
)


_US_CODES = re.compile(
    r"(?-i:\b(?:AL|AK|AZ|AR|CA|CO|CT|DE|FL|GA|HI|ID|IL|IN|IA|KS|KY|LA|ME|MD|"
    r"MA|MI|MN|MS|MO|MT|NE|NV|NH|NJ|NM|NY|NC|ND|OH|OK|OR|PA|RI|SC|SD|TN|TX|"
    r"UT|VT|VA|WA|WV|WI|WY|DC)\b)"
)


def _names_place(text):
    return (
        _has_place(text, _PLACE_WORDS + ("u.s",) + _US_STATES) or len(_US_CODES.findall(text)) >= 2
    )


def _reachable(text, cfg):
    """Does a place list include somewhere the user can work from? "Anywhere in
    the U.S." names the U.S., not anywhere."""
    text = re.sub(
        r"(?i)\b(?:anywhere|everywhere|worldwide|globally)\s+"
        r"(?:in|within|across|throughout)\b",
        " ",
        text,
    )
    mine = [m.lower() for m in cfg.get("locations", [])]
    return _has_place(text, list(_OPEN_REGIONS) + mine)


def title_location_limit(job: Job, cfg: Config) -> str:
    """A place the TITLE ties a remote job to: "(Remote in the U.S.)",
    "Remote (Anywhere in the U.S.)", "- Remote in VA, MD, PA". Wardline
    puts the whole restriction there and "Remote" in the location field,
    so 62 postings no one outside the US can take reached the dashboard.

    A piece of the title counts only if it is about where you work from
    (it says remote, anywhere, based or only) or it is nothing but a
    place. "Sales (US Market)" is about customers and stays.
    """
    title = str(job.get("title") or "")
    pieces = re.findall(r"\(([^)]*)\)", title)
    bare = re.sub(r"\([^)]*\)", " ", title)
    pieces += re.split(r"\s+[-\u2013\u2014|/]\s+|,\s*|:\s+", bare)[1:]
    for piece in pieces:
        piece = piece.strip()
        if not piece or not _names_place(piece):
            continue
        about_where = re.search(
            r"(?i)\b(?:remote|anywhere|based|located|"
            r"residents?|work from)\b",
            piece,
        )
        # "only" is about where only when places alone come before it:
        # "(Americas only)" yes, "(US b2c subscription only)" no.
        only = re.search(r"(?i)^(.*?)\s+only\b", piece)
        if (
            only
            and only.group(1).split()
            and all(
                _names_place(w) or len(w) <= 2
                for w in re.sub(r"[^\w.]", " ", only.group(1)).split()
            )
        ):
            about_where = True
        rest = re.sub(r"(?i)\b(?:the|in|and|or|of|region|states?)\b|[^\w]", " ", piece)
        just_place = (
            all(_names_place(w) or len(w) <= 2 for w in rest.split()) if rest.split() else False
        )
        if not (about_where or just_place):
            continue
        if _reachable(piece, cfg):
            continue
        return piece.rstrip(" ;,.")
    return ""


# Sentences that say who may be hired, wherever they sit in the advert. The
# old place patterns only read the first 6,000 characters; Wardline's
# "Applicants must be authorized to work for any employer in the U.S." is
# the advert's last line. "U.S." keeps its dots: [^.] stopped at the first
# one and left "U", which names nowhere.
_PLACE_SPAN = r"((?:[^.;\n()]|\.(?=\w))+)"


_DESC_ELIGIBILITY = (
    re.compile(
        r"(?i)\b(?:must|need\s+to|needs\s+to|required\s+to|should|"
        r"applicants|candidates|you)\b[^.;\n]{0,40}?\b(?:legally\s+)?"
        r"(?:authori[sz]ed|eligible|permitted|legally\s+able)\s+to\s+work\s+"
        r"(?:for\s+any\s+employer\s+)?in\s+(?:the\s+)?" + _PLACE_SPAN
    ),
    re.compile(
        r"(?i)\b((?:u\.s\.|usa|(?-i:US)|united states|uk|canada)"
        r"(?:[\s-]+based)?(?:\s+(?:residents|citizens|candidates|"
        r"applicants|persons))?)\s+only\b"
    ),
    re.compile(
        r"(?i)\b(?:must\s+be|requires?|required)\s+(?:a\s+)?"
        r"((?:u\.s\.|us|united states)\s+(?:citizen|citizenship|person))"
    ),
)


# "For U.S.-based roles, applicants must be authorized..." is a rule for
# some of the jobs, not this one.
_CONDITIONAL_BEFORE = re.compile(
    r"(?i)\b(?:if|unless|where|whether|when)\b|\bfor\b.{0,30}\b(?:roles?|"
    r"positions?|employees|candidates)\b.{0,6}$"
)


_SENTENCE_END = re.compile(r"[.!?;:]\s+(?=[A-Z])|\n")


_MONEY_NEAR = re.compile(
    r"(?i)[$€£]|\bsalary|compensation|\bpay\b|"
    r"benefit|insurance|coverage|medical|equity|\brange\b|"
    r"\b(?:usd|eur|gbp)\b"
)


def eligibility_limit(job: Job, cfg: Config) -> str:
    """A statement anywhere in the description that only people allowed to
    work somewhere the user is not may apply. Returns the place, or ""."""
    desc = str(job.get("description") or "")
    if not desc:
        return ""
    if "<" in desc:
        desc = re.sub(r"<[^>]+>", " ", html.unescape(desc))
    for pattern in _DESC_ELIGIBILITY:
        for found in pattern.finditer(desc):
            if not phrase_is_asserted(desc, found.group(0)):
                continue
            # ...and a denial inside the sentence itself: "You don't need
            # to be authorized to work in the US" opens the job up.
            if re.search(
                r"(?i)\b(?:no|not|never|without)\b|n['’]t\b", desc[found.start() : found.start(1)]
            ):
                continue
            before = desc[max(0, found.start() - 120) : found.start()]
            ends = list(_SENTENCE_END.finditer(before))
            if ends:
                before = before[ends[-1].end() :]
            if _CONDITIONAL_BEFORE.search(before):
                continue
            # "US only" is a word about benefits or pay as often as about
            # hiring: "(U.S. only) 100% coverage of medical", "US based
            # applicants only $138,905", "the salary range applies to
            # US-based candidates only". Believed only beside the work
            # arrangement, and never beside money.
            if pattern is _DESC_ELIGIBILITY[1]:
                after = desc[found.end() : found.end() + 60]
                near = desc[max(0, found.start() - 60) : found.start()]
                if _MONEY_NEAR.search(near + " " + after):
                    continue
                if not re.search(
                    r"(?i)remote|workforce|hiring|hire|location|"
                    r"open to|this (?:role|position|job)",
                    near,
                ):
                    continue
            listed = found.group(1).strip()
            # "able to work in the U.S. Eastern time zone" is about hours.
            if re.search(r"(?i)\btime\b|zone|hours", listed):
                continue
            if not _names_place(listed) or _reachable(listed, cfg):
                continue
            return listed.rstrip(" ;,.")
    return ""


def place_limit(job: Job, cfg: Config) -> str:
    """Why a remote job is closed to someone where the user is, or "". The same
    checks the collector uses, asked by the submit queue and fill.bat about
    jobs saved before the checks existed."""
    job = {
        k: str(job.get(k) or "")
        for k in ("title", "company", "location", "tags", "description", "url", "source")
    }
    score, reasons, _ = scorer.score_job(job, cfg)
    return reasons if reasons.startswith("remote but tied to") else ""


def remote_scope_is_open(job: Job, cfg: Config) -> bool:
    """Is a 'remote' job actually open to someone where you are?

    European boards are full of postings that say remote but mean "remote from
    our Paris office". The description is unreliable for this — a benefits
    blurb saying "remote-friendly" is not a remote job — so this reads the
    LOCATION field only. If a concrete place survives after removing
    remote-ish words and your own locations, the job is tied to that place.
    """
    # MERGED with the defaults, not replaced by them.
    #
    # This was "cfg.get(...) or DEFAULT_SCOPES", so once config.json had a
    # remote_scopes key the defaults were ignored entirely - and every later
    # improvement to that list silently did nothing for anyone who had one.
    # Adding "world" to the defaults fixed nothing until this line changed.
    scopes = [s.lower() for s in DEFAULT_SCOPES]
    scopes += [s.lower() for s in (cfg.get("remote_scopes") or []) if s.lower() not in scopes]
    mine = [m.lower() for m in cfg.get("locations", [])]
    loc = (job.get("location") or "").lower()
    if not loc.strip():
        return True  # no location given; nothing to object to

    residue = loc
    for phrase in sorted(scopes + mine, key=len, reverse=True):
        residue = re.sub(r"(?<!\w)" + re.escape(phrase) + r"(?!\w)", " ", residue)

    words = [w for w in re.findall(r"[a-z0-9]+", residue) if w not in _SCOPE_FILLER]
    return not words


INTERN_WORDS = (
    "intern",
    "internship",
    "tirocinio",
    "tirocinante",
    "stage",
    "stagista",
    "praktikum",
    "trainee",
    "apprentice",
    "working student",
    "werkstudent",
    "curricular",
    "curriculare",
    "thesis",
    "tesi",
)


def looks_like_internship(text):
    return any(term_match.has_term(text, w) for w in INTERN_WORDS)


# Boards where every posting is remote by definition.
#
# On these, the location field does NOT say whether the job is remote - it says
# which countries the employer can hire in. "USA", "Europe", "EMEA" are
# restrictions on a remote role, not office addresses. The classifier looked
# for the word "remote" in that field, never found it, and threw the job away
# before the geography rule could decide whether the user was eligible. Nine of
# sixteen typical Remotive rows died that way, including the Europe and EMEA
# ones the user can actually take.
REMOTE_ONLY_SOURCES = frozenset(
    (
        "remotive",
        "remoteok",
        "wwr",
        "weworkremotely",
        "himalayas",
        # jobicy was missing, and it is a remote-only board like the rest. Its
        # postings were being dropped as "neither remote nor in your area" -
        # the identical bug to Remotive's, in a source added after that fix.
        # Found by a test about mathematics, which is the only reason it
        # surfaced at all.
        "jobicy",
    )
)


def classify(job: Job, cfg: Config) -> list[str]:
    """Which track(s) a job belongs to: remote, local, or neither.

    Two independent gates. A job qualifies if it's remote OR it's in a place
    you can physically get to — before this there was one gate and anything
    not remote was thrown away, which made local jobs impossible to find.
    """
    # "remote" is only believed from the title, location or tags. In a free-text
    # description it is usually describing culture, not the job's location
    # ("remote-friendly" on a Paris role). The exception is a posting with no
    # location at all: then the description is the only evidence there is.
    signal = " ".join([job["title"], job["location"], job["tags"]]).lower()
    if not (job.get("location") or "").strip():
        signal += " " + (job["description"] or "").lower()

    # Where a job IS comes from its location field and title — never from the
    # description. Postings routinely list every country a company hires in, so
    # "...offices in Berlin, Paris and Italy" would otherwise make an Amsterdam
    # job look local.
    place = " ".join([job["title"], job["location"], job["tags"]]).lower()

    tracks = []
    # A remote-only board needs no keyword: the board itself is the evidence.
    # Whether the restriction on it is one the user can live with is a separate
    # question, answered by remote_scope_is_open further down.
    from_remote_board = str(job.get("source") or "").lower() in REMOTE_ONLY_SOURCES
    if from_remote_board or any(
        term_match.has_term(signal, t) for t in cfg.get("remote_terms", [])
    ):
        tracks.append("remote")
    if any(term_match.has_term(place, t) for t in cfg.get("locations", [])):
        tracks.append("local")
    return tracks


# Boards excluded by default, merged UNDER config.json like every other
# default list here. config.json is yours and is never shipped over, so a
# board added here reaches you without an edit.
#
# Two kinds. jobleads and the relay aggregators sit behind a paywall or are
# a second hop to the real employer. weworkremotely and remoteok are FETCHED
# DIRECTLY as sources, and are here because both now charge to reach the
# application - so every posting they return costs a request and a dashboard
# row and cannot be acted on.
#
# To put one back: list it in "allow_domains" in config.json. That wins over
# this list. Removing the source from "sources" in config.json also stops the
# fetch, and is the tidier fix if you never want it again.
# Phrases that commit THIS role to an office, as opposed to words that merely
# describe the company. "hybrid", "onsite" and friends are matched against the
# title and location only - the fields where a board states the arrangement -
# because in a description they are almost always culture boilerplate ("we
# operate a hybrid work model", "occasional on-site visits"). Six of forty
# realistic remote postings were being thrown away on that sentence alone.
# These, by contrast, say something about the job and are worth trusting
# wherever they appear.
DEFAULT_ONSITE_REQUIREMENTS = (
    # Unambiguous statements that THIS role needs you at a desk. Deliberately
    # narrow. Earlier drafts had "work from our office", "commute to our
    # office", "in-office attendance" and a bare "days in the office", and
    # remote ads use all of those to say the opposite - "you can work from
    # our office or from home", "no need to commute", "in-office attendance
    # is optional", "zero days in the office". A phrase that needs the rest
    # of the sentence to disambiguate it does not belong here.
    "days a week in the office",
    "days per week in the office",
    "in the office 2 days",
    "in the office 3 days",
    "in the office 4 days",
    "in the office 5 days",
    "must relocate",
    "required to relocate",
    "requires relocation",
    "must be based in our office",
    "must be in our office",
)


# NOTE ON THE TWO NEGATION CHECKS. has_term() already refuses a term that is
# negated IMMEDIATELY before it, which is why "No relocation required." was
# never a problem. What it misses is a negator a few words back - "this is
# not an unpaid internship", "you are not required to relocate" - because
# there are words in between. This widens the window, and only for the two
# lists that kill a posting outright (exclude_terms and the onsite phrases),
# where a false positive costs a job rather than a few points. Widening
# has_term itself would change scoring, bonuses and penalties everywhere,
# which is a much larger blast radius for no gain.
#
# A phrase in a negated clause is not an assertion. Remote ads mention
# offices and relocation constantly, usually to say they are not required:
# "No relocation required", "not an unpaid internship". Only the window
# IMMEDIATELY BEFORE the phrase is examined, never the whole sentence -
# "US only, no exceptions" carries a "no" of its own, and reading the
# sentence would excuse the very thing it is confirming.
_NEGATED_BEFORE = re.compile(
    r"(?:(?<!\w)(?:no|not|never|neither|nor|without|zero|non)(?!\w)|n't(?!\w))"
    r"[^.;!?]{0,26}$",
    re.I,
)


def phrase_is_asserted(text, phrase):
    """True if `phrase` appears in `text` as a plain statement, not a denial."""
    low, needle = str(text or "").lower(), str(phrase or "").lower()
    if not needle:
        return False
    at = low.find(needle)
    while at >= 0:
        stop = max(
            low.rfind(".", 0, at),
            low.rfind(";", 0, at),
            low.rfind("!", 0, at),
            low.rfind("?", 0, at),
            low.rfind("\n", 0, at),
        )
        before = text[stop + 1 : at]
        if not _NEGATED_BEFORE.search(before):
            return True  # at least one clean assertion
        at = low.find(needle, at + len(needle))
    return False
