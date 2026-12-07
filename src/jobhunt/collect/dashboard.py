"""The local dashboard: HTML, JSON endpoints and access control."""

import html
import json
import os
import re
import secrets
import shutil
import socket
import subprocess
import threading
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer

from jobhunt import paths
from jobhunt.collect import cooldowns, database, geography, liveness, postings

# ---------------------------------------------------------------- dashboard

PAGE_CSS = """
:root{--bg:#0f1115;--card:#171a21;--line:#262b36;--fg:#e6e9ef;--dim:#8b93a7;
--accent:#6ea8fe;--good:#4ade80;--warn:#fbbf24;}
@media(prefers-color-scheme:light){:root{--bg:#f6f7f9;--card:#fff;--line:#e2e5ea;
--fg:#1a1d23;--dim:#6b7280;--accent:#2563eb;}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.5 system-ui,sans-serif;padding:16px}
h1{font-size:19px;margin:0 0 4px}
.sub{color:var(--dim);font-size:13px;margin-bottom:14px}
.bar{display:flex;gap:8px;flex-wrap:wrap;margin-bottom:14px}
input,select,button{background:var(--card);color:var(--fg);border:1px solid var(--line);
border-radius:8px;padding:8px 10px;font-size:14px}
input{flex:1;min-width:180px}
button{cursor:pointer}
table{width:100%;border-collapse:collapse;background:var(--card);
border:1px solid var(--line);border-radius:10px;overflow:hidden}
th,td{text-align:left;padding:10px;border-bottom:1px solid var(--line);vertical-align:top}
th{font-size:12px;text-transform:uppercase;color:var(--dim);letter-spacing:.04em}
tr:last-child td{border-bottom:none}
a{color:var(--accent);text-decoration:none;font-weight:600}
a:hover{text-decoration:underline}
.meta{color:var(--dim);font-size:12.5px;margin-top:3px}
.score{font-weight:700;color:var(--good)}
.act button{padding:5px 9px;font-size:12px;margin:0 3px 3px 0}
.applied{opacity:.5}
.pill{display:inline-block;background:var(--line);color:var(--dim);border-radius:20px;
padding:1px 8px;font-size:11px;margin-right:4px}
.pill.remote{background:#1e3a5f;color:#9dc4f8}
.pill.local{background:#1e4620;color:#86efac}
.pill.intern{background:#4a3210;color:#fcd34d}
.pill.done{background:#14532d;color:#86efac;font-weight:700}
.pill.gone{background:#4c1d1d;color:#fca5a5;font-weight:700}
/* Amber, not red: skipping is a decision you made and can undo, while
   expired is the posting being gone. They should not read as the same thing
   at a glance. */
.pill.skipped{background:#44340f;color:#fcd34d;font-weight:700}
.pill.cool{background:#172554;color:#93c5fd;font-weight:700}
button.cool{border-color:#1d4ed8;color:#93c5fd}
.notice{background:#052e16;border:1px solid #166534;color:#bbf7d0;
  padding:10px 12px;border-radius:8px;margin:0 0 10px}
.pill.when{background:#1f2937;color:#9ca3af}
tr.gone a{opacity:.55}
.pill.tap{cursor:pointer}
.pill.tap:hover{background:var(--accent);color:#fff}
#more{margin:10px 0 0;color:var(--dim);font-size:13px;display:none}
#more b{color:var(--fg)}
#more button{margin-left:8px;padding:3px 10px;font-size:12.5px}
@media(prefers-color-scheme:light){.pill.done{background:#bbf7d0;color:#14532d}}
.act button.done{background:var(--good);border-color:var(--good);color:#06240f;
font-weight:700;cursor:default}
@media(prefers-color-scheme:light){.act button.done{color:#fff}}
@media(prefers-color-scheme:light){.pill.remote{background:#dbeafe;color:#1e40af}
.pill.local{background:#dcfce7;color:#166534}.pill.intern{background:#fef3c7;color:#92400e}
.pill.gone{background:#fee2e2;color:#991b1b}}
.tabs{display:flex;gap:6px;flex-wrap:wrap;margin-bottom:12px}
.tabs button{background:var(--card);border:1px solid var(--line);color:var(--dim);
border-radius:20px;padding:6px 14px;font-size:13px;cursor:pointer}
.tabs button.on{background:var(--accent);border-color:var(--accent);color:#fff;font-weight:600}
.count{opacity:.65;font-size:11.5px;margin-left:4px}

/* Phone: the three-column table becomes a stack of cards. A table on a
   390px screen forces each title into a narrow column and pushes the
   buttons into a tall vertical stack, so you scroll past one job per screen. */
@media(max-width:700px){
  body{padding:12px}
  .hide-phone{display:none}
  table,thead,tbody,tr,td{display:block;width:100%}
  thead{display:none}
  table{border-radius:12px}
  tr{border-bottom:1px solid var(--line);padding:13px 14px}
  tr:last-child{border-bottom:none}
  td{border:none;padding:0}
  td:first-child a{font-size:16px;line-height:1.35}
  .score{text-align:right;font-size:13px;margin-top:6px}
  .score::before{content:"fit ";color:var(--dim);font-weight:400}
  .act{display:flex;gap:8px;margin-top:9px}
  .act button{flex:1;margin:0;padding:11px 4px;font-size:13.5px}
  .tabs button{padding:8px 13px;font-size:13.5px}
  .bar{gap:6px}
  input{min-width:0;font-size:16px}   /* 16px stops iOS zooming on focus */
  select{font-size:15px}
}
"""


