"""Rendering letters and CVs to HTML and PDF; writing a job's folder."""

import hashlib
import html
import json
import os
import pathlib
import re
import shutil
import subprocess
import tempfile
import time
from datetime import datetime

from jobhunt.letters import evidence_lines, fit_paragraph, phrasing
from jobhunt.models import Draft

# ---------------------------------------------------------------- output

RESUME_CSS = """
body{font:11.5pt/1.45 Georgia,serif;max-width:7.2in;margin:0.6in auto;color:#111}
h1{font-size:20pt;margin:0 0 2px}
.role{font-size:12pt;color:#444;margin:0 0 6px}
.contact{font-size:9.5pt;color:#555;margin-bottom:16px}
h2{font-size:11pt;text-transform:uppercase;letter-spacing:.08em;
   border-bottom:1px solid #bbb;padding-bottom:3px;margin:18px 0 8px}
ul{margin:0;padding-left:18px} li{margin-bottom:5px}
p.tools{margin:0;font-size:10pt;color:#333}
@media print{body{margin:0.5in}}
"""


EUROPASS_CSS = """
@page{size:A4;margin:14mm 15mm}
body{font:10.5pt/1.5 Arial,Helvetica,sans-serif;color:#1a1a1a;margin:0;
max-width:190mm;padding:10mm}
.hdr{border-bottom:2px solid #004d7f;padding-bottom:10px;margin-bottom:16px}
.hdr h1{font-size:19pt;margin:0 0 7px;color:#004d7f;font-weight:700}
.pers{font-size:9pt;line-height:1.75;color:#333}
.pers b{color:#000;font-weight:700}
h2{font-size:10.5pt;color:#004d7f;text-transform:uppercase;letter-spacing:.06em;
border-bottom:1px solid #9fc3d8;padding-bottom:3px;margin:19px 0 10px;font-weight:700}
.item{margin-bottom:13px}
.when{font-size:8.5pt;color:#555;text-transform:uppercase;letter-spacing:.03em}
.what{font-weight:700;font-size:10.5pt;text-transform:uppercase;margin:1px 0}
.who{font-size:10pt;color:#222}
.meta{font-size:8.5pt;color:#555;margin-top:1px}
ul{margin:5px 0 0;padding-left:17px}
li{margin-bottom:2.5px}
.sk{margin-bottom:8px}
.sk .grp{font-size:9.5pt;font-weight:700;margin-bottom:3px}
.chip{display:inline-block;border:1px solid #9fc3d8;background:#eef5fa;
border-radius:3px;padding:1px 8px;margin:0 4px 4px 0;font-size:9pt}
table.lang{width:100%;border-collapse:collapse;font-size:8.5pt;margin-top:5px}
table.lang th,table.lang td{border:1px solid #9fc3d8;padding:4px 5px;text-align:center}
table.lang th{background:#eef5fa;font-weight:700;font-size:8pt}
table.lang td.name{text-align:left;font-weight:700;text-transform:uppercase}
.mother{font-size:9.5pt;margin-bottom:7px}
.levels{font-size:7.5pt;color:#555;margin-top:5px;font-style:italic}
.abstract{font-size:9.5pt;margin-top:3px;text-align:justify}
@media print{body{padding:0}}
"""


CEFR = ("A1", "A2", "B1", "B2", "C1", "C2")


def split_language(line):
    """'Italian — A1' or 'English — C1, IELTS band 8.0' -> (name, level, note)."""
    name, _, rest = line.partition("—")
    if not rest:
        name, _, rest = line.partition(" - ")
    name, rest = name.strip(), rest.strip()
    level, note = "", rest
    m = re.match(r"^(A1|A2|B1|B2|C1|C2)\b[,;]?\s*(.*)$", rest, re.I)
    if m:
        level, note = m.group(1).upper(), m.group(2).strip()
    return name, level, note


