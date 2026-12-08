"""The submit queue: one saved job at a time, with copy buttons."""

import html
import json
import os
import re
import sqlite3
import sys
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from jobhunt import paths
from jobhunt.apply import bridge
from jobhunt.collect import cooldowns, geography, settings
from jobhunt.letters import evidence_lines, factbase, phrasing
from jobhunt.models import Row

# ---------------------------------------------------------------- facts

FIELD_LABELS = {
    "first_name": "First name",
    "last_name": "Last name",
    "preferred_name": "Preferred name",
    "email": "Email",
    "phone_country_code": "Phone country code",
    "phone": "Phone",
    "address_line1": "Address",
    "city": "City",
    "postal_code": "Postal code",
    "country": "Country",
    "linkedin_url": "LinkedIn",
    "github_url": "GitHub",
    "portfolio_url": "Portfolio",
    "current_title": "Current title",
    "current_employer": "Current employer",
    "years_experience": "Years of experience",
    "highest_degree": "Highest degree",
    "school": "School",
    "field_of_study": "Field of study",
    "graduation_year": "Graduation year",
    "work_authorization": "Work authorization",
    "requires_sponsorship": "Requires sponsorship",
    "willing_to_relocate": "Willing to relocate",
    "notice_period": "Notice period",
    "earliest_start_date": "Earliest start date",
    "desired_salary": "Desired salary",
    "how_did_you_hear": "How did you hear about us",
}


FIELD_ORDER = list(FIELD_LABELS)


def read_section(text, name):
    """Raw body of one '## name' section."""
    m = re.search(rf"^##\s+{re.escape(name)}\s*$(.*?)(?=^##\s|\Z)", text, re.M | re.S | re.I)
    return m.group(1) if m else ""


# A comment spans lines, and only its first line starts with "<!--". Skipping
# by prefix let the middle of one through: a note ending "...on purpose: outside"
# became a form field called "Which Expects Them. They Are Left Off The Compact
# Cv On Purpose", with a copy button, next to the real ones.
_COMMENT_RE = re.compile(r"<!--.*?(?:-->|\Z)", re.S)


def looks_like_field_name(key):
    """A form field is a name, not a sentence."""
    return bool(key) and "." not in key and len(key.split()) <= 4


def kv_pairs(body):
    out = {}
    for line in _COMMENT_RE.sub(" ", body).splitlines():
        line = line.strip().lstrip("-").strip()
        if not line:
            continue
        if ":" in line:
            k, _, v = line.partition(":")
            k, v = k.strip().lower(), v.strip()
            if v and "TODO" not in v and looks_like_field_name(k):
                out[k] = v
    return out


def load_ats_fields(text):
    """ATS section wins; identity fills anything it didn't cover."""
    fields = kv_pairs(read_section(text, "ats"))
    for k, v in kv_pairs(read_section(text, "identity")).items():
        fields.setdefault(k, v)
    return fields


ROLE_RE = re.compile(
    r"^###\s+(?P<title>.+?)\s+[—-]\s+(?P<company>.+?)\s*"
    r"(?:\((?P<meta>[^)]*)\))?\s*$"
)


def load_roles(text):
    """Per-role fields, for forms that want each job typed in separately."""
    roles = []
    for line in read_section(text, "experience").splitlines():
        m = ROLE_RE.match(line.strip())
        if not m:
            continue
        meta = (m.group("meta") or "").strip()
        dates, location = meta, ""
        if "," in meta:
            dates, _, location = meta.partition(",")
        start, end = dates.strip(), ""
        for dash in ("–", "—", " - "):
            if dash in dates:
                start, _, end = dates.partition(dash)
                break
        roles.append(
            {
                "title": m.group("title").strip(),
                "company": m.group("company").strip(),
                "start": start.strip(),
                "end": end.strip(),
                "location": location.strip(),
            }
        )
    return roles


def load_draft(job):
    folder = os.path.join(paths.OUT_DIR, evidence_lines.slugify(f"{job['company']}-{job['title']}"))
    path = os.path.join(folder, "draft.json")
    if not os.path.exists(path):
        return None, folder
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh), folder
    except (json.JSONDecodeError, OSError):
        return None, folder


# ---------------------------------------------------------------- page

