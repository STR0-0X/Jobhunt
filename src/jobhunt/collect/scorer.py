"""Scoring a posting against the user's terms."""

import re
import urllib.error
import urllib.parse
import urllib.request

from jobhunt.collect import geography, term_match
from jobhunt.models import Config, Job

# Words that recur in every advert and mean nothing on their own. Kept
# separate from the scoring lists: this one only filters the gap report.
_GAP_NOISE = frozenset(
    (
        "the",
        "and",
        "for",
        "with",
        "you",
        "our",
        "your",
        "will",
        "are",
        "has",
        "have",
        "this",
        "that",
        "from",
        "role",
        "team",
        "work",
        "working",
        "experience",
        "years",
        "year",
        "job",
        "company",
        "about",
        "all",
        "any",
        "can",
        "who",
        "what",
        "when",
        "how",
        "they",
        "them",
        "their",
        "its",
        "not",
        "but",
        "also",
        "more",
        "most",
        "other",
        "such",
        "than",
        "then",
        "there",
        "these",
        "those",
        "which",
        "while",
        "would",
        "could",
        "should",
        "may",
        "must",
        "new",
        "well",
        "within",
        "across",
        "including",
        "etc",
        "please",
        "apply",
        "candidate",
        "candidates",
        "applicants",
        "position",
        "opportunity",
        "benefits",
        "salary",
        "contract",
        "full",
        "time",
        "part",
        "remote",
        "office",
        "hybrid",
        "per",
        "via",
        "using",
        "use",
        "based",
        "strong",
        "good",
        "great",
        "excellent",
        "ability",
        "able",
        "skills",
        "knowledge",
        "understanding",
        "environment",
        "business",
        "client",
        "clients",
        "customer",
        "customers",
        "service",
        "support",
        "manage",
        "management",
        "ensure",
        "help",
        "join",
        "looking",
        "like",
        "make",
        "need",
        "needs",
        "offer",
        "provide",
        "require",
        "required",
        "requires",
        "responsibilities",
        "requirements",
        "qualifications",
        "preferred",
        "plus",
        "nice",
        "day",
        "days",
        "week",
        "month",
        "months",
        "sede",
        "azienda",
        "ruolo",
        "attivita",
        "gestione",
        "offriamo",
        "ricerca",
        "ricerchiamo",
        "candidato",
        "candidati",
        "profilo",
        "inserimento",
        "contratto",
        "orario",
        "sarai",
        "nostro",
        "nostra",
        "delle",
        "degli",
        "della",
        "dello",
        "alla",
        "allo",
        "con",
        "per",
        "una",
        "uno",
        "che",
        "non",
        "come",
        "sono",
        "anche",
        "oppure",
        "presso",
        "delle",
    )
)


DEFAULT_SOURCES = ("remotive", "himalayas", "jobicy", "arbeitnow")


DEFAULT_EXCLUDE_DOMAINS = (
    "jobleads.com",
    "jobrapido.com",
    "whatjobs.com",
    "jobsora.com",
    "joblift.com",
    "jobomas.com",
    "trabajo.org",
    "learn4good.com",
    "weworkremotely.com",
    "remoteok.com",
    "remoteok.io",
)


# Which host a fetched source belongs to, so an excluded board is not even
# requested. Without this the exclusion only filtered the rows AFTER paying
# for them.
SOURCE_DOMAINS = {
    "remoteok": "remoteok.com",
    "wwr": "weworkremotely.com",
    "weworkremotely": "weworkremotely.com",
    "remotive": "remotive.com",
    "himalayas": "himalayas.app",
    "arbeitnow": "arbeitnow.com",
    "jooble": "jooble.org",
    "adzuna": "adzuna.com",
}


def excluded_domains(cfg):
    """The block list: defaults plus yours, minus anything you allow back."""
    out = [d.lower().strip() for d in DEFAULT_EXCLUDE_DOMAINS]
    for d in cfg.get("exclude_domains") or []:
        d = str(d).lower().strip()
        if d and d not in out:
            out.append(d)
    allowed = {str(d).lower().strip() for d in (cfg.get("allow_domains") or [])}
    return [d for d in out if d and d not in allowed]


