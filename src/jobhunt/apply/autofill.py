"""Fills application forms in a browser with Playwright. Never submits."""

import os
import re
import sys
import time

from jobhunt import paths
from jobhunt.apply import submit_queue
from jobhunt.letters import factbase, screening, work_record
from jobhunt.models import Job

PROFILE_DIR = os.path.join(paths.HERE, "browser-profile")


# ---------------------------------------------------------------- where the form is


def form_url(url):
    """The application form for a posting URL, where the board puts it on a
    page of its own; otherwise the posting itself."""
    u = (url or "").strip()
    base = u.split("?")[0].split("#")[0].rstrip("/")
    if re.search(r"//jobs\.ashbyhq\.com/[^/]+/[0-9a-f-]{8,}$", base, re.I):
        return base + "/application"
    if re.search(r"//jobs\.(?:eu\.)?lever\.co/[^/]+/[0-9a-f-]{8,}$", base, re.I):
        return base + "/apply"
    if re.search(r"//apply\.workable\.com/[^/]+/j/[0-9A-F]+$", base, re.I):
        return base + "/apply/"
    return u


# ---------------------------------------------------------------- what goes where


def norm(text):
    return " ".join(re.sub(r"[^a-z0-9+]+", " ", (text or "").lower()).split())


# Never filled. Diversity questions are the user's to answer or decline; a consent
# box is the user's agreement to give; a work permit or salary that facts.md does
# not state would be a guess sent under the user's name.
_NEVER = re.compile(
    # Whole words where a product name can hide one: "Dynatrace" is not a
    # question about race.
    r"gender|pronoun|\brace\b|ethnic|hispanic|latino|veteran|disabilit|sexual|"
    r"orientation|transgender|consent|i agree|agree to|privacy|gdpr|\bterms\b|"
    r"acknowledg|certify|declar|captcha|password",
    re.I,
)


_QUESTION_KINDS = (
    (
        "interest",
        r"why .*(?:interest|want|apply|join|excit)|what (?:excites|attracts|"
        r"draws|interests) you|motivat",
    ),
    (
        "remote",
        r"why remote|work(?:ing)? remotely|remote work|why northport|"
        r"where (?:are you|do you) (?:based|live|located)",
    ),
    ("achievement", r"achievement|proud|accomplish"),
    (
        "next",
        r"looking for in (?:your|a) (?:next|new)|next role|career goal|"
        r"ideal (?:role|job)",
    ),
)


def question_kind(text):
    for kind, rx in _QUESTION_KINDS:
        if re.search(rx, text or "", re.I):
            return kind
    return None


def answer_for(label, answers):
    """A drafted screening answer for a form question, if one fits: same
    kind of question, or most of the same words."""
    kind = question_kind(label)
    lw = set(norm(label).split())
    best, best_score = None, 0.0
    for qa in answers:
        q, a = qa.get("question", ""), (qa.get("answer") or "").strip()
        if not a:
            continue
        if kind and question_kind(q) == kind:
            return a
        qw = set(norm(q).split())
        if qw and lw:
            score = len(qw & lw) / max(1, len(qw))
            if score > best_score:
                best, best_score = a, score
    return best if best_score >= 0.6 else None


# ---------------------------------------------------------------- answers from facts.md

# Places a form may ask about. EU/Europe is kept apart: allowed to work in
# Italy is not the same as allowed to work in Germany, and "Yes" or "No" to
# "authorized to work in the EU?" would each be wrong for some reader.
_PLACES = (
    ("us", r"united states|\bu\.\s?s\.(?:\s?a\.?)?|\busa\b|(?-i:\bUS\b)|\bamerica\b"),
    ("uk", r"united kingdom|\bu\.?k\.?\b|britain|england"),
    ("canada", r"canad"),
    ("italy", r"\bital(?:y|ia)\b"),
    ("egypt", r"\begypt"),
    ("germany", r"german|deutschland"),
    ("france", r"\bfrance\b"),
    ("spain", r"\bspain\b"),
    ("netherlands", r"netherlands|holland"),
    ("ireland", r"\bireland\b"),
    ("switzerland", r"switzerland"),
    ("portugal", r"portugal"),
    ("poland", r"\bpoland\b"),
    ("australia", r"australia"),
    ("india", r"\bindia\b"),
    ("eu", r"european union|\beu\b|\beea\b|\beurope\b|schengen"),
)


def places_in(text):
    return [key for key, rx in _PLACES if re.search(rx, text or "", re.I)]


def _authorized(fields):
    raw = fields.get("authorized_to_work_in") or ""
    return set(places_in(raw))


_ASKS_SPONSOR = re.compile(
    r"(?:require|need)\w*\b[^?]{0,60}\b(?:sponsor|visa|work permit)|"
    r"sponsor\w*\b[^?]{0,25}\b(?:require|need)",
    re.I,
)


_ASKS_AUTH = re.compile(
    r"authori[sz]ed|authori[sz]ation|eligib\w* to work|right to work|"
    r"legally (?:able|allowed|permitted|entitled) to work|permitted to work|"
    r"allowed to work|work permit",
    re.I,
)


def permit_answer(label: str, ctx: dict) -> str | None:
    """Yes or No to "authorized to work in X?" and "will you need a visa to
    work in X?", from the places facts.md says the user may work. Only when the
    question names its country, and never for the EU as a whole."""
    f = ctx["fields"]
    mine = _authorized(f)
    if not mine:
        return None
    sponsor = bool(_ASKS_SPONSOR.search(label))
    if not (sponsor or _ASKS_AUTH.search(label)):
        return None
    asked = places_in(label)
    if not asked or ("eu" in asked and "eu" not in mine):
        return None
    ok = [p in mine for p in asked]
    if all(ok):
        allowed = True
    elif not any(ok):
        allowed = False
    else:
        return None
    if sponsor:
        return "No" if allowed else "Yes"
    return "Yes" if allowed else "No"