def render_europass(sections, ident):
    """A Europass-styled complete CV.

    Europass is a standard, whole-career document — it is not meant to be
    tailored per job — so this renders everything in facts.md and the model is
    not involved at all. Nothing here can be invented.
    """
    e = html.escape

    def groups(key):
        sec = sections.get(key) or {}
        out = [(None, sec.get("bullets", []))] if sec.get("bullets") else []
        for head, bullets in (sec.get("groups") or {}).items():
            out.append((head, bullets))
        return out

    # --- header
    pers = []
    if ident.get("date_of_birth"):
        pers.append(f"<b>Date of birth:</b> {e(ident['date_of_birth'])}")
    if ident.get("nationality"):
        pers.append(f"<b>Nationality:</b> {e(ident['nationality'])}")
    if ident.get("phone"):
        pers.append(f"<b>Phone:</b> {e(ident['phone'])}")
    for key in ("email", "email_academic"):
        if ident.get(key):
            pers.append(f"<b>Email:</b> {e(ident[key])}")
    addr = ", ".join(
        filter(
            None,
            [
                ident.get("address"),
                ident.get("postal_code"),
                ident.get("city"),
                ident.get("country"),
            ],
        )
    )
    if addr:
        pers.append(f"<b>Address:</b> {e(addr)}")
    for key, label in (("linkedin", "LinkedIn"), ("github", "GitHub"), ("portfolio", "Portfolio")):
        if ident.get(key):
            pers.append(f"<b>{label}:</b> {e(ident[key])}")

    body = [
        f'<div class="hdr"><h1>{e(ident.get("name", ""))}</h1>'
        f'<div class="pers">{" &nbsp;|&nbsp; ".join(pers)}</div></div>'
    ]

    # --- about (Europass calls it the personal statement)
    summary = (sections.get("summary") or {}).get("bullets", [])
    if summary:
        body.append(
            "<h2>About me</h2><ul>" + "".join(f"<li>{e(s)}</li>" for s in summary) + "</ul>"
        )

    # --- education / experience / publications share one shape
    for key, heading in (
        ("education", "Education and training"),
        ("experience", "Work experience"),
        ("publications", "Publications"),
    ):
        blocks = [(h, b) for h, b in groups(key) if h]
        if not blocks:
            continue
        body.append(f"<h2>{heading}</h2>")
        entry_tools = (sections.get(key) or {}).get("tools") or {}
        for head, bullets in blocks:
            title, org, when, where = head, "", "", ""
            m = re.match(
                r"^(?P<t>.+?)\s+[—-]\s+(?P<o>.+?)\s*"
                r"(?:\((?P<m>[^)]*)\))?\s*$",
                head,
            )
            if m:
                title, org = m.group("t").strip(), m.group("o").strip()
                meta = (m.group("m") or "").strip()
                if "," in meta:
                    when, _, where = meta.partition(",")
                else:
                    when = meta
            line2 = " · ".join(filter(None, [org, where.strip()]))
            body.append(
                '<div class="item">'
                + (f'<div class="when">{e(when.strip())}</div>' if when.strip() else "")
                + f'<div class="what">{e(title)}</div>'
                + (f'<div class="who">{e(line2)}</div>' if line2 else "")
                + (
                    "<ul>" + "".join(f"<li>{e(b)}</li>" for b in bullets) + "</ul>"
                    if bullets
                    else ""
                )
                + (
                    f'<div class="who">Tools: {e(", ".join(entry_tools.get(head, [])))}</div>'
                    if entry_tools.get(head)
                    else ""
                )
                + "</div>"
            )

    # --- skills, as Europass chip groups
    skill_blocks = groups("skills")
    if skill_blocks:
        body.append("<h2>Skills</h2>")
        for head, bullets in skill_blocks:
            chips = "".join(f'<span class="chip">{e(b)}</span>' for b in bullets)
            body.append(
                '<div class="sk">'
                + (f'<div class="grp">{e(head)}</div>' if head else "")
                + chips
                + "</div>"
            )

    # --- languages, with the CEFR grid Europass expects
    langs = (sections.get("languages") or {}).get("bullets", [])
    if langs:
        mother, others = [], []
        for line in langs:
            name, level, note = split_language(line)
            if level:
                others.append((name, level, note))
            else:
                mother.append(name)
        body.append("<h2>Language skills</h2>")
        if mother:
            body.append(
                f'<div class="mother"><b>Mother tongue(s):</b> {e(", ".join(mother)).upper()}</div>'
            )
        if others:
            rows = ""
            for name, level, note in others:
                cells = "".join(f"<td>{level}</td>" for _ in range(5))
                rows += (
                    f'<tr><td class="name">{e(name)}</td>{cells}<td>{e(note) or "&nbsp;"}</td></tr>'
                )
            body.append(
                '<table class="lang"><tr><th rowspan="2">Language</th>'
                '<th colspan="2">Understanding</th><th colspan="2">Speaking</th>'
                '<th rowspan="2">Writing</th><th rowspan="2">Notes</th></tr>'
                "<tr><th>Listening</th><th>Reading</th>"
                "<th>Spoken production</th><th>Spoken interaction</th></tr>"
                + rows
                + "</table>"
                + '<div class="levels">A1 and A2: Basic user &nbsp;·&nbsp; '
                "B1 and B2: Independent user &nbsp;·&nbsp; "
                "C1 and C2: Proficient user</div>"
            )

    # --- anything else worth carrying (projects, etc.)
    for key, heading in (("projects", "Projects"),):
        blocks = [(h, b) for h, b in groups(key) if h]
        if not blocks:
            continue
        body.append(f"<h2>{heading}</h2>")
        for head, bullets in blocks:
            body.append(
                f'<div class="item"><div class="what">{e(head)}</div>'
                + (
                    "<ul>" + "".join(f"<li>{e(b)}</li>" for b in bullets) + "</ul>"
                    if bullets
                    else ""
                )
                + "</div>"
            )

    return (
        f'<!doctype html><html lang="en"><head><meta charset="utf-8">'
        f"<title>{e(ident.get('name', 'CV'))} — Europass CV</title>"
        f"<style>{EUROPASS_CSS}</style></head><body>" + "".join(body) + "</body></html>"
    )


