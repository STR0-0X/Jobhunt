"""Composes answers to screening questions."""

import re

from jobhunt.letters import composer, work_record
from jobhunt.models import Job, Sections


def screening_questions(sections):
    """[(question, the user's own answer or "")] from facts.md's screening section.
    A line the user has answered themselves ("- Why remote? I live in...") is used
    as the user wrote it."""
    out = []
    for b in (sections.get("screening_answers") or {}).get("bullets") or []:
        m = re.match(r"^(.*?[?:])\s+(\S.*)$", b.strip())
        if m:
            out.append((m.group(1).rstrip(":").strip(), m.group(2).strip()))
        else:
            out.append((b.strip().rstrip(":").strip(), ""))
    return [(q, a) for q, a in out if q]


_FIELD_WORDS = {
    "data": "data",
    "databases": "databases",
    "ml": "AI and machine learning",
    "nlp": "language technology",
    "it": "IT",
    "security": "security",
    "software": "software",
    "embedded": "embedded systems",
    "research": "research",
}


def his_tools(sections):
    """Every tool the user's facts name: skills lists, entry tools, and the common
    tools the user's lines mention in passing."""
    known = []
    skills = sections.get("skills") or {}
    for block in [skills.get("bullets") or []] + list((skills.get("groups") or {}).values()):
        for b in block:
            head = b.split("—")[0].split(" - ")[0]
            known += [t.strip() for t in re.split(r",|;|\band\b", head) if t.strip()]
    for sec in ("experience", "publications", "projects"):
        for tools in ((sections.get(sec) or {}).get("tools") or {}).values():
            known += tools
        for lines in ((sections.get(sec) or {}).get("groups") or {}).values():
            known += [
                t
                for t in work_record._COMMON_TOOLS
                if any(work_record._tool_in(t, ln) for ln in lines)
            ]
    seen, out = set(), []
    for t in known:
        t = t.strip().rstrip(".")
        if t and t.lower() not in seen and len(t) <= 30:
            seen.add(t.lower())
            out.append(t)
    return out


_TOOL_QUESTION = re.compile(
    r"(?i)(?:experience|familiarity|proficiency|expertise|worked)\s+"
    r"(?:\w+\s+){0,3}?(?:with|using|in)\s+(?:tools\s+(?:like|such\s+as)\s+)?"
    r"(.+?)\s*(?:\?|\.|$)"
)


def question_tools(question):
    """The tools a question names: "Tell us about your experience with
    Cribl, Onum, Observo, Darabahn, or similar tools?" -> the four."""
    m = _TOOL_QUESTION.search(question or "")
    if not m:
        return []
    listed = re.sub(
        r"(?i)\b(?:or|and|any|other|similar|comparable|related|"
        r"equivalent|tools?|platforms?|technolog(?:y|ies)|"
        r"solutions?|products?|etc|e\.g)\b\.?",
        ",",
        m.group(1),
    )
    names = [n.strip(" ,.;:()/") for n in re.split(r"[,/;()]", listed)]
    # Product names: a capital, a digit or a symbol in them. "data
    # pipelines" is a topic, not a tool, and is not a list of names.
    return [
        n
        for n in names
        if n and len(n) <= 30 and re.search(r"[A-Z0-9+#]", n) and len(n.split()) <= 3
    ]


def compose_tool_answer(question: str, job: Job, sections: Sections, weights=None) -> str | None:
    """The user's answer to "Tell us about your experience with X, Y or similar
    tools": the ones the user has used and where, or plainly that the user has not used
    them and the nearest thing the user has done. None if the question names no
    tools."""
    # "How many years...", "Rate your experience 1-5": a number, not a story.
    if re.search(r"(?i)how (?:many|much|long)|\byears?\b|\brate\b|scale|level", question or ""):
        return None
    named = question_tools(question)
    if not named:
        return None
    mine = his_tools(sections)
    have = [
        t
        for t in named
        if any(work_record._tool_in(t, m) or work_record._tool_in(m, t) for m in mine)
    ]
    lacking = [t for t in named if t not in have]
    try:
        ranked = work_record.match_record(
            dict(job, description=(job.get("description") or "") + "\n" + question),
            sections,
            weights,
        )
    except Exception:
        ranked = []
    rng = composer._letter_rng(dict(job, uid=str(job.get("uid", "")) + "#tools"))

    def where(e):
        if e["section"] == "experience":
            return f"as {work_record._indef(e['head'])} at {work_record.with_article(work_record.org_name(e['org']))}"
        if e["section"] == "projects":
            return f"on my own project {e['head']}"
        return "in a published paper"

    def best_line(e, tools=()):
        for r in e.get("ranked") or [dict(bullet=b) for b in e["bullets"]]:
            b = r["bullet"]
            if not work_record.is_action(b):
                continue
            if tools and not any(work_record._tool_in(t, b) for t in tools):
                continue
            return work_record.bullet_clause(b, rng)
        return None

    parts = []
    if have:
        hits = [
            e
            for e in ranked
            if any(work_record._tool_in(t, " ".join(e["bullets"] + e["tools"])) for t in have)
        ]
        line = None
        for e in hits:
            line = best_line(e, have) or best_line(e)
            if line:
                parts.append(
                    f"I've used {work_record.join_names(have)} {where(e)}, where I {line}."
                )
                break
        if not line:
            parts.append(f"I've used {work_record.join_names(have)}.")
        if lacking:
            parts.append(f"I haven't used {_join_or(lacking)} yet.")
        return " ".join(parts)
    parts.append(f"I haven't used {_join_or(named)} yet.")
    for e in ranked:
        line = best_line(e)
        if line:
            used = [t for t in e["tools"] if t in mine and not work_record._tool_in(t, line)][:3]
            if re.search(r"\b(?:using|with|in)\s+[A-Z]", line):
                used = []
            parts.append(
                f"The closest work I've done was {where(e)}, where I {line}"
                + (f", using {work_record.join_names(used)}" if used else "")
                + "."
            )
            break
    parts.append(f"I'd be glad to learn {'it' if len(named) == 1 else 'them'} on the job.")
    return " ".join(parts)