CSS = """
:root{--bg:#0f1115;--card:#171a21;--line:#262b36;--fg:#e6e9ef;--dim:#8b93a7;
--accent:#6ea8fe;--good:#4ade80;--warn:#fbbf24;}
@media(prefers-color-scheme:light){:root{--bg:#f6f7f9;--card:#fff;--line:#e2e5ea;
--fg:#1a1d23;--dim:#6b7280;--accent:#2563eb;--good:#15803d;}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);
font:15px/1.5 system-ui,-apple-system,sans-serif;padding:16px}
.wrap{max-width:1100px;margin:0 auto}
.top{display:flex;justify-content:space-between;align-items:baseline;
gap:12px;flex-wrap:wrap;margin-bottom:6px}
h1{font-size:19px;margin:0}
.prog{color:var(--dim);font-size:13px}
.jobcard{background:var(--card);border:1px solid var(--line);border-radius:12px;
padding:16px;margin-bottom:14px}
.jobcard h2{margin:0 0 4px;font-size:17px}
.pill{display:inline-block;background:var(--line);color:var(--dim);
border-radius:20px;padding:1px 9px;font-size:11.5px;margin-right:5px}
.go{display:inline-block;margin-top:12px;background:var(--accent);color:#fff;
padding:9px 16px;border-radius:8px;text-decoration:none;font-weight:600}
.cols{display:grid;grid-template-columns:1fr 1fr;gap:14px;align-items:start}
@media(max-width:860px){.cols{grid-template-columns:1fr}}
.panel{background:var(--card);border:1px solid var(--line);
border-radius:12px;padding:14px}
.panel h3{margin:0 0 10px;font-size:12px;text-transform:uppercase;
letter-spacing:.06em;color:var(--dim)}
.f{display:flex;gap:8px;align-items:center;padding:5px 0;
border-bottom:1px solid var(--line)}
.f:last-child{border-bottom:none}
.f .lab{flex:0 0 40%;color:var(--dim);font-size:12.5px}
.f .val{flex:1;font-size:13.5px;word-break:break-word}
.cp{flex:0 0 auto;background:transparent;border:1px solid var(--line);
color:var(--dim);border-radius:6px;padding:3px 9px;font-size:11.5px;cursor:pointer}
.cp:hover{color:var(--fg);border-color:var(--accent)}
.cp.done{color:var(--good);border-color:var(--good)}
.block{background:var(--bg);border:1px solid var(--line);border-radius:8px;
padding:10px;font-size:13.5px;white-space:pre-wrap;margin:6px 0 4px;
max-height:230px;overflow:auto}
.qa{margin-bottom:12px}
.qa .q{font-weight:600;font-size:13.5px;margin-bottom:2px}
.role{border-left:2px solid var(--line);padding-left:10px;margin-bottom:10px}
.warn{background:#3a2a0a;border:1px solid var(--warn);color:#fde68a;
border-radius:8px;padding:10px;font-size:13px;margin-bottom:12px}
@media(prefers-color-scheme:light){.warn{background:#fffbeb;color:#854d0e}}
.nav{display:flex;gap:8px;flex-wrap:wrap;margin-top:16px}
.nav button,.nav a{background:var(--card);color:var(--fg);border:1px solid var(--line);
border-radius:8px;padding:10px 15px;font-size:14px;cursor:pointer;
text-decoration:none;display:inline-block}
.nav .primary{background:var(--good);border-color:var(--good);color:#06240f;font-weight:700}
@media(prefers-color-scheme:light){.nav .primary{color:#fff}}
.nav .danger{border-color:var(--warn);color:#fca5a5}
@media(prefers-color-scheme:light){.nav .danger{color:#991b1b}}
.nav.navtop{margin:0 0 16px}
.undobar{background:#44340f;color:#fcd34d;padding:10px 14px;border-radius:8px;margin:0 0 14px;font-size:14px}
.undobar button{margin-left:10px;background:#fcd34d;color:#1a1a1a;border:0;border-radius:6px;padding:4px 12px;font-weight:700;cursor:pointer}
/* The bottom bar follows you down the page, so the buttons are always one
   click away however long the letter runs. */
.nav.navbot{position:sticky;bottom:0;background:var(--bg);
padding:10px 0 12px;margin-top:16px;border-top:1px solid var(--line);z-index:5}
.hint{color:var(--dim);font-size:12.5px;margin:6px 0 0}
.empty{background:var(--card);border:1px solid var(--line);border-radius:12px;
padding:30px;text-align:center;color:var(--dim)}
code{background:var(--line);padding:1px 5px;border-radius:4px;font-size:12.5px}
"""


