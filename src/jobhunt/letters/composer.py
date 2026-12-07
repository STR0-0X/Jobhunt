"""Composes the cover letter from the record and the posting."""

import hashlib
import random
import re

from jobhunt.letters import (
    advert,
    evidence_lines,
    fit_paragraph,
    letter_body,
    screening,
    work_record,
)
from jobhunt.models import Draft, Job, Sections

# ------------------------------------------------------------ the letter


def _letter_rng(job):
    key = "|".join(str(job.get(k) or "") for k in ("uid", "url", "title", "company"))
    return random.Random(int(hashlib.md5(key.encode()).hexdigest()[:12], 16))


_TITLE_WORDS = {
    "initiativbewerbung": "role",
    "candidatura spontanea": "role",
    "tirocinio": "internship",
    "stage": "internship",
    "praktikum": "internship",
    "praktikant": "internship",
    "werkstudent": "working student position",
    "werkstudentin": "working student position",
}


def letter_title(title):
    """'Senior AI Engineer - Northport' -> 'Senior AI Engineer'; noun for it."""
    t = re.sub(r"\s*[\(\[][^)\]]*[\)\]]", "", title or "").strip()
    # flags and other pictographs: "DevOps Engineer W/M 🇪🇺". Between words
    # they separate the role from the sales pitch: "Senior Sales Executive
    # ⚡ SaaS, IoT & PropTech".
    parts = [x.strip() for x in re.split(r"[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F]+", t)]
    t = next((x for x in parts if len(x.split()) >= 1 and re.search(r"[A-Za-z]{3}", x)), "")
    # "100 % Remote DE", "Fully remote": where, not what
    t2 = re.sub(r"(?i)\s*\b(?:\d+\s*%\s*)?(?:fully\s+)?remote\b.*$", "", t).strip(" -|,–—")
    if len(t2.split()) >= 2:
        t = t2
    t = re.sub(
        r"(?i)\s*\b[mwfdxn]{1,2}\s*/\s*[mwfdxn]{1,2}(?:\s*/\s*[mwfdxnb]{1,2})*\b\s*$", "", t
    ).strip()
    t = re.sub(r"\bSr\.?(?=\s)", "Senior", t)
    t = re.sub(r"\bJr\.?(?=\s)", "Junior", t)
    t = re.sub(r"[!?]+", "", t).replace("\u2011", "-").replace("\u2010", "-")
    t = re.sub(r"\b([A-Z])\.([A-Z])\.", r"\1\2", t)  # "A.I." -> "AI"
    t = re.sub(r"\.(?=\s|$)", "", t)  # "DEC. 2026"
    t = re.sub(r"[‘’“”\"]", "", t).strip()
    parts = re.split(r"\s+[-|–—]\s+|\s+/\s+(?=remote|hybrid)", t, flags=re.I)
    t = parts[0].strip()
    # "Internship - UAV Robotics/Mechatronics": the first part only says
    # what kind of position; the second is the role.
    if len(parts) > 1 and t.lower() in (
        "internship",
        "intern",
        "stage",
        "tirocinio",
        "praktikum",
        "werkstudent",
        "werkstudentin",
        "traineeship",
        "apprenticeship",
    ):
        t = (
            parts[1].strip()
            + " "
            + ("Internship" if t.lower() not in ("werkstudent", "werkstudentin") else "")
        )
        t = t.strip()
    # "Staff Data Scientist, Ads" -> the role; "Director, License Assurance"
    # -> "Director of License Assurance", since "Director" alone is no role.
    head, _, tail = t.partition(",")
    if tail.strip():
        core = [
            w
            for w in head.split()
            if w.lower()
            not in (
                "senior",
                "junior",
                "staff",
                "principal",
                "associate",
                "lead",
                "chief",
                "deputy",
                "assistant",
                "vice",
            )
        ]
        t = head.strip() if len(core) >= 2 else f"{head.strip()} of {tail.strip()}"
    if t.isupper() and len(t) > 5:
        small = {"and", "or", "of", "the", "for", "in", "at", "to", "with"}
        t = re.sub(
            r"[A-Za-z]+",
            lambda m: (
                m.group(0).lower()
                if m.group(0).lower() in small and m.start() > 0
                else m.group(0)
                if len(m.group(0)) <= 3
                else m.group(0).capitalize()
            ),
            t,
        )
    noun = "role"
    first = t.split(" ", 1)[0].lower() if t else ""
    if first in _TITLE_WORDS and len(t.split()) > 1:
        noun = _TITLE_WORDS[first]
        t = t.split(" ", 1)[1]
        # "Stage nella nostra sede principale di Postal...": a sentence, not
        # a title. "the advertised internship" says it better.
        if re.search(
            r"(?i)\b(?:nella|nostra|nostro|presso|sede|della|degli|"
            r"nei|stabiliment\w*|bei|unserem|unserer)\b",
            t,
        ):
            t = ""
    if re.search(r"(?i)\binternship$", t) and len(t.split()) > 1:
        t, noun = t[: -len("internship")].strip(), "internship"
    elif re.search(r"(?i)\bintern$", t):
        noun = "position"
    words = t.split()
    if len(words) > 8:
        t = " ".join(words[:8])
    return t or "advertised", noun


