import base64
import json
import os
import re
import time
from pathlib import Path

from jobhunt import paths
from jobhunt.apply import autofill, submit_queue

# The browser extension: the folder you load in Chrome or Brave.
EXTENSION_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "extension")


_FACTS = {"mtime": None, "facts": None, "fields": None}


def from_extension(headers):
    """True for a request the extension made. Browsers name the page that
    sent a request in its Origin header; the extension's own requests carry
    chrome-extension://... (Brave uses the same scheme). A request with no
    Origin comes from a program on this computer, not from a web page."""
    origin = headers.get("Origin") or ""
    return origin == "" or origin.startswith("chrome-extension://")


def _facts():
    """facts.md, read again only when it changes."""
    path = paths.FACTS_PATH
    mtime = os.path.getmtime(path) if os.path.exists(path) else None
    if _FACTS["mtime"] != mtime or _FACTS["facts"] is None:
        raw = Path(path).read_text(encoding="utf-8") if mtime else ""
        _FACTS.update(
            mtime=mtime, facts=autofill.load_facts(), fields=submit_queue.load_ats_fields(raw)
        )
    return _FACTS["facts"], _FACTS["fields"]


def job_by_uid(uid):
    conn = submit_queue.db()
    try:
        row = conn.execute("SELECT * FROM jobs WHERE uid=?", (uid,)).fetchone()
    finally:
        conn.close()
    return row


def queue():
    """The jobs to apply to, in the queue's order, with the address of
    each one's application form."""
    out = []
    for job in submit_queue.queue_jobs():
        out.append(
            {
                "uid": job["uid"],
                "title": job["title"],
                "company": job["company"],
                "url": autofill.form_url(job["url"]),
            }
        )
    return out


# Upload boxes are decided here, not in autofill.py, so the extension works
# the same whichever copy of autofill.py is in the folder.
_RESUME_FILE = re.compile(
    r"resume|résumé|\bcv\b|curriculum|lebenslauf|_systemfield_resume", re.IGNORECASE
)


_PHOTO_FILE = re.compile(
    r"photo|picture|\bimage\b|head ?shot|avatar|portrait|selfie|\bfoto\b|"
    r"fotografia|immagine|\bbild\b|lichtbild",
    re.IGNORECASE,
)


_COVER_FILE = re.compile(r"cover|motivation|anschreiben|lettera", re.IGNORECASE)


_IMAGE_TYPES = (".jpg", ".jpeg", ".png", ".gif", ".webp", ".heic")


def _meta(f):
    return " ".join([f.get("label") or "", f.get("name") or "", f.get("id") or ""])


def _is_photo(f):
    """A box for a picture of you: by its words, or by taking only images."""
    meta = _meta(f)
    if _RESUME_FILE.search(meta) or _COVER_FILE.search(meta):
        return False
    accept = [a.strip().lower() for a in (f.get("accept") or "").split(",") if a.strip()]
    if accept and all(a.startswith("image/") or a in _IMAGE_TYPES for a in accept):
        return True
    return bool(_PHOTO_FILE.search(meta))


def _named(f):
    meta = _meta(f)
    return bool(_RESUME_FILE.search(meta) or _COVER_FILE.search(meta) or _is_photo(f))


def _upload(f, fields, ctx):
    """What goes in one upload box: ("cv"|"letter", path) or None."""
    if _is_photo(f):
        return None  # never the CV
    if _COVER_FILE.search(_meta(f)):
        return ("letter", ctx["letter_pdf"]) if ctx.get("letter_pdf") else None
    if _RESUME_FILE.search(_meta(f)):
        return ("cv", ctx["cv"]) if ctx.get("cv") else None
    # A nameless box gets the CV only when no box on the page asks for a
    # resume by name.
    named_cv = any(g.get("type") == "file" and _RESUME_FILE.search(_meta(g)) for g in fields)
    return ("cv", ctx["cv"]) if ctx.get("cv") and not named_cv else None


def _github(f, ats):
    """Your GitHub link, in any box that asks for it, required or not (you
    asked for that in December 2026; LinkedIn still goes in only where the
    form requires it)."""
    url = ((ats or {}).get("github_url") or "").strip()
    if not url or url.upper().startswith("TODO") or f.get("value") or f.get("tag") == "select":
        return None
    meta = " ".join([f.get("label") or "", f.get("name") or "", f.get("id") or ""])
    return url if re.search(r"github", meta, re.IGNORECASE) else None


_START_Q = re.compile(
    r"start(?:ing)? ?date|date available|available (?:from|to start|date)|availability date|"
    r"earliest (?:start|possible|date)|when (?:can|could) you start|data di inizio|"
    r"eintrittsdatum|verfügbar ab|startdatum",
    re.IGNORECASE,
)


