"""The user's record as entries, and matching it against a posting."""

import math
import os
import re
import sqlite3

from jobhunt import paths
from jobhunt.letters import advert, prose, vocabulary
from jobhunt.models import Job, Sections

# ------------------------------------------------------------ weights

_IDF = {}


def term_weights(db_path=None):
    """How rare each word is across every posting in jobs.db. A word in one
    posting of fifty says what THIS job is about; 'data' and 'team' say
    nothing. Without the database (tests), every word weighs the same."""
    path = db_path or paths.DB_PATH
    if path in _IDF:
        return _IDF[path]
    df, n = {}, 0
    if os.path.exists(path):
        try:
            con = sqlite3.connect(path)
            for (d,) in con.execute("SELECT description FROM jobs"):
                n += 1
                for t in _wterms(" ".join(t for _, t in advert.posting_lines(d or ""))[:6000]):
                    df[t] = df.get(t, 0) + 1
            con.close()
        except sqlite3.Error:
            df, n = {}, 0
    w = {t: math.log((n + 1) / (c + 1)) + 0.1 for t, c in df.items()} if n > 50 else {}
    _IDF[path] = (w, math.log(n + 1) + 0.1 if n > 50 else 1.0)
    return _IDF[path]


# Languages and libraries are not expanded: a posting that wants "Python"
# for Linux scripting is not asking for the machine-learning work that the
# synonym table lends the word, and that loan put a moisture-sensor project at
# the top of a Linux administrator's letter.
_NO_EXPAND = {
    "python",
    "javascript",
    "typescript",
    "java",
    "pytorch",
    "tensorflow",
    "pandas",
    "numpy",
    "scala",
    "rust",
    "go",
    "c++",
    "matlab",
    "r",
}


def _wterms(text):
    stems = prose._stems(text or "")
    out = set(stems)
    for st in stems:
        if st not in _NO_EXPAND:
            out.update(vocabulary._SYNONYMS.get(st, ()))
    return {vocabulary._family_root(x) for x in vocabulary._hard(out)}


def _wt(t, weights):
    w, default = weights
    return w.get(t, default) if w else 1.0


# ------------------------------------------------------------ the user's record

_LEGAL = re.compile(
    r"[,\s]+(?:ltd\.?|limited|inc\.?|llc|gmbh|s\.?r\.?l\.?|"
    r"s\.?p\.?a\.?|plc|co\.?|corp\.?|ag|bv|sa|sas|s\.a\.s\.?|pvt\.?|private|"
    r"se|oy|ab|as|aps|nv|kg|ug)$",
    re.I,
)


_GENERIC_ORG = {
    "software",
    "development",
    "solutions",
    "technologies",
    "technology",
    "group",
    "systems",
    "consulting",
    "services",
    "labs",
    "digital",
    "international",
    "holding",
    "company",
}


def org_name(org):
    """'Northwind Analytics Ltd' -> 'Northwind'; 'Contoso Consulting Inc.' -> 'Contoso'."""
    o = _LEGAL.sub("", org.strip()).strip(" ,")
    words = o.split()
    if len(words) > 1 and all(w.lower() in _GENERIC_ORG for w in words[1:]):
        first = words[0]
        if (first.isupper() and len(first) >= 3) or re.search(r"[a-z][A-Z]|^[A-Z]{2,}[a-z]", first):
            return first
    return o


def with_article(org):
    first = org.split()[0].lower() if org else ""
    if first in (
        "university",
        "università",
        "universität",
        "universidad",
        "université",
        "institute",
        "college",
        "school",
    ) or re.search(r"\s(?:of|di|de|der|for)\s", org):
        return "the " + org
    return org


def _indef(phrase):
    return ("an " if re.match(r"(?i)[aeio]|u(?!ni|s[aeiou])|hon|hour", phrase) else "a ") + phrase