def _join_or(names):
    names = list(names)
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " or " + names[-1]


def compose_answers(job, sections, ident, letter, questions):
    """Answers to the user's screening questions, built like the letter: from the user's
    record and the posting, nothing else. Returns (answers, unanswered).

    The model's answers were the weakest part of every application: "Northport
    offers a vibrant tech community" in a dozen of them, "I am open to remote
    work as it offers flexibility", and one that placed the user at the company
    in the posting. Questions this cannot answer go back to the model.
    """
    rng = composer._letter_rng(dict(job, uid=str(job.get("uid", "")) + "#answers"))
    works = letter.get("_works") or []
    wish = letter.get("_wish")
    deg = letter.get("_degree")
    fields = [f for f in letter.get("_fields") or [] if f in _FIELD_WORDS]
    remote = letter.get("_remote_line")
    city = (ident or {}).get("city") or ""
    tz = ((ident or {}).get("timezone") or "").split(" ")[0]
    study = ""
    if deg:
        study = (
            f"a {deg['level']}"
            + (f" in {deg['subject']}" if deg["subject"] else "")
            + f" at {work_record.with_article(deg['school'])}"
        )

    def work_line(w, first_only=False):
        cl = w["clauses"][:1] if first_only else w["clauses"][:2]
        if w["section"] == "experience":
            return f"as {w['a_role']} at {w['where']}, where I {work_record.join_clauses(cl)}"
        if w["section"] == "projects":
            return f"on my own project {w['head']}, where I {work_record.join_clauses(cl)}"
        return f"in a paper published in {w['venue']}, for which I {work_record.join_clauses(cl)}"

    answers, left = [], []
    for q, own in questions:
        ql = q.lower()
        if own:
            answers.append({"question": q, "answer": own})
            continue
        a, known = "", True
        if re.search(
            r"why .*interest|why .*(?:this|the) (?:role|position|job)|"
            r"why do you want|why .*apply",
            ql,
        ):
            if works and wish:
                a = f"It's close to the work I did {work_line(works[0], True)}. " + rng.choice(
                    [
                        f"I'd especially like the chance to {wish}.",
                        f"Most of all, I'd like to {wish}.",
                    ]
                )
            elif works:
                a = (
                    f"It's close to the work I did {work_line(works[0])}, and "
                    f"I'd like to keep building on it."
                )
            elif wish and study:
                a = f"I'd like the chance to {wish}, alongside my studies: I'm doing {study}."
            # Nothing of the user's in the job's field and no duty to want: no
            # answer is better than "it fits what I'm studying" for sales.
        elif re.search(r"remote|northport|location|relocat|where .*(?:based|live)", ql):
            if city:
                a = (
                    f"I live in {city}"
                    + (f", where I'm doing my {deg['level']}" if deg and deg.get("current") else "")
                    + ", so I can work on site there or remotely"
                    + (f" on {tz}" if tz else "")
                    + "."
                )
                if remote:
                    a += f" I've worked remotely before: at {remote[0]} I {remote[1]}."
        elif re.search(r"achievement|proud|accomplish", ql):
            pubs = [w for w in works if w["section"] == "publications"]
            projs = [w for w in works if w["section"] == "projects"]
            if pubs:
                w = pubs[0]
                a = (
                    f"Publishing a paper in {w['venue']}, for which I "
                    f"{work_record.join_clauses(w['clauses'][:2])}."
                )
            elif projs:
                w = projs[0]
                a = (
                    f"{w['head']}, a project of my own, where I "
                    f"{work_record.join_clauses(w['clauses'][:2])}."
                )
            elif works:
                w = works[0]
                a = (
                    f"My work as {w['a_role']} at {w['where']}, where I "
                    f"{work_record.join_clauses(w['clauses'][:2])}."
                )
        elif re.search(r"looking for|next role|ideal (?:role|job)|career|goal", ql):
            # Not the wish again - the letter and the first answer said it.
            area = " and ".join(_FIELD_WORDS[f] for f in fields[:2])
            if works:
                w = works[0]
                at = (
                    f"as {w['a_role']} at {w['where']}"
                    if w["section"] == "experience"
                    else f"on {w['head']}"
                    if w["section"] == "projects"
                    else f"in my {w['venue']} paper"
                )
                a = (
                    f"A role{' in ' + area if area else ''} where I can build on "
                    f"what I did {at} and on my Master's, "
                    + rng.choice(
                        [
                            "with people I can learn from.",
                            "on problems that matter to the business.",
                            "with room to take on more over time.",
                        ]
                    )
                )
            elif area and study:
                a = f"A role in {area} where I can use what I'm learning in my studies."
        else:
            known = False
        if a:
            answers.append({"question": q, "answer": a, "_composed": True})
        elif not known:
            left.append(q)  # a question of the user's this cannot read
    return answers, left


def _poss(name):
    return name + ("'" if name.endswith("s") else "'s")


_JUNIOR = re.compile(
    r"(?i)\b(junior|graduate|grad|intern(ship)?|entry|trainee|"
    r"tirocini\w*|stage|werkstudent\w*|praktik\w*|apprentice|"
    r"early[- ]career|new grad)\b"
)