_AI_WORDS = re.compile(
    r"(?i)\b(ai|ml|machine learning|deep learning|llms?|"
    r"artificial intelligence|robotic\w*|computer vision|"
    r"data scien\w+|neural|nlp|models?)\b"
)


_REMOTE_WORK = re.compile(
    r"(?i)remote[- ]first|fully remote|100% remote|"
    r"distributed (?:team|company)|time ?zones|async(?:hronous)?\b"
)


_REMOTE = re.compile(r"(?i)\bremote\b|\bwork from (?:home|anywhere)\b|\bdistributed team\b")


def _degree(sections):
    for title, bullets in ((sections.get("education") or {}).get("groups") or {}).items():
        m = re.match(r"^(.*?)\s+[—–]\s+(.*?)(?:\s*\(([^)]*)\))?\s*$", title)
        if not m:
            continue
        deg, school, paren = m.group(1), m.group(2), m.group(3) or ""
        level = (
            "Master's"
            if re.match(r"(?i)m\.?\s?sc|master|laurea magistrale|mba|m\.?eng", deg)
            else "Bachelor's"
            if re.match(r"(?i)b\.?\s?sc|bachelor|b\.?eng|laurea\b", deg)
            else "PhD"
            if re.match(r"(?i)ph\.?d|dottorato", deg)
            else None
        )
        subject = re.sub(
            r"(?i)^(m\.?\s?sc\.?|b\.?\s?sc\.?|master'?s?(?: of science)?(?: in)?|"
            r"bachelor'?s?(?: of science)?(?: in)?|ph\.?d\.?(?: in)?)\s*",
            "",
            deg,
        ).strip()
        current = bool(re.search(r"(?i)current|present|ongoing|expected", paren))
        spec = None
        cyber = False
        courses = []
        for b in bullets:
            sm = re.match(r"(?i)^(.*?)\s+speciali[sz]ation$", b)
            if sm:
                spec = sm.group(1)
            # "Coursework in Network Security, Cryptography and Secure
            # Software Design": the names, when the user writes them in.
            cm = re.match(
                r"(?i)^(?:coursework|courses|modules)\s+(?:in|on|including)\s+(.+?)\.?$", b
            )
            if cm:
                courses = [c.strip() for c in re.split(r",\s*|\s+and\s+", cm.group(1)) if c.strip()]
            if re.search(r"(?i)cyber\s?security|security coursework", b) or any(
                re.search(r"(?i)secur|cryptograph", c) for c in courses
            ):
                cyber = True
        if level:
            yield dict(
                level=level,
                subject=subject,
                school=school,
                current=current,
                spec=spec,
                cyber=cyber,
                courses=courses,
                bullets=bullets,
            )