def role_phrase(role):
    """'Technical Consultant / ServiceNow Intern' -> 'technical consultant and
    ServiceNow intern'."""
    words = []
    for w in re.split(r"\s+", role.replace("/", " and ").replace("&", "and")):
        if w and w[0].isupper() and w[1:].islower() and w.lower() not in prose._PROPER:
            w = w.lower()
        words.append(w)
    return " ".join(" ".join(words).split())


def _entry_dates(paren):
    found = re.findall(
        r"(?:(\d{1,2})/)?(?:(\d{1,2})/)?(\d{4})|(current|present|now|ongoing)", paren or "", re.I
    )
    out = []
    for d1, d2, y, cur in found:
        if cur:
            out.append((9999, 12))
        else:
            month = int(d2 or d1 or 1) if (d2 or d1) else 1
            out.append((int(y), month if 1 <= month <= 12 else 1))
    return out


def record_entries(sections: Sections) -> list[dict]:
    out = []
    for sec in ("experience", "publications", "projects"):
        block = sections.get(sec) or {}
        tools = block.get("tools") or {}
        for title, bullets in (block.get("groups") or {}).items():
            bullets = [b for b in bullets if b and not re.match(r"(?i)^(what|link)\b", b)]
            if not bullets:
                continue
            m = re.match(r"^(.*?)\s+[—–]\s+(.*?)(?:\s*\(([^)]*)\))?\s*$", title)
            head, org, paren = (m.group(1), m.group(2), m.group(3)) if m else (title, "", "")
            dates = _entry_dates(paren)
            out.append(
                dict(
                    section=sec,
                    title=title,
                    head=head.strip(),
                    org=(org or "").strip(),
                    paren=paren or "",
                    start=dates[0] if dates else (0, 0),
                    end=dates[-1] if dates else (0, 0),
                    bullets=list(bullets),
                    tools=list(tools.get(title, [])),
                )
            )
    return out


# ------------------------------------------------------------ the user's lines, said plainly

_REWORD = [
    (r"^Assisted (?:in|with) ", ["helped with "]),
    (r"^Aided (?:in|with) ", ["helped with "]),
    (r"^Supported ", ["helped with ", "supported "]),
    (r"^Conducted ", ["carried out ", "conducted "]),
    (r"^Collaborated ", ["worked "]),
    (r"^Utili[sz]ed ", ["used "]),
    (r"^Managed ", ["managed ", "handled "]),
    (r"^Performed ", ["carried out ", "performed "]),
]


def bullet_clause(bullet, rng, used=None):
    """A bullet as the tail of 'I ...': lower-case verb, no parentheticals.
    `used` collects the verbs already said in this paragraph, so two lines
    never both come out as 'helped with'."""
    b = re.sub(r"\s*\([^)]*\)", "", bullet).strip().rstrip(".")
    used = set() if used is None else used
    for pat, choices in _REWORD:
        if re.match(pat, b):
            fresh = [c for c in choices if c not in used]
            pick = rng.choice(fresh) if fresh else None
            if pick:
                b = re.sub(pat, pick, b, count=1)
                used.add(pick)
            break
    first, _, rest = b.partition(" ")
    if first[:1].isupper() and first[1:].islower():
        first = first.lower()
    b = (first + " " + rest).strip()
    b = re.sub(r" to support ", " for ", b)
    return b


def is_action(bullet):
    first = bullet.split(" ", 1)[0].lower()
    return first.endswith("ed") or first in prose._CV_VERBS


def join_clauses(parts):
    if len(parts) == 1:
        return parts[0]
    if len(parts) == 2:
        return f"{parts[0]} and {parts[1]}"
    return ", ".join(parts[:-1]) + f", and {parts[-1]}"


def join_names(names):
    names = list(names)
    if len(names) <= 1:
        return "".join(names)
    return ", ".join(names[:-1]) + " and " + names[-1]


# ------------------------------------------------------------ matching


def _tool_in(tool, text):
    t = re.escape(tool)
    if tool.lower() in ("c", "r", "go"):
        # A lone capital C is the language only when it is not C++/C#/C-level.
        return re.search(r"(?<![\w+#/-])" + t + r"(?![\w+#-])", text) is not None
    return re.search(r"(?<![\w+#])" + t + r"(?![\w+#])", text, re.I) is not None


