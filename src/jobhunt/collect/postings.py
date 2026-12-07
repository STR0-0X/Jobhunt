"""Turning feed items into postings: HTML to text, field picking."""

import html
import re

from jobhunt.models import Job

# ------------------------------------------------------------- liveness
#
# Aggregators keep serving postings after the employer has closed them —
# Jooble worst of all, because it indexes other boards and only drops a link
# when it re-crawls. The feed cannot be trusted on this, so the only honest
# answer is to open the link and look.
#
# The rule is deliberately one-sided: a posting is called dead only on clear
# evidence. Anything ambiguous — a block, a timeout, a login wall, a 500 —
# stays unknown, because wrongly burying a live job costs more than leaving a
# dead one on the list.

# Apostrophes arrive as ' and ’ depending on the site; normalise before matching.
_APOS = str.maketrans({"’": "'", "‘": "'", "´": "'"})


# Accents vary by site encoding, so compare with them folded away.
_ACCENTS = str.maketrans("àáâäãèéêëìíîïòóôöõùúûüçñ", "aaaaaeeeeiiiiooooouuuucn")


def _fold(text):
    return (text or "").translate(_APOS).lower().translate(_ACCENTS)


def pick(d, *keys, default=""):
    """First present, non-empty value among keys. Feeds rename fields; this survives it."""
    for k in keys:
        v = d.get(k)
        if v not in (None, "", [], {}):
            return v
    return default


def strip_html(text: str, keep_lines: bool = False) -> str:
    """Plain text from a feed's HTML.

    keep_lines keeps the posting's shape - one line per paragraph, heading
    and list item - which is how tailor.py finds "What you'll do" and the
    requirements under it. Flattened, a list of duties is one long sentence.
    Greenhouse sends its HTML escaped ("&lt;li&gt;"), so it is unescaped
    first or the tags survive into the stored text.
    """
    if not text:
        return ""
    text = str(text)
    if "&lt;" in text:
        text = html.unescape(text)
    if keep_lines:
        text = re.sub(r"(?i)<li\b[^>]*>", "\n- ", text)
        text = re.sub(r"(?i)</?(?:p|div|br|ul|ol|h\d|tr|section)\b[^>]*>", "\n", text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    if keep_lines:
        lines = (re.sub(r"[ \t\r\f\v\xa0]+", " ", ln).strip() for ln in text.split("\n"))
        return "\n".join(ln for ln in lines if ln and ln != "-")
    return re.sub(r"\s+", " ", text).strip()


def as_text(v):
    if isinstance(v, (list, tuple)):
        return ", ".join(str(x) for x in v)
    if isinstance(v, dict):
        return ", ".join(str(x) for x in v.values())
    return str(v) if v is not None else ""


def make_job(source: str, title: str, company: str, **kw) -> Job:
    url = kw.get("url", "")
    ident = kw.get("ident") or url or f"{company}:{title}"
    return {
        "uid": f"{source}:{ident}"[:300],
        "source": source,
        "title": strip_html(title)[:300],
        "company": strip_html(company)[:200],
        "location": strip_html(as_text(kw.get("location", "")))[:200],
        "url": url,
        "posted_at": str(kw.get("posted_at", ""))[:40],
        "salary": strip_html(as_text(kw.get("salary", "")))[:120],
        "tags": strip_html(as_text(kw.get("tags", "")))[:300],
        "description": strip_html(kw.get("description", ""), keep_lines=True),
        "score": 0,
        "reasons": "",
    }