PAGE_JS = r"""
// Every posting from the same company changes together: the cooldown is the
// company's, not the posting's. data-ck is that company, normalised the same
// way the server normalises it, so "SoundForge" and "Soundforge Inc." move
// as one.
function markCompany(ck, cool, label){
  document.querySelectorAll('tbody tr').forEach(tr=>{
    if(!ck || tr.dataset.ck !== ck) return;
    tr.dataset.cool = cool ? '1' : '0';
    const meta = tr.querySelector('.meta');
    const old = tr.querySelector('.pill.cool');
    if(old) old.remove();
    if(cool && meta){
      const pill = document.createElement('span');
      pill.className = 'pill cool'; pill.textContent = 'cooldown · ' + label;
      meta.insertBefore(pill, meta.firstChild);
    }
    const btn = [...tr.querySelectorAll('.act button')]
      .find(b => /cooldown/i.test(b.textContent));
    if(btn){
      const uid = tr.querySelector('.act button[onclick*="setStatus"]')
        ?.getAttribute('onclick')?.match(/'([^']+)'/)?.[1];
      btn.textContent = cool ? 'End cooldown' : 'Cooldown';
      btn.classList.toggle('cool', cool);
      btn.setAttribute('onclick', cool ? `endCooldown('${uid}',this)`
                                       : `setCooldown('${uid}',this)`);
    }
  });
}
function postCooldown(uid, days){
  return fetch('/cooldown', {method:'POST',
    headers:{'Content-Type':'application/json'},
    body: JSON.stringify({uid:uid, days:days})})
  .then(r=>r.json().then(j=>{ if(!r.ok) throw new Error(j.error||r.status);
                              return j; }));
}
function setCooldown(uid, el){
  const keepY = window.scrollY;
  // Limits differ - SoundForge is two per 90 days, others are 30 or 180 -
  // so the length is asked, with 90 filled in.
  const answer = prompt('How many days before this company will take '
                        + 'another application?', '90');
  if(answer === null) return;
  const days = parseInt(answer, 10);
  if(!(days > 0)){ alert('Enter a number of days, like 90.'); return; }
  postCooldown(uid, days).then(j=>{
    const label = j.days_left <= 1 ? 'ends today' : j.days_left + ' days left';
    markCompany(j.key, true, label);
    applyFilter(); window.scrollTo(0, keepY);
  }).catch(e=>alert('Could not set the cooldown: '+e.message));
}
function endCooldown(uid, el){
  const keepY = window.scrollY;
  postCooldown(uid, 0).then(j=>{
    markCompany(j.key, false, '');
    applyFilter(); window.scrollTo(0, keepY);
  }).catch(e=>alert('Could not end the cooldown: '+e.message));
}
function setStatus(uid, status, el){
  // Hiding the button that was just clicked moves focus to the body, and the
  // browser re-scrolls. Pin the position and put it back afterwards, so
  // working down a list does not keep throwing you somewhere else.
  const keepY = window.scrollY;
  try{ el.blur(); }catch(e){}
  fetch('/status', {method:'POST', headers:{'Content-Type':'application/json'},
    body: JSON.stringify({uid:uid, status:status})})
  .then(r=>{ if(!r.ok) throw new Error(r.status);
    const row = el.closest('tr');
    if(status==='hidden'){ row.remove(); applyFilter();
      window.scrollTo(0, keepY); return; }
    row.dataset.status = status;
    row.dataset.filtered = (status === 'filtered') ? '1' : '0';
    row.classList.toggle('applied',
      status !== 'new' && status !== 'filtered');

    // Marking something applied used to change almost nothing on screen, so
    // the button looked dead. Say it plainly: a badge on the row and a
    // finished-looking button.
    const meta = row.querySelector('.meta');
    const existing = row.querySelector('.pill.done');
    if(status === 'applied' && meta && !existing){
      const pill = document.createElement('span');
      pill.className = 'pill done'; pill.textContent = 'applied';
      meta.insertBefore(pill, meta.firstChild);
    } else if(status !== 'applied' && existing){
      existing.remove();
    }
    renderActions(row, uid, status);
    applyFilter();
    window.scrollTo(0, keepY);
  }).catch(e=>alert('Could not save: '+e));
}
// Reordering is done here rather than in SQL because every other control on
// this page is client-side: changing the sort should not cost a round trip or
// your scroll position.
//
// A confirmed-dead posting stays last whatever the sort. It is still visible
// and still openable, because the liveness check can be wrong, but it should
// never be the first thing you see.
function sortRows(){
  const mode = (document.getElementById('sort')||{}).value || 'fit';
  const tb = document.querySelector('table tbody');
  if(!tb) return;
  const rows = [...tb.querySelectorAll('tr')];
  const dead = tr => (tr.classList.contains('gone') ||
                      tr.dataset.dead === '1') ? 1 : 0;
  const num = v => { const n = parseFloat(v); return isNaN(n) ? null : n; };
  const key = tr => {
    if(mode === 'posted'){
      // Days since the employer posted it. No date means unknown, not new,
      // so it sorts after everything that has one.
      const a = num(tr.dataset.age);
      return a === null ? Infinity : a;
    }
    if(mode === 'found') return -(Date.parse(tr.dataset.seen || '') || 0);
    if(mode === 'acted'){
      // When you last pressed a button on this row. The one you just applied
      // to by mistake is the newest, so it comes first and you can undo it
      // without hunting for a title you never read.
      const t = Date.parse(tr.dataset.acted || '');
      return isNaN(t) ? Infinity : -t;   // never actioned sorts last
    }
    return -(num(tr.dataset.score) || 0);
  };
  // "Last actioned" ignores the dead-last rule: an expired or skipped job IS
  // an action, and burying it defeats the point of the sort.
  const deadLast = mode === 'acted' ? () => 0 : dead;
  // Each row's keys are read ONCE, not inside the comparator. Reading
  // dataset on every comparison is about 14 reads per row per click at 1,000
  // rows and 12 seconds a click at 10,000 - which is why the dashboard used
  // to stop at 1,200 rows and its counts stopped at whatever fit.
  const keyed = rows.map((tr, i) => ({tr, i, d: deadLast(tr), k: key(tr),
                                      s: num(tr.dataset.score) || 0}));
  keyed.sort((x, y) => x.d - y.d || x.k - y.k
                      // Ties broken by fit, so "Newest posted" does not
                      // shuffle everything posted on the same day at random.
                      || y.s - x.s || x.i - y.i);
  // Moving rows that are already in place is the other half of the cost:
  // most clicks change the tab, not the order.
  if(keyed.every((r, i) => r.i === i)) return;
  const frag = document.createDocumentFragment();
  keyed.forEach(r => frag.appendChild(r.tr));
  tb.appendChild(frag);
}
let TAB = 'all';
function setTab(t, btn){
  TAB = t;
  // btn is optional: a tag click and "Show all" switch tabs with no button to
  // hand, and setTab used to assume one and throw.
  if(!btn) btn = document.querySelector('.tabs button[data-tab="'+t+'"]');
  document.querySelectorAll('.tabs button').forEach(b=>b.classList.remove('on'));
  if(btn) btn.classList.add('on');
  saveView();
  applyFilter();
}
// Remember which tab and filter you were on. Nothing here reloads any more,
// but a manual refresh should not cost you your place either.
function saveView(){
  try{
    localStorage.setItem('jh_tab', TAB);
    localStorage.setItem('jh_status', document.getElementById('st').value);
    localStorage.setItem('jh_sort', document.getElementById('sort').value);
  }catch(e){}
}
function restoreView(){
  let tab = 'all', st = 'new', so = 'fit';
  try{
    tab = localStorage.getItem('jh_tab') || 'all';
    st = localStorage.getItem('jh_status') || 'new';
    so = localStorage.getItem('jh_sort') || 'fit';
  }catch(e){}
  const ssel = document.getElementById('sort');
  if(ssel && [...ssel.options].some(o=>o.value===so)) ssel.value = so;
  const sel = document.getElementById('st');
  if(sel && [...sel.options].some(o=>o.value===st)) sel.value = st;
  const btn = document.querySelector('.tabs button[data-tab="'+tab+'"]');
  if(btn){ TAB = tab;
    document.querySelectorAll('.tabs button').forEach(b=>b.classList.remove('on'));
    btn.classList.add('on');
  }
}
// The action buttons depend entirely on the row's state, so they are rebuilt
// from it. Previously a row moving out of the Filtered tab forced a page
// reload, which threw you back to the top of the All tab after every click.
function renderActions(row, uid, status){
  const cell = row.querySelector('.act');
  if(!cell) return;
  const b = function(label, st, cls, title, confirmMsg){
    const act = st
      ? ' onclick="' + (confirmMsg
          ? 'if(confirm(&#39;' + confirmMsg + '&#39;))'
          : '') + 'setStatus(&#39;' + uid + '&#39;,&#39;' + st + '&#39;,this)"'
      : '';
    return '<button' + (cls ? ' class="' + cls + '"' : '') +
      (title ? ' title="' + title + '"' : '') + act + '>' + label + '</button>';
  };
  let out = '';
  if(status === 'filtered'){
    out = b('Bring back','new') + b('Save','shortlist');
  } else {
    // Applied used to be a dead badge with no handler, so a mis-click was
    // permanent as far as this page was concerned - the only way back was to
    // press Save and hope you understood what that did. It undoes now, and
    // asks first, because the opposite accident (un-applying a job you
    // really did apply to) is just as easy to make.
    out = (status === 'applied')
      ? b('&#10003; Applied', 'shortlist', 'done',
          'Applied - click to undo, which puts it back in the submit queue',
          'Undo this? It goes back to Saved and returns to the submit queue.')
      : b('Applied','applied','','Mark as applied');
    out += (status === 'shortlist') ? b('Unsave','new') : b('Save','shortlist');
  }
  cell.innerHTML = out + b('Hide','hidden');
}
// Search terms. A bare word matches from the START of a word, so "ai" finds
// "AI" and "aiming" but not "maintenance", "email" or "available". Quote it
// for a whole-word exact match, and prefix with - to exclude.
function parseQuery(q){
  const terms = []; const re = /(-?)"([^"]*)"|(-?)(\S+)/g; let m;
  while((m = re.exec(q)) !== null){
    if(m[2] !== undefined){
      if(m[2].trim()) terms.push({neg: m[1] === '-', text: m[2].trim(), exact: true});
    } else if(m[4]){
      terms.push({neg: m[3] === '-', text: m[4], exact: false});
    }
  }
  return terms;
}
function termTest(t){
  const esc = t.text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&').replace(/\s+/g, '\\s+');
  try{
    // (?<!\w) rather than \b so terms like "c++" and ".net" still work
    return new RegExp('(?<!\\w)' + esc + (t.exact ? '(?!\\w)' : ''), 'i');
  }catch(e){
    try{ return new RegExp(esc, 'i'); }        // older browser, no lookbehind
    catch(e2){ return null; }
  }
}
function matchesQuery(text, terms){
  for(const t of terms){
    const re = termTest(t);
    if(!re) continue;
    const hit = re.test(text);
    if(t.neg ? hit : !hit) return false;
  }
  return true;
}
function inTab(tr, tab){
  const filtered = tr.dataset.filtered === '1';
  // A job you marked expired or skipped in the submit queue used to go
  // straight back into the browsable pool, because the dashboard only ever
  // excluded 'hidden' and 'duplicate'. So you saved it again, it was drafted
  // again, and it led the next queue. Like filtered jobs, these now live
  // only in their own tab - still there, still openable, out of the way.
  const dead = tr.dataset.dead === '1';
  if(tab==='dead') return dead;
  if(dead) return false;
  // Filtered-out jobs live only in their own tab, never in the others.
  if(tab==='filtered') return filtered;
  if(filtered) return false;
  // A company on cooldown will not read another application yet, so its
  // postings wait in their own tab and come back by themselves when it ends.
  const cool = tr.dataset.cool === '1';
  if(tab==='cool') return cool;
  if(cool) return false;
  if(tab==='remote') return (tr.dataset.track||'').includes('remote');
  if(tab==='local')  return (tr.dataset.track||'').includes('local');
  if(tab==='intern') return tr.dataset.intern === '1';
  return true;
}
function applyFilter(){
  // Reorder before hiding, so the sort is applied to every row and not just
  // to whatever happened to be visible from the last filter.
  sortRows();
  const terms = parseQuery(document.getElementById('q').value);
  const st = document.getElementById('st').value;
  const rows = document.querySelectorAll('tbody tr');
  // Tab counts must respect the status filter. Showing "Internships 70" while
  // displaying only the new ones makes it look like jobs went missing.
  const counts = {all:0, remote:0, local:0, intern:0, filtered:0, dead:0,
                  cool:0};
  let shown = 0, savedHidden = 0, matchedAnywhere = 0;
  rows.forEach(tr=>{
    // data-q, not innerText: innerText is what is RENDERED, so it misses
    // anything not printed on the row and is empty for a row some other
    // filter has already hidden. Search has to see the whole record.
    const okQ = !terms.length || matchesQuery(tr.dataset.q || tr.textContent, terms);
    // the status dropdown does not apply to the Filtered tab: those rows are
    // all 'filtered' and would otherwise vanish under the default 'New'
    const okS = TAB==='filtered' || TAB==='dead' || TAB==='cool'
                || st==='all' || tr.dataset.status===st;
    if(okQ && okS){
      ['all','remote','local','intern'].forEach(t=>{ if(inTab(tr,t)) counts[t]++; });
    }
    // The filtered count ignores the status dropdown: those rows are all
    // 'filtered', so under the default 'New' the tab would always read 0.
    if(okQ && tr.dataset.filtered === '1') counts.filtered++;
    // Same reason: these rows are never 'new', so under the default status
    // filter the tab would always read 0.
    if(okQ && tr.dataset.dead === '1') counts.dead++;
    // Cooled postings are every status - new, saved, applied - so like the
    // two tabs above, the status dropdown does not decide this count.
    if(okQ && tr.dataset.cool === '1' && tr.dataset.dead !== '1'
       && tr.dataset.filtered !== '1') counts.cool++;
    const ok = okQ && okS && inTab(tr, TAB);
    tr.style.display = ok ? '' : 'none';
    if(ok) shown++;
    if(okQ && inTab(tr,TAB) && !okS && tr.dataset.status==='shortlist') savedHidden++;
    if(okQ) matchedAnywhere++;
  });
  ['all','remote','local','intern','filtered','dead','cool'].forEach(t=>{
    const el = document.getElementById('c-'+t);
    if(el) el.innerText = counts[t];
  });
  document.getElementById('shown').innerText = shown;
  const ac = document.getElementById('appliedcount');
  if(ac){
    const n = document.querySelectorAll('tbody tr[data-status="applied"]').length;
    ac.innerHTML = n ? ' · <b>' + n + ' applied</b>' : '';
  }
  const note = document.getElementById('savednote');
  if(note){
    note.innerHTML = savedHidden
      ? ' · <a href="#" onclick="showSaved();return false;">' + savedHidden +
        ' already saved, not shown</a>'
      : '';
  }
  // "Nothing comes up" was usually not nothing: the matches were sitting in
  // another tab, or under a status the dropdown was hiding. Say so.
  const more = document.getElementById('more');
  if(more){
    const hidden = matchedAnywhere - shown;
    if(terms.length && hidden > 0){
      let msg = '<b>' + hidden + '</b> more match' + (hidden===1?'':'es') +
                ' hidden by the current tab or status.';
      let btns = '<button onclick="showEverything()">Show all</button>';
      // Rejected jobs live only in the Filtered tab, so an employer whose
      // postings all scored below the bar looks like it is not there at all.
      // Name that case rather than leaving you to guess.
      if(TAB !== 'filtered' && counts.filtered > 0){
        msg += ' <b>' + counts.filtered + '</b> of them scored below the bar.';
        btns += '<button onclick="setTab(\'filtered\')">Open Filtered</button>';
      }
      more.innerHTML = msg + btns;
      more.style.display = 'block';
    } else if(terms.length && shown === 0){
      more.innerHTML = 'No match anywhere — not in the filtered-out jobs either.';
      more.style.display = 'block';
    } else {
      more.style.display = 'none';
    }
  }
}
function showSaved(){
  document.getElementById('st').value = 'shortlist';
  applyFilter();
}
function showEverything(){
  document.getElementById('st').value = 'all';
  setTab('all');
}
function tagSearch(el){
  // Exact phrase, so clicking "Lumio" does not also drag in "lumiowood".
  const box = document.getElementById('q');
  const want = '"' + el.innerText.trim() + '"';
  box.value = (box.value.trim() === want) ? '' : want;   // click again to clear
  document.getElementById('st').value = 'all';
  setTab('all');
  box.scrollIntoView({block:'nearest'});
}
"""