JS = """
function cp(btn, id){
  const el = document.getElementById(id);
  const txt = el.dataset.raw !== undefined ? el.dataset.raw : el.innerText;
  navigator.clipboard.writeText(txt).then(()=>{
    const old = btn.innerText;
    btn.innerText = 'copied'; btn.classList.add('done');
    setTimeout(()=>{btn.innerText = old; btn.classList.remove('done');}, 1100);
  }).catch(()=>{
    // clipboard API needs a secure context; localhost qualifies, but fall back
    const r = document.createRange(); r.selectNodeContents(el);
    const s = window.getSelection(); s.removeAllRanges(); s.addRange(r);
    alert('Press Ctrl-C to copy the selected text.');
  });
}
// A reload restores the scroll position you were at. Acting from the bottom
// of a long posting therefore loaded the NEXT job with the view still at the
// bottom, which looked exactly like the button had done nothing. Turning off
// scroll restoration makes every new job start at the top, where its title is.
try{ if('scrollRestoration' in history) history.scrollRestoration = 'manual'; }catch(e){}

let BUSY = false;
function mark(uid, status){
  if(BUSY) return;                 // double-tap must not skip two jobs
  BUSY = true;
  document.querySelectorAll('.nav button').forEach(b => b.disabled = true);
  fetch('/status', {method:'POST', headers:{'Content-Type':'application/json'},
    body: JSON.stringify({uid:uid, status:status})})
   .then(r => { if(!r.ok) throw new Error(r.status);
     // Remember what was just done, so the NEXT page can offer to undo it.
     // "a" acts instantly and the page reloads onto a different job, so an
     // accidental press used to be unrecoverable here - you had to go to the
     // dashboard and hunt for a title you never read.
     try{ sessionStorage.setItem('jh_last',
            JSON.stringify({uid:uid, status:status, t:Date.now(),
                            title:(window.__title || '')})); }catch(e){}
     window.scrollTo(0, 0);
     location.reload();
   })
   .catch(e => {
     BUSY = false;
     document.querySelectorAll('.nav button').forEach(b => b.disabled = false);
     alert('Could not save: ' + e);
   });
}
window.addEventListener('pageshow', () => { window.scrollTo(0, 0); });

// An undo bar for the action that brought you here. Shown only for a minute:
// long enough to catch a mis-press, short enough that it is never ambiguous
// which job it refers to.
function showUndo(){
  let last = null;
  try{ last = JSON.parse(sessionStorage.getItem('jh_last') || 'null'); }catch(e){}
  if(!last || !last.uid) return;
  if(Date.now() - (last.t || 0) > 60000){
    try{ sessionStorage.removeItem('jh_last'); }catch(e){}
    return;
  }
  const bar = document.getElementById('undobar');
  if(!bar) return;
  const what = {applied:'Marked applied', skipped:'Skipped', hidden:'Hidden',
                expired:'Marked expired', new:'Unsaved'}[last.status] || 'Changed';
  bar.innerHTML = what + ': <b>' + (last.title || 'previous job') + '</b> ' +
    '<button onclick="undoLast()">Undo</button>';
  bar.style.display = 'block';
}
function undoLast(){
  let last = null;
  try{ last = JSON.parse(sessionStorage.getItem('jh_last') || 'null'); }catch(e){}
  if(!last || !last.uid) return;
  try{ sessionStorage.removeItem('jh_last'); }catch(e){}
  // Back to saved, which is where it was before any of these actions.
  fetch('/status', {method:'POST', headers:{'Content-Type':'application/json'},
    body: JSON.stringify({uid:last.uid, status:'shortlist'})})
   .then(r => { if(!r.ok) throw new Error(r.status); location.reload(); })
   .catch(e => alert('Could not undo: ' + e));
}
function markCooldown(uid){
  if(BUSY) return;
  const answer = prompt('How many days before this company will take '
                        + 'another application?', '90');
  if(answer === null) return;
  const days = parseInt(answer, 10);
  if(!(days > 0)){ alert('Enter a number of days, like 90.'); return; }
  BUSY = true;
  fetch('/cooldown', {method:'POST', headers:{'Content-Type':'application/json'},
    body: JSON.stringify({uid:uid, days:days})})
   .then(r => r.json().then(j => { if(!r.ok) throw new Error(j.error || r.status);
     window.scrollTo(0, 0); location.reload(); }))
   .catch(e => { BUSY = false; alert('Could not set the cooldown: ' + e.message); });
}
window.addEventListener('load', showUndo);
document.addEventListener('keydown', e => {
  if(e.target.tagName === 'INPUT' || e.target.tagName === 'TEXTAREA') return;
  if(e.metaKey || e.ctrlKey || e.altKey) return;
  if(e.key === 'a' && window.__uid) mark(window.__uid, 'applied');
  if(e.key === 's' && window.__uid) mark(window.__uid, 'skipped');
  if(e.key === 'u' && window.__uid) mark(window.__uid, 'new');
  if(e.key === 'x' && window.__uid) mark(window.__uid, 'expired');
  if(e.key === 'h' && window.__uid) mark(window.__uid, 'hidden');
  if(e.key === 'c' && window.__uid) markCooldown(window.__uid);
  if(e.key === 'o' && window.__url) openForm(null);
});
// With the browser extension installed, the form opens in a tab it knows
// belongs to this job, so its Fill button knows what to put in. Without
// it, an ordinary new tab.
function openForm(ev){
  if(document.documentElement.dataset.jhExtension && window.__uid){
    window.postMessage({jobhunt: 'open', uid: window.__uid}, location.origin);
    return false;
  }
  if(!ev) window.open(window.__url, '_blank');
  return true;
}
"""