_MONTHS = (
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)


def _start_date(f, today=None):
    """Tomorrow, in any box asking when you can start (you asked for that in
    December 2026), written the way the box asks: its placeholder
    ("mm/dd/yyyy"), a date box's own format, or else "8 December 2026",
    which no one can read the wrong way round."""
    import datetime

    if (
        f.get("value")
        or f.get("tag") not in ("input", "textarea")
        or f.get("type") not in ("text", "date", "textarea", "input", "")
    ):
        return None
    if not _START_Q.search(_meta(f)):
        return None
    d = (today or datetime.date.today()) + datetime.timedelta(days=1)
    return _fmt_date(d, f)


def _fmt_date(d, f):
    """A date the way the box asks for it."""
    if f.get("type") == "date":
        return d.isoformat()
    m = re.fullmatch(
        r"\s*([dmy]{1,4})([./ -])([dmy]{1,4})\2([dmy]{1,4})\s*",
        (f.get("placeholder") or "").lower(),
    )
    if m and sorted(p[0] for p in (m[1], m[3], m[4])) == ["d", "m", "y"]:
        parts = {"d": d.day, "m": d.month, "y": d.year}
        out = []
        for p in (m[1], m[3], m[4]):
            n = parts[p[0]]
            out.append(str(n % 100 if p == "yy" else n).zfill(len(p) if p != "yyyy" else 4))
        return m[2].join(out)
    return f"{d.day} {_MONTHS[d.month - 1]} {d.year}"


# ---------------------------------------------------------------- sections
# HiBob-style forms: "Languages", "Education", "Experience", each with an
# Add button that opens a small form per entry. The entries come from
# facts.md, the same sections the letters use; nothing is added to them.


def _facts_text():
    path = Path(paths.FACTS_PATH)
    return path.read_text(encoding="utf-8") if path.exists() else ""


def _section_kind(words):
    low = (words or "").lower()
    if re.search(r"volunteer|association|membership|qualification|licen|certif|reference", low):
        return None
    if re.search(r"language", low):
        return "languages"
    if re.search(r"education|academic|school", low):
        return "education"
    if re.search(r"experience|employment|work history", low):
        return "experience"
    return None


def _when(text):
    """'30/11/2023', '01/2023', '2023' -> a date; 'current' -> 'current'."""
    import datetime

    text = (text or "").strip()
    if re.fullmatch(r"(?i)current|present|now|ongoing|today", text):
        return "current"
    m = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", text)
    if m:
        return datetime.date(int(m[3]), int(m[2]), int(m[1]))
    m = re.fullmatch(r"(\d{1,2})/(\d{4})", text)
    if m:
        return datetime.date(int(m[2]), int(m[1]), 1)
    m = re.fullmatch(r"(\d{4})", text)
    return datetime.date(int(m[1]), 1, 1) if m else None


_DEGREE = re.compile(
    r"^((?:B|M)\.?\s?(?:Sc|A|Eng|S)\.?|Ph\.?D\.?|MBA|Bachelor(?:'s)?(?: of \w+)?|"
    r"Master(?:'s)?(?: of \w+)?|Laurea(?: magistrale)?)\s+(.*)$",
    re.IGNORECASE,
)


def entries(words):
    """(kind, [entry, ...]) for the section a form names, or (None, [])."""
    kind = _section_kind(words)
    if not kind:
        return None, []
    text = submit_queue._COMMENT_RE.sub(" ", _facts_text())
    body = submit_queue.read_section(text, kind)
    out = []
    if kind == "languages":
        for line in body.splitlines():
            m = re.match(r"\s*-\s*([^—–:-]+?)\s*[—–:-]\s*(.+)$", line)
            if not m or "TODO" in line:
                continue
            level = m[2].strip()
            cefr = re.search(r"\b([ABC][12])\b", level)
            if re.search(r"(?i)mother tongue|native|first language", level):
                level = "Native"
            elif cefr:
                level = cefr[1]
            out.append({"language": m[1].strip(), "level": level})
        return kind, out
    # education and experience: "### title — place (start – end, where)" and bullets
    blocks = re.split(r"(?m)^(?=###\s)", body)
    for block in blocks:
        head = block.strip().splitlines()[0] if block.strip() else ""
        m = submit_queue.ROLE_RE.match(head.strip())
        if not m:
            continue
        meta = (m.group("meta") or "").strip()
        dates, _, location = meta.partition(",")
        start, end = dates, ""
        for dash in ("–", "—", " - "):
            if dash in dates:
                start, _, end = dates.partition(dash)
                break
        bullets = []
        for line in block.splitlines()[1:]:
            line = line.strip()
            if (
                not line.startswith("- ")
                or "TODO" in line
                or re.match(r"-\s*tools\s*:", line, re.IGNORECASE)
            ):
                continue
            bullets.append(line[2:].strip())
        e = {
            "start": _when(start),
            "end": _when(end),
            "location": location.strip(),
            "summary": "\n".join(bullets),
        }
        if kind == "experience":
            e.update(title=m.group("title").strip(), company=m.group("company").strip())
        else:
            title = m.group("title").strip()
            d = _DEGREE.match(title)
            e.update(
                school=m.group("company").strip(),
                degree=d[1].strip() if d else title,
                field=d[2].strip() if d else "",
            )
        out.append(e)
    return kind, out


