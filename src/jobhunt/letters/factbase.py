"""Reading facts.md: the only source of claims about the user."""

import re

from jobhunt.letters import prose
from jobhunt.models import Sections

# ---------------------------------------------------------------- facts

_COMMENT_RE = re.compile(r"<!--.*?(?:-->|\Z)", re.S)


def parse_facts(text: str) -> Sections:
    """Split facts.md into sections and pull out the usable bullets.

    Deliberately forgiving: this file is hand-maintained, so a stray blank
    section or an odd heading must not crash a batch run at 2am.
    """
    sections, current, sub = {}, None, None
    # Comments span lines; skipping by prefix only dropped the first one, so
    # the middle of a note could be read as a permitted fact.
    for raw in _COMMENT_RE.sub("", text).splitlines():
        line = raw.rstrip()
        stripped = line.strip()
        if stripped.startswith("<!--") or stripped.startswith("-->"):
            continue
        m2 = re.match(r"^##\s+(.+)$", line)
        m3 = re.match(r"^###\s+(.+)$", line)
        if m2 and not m3:
            current = m2.group(1).strip().lower()
            sections.setdefault(current, {"bullets": [], "groups": {}})
            sub = None
            continue
        if m3 and current:
            sub = m3.group(1).strip()
            # "### <project name>" is the template's placeholder, not a heading.
            if re.match(r"^<.+>$", sub) or "TODO" in sub:
                sub = None
                continue
            sections[current]["groups"].setdefault(sub, [])
            continue
        # "tools: Python, Arduino, MATLAB" under a ### entry. Kept as the
        # entry's metadata, never as a bullet — a resume's experience section
        # should not contain a line that is just a list of nouns.
        #
        # This exists because the bullets say what a project was ABOUT and
        # never what it was built WITH: "Assisted in designing and testing an
        # ML-based sensor" is embedded C, signal processing and Python, and
        # none of those three words are in it. A C++ or embedded posting
        # therefore matched nothing, and every letter fell back to "which I
        # work in, though it is not the same work" — hedging about work the user
        # had actually done. Nobody writes the stack into a paper abstract.
        if current and sub and re.match(r"^-?\s*tools?\s*:", stripped, re.I):
            listed = stripped.split(":", 1)[1]
            if "TODO" not in listed:
                tools = [t.strip(" .") for t in re.split(r"[,;/]| and ", listed)]
                sections[current].setdefault("tools", {})[sub] = [t for t in tools if t]
            continue
        if current and stripped.startswith("-"):
            item = stripped.lstrip("-").strip()
            if not item or item.startswith("tags:"):
                continue
            if re.match(r"^<.+>$", item):  # unfilled placeholder
                continue
            if (
                item.endswith(":") or re.match(r"^[\w_ ]+:\s*$", item)
            ) and current != "screening_answers":
                continue  # "phone:" with nothing after it
            if "TODO" in item:
                continue  # not yet written ⇒ not a fact
            if sub:
                sections[current]["groups"][sub].append(item)
            else:
                sections[current]["bullets"].append(item)

    # Learn the proper nouns from the file itself, so _decapitalise does not
    # lowercase a tool's name. Only the skills section: a capitalised word at
    # the start of a sentence elsewhere ("Led preprocessing") proves nothing.
    for group in ((sections.get("skills") or {}).get("groups") or {}).values():
        for item in group:
            name = item.split("—")[0].split(" - ")[0].strip()
            for word in re.findall(r"[^\W\d_]+", name):
                # "spaCy" would otherwise teach it that "tools" is a
                # proper noun and stop "Tools and platforms" lowercasing.
                if word[:1].isupper() and word.lower() not in prose._NOT_PROPER:
                    prose._PROPER.add(word.lower())
    return sections


def facts_identity(sections):
    out = {}
    for item in sections.get("identity", {}).get("bullets", []):
        if ":" in item:
            k, _, v = item.partition(":")
            if v.strip():
                out[k.strip().lower()] = v.strip()
    # identity is often written as bare "key: value" lines, not bullets
    return out


def identity_from_text(text):
    out = {}
    block = re.search(
        r"^##\s+identity\s*$(.*?)^##\s", _COMMENT_RE.sub("", text), re.M | re.S | re.I
    )
    if not block:
        return out
    for line in block.group(1).splitlines():
        line = line.strip().lstrip("-").strip()
        if ":" in line:
            k, _, v = line.partition(":")
            k = k.strip().lower()
            # A field is a name, not a sentence: "...on purpose" is prose.
            if v.strip() and "TODO" not in v and "." not in k and len(k.split()) <= 4:
                out[k] = v.strip()
    return out


def strip_todos(text: str) -> str:
    """What the model sees. An unwritten line is not a fact and must not be
    offered as one, or it ends up quoted on a resume."""
    # Comments are notes to the user, not facts: one in projects ("from earlier
    # chats you have a local AI voice and call-transcription pipeline")
    # reached a screening answer as "where I previously worked on AI voice
    # and call-transcription pipelines" at the company in the posting.
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    keep = [ln for ln in text.splitlines() if "TODO" not in ln]
    return "\n".join(keep)


def all_fact_strings(sections):
    """Every claim the drafter is allowed to make, flattened."""
    out = []
    for name, sec in sections.items():
        out.extend(sec["bullets"])
        for group, bullets in sec["groups"].items():
            out.append(group)
            out.extend(bullets)
    return [s for s in out if s]


def facts_is_filled(sections):
    body = [
        s
        for name, sec in sections.items()
        if name != "identity"
        for s in sec["bullets"] + [b for g in sec["groups"].values() for b in g]
    ]
    return len(body) >= 5