# Fields of work, for deciding what belongs in a letter. A line of the user's and a
# job are in the same field when the same field's words appear in both.
_FIELDS = {
    "security": r"secur|cyber|sicurezza|sicherheit|vulnerab|threat|penetration|pentest|\bsiem\b|\bsoc\b|"
    r"incident response|firewall|encrypt|cryptograph|malware|forensic|"
    r"\biam\b|zero trust|exposure management|detection engineer",
    "it": r"system administrat|database administrat|sysadmin|\btickets?\b|systems? administrator|network|infrastructure|"
    r"data cent(?:er|re)|servicenow|\bitsm\b|\bitil\b|help ?desk|service desk|"
    r"it support|technical support|support engineer|support specialist|\bit (?:engineer|specialist|technician|"
    r"administrator|manager|operations|service)|(?-i:\bIT\b)(?![-'’]\w)|server|linux|"
    r"active directory|intune|microsoft 365|devops|\bsre\b|site reliability|"
    r"cloud engineer|platform engineer|troubleshoot|informatic|sistemist|"
    r"\brete\b|\breti\b|assistenza tecnica|amministrazione di sistema|"
    r"systemadministrat|netzwerk|it-administrat|it-support|\bsistemi\b",
    "data": r"\bdata\b(?! cent)|dataset|analy[sz]|analytics|statistic|visuali[sz]|report|"
    r"dashboard|\bbi\b|business intelligence|\betl\b|pipeline|warehouse|"
    r"tableau|power bi|excel|preprocess|insight|\bdati\b|analista|daten",
    "databases": r"database|banche dati|datenbank|\bsql\b|oracle|postgres|mysql|\bdba\b|data management|"
    r"data governance",
    "ml": r"machine learning|\bml\b|\bai\b|\bia\b|\bki\b|artificial intelligence|"
    r"intelligenza artificiale|künstliche intelligenz|deep learning|"
    r"neural|\blstm\b|\bllms?\b|model|predict|scikit|tensorflow|pytorch|"
    r"computer[- ]vision|applied scientist|data scientist|\bsvm\b|classif|"
    r"k-means|clustering",
    "nlp": r"\bnlp\b|natural language|sentiment|language model|\btext\b|tweets|"
    r"linguist|arabic",
    "research": r"research|publication|\bpaper\b|\bphd\b|scientist|\breview",
    "embedded": r"sensor|embedded (?:software|systems?|engineer|developer|linux|"
    r"c\b|firmware|hardware)|\bembedded$|arduino|firmware|"
    r"hardware (?:engineer|design|developer)|\biot\b|signal processing|"
    r"electronic|elettronic|microcontroller|robot|mechatronic|\bplc\b|"
    r"automazione industriale",
    "software": r"javascript|typescript|software|developer|programm|backend|"
    r"sviluppo|sviluppator|entwickl|webassembly|\bwasm\b|browser|"
    r"test suites?|rules engine|test environment|workflows?|\bgame\b|"
    r"front-?end|full[- ]stack|\bapi\b|automation|scripting|\bqa\b|"
    r"test engineer|tester|test automation|engineer(?:ing)? (?:intern|graduate)",
}


_FIELD_RE = {k: re.compile(v, re.I) for k, v in _FIELDS.items()}


# Next door: lines from these fields also belong in a letter for the key.
_NEIGHBOURS = {
    "security": {"it"},
    "it": {"software"},
    "databases": {"data", "it"},
    "data": {"databases"},
    "ml": {"data", "nlp"},
    "nlp": {"ml"},
    "research": {"ml"},
    "embedded": {"software"},
    "software": set(),
}


def line_fields(text):
    """The fields one line of the user's record is in. What a line says it did
    NOT need is no field ("no server" is not IT work), and a chess program's
    "AI opponent" is game logic, not machine learning."""
    t = re.sub(r"(?i)\bno \w+|\bwithout (?:a |any )?\w+|\bai opponents?\b", " ", text or "")
    return {k for k, rx in _FIELD_RE.items() if rx.search(t)}


# Jobs whose work is selling, marketing, recruiting or looking after
# customers. Their titles name the product ("New Business Manager SaaS &
# IoT", "Linux Sales Engineer"), and the product is not the work: an IoT
# sales letter recited the moisture sensor.
_COMMERCIAL = re.compile(
    r"(?i)\bsales\b|account (?:executive|manager|director)|new business|"
    r"business development|\bbdr\b|\bsdr\b|marketing|recruit|talent acqui|"
    r"customer success|partnerships?\b|alliances?\b|\bgrowth\b|"
    r"\bpresales\b|pre-sales|community manager|copywrit|\bpr\b"
)


def job_fields(job, primary=False):
    """The fields this job is in, with their neighbours. The title decides
    when it names a field; otherwise the posting's duties and requirements,
    by what they name most."""
    # The whole title, not the trimmed one the letter uses: "Full Stack
    # Engineer - Databases - Analytics" is a database job.
    # Brackets too: "Senior Python Developer (CRM - AI/LLM)" is an AI job.
    title = job.get("title", "") or ""
    # ...unless the title also says the work is analysis or code:
    # a Marketing Analyst is a data job.
    if _COMMERCIAL.search(title) and not re.search(
        r"(?i)analyst|analytics|scientist|developer", title
    ):
        return set()
    found = line_fields(title)
    # "Data" in "Data Security Engineer" is the thing secured, not the work.
    if "security" in found:
        found -= {"data", "databases"}
    if not found:
        counts = {}
        for k, t in advert.posting_needs(job):
            if k in ("duty", "need"):
                for f in line_fields(t):
                    counts[f] = counts.get(f, 0) + 1
        if counts:
            top = max(counts.values())
            # Three lines at least: a sales advert for a server product
            # names "server" and "IT administrators" twice and is no IT job.
            found = {f for f, c in counts.items() if c >= 3 and c >= 0.6 * top}
    if primary:
        return set(found)
    out = set(found)
    for f in found:
        out |= _NEIGHBOURS.get(f, set())
    return out