def field_row(label, value, idx):
    e = html.escape
    return (
        f'<div class="f"><div class="lab">{e(label)}</div>'
        f'<div class="val" id="f{idx}" data-raw="{e(value)}">{e(value)}</div>'
        f'<button class="cp" onclick="cp(this,\'f{idx}\')">copy</button></div>'
    )


def render(job, draft, folder, fields, roles, done, total, held=0, gone=0, abroad=0):
    e = html.escape
    held_note = f" · {held} held by a company cooldown" if held else ""
    held_note += (
        f" · {abroad} left out: only open to people allowed to work "
        f"in the US or another country you can't"
        if abroad
        else ""
    )
    gone_note = f" ({gone} likely expired, at the back)" if gone else ""
    if job is None:
        # Empty because every remaining posting is waiting on a cooldown is
        # not the same as empty, and should not look like it.
        waiting = (
            f"<p>{held} saved posting{'s are' if held != 1 else ' is'} "
            f"waiting because the company is on cooldown. "
            f"{'They come' if held != 1 else 'It comes'} back here by "
            f"{'themselves' if held != 1 else 'itself'} when it ends "
            f"&mdash; the <b>Cooldown</b> tab on the dashboard shows how "
            f"long.</p>"
            if held
            else ""
        )
        # Double-clicks, not commands: the user runs this from Windows Explorer.
        return f"""<!doctype html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Submit queue</title><style>{CSS}</style></head><body><div class="wrap">
<h1>Submit queue</h1>
<div class="empty"><p>Nothing in the queue.</p>{waiting}
<p>Open the dashboard with <b>start.bat</b>, click <b>Save</b> on jobs worth
applying to, then double-click <b>draft.bat</b>.</p></div>
</div></body></html>"""

    idx = [0]

    # The last check found this posting gone. Said here rather than hidden,
    # because the check can be wrong and the link is one click away.
    keys = job.keys()
    thin = draft.get("_thin") if isinstance(draft, dict) else False
    thin_note = (
        (
            '<div class="warn"><b>This posting barely matches your record.</b><br>'
            f"Only {draft.get('_match_count', 0)} of its requirements could be "
            "backed by anything in facts.md, so the letter is short and general. "
            "Either write the bridge yourself or skip it — a letter that plainly "
            "does not know what the job is does more harm than no application."
            "</div>"
        )
        if thin
        else ""
    )

    expired_note = (
        '<div class="warn"><b>This posting looks closed.</b><br>'
        "The last check found the page gone or marked expired. Open it before "
        "drafting — if it loads fine, apply as normal.</div>"
        if "alive" in keys and job["alive"] == 0
        else ""
    )

    def row(label, value):
        idx[0] += 1
        return field_row(label, value, idx[0])

    # The same controls at the top and the bottom. Working a long posting used
    # to mean scrolling to the end to act, and the page then reloaded at that
    # same scroll position, so the next job looked like nothing had happened.
    def nav(where):
        uid = e(job["uid"])
        return (
            f'<div class="nav nav{where}">'
            f"<button class=\"primary\" onclick=\"mark('{uid}','applied')\">"
            f"Mark applied &rarr; next <small>(a)</small></button>"
            f"<button onclick=\"mark('{uid}','skipped')\">Skip <small>(s)</small></button>"
            # Unsave, not Skip. Skip means "not now" and leaves a skipped
            # badge on the row; Unsave puts it back in the pool as if it had
            # never been saved, so it can be saved again later without
            # looking like a decision already made.
            f"<button onclick=\"mark('{uid}','new')\" "
            f'title="Back to the pool - it leaves this queue and stops being '
            f'saved">Unsave <small>(u)</small></button>'
            f"<button class=\"danger\" onclick=\"mark('{uid}','expired')\">"
            f"Expired <small>(x)</small></button>"
            # The company is not reading applications: hold every posting of
            # theirs, not just this one, until it ends.
            f'<button onclick="markCooldown(\'{uid}\')" title="This company '
            f"is not taking applications for a while - hold all of its "
            f'postings">Cooldown <small>(c)</small></button>'
            f"<button class=\"danger\" onclick=\"mark('{uid}','hidden')\">"
            f"Hide <small>(h)</small></button>"
            f'<a href="/">Reload</a></div>'
        )

    # --- ATS fields
    rows = "".join(
        row(FIELD_LABELS.get(k, k.replace("_", " ").title()), fields[k])
        for k in FIELD_ORDER
        if k in fields
    )
    extra = "".join(
        row(k.replace("_", " ").title(), v)
        for k, v in fields.items()
        if k not in FIELD_LABELS and k not in ("name", "email_academic")
    )
    ats_panel = (
        f'<div class="panel"><h3>Your details</h3>{rows}{extra}</div>'
        if (rows or extra)
        else '<div class="panel"><h3>Your details</h3>'
        '<p style="color:var(--dim);font-size:13px">Nothing filled in yet — '
        "add an <code>## ats</code> section to facts.md.</p></div>"
    )

    # --- per-role fields
    role_html = ""
    for r in roles:
        bits = "".join(
            row(lab, r[key])
            for lab, key in (
                ("Job title", "title"),
                ("Company", "company"),
                ("Start", "start"),
                ("End", "end"),
                ("Location", "location"),
            )
            if r.get(key)
        )
        role_html += f'<div class="role">{bits}</div>'
    roles_panel = f'<div class="panel"><h3>Work history</h3>{role_html}</div>' if role_html else ""

    # --- drafted content
    draft_panel = ""
    if draft:
        idx[0] += 1
        cl_id = f"f{idx[0]}"
        # Letters are written as paragraphs now; fall back to the old single
        # field so folders drafted before that still display.
        # tailor.py writes the assembled letter into draft.json, so there is
        # nothing to rebuild. Rebuilding it here is what put a different
        # letter in this panel than in the PDF: this code never learned about
        # the fit paragraph, so the one paragraph that argues the job was
        # missing from the box the user copies out of.
        paras = list(draft.get("letter_paragraphs") or [])
        if not paras:
            # Folders drafted before that was written still display.
            paras = [draft.get("letter_opening", "")]
            paras += list(draft.get("letter_body") or [])
            fit = (draft.get("fit") or "").strip()
            if fit:
                paras.append(fit)
            why = (draft.get("why_company") or "").strip()
            if why and why.upper() != "NEEDS_RESEARCH":
                paras.append(why)  # empty when there was nothing honest to say
            paras.append(draft.get("letter_closing", ""))
        # Everything here has to be sendable as it stands. This panel used to
        # add "[ADD ONE SENTENCE ON WHY THIS EMPLOYER]" when the drafter had
        # nothing honest to say about the employer, which is an instruction to
        # you, not part of the letter — the PDF dropped it and this copy box
        # kept it. sendable() is the same filter the PDF uses.
        cover = phrasing.sendable(
            "\n\n".join(p.strip() for p in paras if p and p.strip())
            or draft.get("cover_letter", "")
        )
        # Greeting and sign-off included, as the .md has it: the box is
        # pasted into the application form whole.
        if draft.get("letter_text"):
            cover = phrasing.sendable(draft["letter_text"])
        parts = ['<div class="panel"><h3>Drafted for this job</h3>']
        if draft.get("_unsupported"):
            parts.append(
                '<div class="warn"><b>⚠ Check before sending.</b><br>'
                + "<br>".join(e(u.get("claim", "")) for u in draft["_unsupported"])
                + "</div>"
            )
        if cover:
            parts.append(
                f'<div class="qa"><div class="q">Cover letter '
                f'<button class="cp" onclick="cp(this,\'{cl_id}\')">copy</button></div>'
                f'<div class="block" id="{cl_id}">{e(cover)}</div></div>'
            )
        for qa in draft.get("screening_answers", []):
            # Same rule as the letter: a form field is pasted straight into
            # someone's ATS, so an answer that is really an instruction to you
            # ("[YOUR NOTICE PERIOD]") is dropped rather than shown as copyable.
            answer = phrasing.sendable(qa.get("answer", ""))
            if not answer:
                continue
            idx[0] += 1
            aid = f"f{idx[0]}"
            parts.append(
                f'<div class="qa"><div class="q">{e(qa.get("question", ""))} '
                f'<button class="cp" onclick="cp(this,\'{aid}\')">copy</button></div>'
                f'<div class="block" id="{aid}">{e(answer)}</div></div>'
            )
        parts.append("</div>")
        draft_panel = "".join(parts)
    else:
        draft_panel = (
            '<div class="panel"><h3>Drafted for this job</h3>'
            '<p style="color:var(--dim);font-size:13px">No draft yet. '
            "Save it on the dashboard, then double-click "
            "<b>draft.bat</b>.</p></div>"
        )

    meta = "".join(
        f'<span class="pill">{e(str(v))}</span>'
        for v in (job["company"], job["location"], job["source"])
        if v
    )

    return f"""<!doctype html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Apply — {e(job["title"])}</title><style>{CSS}</style></head><body>
<div class="wrap">
<div class="top"><h1>Submit queue</h1>
<div class="prog">{done} applied · {total} in queue{gone_note}{held_note}</div></div>
<div id="undobar" class="undobar" style="display:none"></div>

<div class="jobcard">
  <h2>{e(job["title"])}</h2>
  {expired_note}
  {thin_note}
  <div>{meta}</div>
  <a class="go" id="jh-open" href="{e(job["url"] or "#")}" target="_blank" rel="noopener"
     onclick="return openForm(event)"
     data-jh-uid="{e(job["uid"])}" data-jh-title="{e(job["title"] or "")}"
     data-jh-company="{e(job["company"] or "")}" data-jh-left="{total}">
    Open application form →</a>
</div>

{nav("top")}

<div class="cols">
  <div>{ats_panel}{roles_panel}</div>
  <div>{draft_panel}</div>
</div>

{nav("bot")}
<p class="hint">Shortcuts: <b>o</b> open form · <b>a</b> applied · <b>s</b> skip ·
<b>u</b> unsave · <b>x</b> expired · <b>h</b> hide</p>
</div>
<script>window.__uid={js_str(job["uid"])};window.__url={js_str(job["url"] or "")};
window.__title={js_str(job["title"] or "")};
{JS}</script></body></html>"""