_FORMER = re.compile(
    r"current or former|former or current|previously (?:been )?(?:employed|"
    r"worked)|ever (?:been )?(?:employed|worked)|(?:have|did) you (?:ever )?"
    r"work(?:ed)? (?:for|at)|are you (?:a )?(?:current|former) \w* ?employee",
    re.I,
)


def former_answer(label, ctx):
    """ "Are you a current or former Wardline employee?" - No, unless the
    company is one the user lists under experience."""
    if not _FORMER.search(label):
        return None
    if re.search(r"relative|family|friend|referr|know anyone|contractor", label, re.I):
        return None
    company = norm((ctx.get("job") or {}).get("company") or "")
    if not company:
        return None
    skip = {
        "inc",
        "ltd",
        "llc",
        "gmbh",
        "the",
        "for",
        "and",
        "software",
        "development",
        "university",
        "technology",
        "science",
    }
    words = [w for w in company.split() if len(w) > 2 and w not in skip]
    asked = set(norm(label).split())
    for org in ctx.get("employers") or []:
        on = norm(org)
        own = [w for w in on.split() if len(w) > 2 and w not in skip]
        if any(w in on.split() for w in words) or company.replace(" ", "") in on.replace(" ", ""):
            return None  # the user did work there: the user's to answer
        if any(w in asked for w in own):
            return None  # it asks about a place the user worked
    return "No"


def cert_answer(label, ctx):
    """ "Do you hold any certification from Cribl, Onum or a comparable
    provider? If yes, list." - No, when facts.md lists none of them. Only
    for a question that names its providers or field; "any
    certifications?" on its own is the user's to answer."""
    if not re.search(r"certif", label, re.I):
        return None
    if not re.search(r"\b(?:do|have|hold|any|which|list)\b", label, re.I):
        return None
    named = [
        w
        for w in re.findall(r"(?<![.?!]\s)(?<!^)\b[A-Z][\w+#.-]+", label)
        if w.lower() not in ("if", "yes", "no", "please", "i", "do", "list")
    ]
    if not named:
        return None
    for cert in ctx.get("certs") or []:
        if any(re.search(r"(?i)\b" + re.escape(w) + r"\b", cert) for w in named):
            return None  # the user holds one of them
    return "No"


_CUR = r"(?:US\$|C\$|A\$|[$\u20ac\u00a3]|\b(?:USD|EUR|GBP|CHF|CAD|AUD)\b)"


_NUM = r"\d{1,3}(?:[,.\u2009\u202f ]\d{3})+(?:[.,]\d{1,2})?|\d+(?:[.,]\d+)?"


_AMOUNT = r"(?P<c{n}>{cur})?\s?(?P<n{n}>{num})\s?(?P<k{n}>[kK]\b)?\s?(?P<d{n}>{cur})?"


_RANGE = re.compile(
    _AMOUNT.format(n=1, cur=_CUR, num=_NUM)
    + r"\s*(?:-|\u2013|\u2014|to|bis|a)\s*"
    + _AMOUNT.format(n=2, cur=_CUR, num=_NUM)
    + r"(?!\s*(?:m\b|mm\b|million|billion|bn\b|%|years?|yrs?|employees|people|"
    r"customers|users|hours? (?:a|per) week))",
    re.I,
)


_SINGLE = re.compile(
    r"(?i)(?:salary|compensation|pay|stipend|\bRAL\b|retribuzione)"
    r"[^.\n]{0,40}?" + _AMOUNT.format(n=1, cur=_CUR, num=_NUM)
)


_SYMBOL = {
    "usd": "$",
    "us$": "$",
    "eur": "\u20ac",
    "gbp": "\u00a3",
    "cad": "C$",
    "c$": "C$",
    "aud": "A$",
    "a$": "A$",
    "chf": "CHF ",
}


def _number(text, k):
    t = re.sub(r"[\u2009\u202f ]", "", text)
    if re.search(r"[.,]\d{3}(?:[.,]|$)", t):  # 120,000 / 120.000 / 1.200,50
        t = re.sub(r"[.,](?=\d{3}(?:[.,]|$))", "", t)
    t = t.replace(",", ".")
    try:
        v = float(t)
    except ValueError:
        return None
    return v * 1000 if k else v