_SECURITY_WORK = re.compile(
    r"(?i)secur|vulnerab|threat|penetration|\bsiem\b|\bsoc\b|incident response|"
    r"firewall|encrypt|cryptograph|malware|forensic"
)


_ROBOTICS = re.compile(
    r"(?i)\brobot\w*|\bros ?2?\b|motion planning|kinematic\w*|manipulator\w*|"
    r"\bslam\b|\bdrones?\b|\buavs?\b|actuator\w*|mechatronic\w*"
)


def _work_text(sections):
    """Everything the user has DONE: jobs, papers, projects and their tools."""
    out = []
    for e in work_record.record_entries(sections):
        out += e["bullets"] + e["tools"]
    return " ".join(out)


def coursework_line(job, sections, degree, spec_said, security, rng):
    """One sentence on the part of the user's degree this job draws on, or "".

    When the user's jobs and papers already cover the posting's field, the
    coursework is a footnote ("My degree also includes cybersecurity
    coursework"). When they do not, the letter names the gap and what the user
    studied for it ("I haven't done security work outside my studies yet;
    my Master's includes cybersecurity coursework") - the only gap a letter
    ever names, at the user's request, because it comes with coursework behind it.
    """
    work = _work_text(sections)
    title = job.get("title", "") or ""
    text = " ".join([title, (job.get("description") or "")[:4000]])
    level = degree["level"]
    named = [c for c in degree.get("courses") or []]

    def gap(area, course, said_lines=None):
        if said_lines:
            return rng.choice(said_lines)
        return rng.choice(
            [
                f"I haven't done {area} work outside my studies yet; my {level} includes {course}.",
                f"My {area} background so far comes from my degree: my {level} includes {course}.",
                f"I haven't worked in {area} yet, but I have studied it: my "
                f"{level} includes {course}.",
            ]
        )

    if degree.get("cyber") and security:
        sec_named = [
            c
            for c in named
            if re.search(
                r"(?i)secur|cryptograph|forensic|"
                r"privacy|network",
                c,
            )
        ]
        course = (
            f"coursework in {work_record.join_names(sec_named)}"
            if sec_named
            else "cybersecurity coursework"
        )
        if not _SECURITY_WORK.search(work):
            return gap("security", course)
        return rng.choice(
            [f"My {level} also includes {course}.", f"My degree also includes {course}."]
        )
    if (
        degree.get("spec")
        and re.search(r"(?i)robotic", degree["spec"])
        and (_ROBOTICS.search(title) or len(_ROBOTICS.findall(text)) >= 2)
        and not _ROBOTICS.search(work)
    ):
        # The opening already named the specialization; point back to it
        # rather than say "robotics" twice in one sentence.
        return gap(
            "robotics",
            f"a specialization in {degree['spec']}",
            [
                "I haven't done robotics work outside my studies yet; that side "
                "of my background comes from the specialization.",
                "My robotics experience so far comes from that specialization "
                "rather than from a job.",
                "I haven't held a robotics role yet; what I know of it comes from "
                "my specialization.",
            ]
            if spec_said
            else None,
        )
    # A course the user names, that the posting names, in a field none of the user's
    # work touches: "Embedded Systems" for an embedded job.
    posting = work_record._wterms(text)
    mine = work_record._wterms(work)
    for c in named:
        ct = work_record._wterms(c)
        if ct and ct <= posting and not (ct & mine):
            return gap(c.lower(), f"coursework in {c}")
    return ""


def from_his_line(sentence, sections):
    """True when a sentence carries one of the user's facts.md lines: its last
    words, as the letter writes them. Checks written to catch a model
    inventing a consequence or disowning the user's record read the user's own CV
    ("ensuring seamless operations", "no server") as the model's."""
    low = " ".join(re.sub(r"\s*\([^)]*\)", "", sentence or "").lower().split())
    for e in work_record.record_entries(sections):
        for b in e["bullets"]:
            words = re.sub(r"\s*\([^)]*\)", "", b).lower().rstrip(".").split()
            tail = " ".join(words[-min(6, max(1, len(words) - 1)) :])
            if len(words) >= 3 and tail in low:
                return True
    return False


def remote_line_for(entries, cited):
    """(where, clause) for the user's line about working remotely, if the user has one."""
    in_body = {c["evidence"] for c in cited}
    for e in entries:
        for b in e["bullets"]:
            if re.search(r"(?i)\bremote", b) and b not in in_body:
                return (
                    work_record.with_article(work_record.org_name(e["org"])),
                    re.sub(
                        r"(?i)\s*\bremotely\b", "", work_record.bullet_clause(b, random.Random(0))
                    ),
                )
    return None