def _entry_value(f, kind, e):
    """What one box of an Add form gets from entry e: ("text"|"check", value) or None."""
    low = _meta(f).lower()
    if f.get("type") == "checkbox":
        return (
            ("check", True)
            if re.search(r"current|present", low) and e.get("end") == "current"
            else None
        )
    if kind == "languages":
        if re.search(r"proficien|level|fluency", low):
            return ("text", e["level"])
        if re.search(r"language", low):
            return ("text", e["language"])
        return None
    for rx, key in ((r"start|from", "start"), (r"\bend\b|until|\bto\b|graduat|finish", "end")):
        if re.search(rx, low):
            d = e.get(key)
            if d == "current":
                return ("skip", None)  # the "current" box says it
            return ("text", _fmt_date(d, f)) if d else None
    rules = (
        (r"school|university|institution|college", "school"),
        (r"field|major|discipline|study", "field"),
        (r"degree|qualification", "degree"),
        (r"title|position|role", "title"),
        (r"company|employer|organi[sz]ation", "company"),
        (r"summary|description|responsibilit|achievement|details", "summary"),
        (r"location|city|where", "location"),
    )
    for rx, key in rules:
        if re.search(rx, low) and e.get(key):
            return ("text", e[key])
    return None


# ---------------------------------------------------------------- skills and salary


def _skills(job, limit=12):
    """Your skills from facts.md, the ones the posting names first."""
    body = submit_queue._COMMENT_RE.sub(" ", submit_queue.read_section(_facts_text(), "skills"))
    have = []
    for line in body.splitlines():
        line = line.strip()
        if line.startswith("- ") and "TODO" not in line:
            have.append(line[2:].strip())
    posting = " ".join(
        [(job or {}).get("title") or "", (job or {}).get("description") or ""]
    ).lower()
    named = [
        s for s in have if re.search(r"(?<![\w+#])" + re.escape(s.lower()) + r"(?![\w+#])", posting)
    ]
    return (named + [s for s in have if s not in named])[:limit]


_CURRENCY = {"$": "USD", "€": "EUR", "£": "GBP", "₹": "INR", "CHF": "CHF"}


def _salary(f, job, ats, answered):
    """The salary box: the posting's lowest figure, else the figure you gave
    for postings that name none (salary_if_unposted in facts.md, Dec 2026).
    A number box gets digits only. The currency list beside it gets the
    posting's currency, else your."""
    low = _meta(f).lower()
    fallback = ((ats or {}).get("salary_if_unposted") or "").strip()
    fb_amount = re.sub(r"[^\d]", "", fallback.split()[0]) if fallback else ""
    fb_cur = (re.search(r"\b([A-Z]{3})\b", fallback) or [None, ""])[1] if fallback else ""
    posted = autofill.posted_salary(job) if hasattr(autofill, "posted_salary") else None
    if re.search(r"currency", low):
        if posted:
            return _CURRENCY.get(posted[1].strip(), posted[1].strip()) or None
        return fb_cur or None
    if not re.search(
        r"salary|compensation|pay (?:expectation|requirement)|expected pay|desired pay", low
    ):
        return answered
    number = f.get("type") in ("number", "tel") or f.get("role") == "spinbutton"
    value = answered
    if not value and fb_amount and not posted:
        value = fb_amount if number else f"{int(fb_amount):,} {fb_cur}".strip()
    if value and number:
        value = re.sub(r"[^\d]", "", value.split(".")[0]) or None
    return value


# ---------------------------------------------------------------- questions
# A question is not a profile box. autofill's keyword rules answer short
# boxes ("School", "Location"); on a question they matched by accident:
# "How did you perform in mathematics at high school?" got the university's
# name, "...new and interesting locations... are you willing?" got the home
# city, and "how many companies have you worked for?" got "No"
# from the former-employee rule. On a question only answers that are about
# that question are kept: your drafted answers, the permit, salary,
# certificate and tool answers, and the few below.

_ASKS_WHAT = re.compile(
    r"\bhow (?:many|much|long|often)\b|^\W*(?:how did|how do|how would|which|what|"
    r"when|where|why|who|please (?:describe|share|indicate|list|explain|"
    r"tell|provide))\b",
    re.IGNORECASE,
)