def is_internship(row):
    text = " ".join(str(row[k] or "") for k in ("title", "tags", "description")).lower()
    return geography.looks_like_internship(text)


def dashboard_page(conn, now=None):
    """The live dashboard: postings, plus which companies are on cooldown
    and which cooldowns have just ended. The server calls this, not
    render_dashboard directly, so the cooldown overlay cannot be left out."""
    rows = conn.execute(
        "SELECT * FROM jobs WHERE status NOT IN ('hidden','duplicate') "
        # Postings confirmed gone sink to the bottom of whatever tab they
        # are in. They are never deleted: a wrong verdict would otherwise
        # cost you a job silently, and you can still see and open them.
        #
        # CASE, not "(alive = 0)". That expression is NULL for a posting
        # nothing has checked yet, and SQLite sorts NULL FIRST, so the
        # never-checked postings led every list ahead of the ones known
        # to be live - which is most of why the top of a fresh queue was
        # reliably dead.
        "ORDER BY CASE WHEN alive IS NULL THEN 1 "
        "              WHEN alive = 0 THEN 2 ELSE 0 END, "
        "         score DESC, first_seen DESC"
        # No LIMIT. There was one, 1,200, and the tab counts were counted
        # inside it: the user's All tab read 999 with 1,299 postings stored. Every
        # count on this page must be a count of the database.
    ).fetchall()
    return render_dashboard(
        rows,
        cooled=cooldowns.cooled_companies(conn, now),
        notices=cooldowns.cooldown_notices(conn, now),
    )