def posted_salary(job: Job) -> tuple[float, str, str] | None:
    """The bottom of the pay the posting states, as (amount, symbol, period)
    - the lowest figure of any range it gives - or None."""
    found = []
    for text, need_cur in (
        ((job or {}).get("salary") or "", False),
        (_plain((job or {}).get("description") or ""), True),
    ):
        for m in list(_RANGE.finditer(text)) + list(_SINGLE.finditer(text)):
            g = m.groupdict()
            cur = g.get("c1") or g.get("d1") or g.get("c2") or g.get("d2")
            if need_cur and not cur:
                continue
            lo = _number(g["n1"], g.get("k1") or g.get("k2"))
            if lo is None:
                continue
            after = text[m.end() : m.end() + 40].lower()
            before = text[max(0, m.start() - 100) : m.end()].lower()
            hourly = re.search(
                r"/\s?(?:hr|hour|h)\b|per hour|hourly|an hour|"
                r"/ora|all'ora|pro stunde",
                after,
            )
            monthly = re.search(
                r"/\s?mo|per month|monthly|a month|mensil|mese|"
                r"pro monat|im monat",
                after,
            )
            # In an advert a range is pay only beside a word for pay:
            # "$1,000,000 - $2,000,000 in revenue" is not the user's salary.
            if need_cur and not (
                hourly
                or monthly
                or re.search(
                    r"salar|compensation|\bpay\b|range|\bbase\b|\bote\b|\bral\b|"
                    r"retribuzione|stipend|wage|gehalt|lordo|gross",
                    before + " " + after,
                )
                or re.search(r"per year|annual|/\s?y(?:ea)?r|a year|p\.a\.", after)
            ):
                continue
            if hourly:
                period, lo_ok = "hour", 5 <= lo <= 500
            elif monthly:
                period, lo_ok = "month", 300 <= lo <= 50000
            else:
                period, lo_ok = "year", 5000 <= lo < 1000000
                if lo < 1000 and 5 <= lo <= 500:
                    period, lo_ok = "hour", True
            if not lo_ok:
                continue
            sym = _SYMBOL.get((cur or "").strip().lower(), (cur or "").strip())
            found.append((period != "year", lo, sym, period))
    if not found:
        return None
    found.sort()
    _, lo, sym, period = found[0]
    return lo, sym, period


def salary_answer(field, ctx):
    stated = ctx["fields"].get("desired_salary")
    if stated:
        return stated
    got = posted_salary(ctx.get("job"))
    if not got:
        return None
    lo, sym, period = got
    if field.get("type") == "number":
        return str(int(round(lo)))
    amount = f"{lo:,.0f}" if lo >= 1000 else (f"{lo:g}")
    return f"{sym}{amount}" + ("" if period == "year" else f" per {period}")


def _plain(text):
    if "<" in text:
        import html as _html

        text = re.sub(r"<[^>]+>", " ", _html.unescape(text))
    return re.sub(r"[ \t]+", " ", text)


def tool_answer(label, ctx):
    if not ctx.get("sections"):
        return None
    try:
        return screening.compose_tool_answer(
            label, ctx.get("job") or {}, ctx["sections"], ctx.get("weights")
        )
    except Exception:
        return None


def fact_answer(field, ctx):
    """An answer facts.md settles, or None."""
    label = field.get("label") or ""
    for ask in (permit_answer, former_answer, cert_answer):
        a = ask(label, ctx)
        if a:
            return a
    if re.search(
        r"salary|compensation|pay (?:expectation|requirement|range)|"
        r"expected (?:pay|rate)|desired (?:pay|rate)|\bRAL\b",
        label,
        re.I,
    ):
        return salary_answer(field, ctx)
    if field.get("tag") == "textarea" or len(label) > 30:
        return tool_answer(label, ctx)
    return None


_RESUME_FILE = re.compile(r"resume|résumé|\bcv\b|curriculum|lebenslauf|_systemfield_resume", re.I)


_PHOTO_FILE = re.compile(
    r"photo|picture|\bimage\b|head ?shot|avatar|portrait|selfie|\bfoto\b|"
    r"fotografia|immagine|\bbild\b|lichtbild",
    re.I,
)


def is_photo_field(field):
    """An upload for a picture of the user: by its label, or by accepting only images."""
    meta = " ".join([field.get("label") or "", field.get("name") or "", field.get("id") or ""])
    if _RESUME_FILE.search(meta) or re.search(r"cover", meta, re.I):
        return False
    accept = (field.get("accept") or "").lower()
    images_only = bool(accept) and all(
        a.strip().startswith("image/")
        or a.strip() in (".jpg", ".jpeg", ".png", ".gif", ".webp", ".heic")
        for a in accept.split(",")
        if a.strip()
    )
    return images_only or bool(_PHOTO_FILE.search(meta))


def prepare(fields, ctx):
    """What plan() needs to know about the whole page before any one field."""
    ctx["has_letter_field"] = any(
        re.search(
            r"cover.?letter|anschreiben|motivation",
            (f.get("label") or "") + (f.get("name") or "") + (f.get("id") or ""),
            re.I,
        )
        for f in fields
    )
    ctx["has_resume_field"] = any(
        f.get("type") == "file"
        and _RESUME_FILE.search(
            " ".join([f.get("label") or "", f.get("name") or "", f.get("id") or ""])
        )
        for f in fields
    )