_DEGREE_RESULT = re.compile(
    r"(?:degree|university|undergraduate|bachelor)\W.*?\b(?:result|grade|gpa|"
    r"classification|score)|\bgpa\b|grade point",
    re.IGNORECASE,
)


_WHICH_COUNTRY = re.compile(
    r"\b(?:which|what) country\b.*\b(?:live|reside|work|based|located)\b|"
    r"\bcountry of (?:residence|residency)\b",
    re.IGNORECASE,
)


# Profile answers that are asked as questions on purpose: kept when the
# question is the one they answer ("How did you hear about this job?").
_ASKED_AS_QUESTION = {
    "how_did_you_hear": r"how did you (?:hear|find|learn)|where did you (?:hear|find|see)|referr|\bsource\b",
    "notice_period": r"notice period",
    "earliest_start_date": r"start date|available to start|earliest start",
    "willing_to_relocate": r"relocat",
    "years_experience": r"years of (?:professional |relevant )?experience",
    "email": r"e-?mail",
    "linkedin_url": r"linkedin",
    "github_url": r"github",
    "portfolio_url": r"website|portfolio",
}


# ---------------------------------------------------------------- your standing answers
# What you told us to answer, every time (December 2026):
#   gender                      -> prefer not to say
#   nationality                 -> facts.md
#   race / ethnicity            -> facts.md, else the list's "prefer not to say"
#   "have you worked for us?"   -> No, always
#   website / portfolio         -> your GitHub
#   years of experience         -> facts.md
#   how many companies          -> facts.md
#   willing to travel / meet    -> facts.md (willing_to_travel)
#   the high-school "evidence"  -> your score, "88 out of 100"

_DECLINE_RE = re.compile(
    r"prefer not|decline|do(?:n'?t|n’t| not) wish|rather not|"
    r"not to (?:say|disclose|answer|identify)|choose not",
    re.IGNORECASE,
)


_GENDER_Q = re.compile(r"\bgender\b|\bsex\b", re.IGNORECASE)


_NATIONALITY_Q = re.compile(r"\bnationalit|\bcitizenship\b", re.IGNORECASE)


_RACE_Q = re.compile(r"\brace\b|\bethnic", re.IGNORECASE)


_WEBSITE_Q = re.compile(r"\bwebsite\b|\bportfolio\b|personal (?:site|url|page|web)", re.IGNORECASE)


_WORKED_Q = re.compile(
    r"current or former|former or current|previously (?:been )?(?:employed|worked)|"
    r"ever (?:been )?(?:employed|worked)|(?:have|did) you (?:ever )?(?:work(?:ed)?|been "
    r"employed) (?:for|at|with|by)|are you (?:a )?(?:current|former) \w* ?employee",
    re.IGNORECASE,
)


_COMPANIES_Q = re.compile(
    r"how many (?:different )?(?:companies|employers|organi[sz]ations|firms)\b", re.IGNORECASE
)


_TRAVEL_Q = re.compile(
    r"\btravel\w*\b|\bin[- ]person\b|\bon[- ]?site\b|\boffsites?\b|company (?:events|meetups)",
    re.IGNORECASE,
)


_WILLING = re.compile(
    r"\b(?:willing|able|commit\w*|open to|happy to|available to|comfortable)\b", re.IGNORECASE
)


_YES_NO_Q = re.compile(
    r"^\W*(?:are|do|did|have|has|is|was|were|will|would|can|could)\b", re.IGNORECASE
)


_YEARS_Q = re.compile(r"years of (?:\w+ ){0,2}experience|how many years", re.IGNORECASE)


# "...years of experience with Python": a tool's years, not your total.
_TOOL_YEARS = re.compile(
    r"experience\s+(?:with|using|in|of)\s+(?!total\b|overall\b|the industry\b|industry\b|"
    r"the (?:tech|it|software)\b|tech\b|it\b|software\b|professional|work\b|the workforce)",
    re.IGNORECASE,
)