def source_excluded(name, cfg):
    """Is this feed one of the blocked boards?"""
    dom = SOURCE_DOMAINS.get(str(name).lower().split("/")[0], "")
    if not dom:
        return ""
    return dom if dom in excluded_domains(cfg) else ""


def blocked_domain(job, cfg):
    """The blocked board this posting came from, or "".

    Checked three ways, because only one of them is reliable per source: the
    link's own host, the aggregator's "source" tag, and the company field,
    which some relays fill with their own name.
    """
    patterns = excluded_domains(cfg)
    if not patterns:
        return ""
    host = ""
    try:
        host = (urllib.parse.urlparse(job.get("url") or "").netloc or "").lower()
    except Exception:
        host = ""
    host = host[4:] if host.startswith("www.") else host
    tags = (job.get("tags") or "").lower()
    company = (job.get("company") or "").lower()
    for d in patterns:
        bare = d[:-4] if d.endswith(".com") else d
        # The host must END with the blocked domain, so "notjobleads.com" is
        # not caught by "jobleads.com" and a subdomain still is.
        if host and (host == d or host.endswith("." + d)):
            return d
        # Tags and company carry a board NAME, not a URL, so match the name.
        for field in (tags, company):
            if re.search(r"(?<![\w.])" + re.escape(bare) + r"(?![\w])", field):
                return d
    return ""