# ---------------------------------------------------------------- server


def db():
    conn = sqlite3.connect(paths.DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def _stamp_status(conn, uid):
    """Record WHEN this changed, if the column is there.

    The dashboard shows "just now" / "4d ago" beside an applied or skipped
    row so a mis-click stands out. Actions taken in this queue were not being
    stamped, so a job applied from here looked older than one applied from
    the dashboard - which is the wrong way round, since this is where most of
    them get marked.
    """
    if not has_column(conn, "status_at"):
        return
    conn.execute(
        "UPDATE jobs SET status_at=? WHERE uid=?",
        (datetime.now(timezone.utc).isoformat(timespec="seconds"), uid),
    )


def js_str(value):
    """A JSON string safe to embed in a <script> block.

    json.dumps alone is not: a scraped title containing "</script>" closes the
    block and whatever follows is parsed as HTML. The existing escaping test
    caught this the moment the job title was passed through to the page.
    """
    return (
        json.dumps(str(value or ""))
        .replace("</", "<\\/")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


def has_column(conn, name):
    """jobhunt.py owns the schema. This file only reads, so it asks rather
    than assuming — a queue that crashes because a column arrived later is
    worse than a queue that simply doesn't sort by it."""
    try:
        return any(r[1] == name for r in conn.execute("PRAGMA table_info(jobs)"))
    except sqlite3.Error:
        return False


def _cooled(conn):
    """Companies on cooldown, as the collector records them."""
    return cooldowns.cooled_companies(conn)


def queue_jobs() -> list[Row]:
    """Every job in the queue, in queue order: what fill.bat works through."""
    return _queue()[0]


def queue_state():
    ready, done, held, gone, _abroad = _queue()
    return (ready[0] if ready else None), done, len(ready), held, gone


def set_status(uid: str, status: str) -> None:
    """One place that marks a job applied, skipped, expired or back in the
    queue - the submit page and fill.bat both use it."""
    if status not in ("applied", "skipped", "new", "shortlist", "hidden", "expired"):
        raise ValueError("bad status")
    conn = db()
    try:
        if status == "expired":
            # Not a status of its own: it drops out of the queue like a
            # skip, and records WHY, so the dashboard shows the same red
            # tag the automatic check uses and a re-check can correct it.
            conn.execute("UPDATE jobs SET status='skipped' WHERE uid=?", (uid,))
            _stamp_status(conn, uid)
            if has_column(conn, "alive"):
                conn.execute(
                    "UPDATE jobs SET alive=0, checked_at=? WHERE uid=?",
                    (datetime.now(timezone.utc).isoformat(timespec="seconds"), uid),
                )
        else:
            conn.execute("UPDATE jobs SET status=? WHERE uid=?", (status, uid))
            _stamp_status(conn, uid)
        conn.commit()
    finally:
        conn.close()


def _queue():
    conn = db()
    # A posting confirmed gone goes last in the queue rather than first: it is
    # still here in case the check was wrong, but it should not be the next
    # thing you spend twenty minutes on.
    # CASE, not "(alive = 0)". For a posting nothing has checked yet that
    # expression is NULL, and SQLite sorts NULL FIRST - so the queue opened
    # with the postings whose state was unknown, ahead of every posting known
    # to be live. Those unknowns are the oldest saves, which by the time you
    # reach them are the ones most likely to be gone. Known live first,
    # unchecked next, confirmed gone last.
    order = (
        ("CASE WHEN alive IS NULL THEN 1 WHEN alive = 0 THEN 2 ELSE 0 END, score DESC")
        if has_column(conn, "alive")
        else "score DESC"
    )
    saved = conn.execute(f"SELECT * FROM jobs WHERE status='shortlist' ORDER BY {order}").fetchall()
    # Held: saved, but the company will not read another application yet.
    # They stay saved and come back to the queue the day the cooldown ends.
    cooled = _cooled(conn)
    ready = [r for r in saved if cooldowns.company_key(r["company"]) not in cooled]
    held = len(saved) - len(ready)
    # Saved before the collector could tell, and only open to people
    # allowed to work somewhere the user is not: "(Remote in the U.S.)" in the
    # title, "must be authorized to work in the U.S." at the bottom. Their
    # forms ask the user to state that the user is, so they leave the queue. They stay
    # saved; the dashboard still shows them.
    abroad = []
    if True:
        try:
            cfg = settings.load_config()
            keep = []
            for r in ready:
                why = geography.place_limit({k: r[k] for k in r.keys()}, cfg)
                (abroad if why else keep).append(r)
            ready = keep
        except Exception as exc:
            print(f"  ! work-location check skipped: {exc}")
    # Postings the last check found gone. They are already at the back of
    # the queue; this says how many, so the queue's length is not mistaken
    # for the work left in it. Held ones are not in the queue, so not here.
    gone = sum(1 for r in ready if "alive" in r.keys() and r["alive"] == 0)
    done = conn.execute("SELECT COUNT(*) FROM jobs WHERE status='applied'").fetchone()[0]
    conn.close()
    return ready, done, held, gone, abroad


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, body, ctype="text/html; charset=utf-8"):
        payload = body.encode("utf-8") if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(payload)))
        origin = self.headers.get("Origin") or ""
        if origin.startswith("chrome-extension://"):
            # The browser extension may read the answer; web pages may not.
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.end_headers()
        self.wfile.write(payload)

    def _api(self, method):
        """The extension's requests (bridge.py). True if this was one."""
        if not self.path.startswith("/api/"):
            return False
        length = int(self.headers.get("Content-Length", 0) or 0)
        body = self.rfile.read(length) if length else b""
        code, data = bridge.handle(method, self.path, self.headers, body)
        self._send(code, json.dumps(data), "application/json")
        return True

    def do_OPTIONS(self):
        self._send(
            204 if (self.headers.get("Origin") or "").startswith("chrome-extension://") else 403,
            b"",
            "text/plain",
        )

    def do_GET(self):
        if self._api("GET"):
            return
        if self.path not in ("/", "/index.html"):
            self._send(404, "not found", "text/plain")
            return

        raw = (
            open(paths.FACTS_PATH, encoding="utf-8").read()
            if os.path.exists(paths.FACTS_PATH)
            else ""
        )
        fields = load_ats_fields(raw)
        roles = load_roles(factbase.strip_todos(raw))
        ready, done, held, gone, abroad = _queue()
        job, total = (ready[0] if ready else None), len(ready)
        draft, folder = load_draft(job) if job else (None, "")
        self._send(
            200, render(job, draft, folder, fields, roles, done, total, held, gone, len(abroad))
        )

    def do_POST(self):
        if self._api("POST"):
            return
        if self.path == "/cooldown":
            try:
                length = int(self.headers.get("Content-Length", 0))
                data = json.loads(self.rfile.read(length) or b"{}")
                conn = db()
                try:
                    result = cooldowns.cooldown_request(conn, data["uid"], int(data.get("days", 0)))
                finally:
                    conn.close()
                self._send(200, json.dumps(result), "application/json")
            except Exception as exc:
                self._send(400, json.dumps({"error": str(exc)}), "application/json")
            return
        if self.path != "/status":
            self._send(404, "not found", "text/plain")
            return
        try:
            length = int(self.headers.get("Content-Length", 0))
            data = json.loads(self.rfile.read(length) or b"{}")
            set_status(data["uid"], data["status"])
            self._send(200, json.dumps({"ok": True}), "application/json")
        except Exception as exc:
            self._send(400, json.dumps({"error": str(exc)}), "application/json")

    def log_message(self, *args):
        pass


