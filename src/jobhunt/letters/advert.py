"""Reading a job posting: sections, needs, duties as clauses."""

import html
import re

from jobhunt.models import Job

# ================================================================ the letter
#
# Composed in code, not written by the model. Seventy letters that went out
# (build e3318763) showed what the model-written route produced once every
# false sentence was cut: three bullets recited as "I did X. I did Y.", the
# same coursework sentence in 44 of them, "the work above is what sits
# closest to it in my record" in a third, and gaps volunteered in 43%. The
# model's prose kept failing the truth checks, and what was left was the
# fallback scaffolding.
#
# So the letter is built the way a person writes one from a CV: pick the
# work that answers this posting, say it plainly with where and as what it
# was done, name the posting's tools the user actually used, say which part of the
# job the user would most like to do, and sign off. Every sentence about the user is a
# facts.md line, reworded only at the verb ("Assisted in" -> "helped with");
# every sentence about the job is one of the posting's own duties. Wording
# varies per job, seeded by the posting, so letters to one company differ.
# The model still answers the screening questions.

# ------------------------------------------------------------ the posting

_HEAD_KINDS = (
    (
        "other",
        r"about (?:us|the company|the team|[A-Z][\w&.-]+)|who we are|"
        r"benefits|what we offer|what(?:'|’)?s in it for you|perks|"
        r"why (?:join|work)|compensation|salary|our values|our culture|"
        r"equal (?:employment )?opportunit|diversity|how to apply|"
        r"application process|wir bieten|unser angebot|das bieten wir|"
        r"cosa offriamo|offriamo|our offer|we offer|the package|"
        r"interview process|hiring process|location|"
        r"additional information|privacy",
    ),
    (
        "bonus",
        r"nice[- ]to[- ]haves?|bonus(?: points)?|preferred(?: qualifications| skills)?|"
        r"(?:it(?:'|’)?s )?a plus|pluses|wünschenswert|von vorteil|"
        r"gradit[oi]|costituisce un plus|even better|extra credit",
    ),
    (
        "need",
        r"requirements?|qualifications|required (?:skills|qualifications)|"
        r"minimum qualifications|basic qualifications|"
        r"what you(?:'|’)?ll bring|what you bring|what we(?:'|’)?re looking for|"
        r"what we are looking for|who you are|about you|you have|"
        r"you (?:might|may) be a good fit|you(?:'|’)?re a (?:good|great) fit|"
        r"skills(?: and experience)?|must[- ]haves?|your profile|profile|"
        r"experience|dein profil|ihr profil|das bringst du mit|"
        r"was du mitbringst|was sie mitbringen|anforderungen|requisiti|"
        r"competenze(?: richieste)?|il tuo profilo|cosa cerchiamo|"
        r"what we need|ideal candidate|you should have|you will have|"
        r"you(?:'|’)?ll have|you are",
    ),
    (
        "duty",
        r"what you(?:'|’)?ll (?:be )?do(?:ing)?|what you will (?:be )?do(?:ing)?|"
        r"what you(?:'|’)?ll work on|what you will work on|"
        r"(?:key |your |main )?responsibilities|the role|about the role|"
        r"your role|role overview|in this role(?:,? you will)?|"
        r"day[- ]to[- ]day|what you(?:'|’)?ll be responsible for|"
        r"your mission|your impact|the job|job description|"
        r"what you(?:'|’)?ll achieve|deine aufgaben|ihre aufgaben|"
        r"aufgaben|das erwartet dich|responsabilità|cosa farai|"
        r"attività|mansioni|your tasks|tasks|the opportunity|overview|"
        r"what the job involves|you will",
    ),
)


_HEAD_RE = [(k, re.compile(r"^(?:%s)\b" % p, re.I)) for k, p in _HEAD_KINDS]


_BULLET_SPLIT = re.compile(r"(?:(?<=[\s:.;!?])|^)(?:[-•*·▪●◦–]|\d{1,2}[.)])\s+(?=[A-Za-zÀ-ÿ(])")


def posting_lines(desc: str) -> list[tuple[str, str]]:
    """The posting as lines, each a heading, a bullet or a sentence."""
    text = desc or ""
    if "&lt;" in text:
        text = html.unescape(text)
    if re.search(r"<(?:p|li|br|div|ul|ol|h\d)\b", text, re.I):
        text = re.sub(r"(?i)<li\b[^>]*>", "\n• ", text)
        text = re.sub(r"(?i)</?(?:p|div|br|ul|ol|h\d|tr|section)\b[^>]*>", "\n", text)
        text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text).replace("\xa0", " ").replace("\u2011", "-").replace("\u2010", "-")
    out = []
    for raw in text.split("\n"):
        raw = " ".join(raw.split())
        if not raw:
            continue
        # Plain-text feeds flatten lists into " - item - item".
        parts = _BULLET_SPLIT.split(raw)
        for i, part in enumerate(parts):
            part = part.strip()
            if not part:
                continue
            bullet = i > 0 or raw.startswith("•")
            out.extend(_split_heads(part.lstrip("• ").strip(), bullet))
    return out