def plan(field: dict, ctx: dict) -> tuple[str, str] | None:
    """What to put in one form field: ("text"|"select"|"file", value) or
    None to leave it for the user."""
    label = field.get("label") or ""
    meta = " ".join([label, field.get("name", ""), field.get("id", "")])
    low = meta.lower()
    kind = field.get("type", "")
    f = ctx["fields"]
    if field.get("value"):
        return None  # already filled: the user's, or the site's
    if kind in ("radio", "checkbox"):
        return None
    if _NEVER.search(label):
        return None

    if kind == "file":
        if is_photo_field(field):
            return None  # a picture of the user: never the CV
        if re.search(r"cover", low):
            return ("file", ctx["letter_pdf"]) if ctx.get("letter_pdf") else None
        # An unnamed upload gets the CV only when no box on the page asks
        # for a resume by name, so a "Picture" first can't take it.
        if _RESUME_FILE.search(low) or not (ctx.get("cv_used") or ctx.get("has_resume_field")):
            if ctx.get("cv"):
                ctx["cv_used"] = True
                return ("file", ctx["cv"])
        return None

    long_text = field.get("tag") == "textarea"
    if re.search(
        r"cover.?letter|motivation(?:al)? letter|anschreiben|"
        r"lettera di presentazione",
        low,
    ):
        return ("text", ctx["letter"]) if long_text and ctx.get("letter") else None

    settled = fact_answer(field, ctx)
    if settled:
        return ("select" if field.get("tag") == "select" else "text", settled)

    # A question, by its length or its shape: the drafted answers.
    if long_text or len(label) > 40 or label.rstrip().endswith("?"):
        a = answer_for(label, ctx["answers"])
        if a:
            return ("text", a)
        if (
            long_text
            and re.search(
                r"additional information|anything else|"
                r"comments|message to|tell us",
                low,
            )
            and not ctx.get("has_letter_field")
            and ctx.get("letter")
        ):
            return ("text", ctx["letter"])  # Lever's box for a letter
        if long_text:
            return None

    # Permit and salary questions were settled above or are the user's. Checked
    # before the address rules: "authorized to work in the country where
    # you live?" has "country" in it, and got "Italy" typed into it.
    if re.search(
        r"sponsor|authori[sz]|work permit|right to work|eligible to work|"
        r"visa\b|salary|compensation|pay expectation",
        low,
    ):
        return None

    def v(key):
        return f.get(key) or None

    full = " ".join(x for x in (v("first_name"), v("last_name")) if x)
    phone = " ".join(x for x in (v("phone_country_code"), v("phone")) if x)
    rules = (
        (r"first.?name|given.?name|vorname|\bnome\b|firstname", v("first_name")),
        (r"last.?name|surname|family.?name|nachname|cognome|lastname", v("last_name")),
        (r"preferred.?name|nickname", v("preferred_name")),
        (r"e-?mail", v("email")),
        (r"phone|mobile|telefon|cellulare|telefono", phone or None),
        (r"linkedin", v("linkedin_url")),
        (r"github", v("github_url")),
        (r"website|portfolio|personal (?:site|url)", v("portfolio_url")),
        (r"postal|zip|\bcap\b|postleitzahl", v("postal_code")),
        (r"address|street|indirizzo|strasse", v("address_line1")),
        (r"country|paese|\bland\b", v("country")),
        (r"\bcity\b|town|città|\bort\b|stadt", v("city")),
        (
            r"location|where are you (?:based|located)|_systemfield_location",
            ", ".join(x for x in (v("city"), v("country")) if x) or None,
        ),
        (r"current (?:company|employer)|^company$|\borg\b|organi[sz]ation", v("current_employer")),
        (r"current (?:job )?title|current (?:role|position)|headline", v("current_title")),
        (r"school|university|universit", v("school")),
        (r"degree|education level", v("highest_degree")),
        (r"field of study|major|discipline", v("field_of_study")),
        (r"graduat", v("graduation_year")),
        (r"how did you (?:hear|find)|where did you (?:hear|find)|source", v("how_did_you_hear")),
        (r"notice period", v("notice_period")),
        (r"start date|available to start|earliest start", v("earliest_start_date")),
        (r"relocat", v("willing_to_relocate")),
        (r"years of (?:professional )?experience", v("years_experience")),
    )
    # "Company name" and "Name of your manager" are not the user's name.
    name_like = re.search(
        r"(?:full.?|your |legal )?name\b|^name$|_systemfield_name", low
    ) and not re.search(
        r"company|school|university|employer|reference|manager|recruiter|"
        r"referr|first|last|preferred|family|given|file",
        low,
    )
    # The user's LinkedIn and GitHub go in only where the form will not go on
    # without them; an optional profile box stays empty, as the user asked.
    if re.search(r"linkedin|github|website|portfolio|personal (?:site|url)", low) and not field.get(
        "required"
    ):
        return None
    for rx, value in rules:
        if re.search(rx, low):
            if value is None:
                return None
            return ("select" if field.get("tag") == "select" else "text", value)
    if name_like and full:
        return ("text", full)
    return None


def best_option(options: list[str], value: str) -> str | None:
    """The option of a dropdown that says what value says, or None."""
    vn = norm(value)
    if not vn:
        return None
    exact = [o for o in options if norm(o) == vn]
    if exact:
        return exact[0]
    if vn in ("yes", "no"):
        # "No, I will require sponsorship" for No; never "Yes, I do not..."
        # just because "no" is inside "not".
        first = [o for o in options if norm(o).split()[:1] == [vn]]
        return first[0] if len(first) == 1 else None
    vw = set(vn.split())
    scored = []
    for o in options:
        ow = set(norm(o).split())
        if not ow or norm(o) in ("select", "please select", "choose", "select one"):
            continue
        overlap = len(ow & vw) / len(ow | vw)
        if norm(o) in vn or vn in norm(o):
            overlap += 0.5
        scored.append((overlap, o))
    scored.sort(reverse=True)
    return scored[0][1] if scored and scored[0][0] >= 0.5 else None


def find_cv(folder=paths.HERE):
    """The user's CV: CV.pdf, Resume.pdf, alex_morgan_cv.pdf ... in this
    folder - "cv" or "resume" as a word anywhere in the name. The newest
    wins if there are several."""
    found = []
    for name in os.listdir(folder):
        if re.search(
            r"(?i)(?:^|[\s_.-])(?:cv|resume|résumé|lebenslauf|curriculum)"
            r"(?:[\s_.-][^\\/]*)?\.(?:pdf|docx?)$",
            name,
        ) and not re.match(r"(?i)^cover", name):
            path = os.path.join(folder, name)
            found.append((os.path.getmtime(path), path))
    return max(found)[1] if found else None


# ---------------------------------------------------------------- the page