_COMMON_TOOLS = (
    "Python",
    "SQL",
    "JavaScript",
    "TypeScript",
    "Java",
    "C++",
    "C#",
    "Go",
    "Rust",
    "R",
    "MATLAB",
    "Excel",
    "Tableau",
    "Power BI",
    "Docker",
    "Kubernetes",
    "Linux",
    "AWS",
    "Azure",
    "GCP",
    "Git",
    "Oracle",
    "PostgreSQL",
    "MySQL",
    "MongoDB",
    "Spark",
    "Pandas",
    "NumPy",
    "TensorFlow",
    "PyTorch",
    "Scikit-learn",
    "ServiceNow",
    "Salesforce",
    "SAP",
    "Arduino",
    "React",
    "Node.js",
)


def posting_tools(job, sections):
    """The user's tools that this posting names, in the order the posting names them."""
    text = " ".join(
        [
            job.get("title", "") or "",
            job.get("tags", "") or "",
            " ".join(t for _, t in advert.posting_lines(job.get("description") or "")),
        ]
    )
    known = []
    skills = sections.get("skills") or {}
    for block in [skills.get("bullets") or []] + list((skills.get("groups") or {}).values()):
        known += [b.split("—")[0].split(" - ")[0].strip() for b in block]
    for sec in ("experience", "publications", "projects"):
        for tools in ((sections.get(sec) or {}).get("tools") or {}).values():
            known += tools
        # A tool the user's lines name in passing ("...pipeline in Python") is the user's
        # too, with or without a skills list.
        for lines in ((sections.get(sec) or {}).get("groups") or {}).values():
            known += [t for t in _COMMON_TOOLS if any(_tool_in(t, ln) for ln in lines)]
    seen, found = set(), []
    for tool in known:
        key = tool.lower()
        if key in seen or len(tool) > 30:
            continue
        seen.add(key)
        m = _tool_in(tool, text)
        if m:
            pos = text.lower().find(key)
            found.append((pos if pos >= 0 else 10**6, tool))
    return [t for _, t in sorted(found)]


_KIND_WEIGHT = {"duty": 1.0, "need": 1.0, "bonus": 0.5, "text": 0.6, "title": 1.2}


def match_record(job: Job, sections: Sections, weights=None) -> list[dict]:
    """Score every entry of the user's record against this posting.

    Returns entries (best first), each with its bullets ranked and the
    posting line each one answers best."""
    weights = weights or term_weights()
    needs = [("title", job.get("title", "") or "")] + advert.posting_needs(job)
    if len(needs) < 3:
        # A snippet: every sentence of it counts.
        needs += [("text", t) for _, t in advert.posting_lines(job.get("description") or "")]
    # "computer-vision" on the user's CV and "computer vision" in the advert are
    # the same words.
    unhyphen = lambda x: re.sub(r"(?<=[A-Za-z])-(?=[A-Za-z])", " ", x or "")
    need_terms = [(k, t, _wterms(unhyphen(t))) for k, t in needs]
    tools_named = {t.lower() for t in posting_tools(job, sections)}
    out = []
    for e in record_entries(sections):
        ranked = []
        for b in e["bullets"]:
            bt = _wterms(unhyphen(b))
            best, best_line, best_kind = 0.0, None, None
            for k, t, nt in need_terms:
                shared = bt & nt
                s = sum(_wt(x, weights) for x in shared) * _KIND_WEIGHT.get(k, 0.6)
                if s > best:
                    best, best_line, best_kind = s, t, k
            ranked.append(dict(bullet=b, score=best, line=best_line, kind=best_kind))
        ranked.sort(key=lambda r: -r["score"])
        tools = [t for t in e["tools"] if t.lower() in tools_named]
        tool_score = (
            sum(_wt(_wterms(t).pop() if _wterms(t) else t.lower(), weights) for t in tools) * 0.6
        )
        score = sum(r["score"] for r in ranked[:3]) + tool_score
        if e["section"] == "publications":
            score *= 0.8
        out.append(dict(e, ranked=ranked, tools_named=tools, score=score))
    # Most recent first among equals, so an empty match still cites real work.
    out.sort(key=lambda e: (-round(e["score"], 3), -e["end"][0], -e["end"][1]))
    return out