def _split_heads(chunk, bullet):
    """A chunk may begin with an inline heading: 'WHAT YOU'LL DO: - ...',
    'Required Qualifications A BS in...'. Return [(kind, text, is_head)]."""
    res = []
    if bullet:
        return [("item", s) for s in _post_sentences(chunk)]
    # heading alone on its line
    words = chunk.rstrip(":").split()
    if len(words) <= 9 and not re.search(r"[.!?]$", chunk):
        for kind, rx in _HEAD_RE:
            if rx.match(chunk.strip().strip(":")):
                return [("head:" + kind, chunk.rstrip(":"))]
        if chunk.endswith(":") or chunk.isupper():
            return [("head:unknown", chunk.rstrip(":"))]
    # inline headings inside running text
    pos = 0
    pieces = []
    for m in re.finditer(r"([A-Z][A-Za-z'’ /&-]{2,60}?):\s", chunk):
        label = m.group(1)
        for kind, rx in _HEAD_RE:
            # the label's tail is the heading: "The Role: We are..."
            tail = label.split(". ")[-1]
            if rx.match(tail) and len(tail.split()) <= 8:
                pieces.append((m.start() + len(label) - len(tail), m.end(), kind, tail))
                break
    for start, end, kind, label in pieces:
        before = chunk[pos:start].strip()
        if before:
            res.extend(("text", s) for s in _post_sentences(before))
        res.append(("head:" + kind, label))
        pos = end
    rest = chunk[pos:].strip()
    if rest:
        res.extend(("text", s) for s in _post_sentences(rest))
    return res


def _post_sentences(t):
    t = t.strip()
    parts = re.split(r"(?<=[a-z0-9)%][.!?])\s+(?=[A-Z])", t)
    return [p.strip() for p in parts if p.strip()]


_NEED_CUE = re.compile(
    r"\b(experience (?:with|in|of|using|building)|knowledge of|proficien|"
    r"familiar(?:ity)? with|degree|background in|skills? in|understanding of|"
    r"ability to|fluent|fluency|you have|you bring|must have|required|"
    r"years of|hands-on|expertise|strong|solid|comfortable with|track record)\b",
    re.I,
)


_DUTY_CUE = re.compile(
    r"^(?:you will|you(?:'|’)ll|you would|you(?:'|’)d|responsible for|"
    r"in this role,? you(?: will|(?:'|’)ll)?)\b",
    re.I,
)


DUTY_VERBS = set(
    """analyse analyze architect assess assist automate build
collaborate communicate conduct configure contribute coordinate create debug
define deliver deploy design develop document drive ensure establish evaluate
own help identify implement improve integrate investigate lead maintain manage
monitor optimise optimize partner participate perform plan prepare process
prototype research resolve review run scale ship shape solve support take
test train translate troubleshoot turn use validate work write collect clean
model visualise visualize report present explore extend mentor operate
administer audit benchmark craft curate engineer enhance execute facilitate
gather handle install integrate iterate launch measure migrate negotiate
organise organize oversee produce provide publish refactor tune upgrade
detect forecast estimate track triage respond escalate schedule sell coach
interview recruit hire onboard advise consult inspect repair diagnose
compute calculate classify label annotate rate rank compare summarise
summarize draft edit translate localize localise""".split()
)


def posting_needs(job: Job) -> list[tuple[str, str]]:
    """[(kind, text)] where kind is duty / need / bonus. Lines under 'about us'
    and 'benefits' are dropped; with no headings at all, sentences are sorted
    by what they say."""
    lines = posting_lines(job.get("description") or "")
    section = None
    out = []
    for kind, text in lines:
        if kind.startswith("head:"):
            section = kind[5:]
            continue
        if section == "other":
            continue
        if re.search(r"https?://|www\.|@\w+\.\w", text):
            continue
        words = text.split()
        if len(words) < 3:
            continue
        k = section if section in ("duty", "need", "bonus") else None
        if k is None or section == "unknown":
            if _DUTY_CUE.search(text) or (kind == "item" and words[0].lower() in DUTY_VERBS):
                k = "duty"
            elif _NEED_CUE.search(text):
                k = "need"
            else:
                k = "text"
        if k == "need" and _DUTY_CUE.search(text):
            k = "duty"
        out.append((k, text))
    return out