COLLECT_JS = r"""
() => {
  const text = el => (el && (el.innerText || el.textContent) || '').replace(/\s+/g, ' ').trim();
  const labelOf = el => {
    if (el.labels && el.labels.length) return text(el.labels[0]);
    const by = el.getAttribute('aria-labelledby');
    if (by) { const t = by.split(/\s+/).map(i => text(document.getElementById(i))).join(' ').trim(); if (t) return t; }
    if (el.getAttribute('aria-label')) return el.getAttribute('aria-label');
    const wrap = el.closest('label'); if (wrap) return text(wrap);
    let node = el;
    for (let up = 0; up < 4 && node; up++) {
      node = node.parentElement; if (!node) break;
      const lab = node.querySelector('label, legend, [class*="label" i], [class*="question" i]');
      if (lab && !lab.contains(el) && text(lab)) return text(lab);
    }
    return el.getAttribute('placeholder') || '';
  };
  const out = []; let i = 0;
  for (const el of document.querySelectorAll('input, textarea, select')) {
    const type = (el.getAttribute('type') || el.tagName).toLowerCase();
    if (['hidden','submit','button','image','reset','search','password'].includes(type)) continue;
    const shown = type === 'file' || !!(el.offsetWidth || el.offsetHeight || el.getClientRects().length);
    if (!shown || el.disabled || el.readOnly) continue;
    const key = 'jh' + (i++); el.setAttribute('data-jh', key);
    const label = labelOf(el);
    // A dropdown still on its first option ("Select...") has not been answered.
    const value = el.tagName === 'SELECT' ? (el.selectedIndex > 0 ? el.value : '')
                : type === 'file' ? (el.files && el.files.length ? 'x' : '')
                : (type === 'checkbox' || type === 'radio') ? (el.checked ? 'x' : '')
                : (el.value || '');
    out.push({key, tag: el.tagName.toLowerCase(), type, name: el.name || '', id: el.id || '',
              label, value, accept: el.getAttribute('accept') || '', combobox: el.getAttribute('role') === 'combobox' || !!el.getAttribute('aria-autocomplete'),
              required: !!(el.required || el.getAttribute('aria-required') === 'true' || /\*\s*$/.test(label)),
              options: el.tagName === 'SELECT' ? [...el.options].map(o => o.text.trim()) : []});
  }
  return out;
}
"""


MARK_JS = r"""
([filled, todo]) => {
  const box = el => (el.type === 'file' ? (el.closest('div') || el) : el);
  for (const k of filled) { const el = document.querySelector('[data-jh="' + k + '"]'); if (el) box(el).style.outline = '2px solid #2e9d4f'; }
  for (const k of todo) { const el = document.querySelector('[data-jh="' + k + '"]'); if (el) box(el).style.outline = '3px solid #d33'; }
}
"""


PANEL_JS = r"""
(() => {
  if (window.top !== window) return;
  const draw = async () => {
    if (!document.documentElement || document.getElementById('jh-panel-host')) return;
    let info = null; try { info = await window.jhInfo(); } catch (e) { return; }
    if (!info || document.getElementById('jh-panel-host')) return;
    const host = document.createElement('div'); host.id = 'jh-panel-host';
    host.style.cssText = 'position:fixed;right:16px;bottom:16px;z-index:2147483647';
    const root = host.attachShadow({mode: 'open'});
    root.innerHTML = `<style>
      .p{font:14px/1.4 system-ui,sans-serif;background:#fff;color:#222;border:1px solid #bbb;
         border-radius:10px;box-shadow:0 4px 18px rgba(0,0,0,.25);padding:12px 14px;width:300px}
      .t{font-weight:600;margin-bottom:4px} .m{margin:6px 0 10px;white-space:pre-line}
      button{font:13px system-ui;margin:3px 4px 0 0;padding:6px 9px;border-radius:6px;border:1px solid #999;background:#f4f4f4;cursor:pointer}
      button.go{background:#2e9d4f;color:#fff;border-color:#2e9d4f}</style>
      <div class="p"><div class="t"></div><div class="m"></div>
      <button data-a="fill">Fill this page</button>
      <button class="go" data-a="done">I submitted it &rarr;</button><br>
      <button data-a="later">Not now &rarr;</button>
      <button data-a="drop">Not applying</button>
      <button data-a="closed">Posting closed</button></div>`;
    root.querySelector('.t').textContent = info.title;
    root.querySelector('.m').textContent = info.msg;
    root.querySelectorAll('button').forEach(b => b.onclick = () => window.jhAction(b.dataset.a));
    document.documentElement.appendChild(host);
  };
  window.jhSet = (title, msg) => {
    const host = document.getElementById('jh-panel-host'); if (!host) return;
    host.shadowRoot.querySelector('.t').textContent = title;
    host.shadowRoot.querySelector('.m').textContent = msg;
  };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', draw); else draw();
  setInterval(draw, 1500);
})();
"""


DONE_RE = re.compile(
    # Not "thank you for your interest in Acme": job pages end with that,
    # and the form is still on them.
    r"thank(?:s| you) for (?:applying|your application)|"
    r"application (?:has been |was )?(?:successfully )?(?:submitted|received|sent)|"
    r"we(?:'|’)ve received your application|your application is (?:in|complete)|"
    r"grazie per (?:la tua candidatura|aver)|vielen dank für ihre bewerbung",
    re.I,
)


CLOSED_RE = re.compile(
    r"no longer (?:accepting|available|open)|(?:job|position|posting) (?:is |has been )?"
    r"(?:closed|filled|expired|not found)|page (?:you(?:'|’)re looking for|not found)|"
    r"this job (?:does not|doesn't) exist",
    re.I,
)


def submitted(page):
    """The site's thank-you page: its words, and the form gone. Words alone
    are not enough - a posting can say "thanks for applying" above the very
    form it is asking you to fill."""
    try:
        form_left = any(fr.query_selector("[data-jh]") for fr in page.frames)
    except Exception:
        form_left = True
    moved = re.search(r"confirm|thank|success|submitted", page.url or "", re.I)
    return bool(DONE_RE.search(page_text(page))) and (not form_left or bool(moved))