# A list of countries where the question asks for a nationality.
_COUNTRY_OF = {
    "american": "United States",
    "argentine": "Argentina",
    "australian": "Australia",
    "austrian": "Austria",
    "belgian": "Belgium",
    "brazilian": "Brazil",
    "british": "United Kingdom",
    "canadian": "Canada",
    "chinese": "China",
    "colombian": "Colombia",
    "croatian": "Croatia",
    "czech": "Czechia",
    "danish": "Denmark",
    "dutch": "Netherlands",
    "egyptian": "Egypt",
    "filipino": "Philippines",
    "finnish": "Finland",
    "french": "France",
    "german": "Germany",
    "greek": "Greece",
    "hungarian": "Hungary",
    "indian": "India",
    "indonesian": "Indonesia",
    "iranian": "Iran",
    "irish": "Ireland",
    "italian": "Italy",
    "japanese": "Japan",
    "jordanian": "Jordan",
    "kenyan": "Kenya",
    "korean": "South Korea",
    "lebanese": "Lebanon",
    "mexican": "Mexico",
    "moroccan": "Morocco",
    "nigerian": "Nigeria",
    "norwegian": "Norway",
    "pakistani": "Pakistan",
    "polish": "Poland",
    "portuguese": "Portugal",
    "romanian": "Romania",
    "russian": "Russia",
    "serbian": "Serbia",
    "spanish": "Spain",
    "swedish": "Sweden",
    "swiss": "Switzerland",
    "syrian": "Syria",
    "tunisian": "Tunisia",
    "turkish": "Turkey",
    "ukrainian": "Ukraine",
    "vietnamese": "Vietnam",
}


_ADULT_Q = re.compile(
    r"\b(?:over|at least|older than|above|under|younger than)\s+(?:the age of\s+)?18\b|"
    r"\b18 (?:years )?(?:of age|or older|or over|years old|\+)|legal (?:working )?age|"
    r"age of majority|\bminor\b",
    re.IGNORECASE,
)


def _standing(f, ats, job_company=""):
    """Your standing answer for this box: {"value", and maybe "decline",
    "years", "alts"} or None."""
    ats = ats or {}
    label = f.get("label") or ""
    meta = _meta(f)
    if re.search(r"rationale|evidence|justify", label, re.IGNORECASE) and re.search(
        r"(?:high|secondary) school", label, re.IGNORECASE
    ):
        m = re.fullmatch(r"\s*([\d.]+)\s*/\s*([\d.]+)\s*", ats.get("high_school_score") or "")
        return {"value": f"{m[1]} out of {m[2]}"} if m else None
    if _GENDER_Q.search(label) and not re.search(
        r"pronoun|relative|partner|spouse|team|role", label, re.IGNORECASE
    ):
        return {"value": "Prefer not to say", "decline": True}
    if _NATIONALITY_Q.search(label) and not _YES_NO_Q.search(label) and ats.get("nationality"):
        nat = ats["nationality"]
        country = _COUNTRY_OF.get(nat.lower())
        return {"value": nat, "alts": [nat] + ([country] if country else [])}
    if (
        _RACE_Q.search(label)
        and not re.search(r"hispanic|latin", label, re.IGNORECASE)
        and not _YES_NO_Q.search(label)
        and ats.get("ethnicity")
    ):
        eth = ats["ethnicity"]
        alts = [eth] + (
            ["Middle East", "MENA", "North Africa"]
            if re.search(r"middle east", eth, re.IGNORECASE)
            else []
        )
        # A list with no such option: the one that declines to say (Dec 2026).
        return {"value": eth, "alts": alts, "fallback": "decline"}
    if _ADULT_Q.search(label) and _YES_NO_Q.search(label):
        return {
            "value": "No"
            if re.search(r"under 18|younger than 18|\bminor\b", label, re.IGNORECASE)
            else "Yes"
        }
    # "...meet in person 2-4 times a year... Are you willing and able to commit
    # to this?": your answer (yes, Dec 2026). Relocating is a different question.
    if (
        _TRAVEL_Q.search(label)
        and _WILLING.search(label)
        and not _ASKS_WHAT.search(label)
        and not re.search(r"relocat", label, re.IGNORECASE)
        and (ats.get("willing_to_travel") or "").strip() in ("Yes", "No")
    ):
        return {"value": ats["willing_to_travel"].strip()}
    # "...how many companies have you worked for?": your count (3, Dec 2026).
    if _COMPANIES_Q.search(label):
        try:
            n = float(ats.get("companies_worked_for") or "")
        except ValueError:
            return None
        return {"value": f"{n:g}", "years": n}  # a number: same list matching as years
    if (
        _WORKED_Q.search(label)
        and not _ASKS_WHAT.search(label)
        and not re.search(r"relative|family|friend|know anyone|referr", label, re.IGNORECASE)
    ):
        # Except a company listed under experience in facts.md: there "No"
        # would be untrue, so that one stays your.
        roles = submit_queue.load_roles(submit_queue._COMMENT_RE.sub(" ", _facts_text()))
        words = {w for r in roles for w in re.findall(r"[a-z]{4,}", r["company"].lower())} - {
            "university",
            "science",
            "technology",
            "software",
            "development",
            "institute",
            "limited",
        }
        if words & set(re.findall(r"[a-z]{4,}", (job_company or "").lower() + " " + label.lower())):
            return None
        return {"value": "No"}
    if (
        _WEBSITE_Q.search(meta)
        and not _is_question(f)
        and ats.get("github_url")
        and not ats["github_url"].upper().startswith("TODO")
    ):
        return {"value": ats["github_url"]}
    if _YEARS_Q.search(label) and not _TOOL_YEARS.search(label):
        try:
            years = float(ats.get("years_experience") or "")
        except ValueError:
            return None
        return {"value": f"{years:g}", "years": years}
    return None