# ------------------------------------------------------------ duties as clauses

_ING_IRREG = {
    "run": "running",
    "plan": "planning",
    "ship": "shipping",
    "set": "setting",
    "get": "getting",
    "map": "mapping",
    "lie": "lying",
    "die": "dying",
    "be": "being",
    "see": "seeing",
}


def gerund(verb):
    v = verb.lower()
    if v in _ING_IRREG:
        return _ING_IRREG[v]
    if v.endswith("ie"):
        return v[:-2] + "ying"
    if v.endswith("e") and not v.endswith(("ee", "ye", "oe")):
        return v[:-1] + "ing"
    return v + "ing"


def ing_clause(d):
    """'design and implement X' -> 'designing and implementing X'."""
    words = d.split()
    out, i, verbs = [], 0, 0
    while i < len(words):
        w = words[i].rstrip(",")
        if w.lower() in DUTY_VERBS and (
            i == 0 or out and out[-1] in ("and", "or") or words[i - 1].endswith(",")
        ):
            out.append(gerund(w) + ("," if words[i].endswith(",") else ""))
            verbs += 1
        elif (
            w.lower() in ("and", "or")
            and verbs
            and i + 1 < len(words)
            and words[i + 1].rstrip(",").lower() in DUTY_VERBS
        ):
            out.append(w)
        else:
            out.extend(words[i:])
            break
        i += 1
    return " ".join(out)


_CLAUSE_CUT = re.compile(
    r",?\s+(?:ensuring|including|such as|to ensure|so that|while|"
    r"in order to|with a focus on|with an emphasis on|and ensure|e\.g\.|i\.e\.|"
    r"as well as|which|that will|across all|when|whenever|where|if|once|"
    r"not just|not only|rather than|all while)\b.*$|,\s+not\b.*$|,\s+[a-z]+ing\b.*$|"
    r"\s*[;:(].*$|\s+[-–—]\s.*$",
    re.I,
)


def duty_clause(text):
    """'Design and implement query routing logic for sharded databases' ->
    ('design and implement query routing logic for sharded databases').
    None when the line is not a plain imperative we can quote."""
    # One sentence: "...trends and performance. 2." is a numbered list
    # flattened into the line.
    t = re.split(r"(?<=[a-z0-9)])[.!?]\s+", text.strip())[0].strip().rstrip(".;:,")
    # "Data Security & Privacy Controls: Evaluate and recommend ..." - the
    # label is a heading; the duty is what follows it.
    m = re.match(r"^[A-Z][^:]{2,60}:\s+(\S.*)$", t)
    if m and m.group(1).split(" ", 1)[0].lower() in DUTY_VERBS:
        t = m.group(1)
    t = re.sub(
        r"^(?:you will|you(?:'|’)ll|you would|you(?:'|’)d|"
        r"in this role,? you(?: will|(?:'|’)ll)?|"
        r"(?:be )?responsible for)\s+",
        "",
        t,
        flags=re.I,
    )
    if re.match(r"(?i)^be\b", t):
        return None
    t = _CLAUSE_CUT.sub("", t).strip().rstrip(".;:,")
    words = t.split()
    if not 4 <= len(words) <= 18:
        return None
    first = words[0].lower()
    if first.endswith("ing") and first[:-3] in DUTY_VERBS | {"writ", "us"}:
        return None  # gerund lines read oddly after "someone to"
    if first not in DUTY_VERBS:
        return None
    if re.search(r"\b(?:we|our|us|you|your)\b", t, re.I) and not re.search(
        r"\b(?:our|your) (?:team|customers?|clients?|users?|product|"
        r"platform|engineers?|stakeholders?)\b",
        t,
        re.I,
    ):
        return None
    if re.search(
        r"(?i)\b(?:that|this|these|those|such|it|its|them|their|"
        r"they|he|she|above|below|following)\b",
        t,
    ):
        return None  # points at something we did not quote
    caps = [w for w in words[1:] if w[:1].isupper()]
    if len(caps) >= 2 and len(caps) * 2 >= len(words) - 1:
        return None  # "Own the Story Lifecycle": a label, not a duty
    if any(w.isupper() and len(w) > 4 for w in words):
        return None  # shouting headings glued to the line
    if t.count("/") > 1 or re.search(r"\betc\b|…|\.\.\.|\b(?:[A-Za-z]\.){2,}", t):
        return None
    words[0] = first
    t = " ".join(words)
    # "our team" -> "the team": the letter is written to them.
    t = re.sub(r"\bour\b", "your", t, flags=re.I)
    return t