def fill_frame(frame, ctx):
    """Fill one frame. Returns (filled, left_for_him) as lists of labels."""
    try:
        fields = frame.evaluate(COLLECT_JS)
    except Exception:
        return [], []
    prepare(fields, ctx)
    filled, todo, filled_keys, todo_keys = [], [], [], []
    for field in fields:
        step = plan(field, ctx)
        loc = frame.locator(f'[data-jh="{field["key"]}"]')
        ok = False
        if step:
            how, value = step
            try:
                if how == "file":
                    loc.set_input_files(value, timeout=5000)
                    ok = True
                elif field["tag"] == "select":
                    opt = best_option(field["options"], value)
                    if opt:
                        loc.select_option(label=opt, timeout=5000)
                        ok = True
                else:
                    ok = type_into(frame, loc, field, value, ctx)
            except Exception:
                ok = False
        if ok:
            filled.append(field["label"] or field["name"])
            filled_keys.append(field["key"])
        elif field.get("required") and not field.get("value"):
            todo.append(field["label"] or field["name"] or field["type"])
            todo_keys.append(field["key"])
    try:
        frame.evaluate(MARK_JS, [filled_keys, todo_keys])
    except Exception:
        pass
    return filled, todo


# Short values go in one key at a time: many dropdowns and location boxes
# only search when keys are pressed, and "fill" sets the text without any.
# Long text (letters, answers) is pasted in one go.
KEY_BY_KEY_MAX = 60


KEY_DELAY_MS = 25


def type_into(frame, loc, field, value, ctx):
    """Put value in a text box; in a typeahead, pick one of its own
    suggestions. Returns False if a typeahead offered nothing that fits,
    so the field is left red for the user."""
    typeahead = bool(field.get("combobox"))
    # A search box finds "Northport", not "Northport, Italy".
    typed = value.split(",")[0].strip() if typeahead and "," in value else value
    try:
        loc.scroll_into_view_if_needed(timeout=1500)
    except Exception:
        pass
    if len(typed) <= KEY_BY_KEY_MAX:
        try:
            loc.click(timeout=3000)
        except Exception:
            pass
        try:
            loc.fill("", timeout=3000)
            loc.press_sequentially(typed, delay=KEY_DELAY_MS, timeout=10000)
        except Exception:
            loc.fill(typed, timeout=5000)
    else:
        loc.fill(typed, timeout=5000)
    if not typeahead:
        return True
    opts = frame.locator('[role="option"]')
    if value in ("Yes", "No"):
        want = re.compile(r"^\s*" + value + r"\b", re.I)
    else:
        want = re.compile(re.escape(typed), re.I)
    # Suggestions often come from a search a moment after the last key.
    deadline = time.time() + 3
    matches = opts.filter(has_text=want)
    while not matches.count() and time.time() < deadline:
        frame.wait_for_timeout(150)
        matches = opts.filter(has_text=want)
    if not matches.count():
        return False
    exact = opts.filter(has_text=re.compile(r"^\s*" + re.escape(value) + r"\s*$", re.I))
    pick = exact.first if exact.count() else None
    if pick is None:
        # Of several "Northport"s, the one in the user's country.
        parts = [p.strip() for p in value.split(",")[1:] if p.strip()]
        country = (ctx.get("fields") or {}).get("country") or ""
        for hint in parts + ([country] if country else []):
            near = matches.filter(has_text=re.compile(re.escape(hint), re.I))
            if near.count():
                pick = near.first
                break
    (pick or matches.first).click(timeout=3000)
    frame.wait_for_timeout(50)
    return True


def fill_page(page, ctx):
    filled, todo = [], []
    for frame in page.frames:
        f, t = fill_frame(frame, ctx)
        filled += f
        todo += t
    return filled, todo


def page_text(page):
    try:
        return page.inner_text("body", timeout=3000)
    except Exception:
        return ""


# ---------------------------------------------------------------- the run


def load_facts():
    """What fill.bat needs from facts.md beyond the ## ats fields: the user's
    record (for questions about tools), the user's employers and certifications."""
    raw = (
        open(paths.FACTS_PATH, encoding="utf-8").read() if os.path.exists(paths.FACTS_PATH) else ""
    )
    out = {"sections": None, "employers": [], "certs": [], "weights": None}
    try:
        sections = factbase.parse_facts(factbase.strip_todos(raw))
        out["sections"] = sections
        out["employers"] = [
            e["org"] for e in work_record.record_entries(sections) if e["section"] == "experience"
        ]
        certs = sections.get("certifications") or {}
        out["certs"] = list(certs.get("bullets") or []) + [h for h in (certs.get("groups") or {})]
        try:
            out["weights"] = work_record.term_weights()
        except Exception:
            out["weights"] = {}
    except Exception as exc:
        print(f"  ! facts.md could not be read for answers: {exc}")
    return out


def job_context(job, fields, cv, facts=None):
    draft, folder = submit_queue.load_draft(job)
    draft = draft or {}
    letter_pdf = os.path.join(folder, "cover-letter.pdf")
    facts = facts if facts is not None else {}
    return {
        "job": {k: job[k] for k in job.keys()} if hasattr(job, "keys") else dict(job),
        "sections": facts.get("sections"),
        "employers": facts.get("employers") or [],
        "certs": facts.get("certs") or [],
        "weights": facts.get("weights"),
        "fields": fields,
        "cv": cv,
        "cv_used": False,
        "letter": (draft.get("letter_text") or "").strip(),
        "letter_pdf": letter_pdf if os.path.exists(letter_pdf) else None,
        "answers": [
            qa for qa in draft.get("screening_answers") or [] if (qa.get("answer") or "").strip()
        ],
        "drafted": bool(draft),
    }