def render_dashboard(rows, cooled=None, notices=None):
    e = html.escape
    cooled = cooled or {}
    notices = notices or []
    body = []
    counts = {"all": 0, "remote": 0, "local": 0, "intern": 0, "filtered": 0, "dead": 0, "cool": 0}
    for r in rows:
        track = (r["track"] if "track" in r.keys() else "") or ""
        intern = is_internship(r)
        is_filtered = r["status"] == "filtered"
        # Marked expired or skipped in the submit queue. These used to be
        # counted in All, which is how they got saved a second time.
        is_dead = r["status"] in ("expired", "skipped")
        # The company will not take another application yet. Held in its
        # own tab like expired and filtered postings, and back in All the
        # day the cooldown ends - nothing about the posting itself changes.
        ckey = cooldowns.company_key(r["company"])
        cool = cooled.get(ckey) if ckey else None
        if is_dead:
            counts["dead"] += 1  # counted, but still rendered below
        elif is_filtered:
            counts["filtered"] += 1  # counted, but still rendered below
        elif cool:
            counts["cool"] += 1
        else:
            counts["all"] += 1
            if "remote" in track:
                counts["remote"] += 1
            if "local" in track:
                counts["local"] += 1
            if intern:
                counts["intern"] += 1

        keys = r.keys()
        # Two ways a posting is expired: the liveness check found it gone, or
        # you marked it expired in the submit queue. Only the first one was
        # labelled, so a posting YOU threw out carried no badge at all and
        # looked identical to a live one.
        gone = (("alive" in keys) and r["alive"] == 0) or r["status"] == "expired"
        badges = ""
        if gone:
            badges += "<span class='pill gone'>expired</span>"
        # Skipped gets the same treatment, which is what was asked for: a
        # skipped posting is a decision you made and it should be visible as
        # one rather than inferred from which tab it is in.
        if r["status"] == "skipped":
            badges += "<span class='pill skipped'>skipped</span>"
        if cool:
            left = cool["days_left"]
            when = "ends today" if left <= 1 and left >= 0 else (f"{left} days left")
            badges += (
                f"<span class='pill cool' title='{e(str(cool['company']))}"
                f" is not taking applications until "
                f"{e(str(cool['until'])[:10])}'>cooldown · {when}</span>"
            )
        # How long ago you pressed the button. Without this, two jobs marked
        # applied by accident are indistinguishable from the twenty you meant.
        if r["status"] in ("applied", "skipped", "hidden", "expired"):
            _ago = liveness.ago_label(r["status_at"] if "status_at" in keys else "")
            if _ago:
                badges += f"<span class='pill when'>{e(_ago)}</span>"
        if r["status"] == "applied":
            badges += "<span class='pill done'>applied</span>"
        if "remote" in track:
            badges += "<span class='pill remote'>remote</span>"
        if "local" in track:
            badges += "<span class='pill local'>local</span>"
        if intern:
            badges += "<span class='pill intern'>internship</span>"
        days = liveness.age_days(r["posted_at"] if "posted_at" in keys else "")
        age = f"{days}d old" if days is not None and days >= 1 else ""
        age_d = days
        shown = [r["company"], r["location"], r["source"], r["salary"], age]

        # Tags were stored but never put on the page. On a Jooble row the tag
        # list is where the ORIGINAL board or company site ends up, so a real
        # employer name could sit in the database, invisible, and searching for
        # it found nothing. Anything already shown is not repeated.
        already = [str(v).strip().lower() for v in shown if v]
        extra = []
        for tag in str(r["tags"] or "").split(","):
            tag = tag.strip()
            low = tag.lower()
            # Skip a tag already covered by a pill next to it: "Lumio" adds
            # nothing beside a company called "Data Lumio".
            if tag and len(tag) < 28 and not any(low in seen for seen in already):
                already.append(low)
                extra.append(tag)
        # Every pill is a filter. Clicking one searches for it as an exact
        # phrase, which is how you see every posting from one agency, one
        # board or one city without typing anything.
        meta = badges + " ".join(
            f"<span class='pill tap' onclick=\"tagSearch(this)\" "
            f"title='Show everything tagged {e(str(v))}'>{e(str(v))}</span>"
            for v in shown + extra[:4]
            if v
        )

        # What search reads. Taking it from the rendered row meant a row could
        # only be found by what happened to be printed on it; this carries the
        # whole record, including tags and the full description's keywords.
        # The opening of the description too, because that is where an agency
        # names itself — "Adecco Italia S.p.A. ricerca per azienda cliente...".
        # Searching for an agency you had already applied to found nothing
        # while the name sat in the database, unsearched. Truncated, or a few
        # thousand full descriptions would weigh tens of megabytes.
        blurb = " ".join(postings.strip_html(str(r["description"] or "")).split())[:400]
        haystack = " ".join(
            str(v)
            for v in (
                r["title"],
                r["company"],
                r["location"],
                r["source"],
                r["salary"],
                r["tags"],
                r["reasons"],
                track,
                age,
                blurb,
            )
            if v
        )
        body.append(f"""
<tr data-status="{e(r["status"])}" data-track="{e(track)}"
    data-intern="{"1" if intern else "0"}"
    data-filtered="{"1" if r["status"] == "filtered" else "0"}"
    data-dead="{"1" if r["status"] in ("expired", "skipped") else "0"}"
    data-cool="{"1" if cool else "0"}"
    data-ck="{e(ckey)}"
    data-score="{r["score"] or 0}"
    data-age="{"" if age_d is None else age_d}"
    data-seen="{e(str(r["first_seen"] or ""))}"
    data-acted="{e(str((r["status_at"] if "status_at" in keys else "") or ""))}"
    data-q="{e(haystack)}"
    class="{"applied" if r["status"] != "new" else ""}{" gone" if gone else ""}">
  <td>
    <a href="{e(r["url"] or "#")}" target="_blank" rel="noopener noreferrer">{e(r["title"])}</a>
    <div class="meta">{meta}</div>
    <div class="meta">{e(r["reasons"] or "")}</div>
  </td>
  <td class="score">{r["score"]}</td>
  <td class="act">
    {
            (
                "<button onclick=\"setStatus('%s','new',this)\">Bring back</button>"
                "<button onclick=\"setStatus('%s','shortlist',this)\">Save</button>"
            )
            % (e(r["uid"]), e(r["uid"]))
            if r["status"] == "filtered"
            else (
                (
                    '<button class="done">&#10003; Applied</button>'
                    if r["status"] == "applied"
                    else "<button onclick=\"setStatus('%s','applied',this)\">Applied</button>"
                    % e(r["uid"])
                )
                + (
                    "<button onclick=\"setStatus('%s','new',this)\">Unsave</button>" % e(r["uid"])
                    if r["status"] == "shortlist"
                    else "<button onclick=\"setStatus('%s','shortlist',this)\">Save</button>"
                    % e(r["uid"])
                )
            )
        }
    {
            (
                '<button class="cool" onclick="endCooldown(\'%s\',this)" '
                'title="Take this company off cooldown now">End cooldown</button>'
            )
            % e(r["uid"])
            if cool
            else (
                '<button onclick="setCooldown(\'%s\',this)" title="This company is '
                'not taking applications for a while - hold all of its postings">'
                "Cooldown</button>"
            )
            % e(r["uid"])
            if ckey and r["status"] != "filtered"
            else ""
        }
    <button onclick="setStatus('{e(r["uid"])}','hidden',this)">Hide</button>
  </td>
</tr>""")

    def tab(key, label):
        on = " on" if key == "all" else ""
        return (
            f'<button class="tab{on}" data-tab="{key}" '
            f"onclick=\"setTab('{key}',this)\">{label}"
            f'<span class="count" id="c-{key}">{counts[key]}</span></button>'
        )

    tabs = "".join(
        [
            tab("all", "All"),
            tab("remote", "Remote"),
            tab("local", "Local"),
            tab("intern", "Internships"),
            tab("filtered", "Filtered out"),
            tab("dead", "Expired / skipped"),
            tab("cool", "Cooldown"),
        ]
    )

    # "You can apply again." The reminder the user asked for: a cooldown that has
    # just ended says so at the top of the board for two weeks, with how
    # many of that company's postings are waiting.
    banner = ""
    for n in notices:
        ago = n["ended_ago"]
        when = "today" if ago <= 0 else ("yesterday" if ago == 1 else f"{ago} days ago")
        waiting = n["waiting"]
        what = (
            f"{waiting} of their postings {'is' if waiting == 1 else 'are'} waiting"
            if waiting
            else "nothing of theirs is saved right now"
        )
        banner += (
            f"<div class='notice'><b>{e(str(n['company']))}</b> is "
            f"taking applications again (cooldown ended {when}) "
            f"&mdash; {what}.</div>"
        )

    return f"""<!doctype html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Job board</title><style>{PAGE_CSS}</style></head><body>
<h1>Job board</h1>
<div class="sub"><span id="shown">{len(rows)}</span> showing · sorted by fit
score<span id="appliedcount"></span><span id="savednote"></span><span
class="hide-phone"> · refresh with <b>start.bat</b></span></div>
{banner}<div class="tabs">{tabs}</div>
<div class="bar">
  <input id="q" oninput="applyFilter()"
    placeholder="Search&nbsp;&mdash;&nbsp;ai &nbsp;·&nbsp; &quot;ai&quot; exact &nbsp;·&nbsp; -senior excludes"
    title="ai         matches AI, aiming - not maintenance or email&#10;&quot;ai&quot;       whole word only&#10;&quot;machine learning&quot;   exact phrase&#10;-senior    excludes&#10;terms are combined with AND">
  <select id="st" onchange="applyFilter()">
    <option value="all">All</option><option value="new" selected>New</option>
    <option value="shortlist">Saved</option><option value="applied">Applied</option>
  </select>
  <select id="sort" onchange="applyFilter()" title="Only some boards publish a
date. Remotive, RemoteOK, Himalayas and company boards usually do; Jooble
mostly does not. Postings with no date go last under &quot;Newest posted&quot;,
which is why &quot;Recently found&quot; exists - that one is known for every
posting, because it is when this tool first saw it.">
    <option value="fit" selected>Best fit</option>
    <option value="posted">Newest posted</option>
    <option value="found">Recently found</option>
    <option value="acted">Last actioned</option>
  </select>
</div>
<p id="more"></p>
<table><thead><tr><th>Position</th><th>Fit</th><th>Action</th></tr></thead>
<tbody>{"".join(body)}</tbody></table>
<script>{PAGE_JS}
document.getElementById('st').addEventListener('change', saveView);
restoreView();applyFilter();</script>
</body></html>"""