def compose_letter(job: Job, sections: Sections, ident=None, weights=None) -> Draft:
    """The whole letter, from the user's record and this posting, without a model.

    Every sentence about the user is one of the user's facts.md lines, reworded only at
    the verb ('Assisted in' -> 'helped with'); every sentence about the job
    is one of the posting's own duties. What the code adds is the joinery."""
    rng = _letter_rng(job)
    weights = weights or work_record.term_weights()
    ident = ident or {}
    title, noun = letter_title(job.get("title", ""))
    raw_company = (job.get("company") or "").strip()
    agency = letter_body.is_agency(raw_company) if raw_company else False
    company = re.sub(r"\s*\([^)]*\)", "", raw_company or "").strip()
    # "KLMB Beratungsgesellschaft mbH & Co. KG": one suffix at a time
    for _ in range(4):
        cut = re.sub(
            r"(?i)[,\s]+(?:mbh|gmbh)\s*&\s*co\.?$|[,\s]+&\s*co\.?$",
            "",
            work_record._LEGAL.sub("", company),
        ).strip(" ,.")
        if cut == company:
            break
        company = cut
    # "Datavant2": a board's second account, not the company's name. But
    # Form3 and Micro1 are names: the digits go only when the posting
    # itself never writes them.
    bare = re.sub(r"(?<=[a-z])\d+$", "", company)
    _d = (job.get("description") or "").lower()
    if bare != company and company.lower() not in _d and bare.lower() in _d:
        company = bare
    if re.fullmatch(r"[A-Za-z][a-z0-9]*(?:-[a-z0-9]+)+", company):
        # a board slug that display_company could not resolve: "bellmere-uk-ltd"
        parts = company.split("-")
        while len(parts) > 1 and parts[-1].lower() in (
            "ltd",
            "inc",
            "llc",
            "gmbh",
            "srl",
            "spa",
            "plc",
            "uk",
            "us",
            "eu",
            "de",
            "it",
            "fr",
            "global",
            "careers",
            "jobs",
            "hq",
        ):
            parts.pop()
        company = " ".join(p[:1].upper() + p[1:] for p in parts)
    desc = job.get("description") or ""
    english = not fit_paragraph.not_english(desc)
    entries = work_record.match_record(job, sections, weights)
    remote = bool(
        _REMOTE.search(" ".join([job.get("title", "") or "", job.get("location", "") or ""]))
        or _REMOTE_WORK.search(desc[:4000])
    )
    ai_job = len(_AI_WORDS.findall(" ".join([job.get("title", "") or "", desc[:3000]]))) >= 2
    # The job has to BE security work: Zscaler's sales and marketing adverts
    # are full of the company's security products, and a paid-social
    # manager's letter was told about the cybersecurity coursework.
    # Three topics, not two: a DevOps advert that asks for "security" and
    # "compliance" in passing is no security job, and its letter told the
    # reader the user had not done security work.
    security = (
        bool(evidence_lines._SECURITY_TITLE.search(job.get("title", "") or ""))
        or evidence_lines._security_topics(
            " ".join(x for k, x in advert.posting_needs(job) if k in ("duty", "need"))
        )
        >= 3
    )
    junior = bool(screening._JUNIOR.search(job.get("title", "") or ""))

    # --- opening --------------------------------------------------------
    at = (f" advertised through {company}" if agency else f" at {company}") if company else ""
    role = f"{title} {noun}"
    opens = [
        f"I'm writing to apply for the {role}{at}.",
        f"I'd like to apply for the {role}{at}.",
        f"I'm applying for the {role}{at}.",
        f"Please consider my application for the {role}{at}.",
        f"I'm interested in the {role}{at}, and I'd like to apply.",
    ]
    if company and not agency:
        opens.append(f"I'd like to be considered for {screening._poss(company)} {title} {noun}.")
    opening = [rng.choice(opens)]

    coursework = ""
    degrees = list(_degree(sections))
    now = next((d for d in degrees if d["current"]), None) or (degrees[0] if degrees else None)
    if now:
        school = work_record.with_article(now["school"])
        subject = f" in {now['subject']}" if now["subject"] else ""
        extra = ""
        robotics_job = (
            bool(_ROBOTICS.search(job.get("title", "") or ""))
            or len(_ROBOTICS.findall(desc[:4000])) >= 2
        )
        if now["spec"] and (ai_job or (robotics_job and re.search(r"(?i)robot", now["spec"]))):
            extra = rng.choice(
                [f", specializing in {now['spec']}", f", with a specialization in {now['spec']}"]
            )
        if now["current"]:
            who = rng.choice(
                [
                    f"I'm currently studying for a {now['level']}{subject} at {school}{extra}.",
                    f"I'm a {now['level']} student{subject} at {school}{extra}.",
                    f"At the moment I'm doing a {now['level']}{subject} at {school}{extra}.",
                ]
            )
        else:
            who = f"I hold a {now['level']}{subject} from {school}{extra}."
        opening.append(who)
        # Said once, near the end, never the headline. Where the posting's
        # field is one the user has studied but not worked in, the letter says so
        # in as many words - the one gap it ever names, because it comes
        # with what the user did about it.
        coursework = coursework_line(job, sections, now, bool(extra), security, rng)
        before = next((d for d in degrees if d is not now), None)
        if junior and before:
            honour = next(
                (
                    b
                    for b in before["bullets"]
                    if re.search(r"(?i)scholarship|award|prize|honou?r|distinction", b)
                ),
                None,
            )
            # "I also hold", not "before that": the user's two degrees overlap by
            # three months, and the letter does not get to tidy that up.
            line = (
                f"I also hold a {before['level']}"
                f"{' in ' + before['subject'] if before['subject'] else ''}"
                f" from {work_record.with_article(before['school'])}"
            )
            if honour:
                h = work_record.bullet_clause(honour, rng)
                line += f", where I was {h}" if h.startswith("awarded") else f" ({h})"
            opening.append(line + ".")

    # --- body: only the work that is in this job's field -----------------
    # Ranking by shared words alone recited whatever scored: sensor data in a
    # security letter, data analysis in an IT one, and a second job added to
    # fill a paragraph. Now a line goes in only when it is in the job's
    # field (or a neighbouring one: system administration for security,
    # databases for IT). A job with nothing of the user's in its field gets no
    # recital at all; a short honest letter beats a padded one.
    fields = job_fields(job)
    own_fields = job_fields(job, primary=True)  # without the neighbours
    title_tools = {
        t.lower() for t in work_record.posting_tools({"title": job.get("title", "")}, sections)
    }
    asked_tools = work_record.posting_tools(job, sections)
    picks = []
    asked_lower = {t.lower() for t in asked_tools}
    for e in entries:
        etools = {t.lower() for t in e["tools"]}
        # A tool in the title, or - for a programming job - anywhere in the
        # posting: Python research code is programming experience for a
        # Python developer, network maintenance is not.
        title_hit = bool(title_tools & etools)
        tool_hit = title_hit or ("software" in own_fields and bool(asked_lower & etools))
        # What a tool can vouch for: from the title, any programming work
        # ("Python Developer"); from the body of a software job, only code
        # - not the data visualisation done in the same internship.
        tool_ok = {"data", "databases", "ml", "nlp", "software"} if title_hit else {"software"}
        # In the field is enough; the posting need not share its words.
        # The ServiceNow administration line was left out of security
        # letters for not saying "security", while network maintenance went
        # in for saying "infrastructure".
        # Hardware and sensor lines stay out of security letters: an "AI
        # Security Engineer" letter is about the model work, not the moisture
        # sensor it ran on (the user's complaint, Dec 2026).
        skip = (
            {"embedded"} if ("security" in own_fields and "embedded" not in own_fields) else set()
        )
        good = [
            r
            for r in e["ranked"]
            if not (line_fields(r["bullet"]) & skip)
            and (
                (fields and line_fields(r["bullet"]) & fields)
                # A tool in the title ("Python Developer") brings in the work
                # that is programming of some kind, not network maintenance
                # from the same internship.
                or (tool_hit and r["score"] > 0 and line_fields(r["bullet"]) & tool_ok)
                # ...and a line that itself names a tool the posting asks for:
                # "report generation using Oracle and SQL" for a job wanting SQL.
                or any(work_record._tool_in(t, r["bullet"]) for t in asked_tools)
            )
        ]
        if not fields and not tool_hit:
            # No field of the user's at all (sales, operations, a snippet): only a
            # line that names a tool the posting asks for. An account
            # executive letter recited data visualisation and an LSTM on two
            # shared words, then network maintenance on one rare one.
            good = [
                r
                for r in e["ranked"]
                if any(work_record._tool_in(t, r["bullet"]) for t in asked_tools)
            ]
        if good:
            # The job the user held in the field leads: an IT letter opens with
            # the ServiceNow consultant role, not the data analyst
            # internship that also touched a server room.
            # Lines in the job's own field (not a neighbour's) rank first,
            # and count for more: an ML letter opens with the model work,
            # not the data internship next door.
            good.sort(key=lambda r: (-bool(line_fields(r["bullet"]) & own_fields), -r["score"]))
            held = (
                10.0
                if (e["section"] == "experience" and line_fields(e["head"]) & own_fields)
                else 0.0
            )
            own = 2.0 * sum(1 for r in good[:3] if line_fields(r["bullet"]) & own_fields)
            picks.append((held + own + sum(r["score"] for r in good[:3]), e, good))
    picks.sort(key=lambda x: -x[0])
    # A paper is a second paragraph only when it beats the user's next job clearly.
    chosen, tops = [], {}
    for score, e, good in picks:
        if len(chosen) == 2:
            break
        if chosen and e["section"] != "experience":
            job2 = next(
                (p for p in picks if p[1] is not chosen[0] and p[1]["section"] == "experience"),
                None,
            )
            if job2 and score < 1.5 * job2[0]:
                continue
        chosen.append(e)
        tops[id(e)] = good
    used_duties, body, mentioned = set(), [], set()
    cited, answered, works = [], set(), []
    for n, e in enumerate(chosen):
        good = tops[id(e)]
        best = good[0]["score"]
        top = [r for i, r in enumerate(good[:3]) if i < 2 or n == 0 or r["score"] >= 0.6 * best]
        order = {b: i for i, b in enumerate(e["bullets"])}
        top.sort(key=lambda r: order[r["bullet"]])  # as it was lived
        acts = [r["bullet"] for r in top if work_record.is_action(r["bullet"])]
        if not acts:
            continue
        for r in top:
            if r["bullet"] in acts:
                cited.append({"requirement": r["line"] or "", "evidence": r["bullet"]})
                if r["score"] > 0 and r["line"] and r["kind"] != "title":
                    answered.add(r["line"])
        verbs = set()
        clauses = [work_record.bullet_clause(b, rng, verbs) for b in acts]
        where = work_record.with_article(work_record.org_name(e["org"])) if e["org"] else ""
        works.append(
            dict(
                section=e["section"],
                where=where,
                head=e["head"],
                venue=e["org"],
                clauses=clauses,
                a_role=work_record._indef(work_record.role_phrase(e["head"])),
            )
        )
        duty, dscore = (
            work_record.pick_duty(job, e, used_duties, weights) if english else (None, 0.0)
        )
        if duty and dscore < 4.0:
            duty = None
        sents = []
        if duty:
            used_duties.add(duty)
            sents.append(
                rng.choice(
                    [
                        f"You're looking for someone to {duty}.",
                        f"In this role you'd {duty}.",
                        f"Part of this job is to {duty}.",
                        f"The person you hire will {duty}.",
                    ]
                )
            )
        if e["section"] == "experience":
            a_role = work_record._indef(work_record.role_phrase(e["head"]))
            if duty:
                lead = rng.choice(
                    [
                        f"That is close to what I did at {where}, where as {a_role} I ",
                        f"I did related work at {where} as {a_role}: I ",
                        f"As {a_role} at {where}, I ",
                    ]
                )
            elif n == 0:
                lead = rng.choice(
                    [
                        f"As {a_role} at {where}, I ",
                        f"At {where}, where I worked as {a_role}, I ",
                        f"My most relevant experience is from {where}, where as {a_role} I ",
                    ]
                )
            else:
                earlier = e["end"] <= chosen[0]["start"]
                lead = rng.choice(
                    ([f"Before that, as {a_role} at {where}, I "] if earlier else [])
                    + [
                        f"I also worked as {a_role} at {where}, where I ",
                        f"At {where}, as {a_role}, I ",
                    ]
                )
        else:
            venue = e["org"] or "a journal"
            lead = (
                rng.choice(
                    [
                        f"For {e['head']}, a project of mine on GitHub, I ",
                        f"In {e['head']}, one of my own projects, I ",
                        f"On my own project {e['head']}, I ",
                    ]
                )
                if e["section"] == "projects"
                else rng.choice(
                    [
                        f"For a paper published in {venue}, I ",
                        (
                            f'In my {venue} paper, "{e["head"]}", I '
                            if len(e["head"].split()) <= 8
                            else f"In a paper I published in {venue}, I "
                        ),
                        f"In research published in {venue}, I ",
                    ]
                )
            )
        # One sentence while it reads as one; past about 38 words the third
        # line gets a sentence of its own.
        if len(clauses) == 3 and len(lead.split()) + sum(len(c.split()) for c in clauses) > 38:
            sents.append(lead + work_record.join_clauses(clauses[:2]) + ".")
            more = ["On top of that, I ", "Alongside that, I "] + (
                [] if "also" in lead else ["I also "]
            )
            sents.append(rng.choice(more) + clauses[2] + ".")
        else:
            sents.append(lead + work_record.join_clauses(clauses) + ".")
        said = " ".join(sents).lower()
        tools = [
            t for t in e["tools_named"] if t.lower() not in said and t.lower() not in mentioned
        ]
        if tools:
            names = work_record.join_names(tools[:4])
            sents.append(
                rng.choice(
                    [
                        f"I used {names} there.",
                        f"That work was in {names}, which you also list.",
                        f"{names} {'was' if len(tools) == 1 else 'were'} part of that work.",
                    ]
                )
            )
        mentioned |= {t.lower() for t in e["tools_named"]}
        body.append(" ".join(sents))

    # --- what else the posting names that the user has: end of the evidence ----
    text = " ".join(body).lower()
    rest = [
        t
        for t in work_record.posting_tools(job, sections)
        if t.lower() not in mentioned and t.lower() not in text
    ][:4]
    if rest:
        more = rng.choice(
            [
                f"I also have experience with {work_record.join_names(rest)}.",
                f"Beyond that, I've worked with {work_record.join_names(rest)}.",
                f"My skills also include {work_record.join_names(rest)}.",
            ]
            if body
            else [
                # nothing before it to be "also" to
                f"I have experience with {work_record.join_names(rest)}.",
                f"My skills include {work_record.join_names(rest)}.",
            ]
        )
        if body:
            body[-1] += " " + more
        else:
            body.append(more)

    # --- the job itself: what the user would most like to do, how the user works -----
    fit = [coursework] if now and coursework else []
    wish = None
    if english:
        wish = work_record.pick_wish(job, sections, used_duties, weights)
        if wish:
            # Base form after "to": no gerunds to get wrong ("validating and
            # restore"), whatever verbs the posting strings together.
            fit.insert(
                0,
                rng.choice(
                    [
                        f"I'd especially like the chance to {wish}.",
                        f"Most of all, I'd like to {wish}.",
                        f"What I'd most like to do in this role is {wish}.",
                    ]
                ),
            )
    if remote:
        in_body = {c["evidence"] for c in cited}
        remote_line = next(
            (
                b
                for e in entries
                for b in e["bullets"]
                if re.search(r"(?i)\bremote", b) and b not in in_body
            ),
            None,
        )
        if remote_line:
            e = next(e for e in entries if remote_line in e["bullets"])
            org = work_record.with_article(work_record.org_name(e["org"]))
            said = re.sub(r"(?i)\s*\bremotely\b", "", work_record.bullet_clause(remote_line, rng))
            fit.append(
                rng.choice(
                    [
                        f"I'm used to remote work: at {org} I {said}.",
                        f"Remote work is familiar to me; at {org} I {said}.",
                    ]
                )
            )
        city, tz = ident.get("city"), ident.get("timezone")
        if (
            city
            and tz
            and re.search(r"(?i)time ?zones?|\bcet\b|\bcest\b|europe|emea|\butc\b|\bgmt\b", desc)
        ):
            fit.append(f"I'm based in {city}, on {tz.split(' ')[0]}.")
    closing = []
    target = company if company and not agency else "your team"
    closing.append(
        rng.choice(
            [
                "Thank you for considering my application. I'd be glad to talk about the role in more detail.",
                f"I'd welcome the chance to discuss how I could contribute to {target}. Thank you for your time.",
                "Thanks for reading. I'd be happy to talk whenever suits you.",
                "I'd be glad to go through any of this in more detail in an interview. Thank you for your consideration.",
                "If my background looks useful to you, I'd be glad to talk further. Thank you for your time.",
                "Thank you for your time. I look forward to hearing from you.",
            ]
        )
    )
    name = (ident.get("name") or "").strip()
    sal = (
        (f"Dear {company}," if re.search(r"(?i)\bteam$", company) else f"Dear {company} team,")
        if company and not agency and len(company) < 40 and rng.random() < 0.7
        else "Dear Hiring Team,"
    )
    sign = rng.choice(["Kind regards,", "Best regards,", "Best wishes,", "Many thanks,"])
    return dict(
        salutation=sal,
        letter_opening=" ".join(opening),
        letter_body=body,
        fit=" ".join(fit),
        why_company="",
        letter_closing=" ".join(closing),
        signoff=sign,
        name=name,
        _composed=True,
        _cited=cited,
        _answered=len(answered),
        _works=works,
        _wish=wish,
        _fields=sorted(job_fields(job, primary=True)),
        _degree=now,
        _remote_line=remote_line_for(entries, cited),
    )