def _years_option(options, years):
    """The option whose range holds your years: "1-2 years", "Less than 2", "3+"."""
    for o in options:
        t = o.lower().replace(",", ".")
        m = re.search(r"(\d+(?:\.\d+)?)\s*(?:-|–|to)\s*(\d+(?:\.\d+)?)", t)
        if m:
            if float(m[1]) <= years <= float(m[2]):
                return o
            continue
        m = re.search(r"(?:less than|under|fewer than|below|<)\s*(\d+(?:\.\d+)?)", t)
        if m:
            if years < float(m[1]):
                return o
            continue
        m = re.search(
            r"(\d+(?:\.\d+)?)\s*\+|(?:more than|over|at least|above)\s*(\d+(?:\.\d+)?)", t
        )
        if m:
            if years >= float(m[1] or m[2]):
                return o
            continue
        m = re.search(r"\b(\d+(?:\.\d+)?)\b", t)
        if m and float(m[1]) == int(years):
            return o
    return None


def _standing_option(options, st):
    """The native dropdown option for a standing answer."""
    if st.get("decline"):
        return next((o for o in options if _DECLINE_RE.search(o)), None)
    if st.get("years") is not None:
        return _years_option(options, st["years"])
    for alt in st.get("alts") or []:
        b = re.sub(r"\W", "", alt.lower())
        hit = next((o for o in options if b and b in re.sub(r"\W", "", o.lower())), None)
        if hit:
            return hit
    got = autofill.best_option(options, st["value"])
    if not got and st.get("fallback") == "decline":
        got = next((o for o in options if _DECLINE_RE.search(o)), None)
    return got


def _is_question(f):
    label = (f.get("label") or "").strip().rstrip("*").strip()
    return len(label) > 40 or "?" in label


_SCHOOL_PERF = re.compile(
    r"\bperform\w*\b.*\b(?:high|secondary) school\b|\b(?:high|secondary) school\b.*"
    r"\b(?:perform\w*|rank\w*|percentile|standing)\b",
    re.IGNORECASE,
)


def _own_answer(f, ats):
    """Questions facts.md answers directly."""
    label = f.get("label") or ""
    # "How did you perform in mathematics at high school?" (Keystone asks it
    # for maths and for your native language): your own answer, top 10% from
    # 88/100, Dec 2026. The box asking for the evidence stays your.
    if (
        _SCHOOL_PERF.search(label)
        and f.get("tag") != "textarea"
        and not re.search(r"rationale|evidence|explain|justify|why", label, re.IGNORECASE)
    ):
        return (ats or {}).get("high_school_performance") or None
    if _WHICH_COUNTRY.search(label) and (ats or {}).get("country"):
        return ats["country"]
    if _DEGREE_RESULT.search(label) and re.search(
        r"bachelor|undergrad|first degree|university degree", label, re.IGNORECASE
    ):
        return (ats or {}).get("undergraduate_gpa") or None
    return None


def _kept(f, ctx, value, ats=None):
    """value, if it may answer this box; None where it came from a keyword
    that happened to be in a question."""
    if value is None or not _is_question(f):
        return value
    label = (f.get("label") or "").strip().rstrip("*").strip()
    allowed = set()
    for name, args in (
        ("answer_for", (f.get("label") or "", ctx.get("answers") or [])),
        ("fact_answer", (f, ctx)),
        ("tool_answer", (f.get("label") or "", ctx)),
    ):
        fn = getattr(autofill, name, None)
        if fn:
            try:
                allowed.add(fn(*args))
            except Exception:
                pass
    for key, rx in _ASKED_AS_QUESTION.items():
        if (ats or {}).get(key) and re.search(rx, label, re.IGNORECASE):
            allowed.add(ats[key])
    allowed.discard(None)
    if value not in allowed:
        return None
    if value in ("Yes", "No") and _ASKS_WHAT.search(label):
        return None  # a yes/no for "how many...?" is no answer
    return value


def _name_uploads(fields):
    """Upload boxes, named by the words around them when their label says
    nothing ("Upload a photo" sits in the box, not in a label). Without that
    a photo box that came before the resume box got the CV.

    Returns the fields and the keys of uploads that still can't be told
    apart: two or more nameless ones are left for you, never guessed."""
    out = []
    for f in fields:
        f = dict(f)
        if f.get("type") == "file" and not _named(f) and f.get("context"):
            f["label"] = ((f.get("label") or "") + " " + f["context"]).strip()
        out.append(f)
    nameless = [f.get("key") for f in out if f.get("type") == "file" and not _named(f)]
    return out, set(nameless) if len(nameless) > 1 else set()