ACCESS_TOKEN = None  # set when serving beyond localhost


def _lan_ip():
    """This machine's address on the local network, for the phone URL."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))  # no packets sent; just picks the route
        return s.getsockname()[0]
    except OSError:
        try:
            return socket.gethostbyname(socket.gethostname())
        except OSError:
            return "127.0.0.1"
    finally:
        s.close()


class DashServer(HTTPServer):
    """One dashboard per port, and a second one fails loudly.

    Python's HTTPServer sets SO_REUSEADDR, which on Windows lets a second
    server bind a port the first still holds. jobhunt serve --lan left running kept
    answering on 8765 with its access token switched on, start.bat's own
    server bound the same port beside it, and the browser got the phone
    server: "Not authorised" on the user's own computer.
    """

    allow_reuse_address = os.name != "nt"

    def server_bind(self):
        if os.name == "nt" and hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, body, ctype="text/html; charset=utf-8", cookie=None):
        payload = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(payload)))
        # Without this, clicking through to a job posting sends this page's full
        # URL — token and all — to that site in the Referer header.
        self.send_header("Referrer-Policy", "no-referrer")
        if cookie:
            self.send_header("Set-Cookie", f"jh={cookie}; Path=/; Max-Age=2592000; SameSite=Lax")
        self.end_headers()
        self.wfile.write(payload)

    def _redirect(self, to, cookie=None):
        self.send_response(302)
        self.send_header("Location", to)
        self.send_header("Content-Length", "0")
        self.send_header("Referrer-Policy", "no-referrer")
        if cookie:
            self.send_header("Set-Cookie", f"jh={cookie}; Path=/; Max-Age=2592000; SameSite=Lax")
        self.end_headers()

    def _from_this_pc(self):
        """A browser on this computer, not the phone and not the tunnel.

        cloudflared also connects from 127.0.0.1, so the address alone would
        open the tunnel to the internet: its requests carry Cloudflare's
        headers and the public host name, and are refused here. So is any
        page that points a browser at localhost under another host name.
        """
        ip = (self.client_address or ("",))[0]
        if ip not in ("127.0.0.1", "::1", "::ffff:127.0.0.1"):
            return False
        if any(
            self.headers.get(h)
            for h in ("Cf-Connecting-Ip", "Cf-Ray", "Cdn-Loop", "X-Forwarded-For", "Forwarded")
        ):
            return False
        host = (self.headers.get("Host") or "").strip().lower()
        host = re.sub(r":\d+$", "", host).strip("[]")
        return host in ("localhost", "127.0.0.1", "::1")

    def _authorised(self):
        """Open on this computer; needs the token once from anywhere else.

        Without this, anyone else on the same Wi-Fi — a shared flat, campus,
        a cafe — could read your job list and change its status. On this
        computer it never asks: the docstring always said so, the code did
        not, and with jobhunt serve --lan open start.bat's page said "Not authorised".
        """
        if not ACCESS_TOKEN or self._from_this_pc():
            return True, False
        q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        if q.get("t", [""])[0] == ACCESS_TOKEN:
            return True, True  # correct token in the link; set a cookie
        cookie = self.headers.get("Cookie", "")
        for part in cookie.split(";"):
            if part.strip().startswith("jh="):
                return part.strip()[3:] == ACCESS_TOKEN, False
        return False, False

    def do_GET(self):
        ok, set_cookie = self._authorised()
        if not ok:
            self._send(
                403,
                "Not authorised. Open the full link with ?t=... shown in the terminal window.",
                "text/plain",
            )
            return
        path = urllib.parse.urlparse(self.path).path
        if path not in ("/", "/index.html"):
            self._send(404, "not found", "text/plain")
            return
        # Swap the token for a cookie and bounce to a clean "/", so the token
        # stops appearing in the address bar, history and shared screenshots.
        if set_cookie:
            self._redirect("/", cookie=ACCESS_TOKEN)
            return
        conn = database.db_connect()
        page = dashboard_page(conn)
        conn.close()
        self._send(200, page)

    def do_POST(self):
        ok, _ = self._authorised()
        if not ok:
            self._send(403, json.dumps({"error": "not authorised"}), "application/json")
            return
        route = urllib.parse.urlparse(self.path).path
        if route == "/cooldown":
            try:
                length = int(self.headers.get("Content-Length", 0))
                data = json.loads(self.rfile.read(length) or b"{}")
                conn = database.db_connect()
                try:
                    result = cooldowns.cooldown_request(conn, data["uid"], int(data.get("days", 0)))
                finally:
                    conn.close()
                self._send(200, json.dumps(result), "application/json")
            except Exception as exc:
                self._send(400, json.dumps({"error": str(exc)}), "application/json")
            return
        if route != "/status":
            self._send(404, "not found", "text/plain")
            return
        try:
            length = int(self.headers.get("Content-Length", 0))
            data = json.loads(self.rfile.read(length) or b"{}")
            uid, status = data["uid"], data["status"]
            if status not in ("new", "shortlist", "applied", "hidden", "filtered"):
                raise ValueError("bad status")
            conn = database.db_connect()
            # Every click is a judgement about this job; record it so the
            # scoring can be learned from what you actually choose.
            prev = conn.execute("SELECT status FROM jobs WHERE uid=?", (uid,)).fetchone()
            fb = None
            if status in ("shortlist", "applied"):
                fb = 1
            elif status == "hidden":
                fb = -1
            elif status == "new" and prev and prev["status"] == "filtered":
                fb = 1  # you overruled the filter: a positive signal
            if fb is None:
                conn.execute(
                    "UPDATE jobs SET status=?, status_at=? WHERE uid=?",
                    (status, database.now_iso(), uid),
                )
            else:
                conn.execute(
                    "UPDATE jobs SET status=?, feedback=?, status_at=? WHERE uid=?",
                    (status, fb, database.now_iso(), uid),
                )
            conn.commit()
            conn.close()
            self._send(200, json.dumps({"ok": True}), "application/json")
        except Exception as exc:
            self._send(400, json.dumps({"error": str(exc)}), "application/json")

    def log_message(self, *args):
        pass  # keep the terminal quiet


CLOUDFLARED_HELP = """
  cloudflared is not installed. It is a single free file from Cloudflare and
  needs no account.

  Windows:
    1. Download:
       https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-windows-amd64.exe
    2. Rename it to  cloudflared.exe
    3. Put it in this same folder, next to jobhunt.py
    4. Double-click jobhunt tunnel again

  macOS:   brew install cloudflared
  Linux:   see https://github.com/cloudflare/cloudflared/releases