def summary(filled, todo, ctx):
    lines = [f"Filled {len(filled)} field{'s' * (len(filled) != 1)}."]
    if todo:
        lines.append(
            f"{len(todo)} left for you (red): "
            + ", ".join(t[:30] for t in todo[:4])
            + ("…" if len(todo) > 4 else "")
        )
    if not ctx["cv"]:
        lines.append("No CV found: put CV.pdf in the jobhunt folder.")
    if not ctx["drafted"]:
        lines.append("No drafted letter for this job yet (run draft.bat).")
    lines.append("Check it, then click the site's Submit button.")
    return "\n".join(lines)


# Cookie banners: "Reject all", "Only necessary", "Decline" - never
# "Accept". Runs in every page and frame from the start and keeps looking for
# twenty seconds, because most banners arrive a second or two after the page.
# A button counts only inside something that is about cookies (its id,
# class, label or text says so), so "Decline to self-identify" on a form is
# never pressed. Where a banner offers no way to refuse, it is left alone.
COOKIES_JS = r"""
(() => {
  const NO = /^(?:reject|decline|deny|refuse|disagree)(?: (?:all|optional|non-essential|additional|all non-essential|unnecessary))?(?: cookies)?$|^(?:only|use only|accept only|allow only|continue with only) (?:the )?(?:strictly )?(?:necessary|essential|required|functional)(?: cookies)?$|^(?:strictly )?(?:necessary|essential|required) (?:cookies )?only$|^continue without (?:accepting|agreeing)$|^(?:i do not|i don't|do not) (?:accept|agree)$|^rifiut(?:a|o)(?: tutt[io])?$|^(?:solo|accetta solo)(?: i)? (?:cookie )?(?:necessari|tecnici|essenziali)$|^(?:alle )?ablehnen$|^nur (?:notwendige|erforderliche|essenzielle)(?: cookies)?(?: (?:akzeptieren|zulassen|erlauben))?$|^(?:tout )?refuser(?: tout)?$|^continuer sans accepter$|^rechazar(?: todo| todas| todas las cookies)?$/i;
  const KNOWN = ['#onetrust-reject-all-handler', '#CybotCookiebotDialogBodyButtonDecline',
    '#didomi-notice-disagree-button', '[data-testid="uc-deny-all-button"]', '.osano-cm-denyAll',
    '.cky-btn-reject', '.cmplz-deny', '.iubenda-cs-reject-btn', '.cm-btn-decline',
    '#truste-consent-required', '.qc-cmp2-summary-buttons button[mode="secondary"]'];
  const ABOUT = /cookie|consent|gdpr|privacy|cmp|onetrust|didomi|usercentrics|cybot|osano|cky|cmplz|iubenda|klaro|truste|termly|qc-cmp/i;
  const words = el => (el.innerText || el.textContent || el.value || el.getAttribute('aria-label') || '').replace(/\s+/g, ' ').trim();
  const shown = el => !!(el.offsetWidth || el.offsetHeight || el.getClientRects().length);
  const tagOf = node => [node.id, typeof node.className === 'string' ? node.className : '',
                          node.getAttribute('aria-label') || '', node.getAttribute('data-testid') || ''].join(' ');
  // The banner itself: a box near the button whose name says cookies, or a
  // small box whose words do. Never the whole page: a page that mentions
  // cookies anywhere is not a banner.
  const aboutCookies = el => {
    let node = el;
    for (let up = 0; up < 8 && node; up++) {
      if (node.nodeType === 1) {
        if (node === document.body || node === document.documentElement) return false;
        if (ABOUT.test(tagOf(node))) return true;
        const text = node.innerText || node.textContent || '';
        if (up >= 1 && text.length < 1500 && /\bcookies?\b/i.test(text)) return true;
      }
      node = node.parentNode || node.host;
    }
    return false;
  };
  const roots = () => {
    const out = [document];
    for (let i = 0; i < out.length; i++)
      for (const el of out[i].querySelectorAll('*')) if (el.shadowRoot) out.push(el.shadowRoot);
    return out;
  };
  let done = false;
  const tryOnce = () => {
    if (done || !document.body) return;
    for (const root of roots()) {
      for (const sel of KNOWN) {
        const el = root.querySelector(sel);
        if (el && shown(el)) { el.click(); done = true; return; }
      }
      for (const el of root.querySelectorAll('button, a, [role="button"], input[type="button"], input[type="submit"]')) {
        const t = words(el);
        if (t.length > 45 || !NO.test(t) || !shown(el)) continue;
        const form = el.closest && el.closest('form');
        if (form && !ABOUT.test(tagOf(form))) continue;   // the application's own buttons
        if (!aboutCookies(el)) continue;
        el.click(); done = true; return;
      }
    }
  };
  const started = Date.now();
  const tick = () => { try { tryOnce(); } catch (e) {} if (!done && Date.now() - started < 20000) setTimeout(tick, 600); };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', tick); else tick();
})();
"""