def plan_fields(uid, fields, entry=None):
    """For each field the extension found, what to do with it:

        {"key", "action": "text"|"select"|"file"|"todo"|"skip", ...}

    text   value; typed (what to type into a search box), hints (words that
           pick the right suggestion), combobox
    select option (the dropdown's own wording)
    file   kind ("cv" or "letter") and name
    todo   required, and your to answer: outlined red
    """
    job = job_by_uid(uid)
    if job is None:
        raise KeyError(f"no job {uid}")
    facts, ats = _facts()
    ctx = autofill.job_context(job, ats, autofill.find_cv(), facts)
    entry_kind, the_entry = None, None
    if entry is not None:
        entry_kind, listed = entries(entry.get("section"))
        idx = int(entry.get("index") or 0)
        if not entry_kind or idx >= len(listed):
            raise KeyError("no such entry")
        the_entry = listed[idx]
    fields, unsure = _name_uploads(fields)
    if hasattr(autofill, "prepare"):
        autofill.prepare(fields, ctx)
    country = (ats or {}).get("country") or ""
    out = []
    for f in fields:
        f = dict(f)
        for k in ("label", "name", "id", "type", "tag", "value", "accept", "placeholder"):
            f[k] = f.get(k) or ""
        f["options"] = f.get("options") or []
        item = {"key": f.get("key")}
        if f.get("key") in unsure:
            item["action"] = "todo"  # which upload is which: your call
            out.append(item)
            continue
        if f["type"] == "file":
            up = None if f["value"] else _upload(f, fields, ctx)
            if up:
                item.update(action="file", kind=up[0], name=os.path.basename(up[1]))
            else:
                item["action"] = "todo" if f.get("required") and not f["value"] else "skip"
            out.append(item)
            continue
        dropdown = f["tag"] == "dropdown"
        if dropdown:
            # A list the site built itself: answered like a text box, then
            # the option with those words is picked.
            f.update(tag="input", type="text")
        if entry is not None:
            # One box of an Add form: from that entry of facts.md only.
            step = _entry_value(f, entry_kind, the_entry)
            if step and step[0] in ("check", "skip"):
                item.update(action=step[0])
                out.append(item)
                continue
        elif (
            not f.get("required")
            and not f["value"]
            and re.search(
                r"(?i)^\W*(?:school|university|college|degree|discipline|field of study|major|"
                r"education|graduation (?:year|date))\W*$",
                f["label"],
            )
        ):
            # Optional education boxes are left alone (you asked, Dec 2026):
            # the lists rarely hold your university.
            item.update(action="skip")
            out.append(item)
            continue
        elif (
            re.search(r"(?i)^\W*(?:skills?|key skills|technical skills)\W*$", f["label"])
            and f["tag"] == "input"
            and not f["value"]
            and not dropdown
        ):
            item.update(action="tags", values=_skills(dict(job)))
            out.append(item)
            continue
        elif (st := _standing(f, ats, job["company"])) and not f["value"]:
            if f["tag"] == "select":
                opt = _standing_option(f["options"], st)
                item.update(action="select", option=opt) if opt else item.update(
                    action="todo" if f.get("required") else "skip"
                )
            else:
                value = st["value"]
                if st.get("years") is not None and (
                    f["type"] in ("number", "tel") or f.get("role") == "spinbutton"
                ):
                    value = str(int(st["years"]))  # whole years: never more than you have
                extra = {
                    k: st[k]
                    for k in ("decline", "years", "alts", "fallback")
                    if st.get(k) is not None
                }
                if dropdown:
                    item.update(action="choose", value=value, yesno=value in ("Yes", "No"), **extra)
                else:
                    item.update(
                        action="text",
                        value=value,
                        typed=value,
                        hints=[],
                        combobox=bool(f.get("combobox")),
                        yesno=value in ("Yes", "No"),
                        **extra,
                    )
            out.append(item)
            continue
        else:
            github = _github(f, ats)
            when = _start_date(f)
            own = _own_answer(f, ats)
            if github or when or own:
                step = ("text", github or when or own)
            else:
                step = autofill.plan(f, ctx)
                kept = _kept(f, ctx, step[1] if step else None, ats)
                # "Do you have experience with Python?" as a Yes/No list: the
                # written answer that you have used it is a Yes there.
                if (
                    kept
                    and (f.get("combobox") or dropdown or f["tag"] == "select")
                    and kept not in ("Yes", "No")
                    and len(kept) > 25
                    and re.match(r"\W*(?:do|have|are|can|is)\b", f["label"], re.IGNORECASE)
                ):
                    kept = "Yes"
                step = ("text", kept) if kept is not None else None
            if not f["value"]:
                paid = _salary(f, dict(job), ats, step[1] if step else None)
                step = (
                    ("text", paid)
                    if paid
                    else None
                    if re.search(r"(?i)currency|salary|compensation", _meta(f))
                    else step
                )
        if step:
            _how, value = step
            if dropdown:
                item.update(
                    action="choose",
                    value=value,
                    yesno=value in ("Yes", "No"),
                    loose=entry is not None,
                )
            elif f["tag"] == "select":
                opt = autofill.best_option(f["options"], value)
                if opt:
                    item.update(action="select", option=opt)
                else:
                    item.update(action="todo" if f.get("required") else "skip")
            else:
                combobox = bool(f.get("combobox"))
                street = (ats or {}).get("address_line1")
                if value == street:
                    # The whole street line, number included ("Via Roma, 74"),
                    # and your city to pick the right suggestion.
                    typed = value
                    hints = [h for h in ((ats or {}).get("city"),) if h]
                else:
                    typed = value.split(",")[0].strip() if combobox and "," in value else value
                    if combobox:
                        # "Master's degree (in progress)": the list says "Master's Degree".
                        typed = re.sub(r"\s*\([^)]*\)", "", typed).strip() or typed
                    hints = [p.strip() for p in value.split(",")[1:] if p.strip()]
                if country and country not in hints:
                    hints.append(country)
                item.update(
                    action="text",
                    value=value,
                    typed=typed,
                    hints=hints,
                    combobox=combobox,
                    yesno=value in ("Yes", "No"),
                )
        else:
            item["action"] = "todo" if f.get("required") and not f.get("value") else "skip"
        out.append(item)
    return {
        "job": {"uid": job["uid"], "title": job["title"], "company": job["company"]},
        "plans": out,
        "drafted": ctx.get("drafted"),
        "cv": bool(ctx.get("cv")),
    }