"""


def _find_cloudflared():
    """Next to this script first, so a plain download into the folder works."""
    for name in ("cloudflared.exe", "cloudflared"):
        local = os.path.join(paths.HERE, name)
        if os.path.isfile(local):
            return local
    return shutil.which("cloudflared")


def _serve_background(port):
    srv = DashServer(("127.0.0.1", port), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def cmd_tunnel(port=8765):
    """Expose the dashboard through a free Cloudflare quick tunnel.

    The tunnel is public, so the token stops being a nicety and becomes the
    only thing between your job list and the open internet. It is swapped for
    a cookie on first load and never appears in a Referer header.
    """
    global ACCESS_TOKEN
    if not os.path.exists(paths.DB_PATH):
        print("No jobs.db yet — run fetch first (start.bat does it for you).")
        return

    exe = _find_cloudflared()
    if not exe:
        print(CLOUDFLARED_HELP)
        return

    ACCESS_TOKEN = secrets.token_urlsafe(16)
    _serve_background(port)
    print("Starting tunnel (this takes a few seconds)...\n")

    proc = subprocess.Popen(
        [exe, "tunnel", "--url", f"http://localhost:{port}", "--no-autoupdate"],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
        encoding="utf-8",
        errors="replace",
    )

    public = None
    try:
        for line in proc.stdout:
            m = re.search(r"https://[a-z0-9-]+\.trycloudflare\.com", line)
            if m and not public:
                public = m.group(0)
                url = f"{public}/?t={ACCESS_TOKEN}"
                print("  Open this on your phone — any network, no Wi-Fi needed:\n")
                print(f"      {url}\n")
                print("  The link swaps itself for a cookie on first load, so the")
                print("  address bar won't show the token afterwards.")
                print("  Anyone with this exact link can see and change your job")
                print("  list, so don't post it anywhere public.")
                print("  Leave this window open. Ctrl-C stops the tunnel.\n")
                try:
                    with open(
                        os.path.join(paths.HERE, "phone-link.txt"), "w", encoding="utf-8"
                    ) as fh:
                        fh.write(url + "\n")
                    print("  (also saved to phone-link.txt)\n")
                except OSError:
                    pass
            if "failed" in line.lower() and "error" in line.lower():
                print("  cloudflared: " + line.strip())
        proc.wait()
    except KeyboardInterrupt:
        print("\nstopping tunnel...")
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
    if not public:
        print(
            "\nThe tunnel did not report a URL. Send me whatever cloudflared "
            "printed above and I'll sort it."
        )


def cmd_serve(port=8765, lan=False):
    global ACCESS_TOKEN
    if not os.path.exists(paths.DB_PATH):
        print("No jobs.db yet — run: `jobhunt fetch`")
        return

    if not lan:
        print(f"Dashboard: http://localhost:{port}   (Ctrl-C to stop)")
        try:
            DashServer(("127.0.0.1", port), Handler).serve_forever()
        except KeyboardInterrupt:
            print("\nstopped")
        return

    # Served to the network: generate a token so the link is not guessable.
    ACCESS_TOKEN = secrets.token_urlsafe(12)
    ip = _lan_ip()
    url = f"http://{ip}:{port}/?t={ACCESS_TOKEN}"
    print("\n  Open this on your phone (same Wi-Fi as this computer):\n")
    print(f"      {url}\n")
    print("  The link remembers itself, so you only type it once.")
    print("  If Windows asks about the firewall, allow it on Private networks.")
    print("  Leave this window open. Ctrl-C here stops it.\n")
    try:
        with open(os.path.join(paths.HERE, "phone-link.txt"), "w", encoding="utf-8") as fh:
            fh.write(url + "\n")
        print("  (also saved to phone-link.txt so you can copy it)\n")
    except OSError:
        pass
    try:
        DashServer(("0.0.0.0", port), Handler).serve_forever()
    except KeyboardInterrupt:
        print("\nstopped")
    except OSError as exc:
        print(f"\nCould not start on port {port}: {exc}")