LETTER_CSS = """
@page{size:A4;margin:20mm 22mm}
body{font:11pt/1.55 Georgia,'Times New Roman',serif;color:#111;
max-width:170mm;margin:0 auto;padding:16mm 10mm}
.head{display:flex;justify-content:space-between;align-items:flex-start;
border-bottom:1px solid #222;padding-bottom:9px;margin-bottom:26px;gap:18px}
.head .who{font-size:16pt;font-weight:700;letter-spacing:.01em}
.head .tag{font-size:8.5pt;letter-spacing:.11em;text-transform:uppercase;
color:#333;margin-top:3px}
.head .contact{font-size:9pt;text-align:right;color:#333;line-height:1.5;
white-space:nowrap}
.to{margin-bottom:20px;display:flex;justify-content:space-between;font-size:10.5pt}
.to .date{color:#333}
.re{font-weight:700;margin-bottom:18px}
p{margin:0 0 12px;text-align:justify;hyphens:auto}
.sig{margin-top:22px}
.sig .name{margin-top:26px;font-weight:700}
.sig .cred{font-size:9.5pt;color:#333}
.todo{background:#fff3cd;border-left:3px solid #d39e00;padding:9px 12px;
color:#6b5200;font-family:system-ui,sans-serif;font-size:10pt;text-align:left}
@media print{body{padding:0}.todo{background:none;border-left:3px solid #999}}
"""


def find_browser():
    """A Chromium that can print to PDF.

    Every Windows machine has Edge, which is Chromium, so this needs nothing
    installed. The same HTML that renders in the browser becomes the PDF —
    no second layout engine to disagree with it.
    """
    for name in ("msedge", "chrome", "chromium", "chromium-browser", "google-chrome", "brave"):
        found = shutil.which(name)
        if found:
            return found
    candidates = [
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    ]
    return next((p for p in candidates if os.path.exists(p)), None)