def launch(p):
    """Edge is on every Windows machine, so nothing to download; Chrome
    next; Playwright's own Chromium last."""
    os.makedirs(PROFILE_DIR, exist_ok=True)
    # Your own language and time zone, so sites show dates and pages the way
    # they show them to you.
    locale = os.environ.get("JH_LOCALE", "en-US")
    timezone_id = os.environ.get("JH_TIMEZONE", "Europe/Rome")
    last = None
    for attempt in range(2):
        for kw in ({"channel": "msedge"}, {"channel": "chrome"}, {}):
            try:
                ctx = p.chromium.launch_persistent_context(
                    PROFILE_DIR,
                    headless=bool(os.environ.get("JH_HEADLESS")),
                    no_viewport=True,
                    locale=locale,
                    timezone_id=timezone_id,
                    **kw,
                )
                ctx.add_init_script(COOKIES_JS)
                return ctx
            except Exception as exc:
                last = exc
        if attempt == 0:
            # Neither Edge nor Chrome: fetch Playwright's own browser, once.
            import subprocess

            print("Downloading a browser for Playwright (one time, about 150 MB)...")
            subprocess.run([sys.executable, "-m", "playwright", "install", "chromium"])
    raise SystemExit(f"Could not start a browser: {last}")


def run(jobs=None, fields=None, cv=None, playwright=None, max_seconds=None, script=None):
    from playwright.sync_api import Error as PWError
    from playwright.sync_api import sync_playwright

    if jobs is None:
        jobs = submit_queue.queue_jobs()
    if fields is None:
        raw = (
            open(paths.FACTS_PATH, encoding="utf-8").read()
            if os.path.exists(paths.FACTS_PATH)
            else ""
        )
        fields = submit_queue.load_ats_fields(raw)
    cv = cv if cv is not None else find_cv()
    facts = load_facts()
    if not jobs:
        print("The queue is empty: save some jobs in the dashboard first.")
        return []
    print(f"{len(jobs)} jobs in the queue. A browser window will open.")
    print("Close the window to stop; everything you marked stays marked.\n")
    log = []
    state = {"action": None, "page": None, "title": "", "msg": "Loading…"}
    started = time.time()

    pm = playwright or sync_playwright().start()
    ctx_browser = launch(pm)
    try:
        ctx_browser.expose_binding(
            "jhAction", lambda source, a: state.update(action=a, page=source["page"])
        )
        ctx_browser.expose_binding(
            "jhInfo", lambda source: {"title": state["title"], "msg": state["msg"]}
        )
        ctx_browser.add_init_script(PANEL_JS)
        new_pages = []
        ctx_browser.on("page", lambda pg: new_pages.append(pg))
        page = ctx_browser.pages[0] if ctx_browser.pages else ctx_browser.new_page()

        def say(pg, msg):
            state["msg"] = msg
            try:
                pg.evaluate("([t, m]) => window.jhSet && window.jhSet(t, m)", [state["title"], msg])
            except Exception:
                pass

        for n, job in enumerate(jobs, 1):
            ctx = job_context(job, fields, cv, facts)
            state.update(
                title=f"{n}/{len(jobs)}  {job['title']} — {job['company']}"[:90], action=None
            )
            for extra in list(ctx_browser.pages):
                if extra is not page:
                    extra.close()
            new_pages.clear()
            try:
                page.goto(form_url(job["url"]), wait_until="domcontentloaded", timeout=30000)
                page.wait_for_selector("input, textarea", timeout=8000)
            except PWError:
                pass
            text = page_text(page)
            if CLOSED_RE.search(text) and not page.query_selector("input[type=email]"):
                say(
                    page,
                    "This posting looks closed.\nClick 'Posting closed' to take it "
                    "out of the queue, or 'Not now' to keep it.",
                )
                filled = []
            else:
                filled, todo = fill_page(page, ctx)
                if filled:
                    say(page, summary(filled, todo, ctx))
                else:
                    say(
                        page,
                        "No application form on this page. Click the site's "
                        "Apply button; when the form opens, click 'Fill this page'.",
                    )
            current, armed = page, bool(filled)
            while True:
                if max_seconds and time.time() - started > max_seconds:
                    return log
                try:
                    current.wait_for_timeout(400)
                except PWError:
                    if current is not page and not page.is_closed():
                        current = page
                        continue
                    return log  # window closed: stop
                if new_pages:  # Apply opened a new tab
                    current = new_pages.pop()
                    try:
                        current.wait_for_load_state("domcontentloaded", timeout=15000)
                        current.wait_for_selector("input, textarea", timeout=8000)
                    except PWError:
                        pass
                    f2, t2 = fill_page(current, ctx)
                    armed = armed or bool(f2)
                    say(
                        current,
                        summary(f2, t2, ctx)
                        if f2
                        else "No form here yet. When it opens, click 'Fill this page'.",
                    )
                if script:  # the selftest's "the user"
                    script(job, current, state)
                act, state["action"] = state["action"], None
                if act == "fill":
                    target = state.get("page") or current
                    f3, t3 = fill_page(target, ctx)
                    armed = armed or bool(f3)
                    say(target, summary(f3, t3, ctx))
                    continue
                if act in ("done", "later", "drop", "closed"):
                    status = {"done": "applied", "drop": "skipped", "closed": "expired"}.get(act)
                    if status:
                        submit_queue.set_status(job["uid"], status)
                    log.append((job["uid"], status or "later"))
                    break
                # The site's own thank-you page: marked, and on to the next.
                if armed and submitted(current):
                    submit_queue.set_status(job["uid"], "applied")
                    log.append((job["uid"], "applied"))
                    say(current, "Submitted - marked as applied. Next job…")
                    current.wait_for_timeout(1500)
                    break
        if jobs:
            say(page, "That was the whole queue. You can close this window.")
            print("Queue finished.")
        return log
    finally:
        try:
            ctx_browser.close()
        except Exception:
            pass
        if playwright is None:
            pm.stop()


def main():
    """fill.bat: work through the submit queue in a browser."""
    run()