def file_for(uid, kind):
    """(name, base64 bytes) of your CV or the job's cover-letter PDF."""
    if kind == "cv":
        path = autofill.find_cv()
    else:
        job = job_by_uid(uid)
        if job is None:
            raise KeyError(f"no job {uid}")
        _, folder = submit_queue.load_draft(job)
        path = os.path.join(folder, "cover-letter.pdf") if folder else None
    if not path or not os.path.exists(path):
        raise FileNotFoundError(kind)
    with open(path, "rb") as fh:
        data = fh.read()
    return {
        "name": os.path.basename(path),
        "type": "application/pdf" if path.lower().endswith(".pdf") else "application/octet-stream",
        "data": base64.b64encode(data).decode("ascii"),
    }


def handle(method, path, headers, body):
    """(status, json) for an /api/ request, or None if it is not one."""
    if not path.startswith("/api/"):
        return None
    if not from_extension(headers):
        return 403, {"error": "only the jobhunt extension may use this"}
    route, _, query = path.partition("?")
    params = dict(p.split("=", 1) for p in query.split("&") if "=" in p)
    try:
        if route == "/api/ping":
            return 200, {"app": "jobhunt", "time": time.time()}
        if route == "/api/queue" and method == "GET":
            return 200, {"jobs": queue()}
        if route == "/api/plan" and method == "POST":
            data = json.loads(body or b"{}")
            return 200, plan_fields(data["uid"], data.get("fields") or [], data.get("entry"))
        if route == "/api/entries" and method == "POST":
            data = json.loads(body or b"{}")
            if job_by_uid(data.get("uid")) is None:
                return 404, {"error": "no such job"}
            kind, listed = entries(data.get("section"))
            if kind == "education" and not data.get("required"):
                listed = []  # optional: left alone, as you asked
            return 200, {"section": kind, "count": len(listed)}
        if route == "/api/file" and method == "GET":
            from urllib.parse import unquote

            return 200, file_for(unquote(params.get("uid", "")), params.get("kind", "cv"))
        if route == "/api/status" and method == "POST":
            data = json.loads(body or b"{}")
            if data.get("status") not in ("applied", "skipped", "expired"):
                return 400, {"error": "unknown status"}
            submit_queue.set_status(data["uid"], data["status"])
            return 200, {"ok": True}
    except FileNotFoundError as exc:
        return 404, {"error": f"no {exc} file"}
    except KeyError as exc:
        return 404, {"error": str(exc)}
    except Exception as exc:  # keep the server up
        return 500, {"error": f"{type(exc).__name__}: {exc}"}
    return 404, {"error": "not found"}