def pdf_command(exe, html_path, pdf_path, profile):
    """The exact command line used to print a page. Separated so it can be
    checked without launching a browser."""
    url = pathlib.Path(os.path.abspath(html_path)).as_uri()
    cmd = [
        exe,
        "--headless=new",
        "--disable-gpu",
        "--no-sandbox",
        "--disable-dev-shm-usage",
        # without this the PDF carries the file:// path and a date in the
        # margins, which looks like a printout rather than a document
        "--no-pdf-header-footer",
        "--print-to-pdf-no-header",
        f"--user-data-dir={profile}",  # don't clash with a running Edge
        # A browser launched cold tries to reach Google for updates, sync
        # and safe-browsing first. On a slow or filtered network that is a
        # minute of waiting before a local file is even rendered.
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-sync",
        "--disable-background-networking",
        "--disable-component-update",
        "--disable-client-side-phishing-detection",
        "--disable-extensions",
        "--disable-default-apps",
        "--safebrowsing-disable-auto-update",
        "--metrics-recording-only",
        "--mute-audio",
        # the page is a local file, so nothing should touch the network;
        # behind a university or corporate proxy this is the difference
        # between a second and a minute of waiting
        "--no-proxy-server",
        "--disable-features=Translate,MediaRouter,OptimizationHints",
        f"--print-to-pdf={os.path.abspath(pdf_path)}",
        url,
    ]
    return cmd