class QueueServer(ThreadingHTTPServer):
    """One server per port. Python's default lets a second server on Windows
    bind a port another still holds, and the browser then reaches either.

    One thread per request: the browser opens spare connections it sends
    nothing on, and with one thread the extension's requests waited behind
    them until they timed out."""

    allow_reuse_address = os.name != "nt"
    daemon_threads = True

    def server_bind(self):
        import socket

        if os.name == "nt" and hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def main():
    if "--selftest" in sys.argv:
        sys.exit("The tests live in tests/: run  python -m pytest")
    if not os.path.exists(paths.DB_PATH):
        sys.exit("No jobs.db yet. Run:  python -m jobhunt fetch")
    port = None
    for a in sys.argv[1:]:
        if a.isdigit():
            port = int(a)
    server = None
    for p in [port] if port else [8766] + list(range(8767, 8786)):
        try:
            server = QueueServer(("127.0.0.1", p), Handler)
            port = p
            break
        except OSError:
            # Something already holds it: an older dashboard or queue
            # window. The next port works just as well.
            continue
    if server is None:
        sys.exit(
            "Could not find a free port for the submit queue. "
            "Restart the computer and double-click submit.bat again."
        )
    ready, done, held, gone, abroad = _queue()
    total = len(ready)
    print(
        f"Submit queue: http://localhost:{port}   ({done} applied, "
        f"{total} in queue"
        + (f", {gone} of them likely expired" if gone else "")
        + (f", {held} held by a company cooldown" if held else "")
        + ")"
    )
    if abroad:
        print(
            f"Left out {len(abroad)} saved job(s) open only to people allowed "
            f"to work in the US (or another country you can't):"
        )
        for r in abroad[:8]:
            print(f"   {r['title'][:60]} - {r['company'][:24]}")
    if not total:
        print("Queue is empty — save some jobs in the dashboard first.")
    # Opened here, at the port that was actually free. submit.bat used to
    # open :8766 itself, which showed whatever else was there.
    if "--no-browser" not in sys.argv:
        import threading
        import webbrowser

        threading.Timer(0.8, lambda: webbrowser.open(f"http://localhost:{port}")).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nstopped")