_VERB_TERMS = None


_LEAD_VERBS = {"lead", "manage", "oversee", "hire", "mentor", "direct", "own", "drive", "head"}


def pick_wish(job, sections, used, weights):
    """The duty the user would most like to take on: the one nearest the user's own
    work, else the first the posting lists. Leading people is left to the
    posting when there is anything else to choose."""
    mine = set()
    for e in record_entries(sections):
        for b in e["bullets"]:
            mine |= _strict(b)
    mine -= _VERB_TERMS or set()
    best, best_score = None, -1.0
    desc = job.get("description") or ""
    lines = [t for k, t in advert.posting_needs(job) if k == "duty"]
    if len(desc) >= DESC_CUT_AT and lines:
        lines = lines[:-1]  # the last line of a cut posting is cut too
    for n, t in enumerate(lines):
        d = advert.duty_clause(t)
        if not d or d in used or len(d.split()) > 14:
            continue
        if re.search(
            r"(?i)\b(?:incl|etc|e\.g|i\.e|approx)\.?$|\b(?:to \w+|to|and|"
            r"or|of|for|with|the|a|an|in|on|by|whether|across|as)$",
            d,
        ):
            continue  # cut short: "...and checks to determine"
        last = d.split()[-1].lower()
        if last in advert.DUTY_VERBS or last in (
            "say",
            "determine",
            "decide",
            "know",
            "see",
            "make",
            "get",
            "find",
            "explain",
            "tell",
            "show",
            "do",
        ):
            continue  # "review other experts' solutions and say"
        if re.search(r",\s+(?:%s)\b" % "|".join(sorted(advert.DUTY_VERBS)), d, re.I):
            continue  # "build forecasting models, detect anomalies"
        if re.match(r"(?i)^\w+ as\b|^work across\b", d):
            continue  # "deliver as a technical lead", "work across
            # multiple areas": nothing to want
        s = sum(_wt(x, weights) for x in (_strict(d) & mine)) - n * 0.01
        if d.split()[0] in _LEAD_VERBS:
            s -= 5
        if s > best_score:
            best, best_score = d, s
    return best


DESC_CUT_AT = 3990  # descriptions stored by the old 4,000-char limit


def _strict(text):
    """Words as written, no synonyms: for saying 'this duty is that work'.
    The wide match lends 'Python' the words 'data' and 'ml', which is right
    for ranking and wrong for putting a sentence next to a duty."""
    return {vocabulary._family_root(s) for s in vocabulary._hard(prose._stems(text or ""))}


def pick_duty(job, entry, used, weights):
    """The posting duty this entry's work speaks to most, as a clause, and
    how strongly. Only the content words count: two lines that share
    'design' or 'data' are not about the same work."""
    global _VERB_TERMS
    if _VERB_TERMS is None:
        _VERB_TERMS = _strict(" ".join(advert.DUTY_VERBS)) | _strict(
            "design designing implementation development support management "
            "evaluation testing building analysis processing data large new "
            "quality high business application applications real world"
        )
    et = set()
    for r in entry["ranked"][:3]:
        et |= _strict(r["bullet"])
    et -= _VERB_TERMS
    best, best_score = None, 0.0
    for k, t in advert.posting_needs(job):
        if k != "duty":
            continue
        d = advert.duty_clause(t)
        if not d or d in used:
            continue
        shared = _strict(d) & et
        # One shared word is a coincidence ('accuracy', 'center'); two is
        # the same kind of work.
        s = sum(_wt(x, weights) for x in shared) if len(shared) >= 2 else 0.0
        if s > best_score:
            best, best_score = d, s
    return best, best_score