def html_to_pdf(html_path, pdf_path=None, browser=None):
    """Render one HTML file to PDF. Returns the path, or None if it couldn't."""
    exe = browser or find_browser()
    if not exe:
        return None
    pdf_path = pdf_path or os.path.splitext(html_path)[0] + ".pdf"
    profile = tempfile.mkdtemp(prefix="jobhunt-pdf-")
    try:
        subprocess.run(
            pdf_command(exe, html_path, pdf_path, profile),
            timeout=60,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    finally:
        shutil.rmtree(profile, ignore_errors=True)
    return pdf_path if os.path.exists(pdf_path) and os.path.getsize(pdf_path) else None


# A fingerprint of the drafting code, written into every letter.
#
# Two rounds were spent arguing about whether a letter came from the current
# build or an older one. That is not a thing to reason about: the file can
# say. It is the first 8 characters of a hash of this source, plus its
# modification time.
def _folder_drafted_at(folder):
    """When this application was drafted, from draft.json or the file date."""
    path = os.path.join(folder, "draft.json")
    try:
        with open(path, encoding="utf-8") as fh:
            saved = json.load(fh)
        if isinstance(saved, dict) and saved.get("_drafted_at"):
            return float(saved["_drafted_at"])
    except (OSError, ValueError, TypeError):
        pass
    try:
        return os.path.getmtime(path)
    except OSError:
        return 0.0


def build_stamp():
    try:
        with open(os.path.abspath(__file__), "rb") as fh:
            digest = hashlib.sha256(fh.read()).hexdigest()[:8]
        when = time.strftime("%Y-%m-%d %H:%M", time.localtime(os.path.getmtime(__file__)))
        return f"{digest} ({when})"
    except OSError:
        return "unknown"


def drafter_mtime():
    try:
        return os.path.getmtime(os.path.abspath(__file__))
    except OSError:
        return 0.0


def letter_greeting(draft):
    return (draft.get("salutation") or "Dear Hiring Team,").strip()


def letter_signoff(draft):
    return (draft.get("signoff") or "Kind regards,").strip()


def letter_text(draft: Draft, ident=None) -> str:
    """The letter as it is pasted into a form: greeting, paragraphs, sign-off
    and name. The .md, the submit page's copy box and the PDF all say the
    same thing, from this one function and letter_paragraphs."""
    name = ((ident or {}).get("name") or draft.get("name") or "").strip()
    paras = [phrasing.sendable(p) for p in letter_paragraphs(draft)]
    paras = [p for p in paras if p]
    if not paras:
        return ""
    sign = letter_signoff(draft) + ("\n" + name if name else "")
    return "\n\n".join([letter_greeting(draft)] + paras + [sign])


def letter_paragraphs(draft):
    """THE letter, as a list of paragraphs. One definition, used by every
    renderer — the markdown writer was assembling its own and silently
    dropped the fit paragraph when that was added, so the PDF and the .md
    were two different letters from the same draft."""
    opening = (draft.get("letter_opening", "") or "").strip()
    body = [b.strip() for b in (draft.get("letter_body") or []) if b and b.strip()]
    # The opening says who the user is; a body sentence saying it again, two words
    # later, is what "I am a Master's student... I am a master's student..."
    # looked like in a letter that went out.
    if opening and body:
        body = [fit_paragraph.drop_echo(b, opening) or b for b in body]
    if opening and body and draft.get("_composed"):
        # A composed opening is two or three sentences of its own: who the user
        # is and what the user is applying for, then the work.
        paras = [opening] + body
    elif opening and body:
        paras = [opening + " " + body[0]] + body[1:]
    else:
        paras = ([opening] if opening else []) + body

    # No instructions, blanks or bracketed notes ever reach a deliverable: it
    # is sent as-is. With nothing honest to say about the employer, the
    # paragraph is simply left out — three solid paragraphs beat four with a
    # hole in one. What is missing is reported in REVIEW.md instead.
    # The case for the job goes after the evidence and before the sign-off,
    # which is where the orphaned sentence about the company used to sit.
    fit = (draft.get("fit") or "").strip()
    if fit:
        paras.append(fit)
    why = (draft.get("why_company") or "").strip()
    if why and why.upper() != "NEEDS_RESEARCH":
        paras.append(why)
    paras.append(draft.get("letter_closing", "") or "")

    if not any(p.strip() for p in paras[:-1]):
        paras = [draft.get("cover_letter", "") or ""]  # older draft.json
    return [p for p in paras if p and p.strip()]


def render_cover_letter(job, draft, ident):
    """A letter on letterhead, not a wall of text.

    The structure is fixed here rather than left to the model: header, date,
    re-line, opening, evidence paragraphs, why-this-employer, close, signature.
    """
    e = html.escape
    contact = "<br>".join(
        e(v)
        for v in (
            ident.get("address"),
            ", ".join(
                filter(None, [ident.get("postal_code"), ident.get("city"), ident.get("country")])
            ),
            ident.get("phone"),
            ident.get("email"),
        )
        if v
    )

    tag = ident.get("headline_tag") or draft.get("headline", "")
    today = (
        datetime.now().strftime("%-d %B %Y")
        if os.name != "nt"
        else datetime.now().strftime("%d %B %Y").lstrip("0")
    )

    # Two paragraphs and a sign-off: who the user is and what the user has done, then the
    # case for this job. The opening is a lead-in sentence, not a paragraph of
    # its own — on its own above three one-sentence blocks it read as a list.
    paras = [phrasing._p(x) for x in letter_paragraphs(draft)]

    cred = ident.get("credential") or ""
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<title>{e(ident.get("name", ""))} — {e(job["company"])}</title>
<style>{LETTER_CSS}</style></head><body>
<div class="head">
  <div><div class="who">{e(ident.get("name", ""))}</div>
       <div class="tag">{e(tag)}</div></div>
  <div class="contact">{contact}</div>
</div>
<div class="to">
  <div><b>{e(job["company"])}</b><br>Hiring Team</div>
  <div class="date">{e(today)}</div>
</div>
<div class="re">Re: {e(job["title"])}</div>
<p>{e(letter_greeting(draft))}</p>
{"".join(paras)}
<div class="sig">
  <div>{e(letter_signoff(draft))}</div>
  <div class="name">{e(ident.get("name", ""))}</div>
  <div class="cred">{e(cred)}</div>
</div>
</body></html>"""


# Files earlier builds wrote into a job folder and this one does not. Removed
# when the folder is redrafted, so a folder holds what the current build
# makes and nothing else. Only these exact names: anything you put in the
# folder yourself is left alone.
_RETIRED_OUTPUTS = ("resume.html", "resume.pdf", "REVIEW.md")


def write_outputs(job, draft, ident, folder):
    """cover-letter.md to paste, cover-letter.pdf to upload. That is all.

    The per-job resume is gone: one CV goes to every application, and each
    resume cost a browser launch to print. REVIEW.md is gone: what it said
    that mattered (unbacked claims, a posting that barely matches) is shown
    on the submit page from draft.json, which stays because that page reads
    it - hidden on Windows, since it is data, not something to open.
    """
    os.makedirs(folder, exist_ok=True)
    # The name as the posting writes it: the md title read "— basewell".
    job = dict(job, company=evidence_lines.display_company(job))
    for name in _RETIRED_OUTPUTS:
        try:
            os.remove(os.path.join(folder, name))
        except OSError:
            pass

    # One letter, two renderers. The markdown was never taught about the fit
    # paragraph when it was added, so the PDF carried an argument the .md did
    # not — two different letters from one draft, and only one of them read.
    letter_paras = letter_paragraphs(draft)
    if not any(p.strip() for p in letter_paras[:-2]):
        letter_paras = [draft.get("cover_letter", "")]  # older draft.json

    # The build that wrote this file, so "is this the current code?" is a
    # thing you read rather than a thing we argue about.
    lines = [
        f"# {job['title']} — {job['company']}",
        "",
        f"{job['url']}",
        "",
        f"<!-- drafted by tailor.py {build_stamp()} -->",
        "",
        "## Cover letter",
        "",
    ]
    full = letter_text(draft, ident)
    if full and any(p.strip() for p in letter_paragraphs(draft)):
        lines += [full, ""]
    else:
        for para in letter_paras:
            clean = phrasing.sendable(para)
            if clean:
                lines += [clean, ""]
    if draft.get("screening_answers"):
        lines += ["## Screening answers", ""]
        for qa in draft["screening_answers"]:
            answer = phrasing.sendable(qa.get("answer", ""))
            if answer:  # screening answers get pasted into forms as-is
                lines += [f"**{qa.get('question', '')}**", "", answer, ""]
    with open(os.path.join(folder, "cover-letter.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines))

    letter_html = os.path.join(folder, "cover-letter.html")
    with open(letter_html, "w", encoding="utf-8") as fh:
        fh.write(render_cover_letter(job, draft, ident))

    # The letter, already assembled, written down beside the raw fields.
    # apply.py was rebuilding the paragraph list from letter_opening /
    # letter_body / why_company / letter_closing — a fourth copy of the
    # assembly, and it never learned about the fit paragraph. So the panel the user
    # copies from in the submit queue was missing the single most
    # job-specific paragraph in the letter, while the PDF and the .md had it.
    # Writing it once here means there is nothing left to reconstruct.
    draft = dict(draft)
    draft["letter_paragraphs"] = letter_paragraphs(draft)
    draft["letter_text"] = letter_text(draft, ident)
    draft["_build"] = build_stamp()
    draft["_drafted_at"] = time.time()
    data_path = os.path.join(folder, "draft.json")
    # A hidden file cannot be opened for writing on Windows ("w" is refused
    # with access denied), so the old one is removed first, not overwritten.
    try:
        os.remove(data_path)
    except OSError:
        pass
    with open(data_path, "w", encoding="utf-8") as fh:
        json.dump(draft, fh, indent=2)
    _hide(data_path)

    # The PDF is what gets uploaded, so it is made here rather than left as a
    # Ctrl-P chore. The page it is printed from is then removed: if no
    # browser could print it, it stays, so there is still something to print.
    made = []
    browser = find_browser()
    if browser and html_to_pdf(letter_html, browser=browser):
        made.append("cover-letter.pdf")
        try:
            os.remove(letter_html)
        except OSError:
            pass
    return made


def _hide(path):
    """Mark a file hidden in Windows Explorer. Elsewhere, do nothing."""
    if os.name != "nt":
        return
    try:
        import ctypes

        ctypes.windll.kernel32.SetFileAttributesW(str(path), 0x02)
    except (AttributeError, OSError):
        pass