def score_job(job: Job, cfg: Config) -> tuple[int, str, str]:
    """Cheap keyword scoring. No model, no cost. Tune the weights in config.json.

    Returns (score, reasons, track). Track is "remote", "local", "remote+local"
    or "" and is what the dashboard tabs filter on.
    """
    parts = [job["title"], job["company"], job["tags"], job["location"], job["description"]]
    raw = " ".join(parts)  # original case, for acronym evidence
    haystack = raw.lower()
    raw_title = job["title"]
    title = raw_title.lower()
    guards = term_match.guard_map(cfg)
    reasons = []

    for term in cfg.get("exclude_terms", []):
        # "relocation required" is in the default exclude list, and a remote
        # posting saying "No relocation required." was being thrown out by
        # the very sentence that made it suitable. Same for "not an unpaid
        # internship". A denial is not an assertion.
        if term_match.has_term(haystack, term) and geography.phrase_is_asserted(haystack, term):
            return -100, f"excluded: {term}", ""
    for comp in cfg.get("exclude_companies", []):
        if comp.lower() in job["company"].lower():
            return -100, f"excluded company: {comp}", ""

    # Boards you cannot apply through without paying them. Jooble is an
    # aggregator: it indexes other boards and relays whatever they list, so a
    # subscription wall arrives on the dashboard looking like any other job,
    # and the first you know of it is the paywall. Its API hands back a
    # "source" field naming the board it came from, which is stored in tags,
    # so there is something to filter on even though the link itself is a
    # masked it.jooble.org/away/ redirect.
    blocked = blocked_domain(job, cfg)
    if blocked:
        return -100, f"excluded board: {blocked}", ""

    tracks = geography.classify(job, cfg)
    gated = cfg.get("remote_terms") or cfg.get("locations")
    if gated and not tracks:
        return -50, "neither remote nor in your area", ""

    # Terms that disqualify a remote job but are fine (or expected) locally.
    # Matched on the title and location only. A description saying "we
    # operate a hybrid work model" is describing the company; the board
    # states the actual arrangement in the title or the location field, which
    # is the same reasoning remote_scope_is_open already uses.
    if tracks == ["remote"]:
        arrangement = (raw_title + " " + job["location"]).lower()
        for term in cfg.get("exclude_remote_only", []):
            if term_match.has_term(arrangement, term):
                return -100, f"excluded from remote: {term}", ""
        # ...and a handful of phrases that do commit this role to a desk,
        # wherever in the posting they turn up. Defaults merged with config,
        # so the built-ins reach you without editing anything.
        for phrase in list(geography.DEFAULT_ONSITE_REQUIREMENTS) + list(
            cfg.get("onsite_requirements") or []
        ):
            if term_match.has_term(haystack, phrase) and geography.phrase_is_asserted(
                haystack, phrase
            ):
                return -100, f"excluded from remote: {phrase}", ""
        if cfg.get("remote_requires_open_scope", True) and not geography.remote_scope_is_open(
            job, cfg
        ):
            return -100, f"remote but tied to: {job['location'][:40]}", ""
        # The field can say "Remote, International" while the posting says
        # "LOCATION: Remote (United States, United Kingdom, Canada,
        # Australia, and India)". The explicit statement about this job
        # wins over a generic word in a field.
        if cfg.get("remote_requires_open_scope", True):
            limit = geography.title_location_limit(job, cfg)
            if limit:
                return (-100, f"remote but tied to: {limit[:48]} (stated in the title)", "")
            limit = geography.description_location_limit(job, cfg) or geography.eligibility_limit(
                job, cfg
            )
            if limit:
                return (-100, f"remote but tied to: {limit[:48]} (stated in the description)", "")

    track = "+".join(tracks)

    # Relevance is what QUALIFIES a job: skills, domains, role titles.
    relevance = 0
    # Defaults first, your config on top: a weight you set wins, and a term
    # you have never heard of still works without editing anything.
    terms = dict(term_match.DEFAULT_SCORE_TERMS)
    terms.update(cfg.get("score_terms") or {})
    for term, weight in terms.items():
        if term.startswith("_"):
            continue  # section marker, not a search term
        if term_match.has_guarded_term(haystack, raw, term, guards):
            relevance += int(weight)
            reasons.append(f"{term} +{weight}")
        if term_match.has_guarded_term(title, raw_title, term, guards):  # title counts double
            relevance += int(weight)

    # A job must be relevant on its own merits. Being nearby, or in English,
    # is a tiebreaker between relevant jobs — never a reason to surface one.
    # Without this a cleaning job in Northport outranks a remote ML role.
    floor = int(cfg.get("min_relevance", 0))
    if floor and relevance < floor:
        near = " (near you)" if "local" in tracks else ""
        return -40, f"nothing relevant{near}: scored {relevance} on skills", ""

    # Bonus terms adjust the ranking once a job has earned its place.
    bonus = 10 if tracks else 0
    if tracks:
        reasons.append(track)
    for term, weight in cfg.get("bonus_terms", {}).items():
        if term.startswith("_"):
            continue
        if term_match.has_guarded_term(haystack, raw, term, guards):
            bonus += int(weight)

    # Penalties demote; they never delete. A senior role you could half-do is
    # worth seeing at the bottom of the list, not worth losing — so the result
    # is floored at min_score once the job has cleared the relevance gate.
    # An internship cannot be a senior role. Words like "senior", "lead" and
    # "manager" turn up in these ads describing the people you would work
    # with or report to, so penalising them buries exactly the postings you
    # most need.
    penalty = 0
    exempt = cfg.get("penalty_exempt_internships", True) and geography.looks_like_internship(
        haystack
    )
    for term, weight in (cfg.get("penalty_terms", {}) if not exempt else {}).items():
        if term.startswith("_"):
            continue
        # "title:staff" matches only the job title. Words like staff, lead and
        # manager appear harmlessly in descriptions ("our staff", "lead
        # generation"), so matching them anywhere punishes the wrong jobs.
        if term.startswith("title:"):
            hit, label = term_match.has_term(title, term[6:]), term[6:]
        else:
            hit, label = term_match.has_term(haystack, term), term
        if hit:
            penalty += abs(int(weight))
            reasons.append(f"{label} -{abs(int(weight))}")

    if exempt:
        reasons.append("internship: seniority ignored")
    total = relevance + bonus - penalty
    if penalty:
        total = max(total, int(cfg.get("min_score", 0)))

    return total, "; ".join(reasons[:9]), track
