import base64
import json
import os
import re
import shutil
import sqlite3
import tempfile
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import fixtures
import test_autofill

from jobhunt import paths
from jobhunt.apply import autofill, bridge, submit_queue
from jobhunt.collect import database, postings

# ---------------------------------------------------------------- selftest

saved = (paths.DB_PATH, paths.OUT_DIR, paths.FACTS_PATH, autofill.find_cv, paths.DB_PATH)


def test_extension_a_queue_a_facts_md_a_cv_and_one_drafted_letter():
    tmp = tempfile.mkdtemp(prefix="bridge-")
    try:
        # --- a queue, a facts.md, a CV and one drafted letter -------------
        paths.DB_PATH = paths.DB_PATH = os.path.join(tmp, "jobs.db")
        paths.OUT_DIR = os.path.join(tmp, "applications")
        paths.FACTS_PATH = os.path.join(tmp, "facts.md")
        with open(paths.FACTS_PATH, "w", encoding="utf-8") as fh:
            fh.write(
                re.sub(r"(?m)^## ats\s*$", "## ats-unused", fixtures._FIXTURE_FACTS).replace(
                    "## experience\n",
                    "## experience\n\n### Teaching Assistant — Test University "
                    "(09/2026 – current, Northport, Italy)\n- Ran the lab sessions\n\n",
                    1,
                )
                + "\n\n## ats\nfirst_name: Alex\nlast_name: Morgan\n"
                "email: alex@example.com\nphone_country_code: +39\nphone: 000 111\n"
                "city: Northport\ncountry: Italy\nhow_did_you_hear: Company careers page\n"
                "address_line1: Via Roma, 74\ngithub_url: https://github.com/example\n"
                "linkedin_url: https://www.linkedin.com/in/example\n"
                "authorized_to_work_in: Italy\nsalary_if_unposted: 100000 EUR\n"
                "undergraduate_gpa: 3.5/4.0\nschool: Test University\n"
                "high_school_performance: Top 10%\nhigh_school_score: 88/100\n"
                "nationality: Italian\nethnicity: Middle Eastern\nyears_experience: 2\n"
                "companies_worked_for: 3\nwilling_to_travel: Yes\n"
            )
        cv = os.path.join(tmp, "CV.pdf")
        Path(cv).write_bytes(b"%PDF-1.4 cv")
        autofill.find_cv = lambda folder=None: cv
        bridge._FACTS.update(mtime=None, facts=None, fields=None)

        pages = dict(test_autofill.FIXTURES)
        # A photo box before the resume box, both named only by the words in them.
        # The nearest label to the photo box is the resume's.
        pages["photo_first"] = """<form><div class="uploads">
          <div class="dz"><p>Upload a photo of yourself</p><input type="file" id="photo"></div>
          <div><label for="res">Resume</label><input type="file" id="res"></div></div>
          <label for="fn">First name</label><input id="fn"><button>Submit</button></form>"""
        # "Address" in a <div>, no <label>, and the map widget's placeholder.
        pages["street"] = """<form><div class="row"><div class="t">Address *</div>
          <input id="addr" placeholder="Enter a location"></div>
          <div class="row"><div class="t">GitHub</div><input id="gh"></div>
          <div class="row"><div class="t">How did you hear about us?</div>
          <select id="sp"><option>Select...</option><option>LinkedIn</option>
          <option>Company careers page</option><option>Other</option></select></div>
          <button>Submit</button></form>"""
        # HiBob: its own dropdown with a search box, a date box with a
        # format, and an "Add file" button that opens an upload window.
        pages["hibob"] = """<form onsubmit="return false">
          <div class="required"><label id="label-country">Country of residence</label>
            <div id="country" role="button" aria-haspopup="true" aria-labelledby="label-country"
                 tabindex="0" style="border:1px solid #888;min-height:20px"></div></div>
          <div role="button" aria-haspopup="true" id="country-switcher" onclick="this.dataset.clicked=1"
               style="width:20px;height:20px;background:#888"><i class="icon"></i></div>
          <div><input type="file" webkitdirectory hidden id="folder"></div>
          <label for="date">Date available</label><input id="date" placeholder="mm/dd/yyyy">
          <div class="upl"><div>Resume</div><div>Upload your resume</div>
            <button type="button" id="addfile">Add file</button></div>
          <button>Apply</button></form>
          <span id="upname"></span><script>
          const names = ['Afghanistan', 'Egypt', 'Italy', 'Saint Barthélemy'];
          const trig = document.getElementById('country');
          trig.addEventListener('click', () => {
            const ov = document.createElement('div'); ov.id = 'ov';
            ov.innerHTML = '<input type="search" placeholder="Search"><div role="tree"></div>';
            document.body.appendChild(ov);
            const q = ov.querySelector('input'), list = ov.querySelector('[role=tree]');
            // Like HiBob's long list, only the first few are drawn until you search.
            const draw = () => { list.innerHTML = '';
              const hit = names.filter(n => n.toLowerCase().includes(q.value.toLowerCase()));
              for (const n of (q.value ? hit : hit.slice(0, 2))) {
                const o = document.createElement('div'); o.setAttribute('role', 'treeitem');
                o.textContent = n; o.onclick = () => { trig.textContent = n; ov.remove(); };
                list.appendChild(o); } };
            q.addEventListener('input', draw); draw(); q.focus();
          });
          document.getElementById('addfile').addEventListener('click', () => {
            const d = document.createElement('div'); d.id = 'dialog';
            d.innerHTML = 'Add document Drag document here or upload from computer ' +
              '<button>browse files</button><input type="file" hidden id="up1">' +
              '<input type="file" hidden webkitdirectory id="up2">';
            document.body.appendChild(d);
            d.querySelector('#up1').addEventListener('change', e => {
              document.getElementById('upname').textContent = e.target.files[0].name; });
          });
          </script>"""
        # The rest of HiBob's form: salary with a currency list that has no
        # label, a Skills box that makes tags, and sections with Add buttons
        # that open a small form per entry.
        pages["hibob_full"] = """<form onsubmit="return false">
          <div class="sal"><label>Desired salary</label><div class="wrap">
            <input id="salary" type="tel" role="spinbutton">
            <div id="cur" role="button" aria-haspopup="true" aria-labelledby="label-nothing"
                 style="border:1px solid #888;min-height:20px;width:80px"></div></div></div>
          <label for="skills">Skills</label>
          <div><span id="chips"></span><input id="skills" role="combobox" aria-autocomplete="list"></div>
          <div class="sec"><span class="label required">Languages</span>
            <button type="button" class="add" data-kind="lang">Add</button><div class="cards"></div></div>
          <div class="sec"><span class="label required">Experience</span>
            <button type="button" class="add" data-kind="exp">Add</button><div class="cards"></div></div>
          <div class="sec"><span class="label required">Volunteer Experiences</span>
            <button type="button" class="add" data-kind="vol" onclick="this.dataset.clicked=1">Add</button></div>
          <button>Apply</button></form><script>
          let seq = 0;
          function dropdown(trig, names) {
            trig.addEventListener('click', () => {
              const ov = document.createElement('div'); ov.className = 'ov';
              ov.innerHTML = '<input type="search"><div role="tree"></div>';
              document.body.appendChild(ov);
              const q = ov.querySelector('input'), list = ov.querySelector('[role=tree]');
              const draw = () => { list.innerHTML = '';
                const hit = names.filter(n => n.toLowerCase().includes(q.value.toLowerCase()));
                for (const n of (q.value ? hit : hit.slice(0, 2))) {
                  const o = document.createElement('div'); o.setAttribute('role', 'treeitem');
                  o.textContent = n; o.onclick = () => { trig.textContent = n; ov.remove(); };
                  list.appendChild(o); } };
              q.addEventListener('input', draw); draw(); q.focus();
            });
          }
          dropdown(document.getElementById('cur'), ['USD $', 'COP $', 'EUR €', 'GBP £']);
          const sk = document.getElementById('skills');
          sk.addEventListener('keydown', e => { if (e.key === 'Enter' && sk.value) {
            const c = document.createElement('span'); c.className = 'chip'; c.textContent = sk.value;
            document.getElementById('chips').appendChild(c); sk.value = ''; } });
          const LEVELS = ['Native', 'Expert (C2)', 'Advanced (C1)', 'Upper Intermediate (B2)',
                          'Intermediate (B1)', 'Foundational (A2)', 'Beginner (A1)'];
          for (const add of document.querySelectorAll('button.add')) add.addEventListener('click', () => {
            if (add.dataset.kind === 'vol') return;
            add.disabled = true;
            const sec = add.parentElement, f = document.createElement('div'); f.className = 'sub';
            const n = ++seq;
            if (add.dataset.kind === 'lang') {
              f.innerHTML = `<label id="l${n}">Language</label><div id="lang${n}" role="button" aria-haspopup="true"
                aria-labelledby="l${n}" style="border:1px solid #888;min-height:20px"></div>
                <label id="p${n}">Proficiency</label><div id="prof${n}" role="button" aria-haspopup="true"
                aria-labelledby="p${n}" style="border:1px solid #888;min-height:20px"></div>`;
            } else {
              f.innerHTML = `<label for="t${n}">Title</label><input id="t${n}">
                <label for="c${n}">Company</label><input id="c${n}">
                <label for="i${n}">Industry</label><input id="i${n}">
                <label for="s${n}">Summary</label><textarea id="s${n}"></textarea>
                <label for="sd${n}">Start date</label><input id="sd${n}" placeholder="mm/dd/yyyy">
                <label for="ed${n}">End date</label><input id="ed${n}" placeholder="mm/dd/yyyy">
                <label><input type="checkbox" id="cur${n}"> Is current</label>`;
            }
            f.insertAdjacentHTML('beforeend', '<button type="button" class="cancel">Cancel</button><button type="button" class="save">Save</button>');
            sec.appendChild(f);
            if (add.dataset.kind === 'lang') {
              dropdown(f.querySelector('#lang' + n), ['Afar', 'Abkhazian', 'Spanish', 'English', 'Italian']);
              dropdown(f.querySelector('#prof' + n), LEVELS);
            }
            f.querySelector('.save').onclick = () => {
              let card;
              if (add.dataset.kind === 'lang') {
                const l = f.querySelector('#lang' + n).textContent, p = f.querySelector('#prof' + n).textContent;
                if (!l || !p) return;
                card = l + ' — ' + p;
              } else {
                const t = f.querySelector('#t' + n).value, c = f.querySelector('#c' + n).value;
                if (!t || !c || !f.querySelector('#sd' + n).value) return;
                card = t + ' — ' + c + ' — ' + f.querySelector('#sd' + n).value + ' — ' +
                       (f.querySelector('#cur' + n).checked ? 'current' : f.querySelector('#ed' + n).value);
              }
              const d = document.createElement('div'); d.className = 'card'; d.textContent = card;
              sec.querySelector('.cards').appendChild(d); f.remove(); add.disabled = false;
            };
            f.querySelector('.cancel').onclick = () => { f.remove(); add.disabled = false; };
          });
          </script>"""
        # A company careers page with the form embedded from another page.
        pages["embed"] = (
            '<h1>Careers at Embedco</h1><iframe src="/form/greenhouse" width="900" height="1600"></iframe>'
        )
        # Your standing answers, on lists that only search when you type.
        pages["standing"] = """<form onsubmit="return false">
          <label for="sx">Which gender do you identify as?*</label><input id="sx" role="combobox" aria-autocomplete="list">
          <label for="nat">Please indicate your nationality:*</label><input id="nat" role="combobox" aria-autocomplete="list">
          <label for="race">Please indicate your race or ethnicity:*</label><input id="race" role="combobox" aria-autocomplete="list">
          <label for="yrs">How many years of professional experience do you have?*</label><input id="yrs" role="combobox" aria-autocomplete="list">
          <label for="yrs2">Years of experience</label><select id="yrs2"><option>Select...</option>
            <option>Less than 1 year</option><option>1-2 years</option><option>3-5 years</option></select>
          <label for="ex">Have you been employed by Acme or any of its subsidiaries before?*</label>
          <select id="ex"><option>Select...</option><option>Yes</option><option>No</option></select>
          <label for="web">Website</label><input id="web">
          <label for="cos">In the past ten years, looking only at the time since you graduated your first
            undergraduate degree, how many companies have you worked for?*</label>
          <input id="cos" role="combobox" aria-autocomplete="list">
          <label for="adult">Are you at least 18 years of age?*</label>
          <select id="adult"><option>Select...</option><option>Yes</option><option>No</option></select>
          <label for="why">Please share your rationale or evidence for the high school performance selections above.*</label>
          <textarea id="why"></textarea>
          <div id="menu"></div><button>Submit</button></form><script>
          const LISTS = {sx: ['Male', 'Female', 'Non-binary', 'Decline To Self Identify'],
                         nat: ['Iceland', 'India', 'Iran', 'Italy'],
                         race: ['Asian', 'Black or African American', 'White', 'I decline to self-identify'],
                         yrs: ['0-1 years', '1-3 years', '3-5 years', '5+ years'],
                         cos: ['0', '1', '2', '3', '4', '5', '6', '7', '8', '9', '10+']};
          for (const [id, names] of Object.entries(LISTS)) {
            const inp = document.getElementById(id), menu = document.getElementById('menu');
            inp.addEventListener('keyup', () => setTimeout(() => {
              menu.innerHTML = '';
              const q = inp.value.toLowerCase();
              if (!q) return;
              for (const n of names) if (n.toLowerCase().includes(q)) {
                const o = document.createElement('div'); o.setAttribute('role', 'option'); o.textContent = n;
                o.onclick = () => { inp.value = n; inp.dataset.chosen = n; menu.innerHTML = ''; };
                menu.appendChild(o);
              }
            }, 150));
          }
          </script>"""
        # A box that keeps every keystroke as an entry of its own, on top of
        # a guess it made itself: "Rome, Italy, T, Tr, Tri..."
        pages["merging"] = """<form><label for="where">Location</label><input id="where">
          <button>Submit</button></form><script>
          const kept = ['Rome', 'Italy'], w = document.getElementById('where');
          w.addEventListener('input', () => {
            for (const t of w.value.split(/,\\s*/)) if (t && !kept.includes(t)) kept.push(t);
            w.value = kept.join(', ');
          });</script>"""
        srv = HTTPServer(
            ("127.0.0.1", 0),
            type(
                "H",
                (BaseHTTPRequestHandler,),
                {
                    "do_GET": lambda self: (
                        self.send_response(
                            200 if self.path.strip("/").split("/")[-1] in pages else 404
                        ),
                        self.send_header("Content-Type", "text/html; charset=utf-8"),
                        self.end_headers(),
                        self.wfile.write(
                            (
                                "<html><body>"
                                + pages.get(self.path.strip("/").split("/")[-1], "<p>404</p>")
                                + "</body></html>"
                            ).encode()
                        ),
                    ),
                    "log_message": lambda self, *a: None,
                },
            ),
        )
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{srv.server_address[1]}/form/"

        conn = database.db_connect()
        jobs = [
            ("Data Analyst", "Acme", "greenhouse", ""),
            ("Analyst", "Closedco", "closed", ""),
            ("Engineer", "Mapco", "location_typeahead", ""),
            (
                "SecOps Data Engineer",
                "wardlinesecurity",
                "greenhouse_new",
                "<p>The base salary range is $95,000 - $125,000 per year.</p>",
            ),
            ("Designer", "Photoco", "photo_first", ""),
            ("Analyst", "Mergeco", "merging", ""),
            ("Analyst", "Streetco", "street", ""),
            ("Clinical AI Engineer", "Hibobco", "hibob", ""),
            (
                "Clinical AI Engineer",
                "Hibobfull",
                "hibob_full",
                "<p>You will train models in PyTorch.</p>",
            ),
            ("Data Analyst", "Embedco", "embed", ""),
            ("Data Analyst", "Boardco", "board", ""),
            ("Data Analyst", "Standingco", "standing", ""),
        ]
        uids = []
        for k, (title, company, page, desc) in enumerate(jobs):
            j = postings.make_job(
                "test",
                title,
                company,
                url=base + page,
                location="Remote, Europe",
                description=desc or "Python.",
            )
            database.upsert(conn, j)
            conn.execute(
                "UPDATE jobs SET status='shortlist', score=?, alive=1 WHERE uid=?",
                (100 - k, j["uid"]),
            )
            uids.append(j["uid"])
        conn.commit()
        conn.close()
        # Another local page dressed up as the queue's.
        pages["fake_queue"] = (
            f'<a id="jh-open" data-jh-uid="{uids[4]}" href="#">Open application form</a>'
        )
        job0 = bridge.job_by_uid(uids[0])
        _, folder = submit_queue.load_draft(job0)
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, "draft.json"), "w", encoding="utf-8") as fh:
            json.dump(
                {
                    "letter_text": "Dear team, ...",
                    "screening_answers": [
                        {"question": "Why do you want to join Acme?", "answer": "Because A."}
                    ],
                },
                fh,
            )
        Path(folder, "cover-letter.pdf").write_bytes(b"%PDF-1.4 letter")

        # --- the server side ----------------------------------------------
        assert bridge.from_extension({"Origin": "chrome-extension://abc"})
        assert bridge.from_extension({})
        assert not bridge.from_extension({"Origin": "https://evil.example"})
        code, body = bridge.handle("GET", "/api/queue", {"Origin": "https://evil.example"}, b"")
        assert code == 403, "a web page could read the queue"
        code, body = bridge.handle("GET", "/api/queue", {}, b"")
        assert code == 200 and [j["uid"] for j in body["jobs"]] == uids, body
        # GitHub goes in even where it is optional; LinkedIn only where required.
        links = [
            {"key": "gh", "tag": "input", "type": "text", "label": "GitHub profile"},
            {"key": "li", "tag": "input", "type": "text", "label": "LinkedIn profile"},
            {"key": "li2", "tag": "input", "type": "text", "label": "LinkedIn*", "required": True},
        ]
        code, body = bridge.handle(
            "POST", "/api/plan", {}, json.dumps({"uid": uids[0], "fields": links}).encode()
        )
        assert code == 200, body
        got = {p["key"]: (p["action"], p.get("value")) for p in body["plans"]}
        assert got["gh"] == ("text", "https://github.com/example"), got
        assert got["li"][0] == "skip", got
        assert got["li2"] == ("text", "https://www.linkedin.com/in/example"), got
        # When can you start: tomorrow, in the box's own format.
        import datetime

        day = datetime.date(2026, 12, 7)
        assert (
            bridge._start_date(
                {
                    "tag": "input",
                    "type": "text",
                    "label": "Date available",
                    "placeholder": "mm/dd/yyyy",
                },
                day,
            )
            == "12/08/2026"
        )
        assert (
            bridge._start_date(
                {
                    "tag": "input",
                    "type": "text",
                    "label": "Start date",
                    "placeholder": "DD.MM.YYYY",
                },
                day,
            )
            == "08.12.2026"
        )
        assert (
            bridge._start_date(
                {"tag": "input", "type": "date", "label": "Earliest start date"}, day
            )
            == "2026-12-08"
        )
        assert (
            bridge._start_date(
                {"tag": "textarea", "type": "textarea", "label": "When can you start?"}, day
            )
            == "8 December 2026"
        )
        assert (
            bridge._start_date(
                {"tag": "input", "type": "text", "label": "Start date", "placeholder": "d/m/yy"},
                datetime.date(2026, 12, 31),
            )
            == "1/1/27"
        )
        assert (
            bridge._start_date(
                {"tag": "input", "type": "text", "label": "Last day at your job"}, day
            )
            is None
        )
        assert (
            bridge._start_date(
                {"tag": "input", "type": "text", "label": "Start date", "value": "x"}, day
            )
            is None
        )
        # A number box gets digits; the posting's lowest figure beats your own.
        gp = {
            "title": "x",
            "description": "<p>The base salary range is $95,000 - $125,000 per year.</p>",
        }
        sal = {"tag": "input", "type": "tel", "label": "Desired salary", "role": "spinbutton"}
        assert bridge._salary(sal, gp, {"salary_if_unposted": "100000 EUR"}, "$95,000") == "95000"
        assert (
            bridge._salary(sal, {"title": "x"}, {"salary_if_unposted": "100000 EUR"}, None)
            == "100000"
        )
        assert (
            bridge._salary(
                dict(sal, type="text", role=""),
                {"title": "x"},
                {"salary_if_unposted": "100000 EUR"},
                None,
            )
            == "100,000 EUR"
        )
        assert (
            bridge._salary(
                {"label": "Salary currency"}, gp, {"salary_if_unposted": "100000 EUR"}, None
            )
            == "USD"
        )
        # Questions get answers about the question, never a keyword's
        # profile answer (Keystone's form, December 2026).
        qs = {
            "m": (
                "Please share your rationale or evidence for the high school performance "
                "selections above.*",
                False,
                "88 out of 100",
            ),
            "t": (
                "We try to pick new and interesting locations that will likely require "
                "international travel. Are you willing and able to commit to this?*",
                True,
                "Yes",
            ),
            "r": ("Are you willing to relocate to our London office?*", True, None),
            "n": (
                "In the past ten years, looking only at the time since you graduated, how many "
                "companies have you worked for?*",
                True,
                "3",
            ),
            "g": (
                "What was your bachelor's university degree result? Please include the grading "
                "system*",
                False,
                "3.5/4.0",
            ),
            "c": ("In which country do you currently work?*", True, "Italy"),
            "f": ("Are you a current or former Acme employee?*", True, "No"),
            "s": ("School*", True, "Test University"),
            "o": ("School", True, None),
            "mp": ("How did you perform in mathematics at high school?*", True, "Top 10%"),
            "lp": ("How did you perform in your native language at high school?*", True, "Top 10%"),
            "h": ("How did you hear about this job?*", False, "Company careers page"),
            "p": ("Do you have experience with Python?*", True, "Yes"),
            "d": ("Degree", True, None),
        }
        qf = [
            {
                "key": k,
                "tag": "input",
                "type": "text",
                "label": lab,
                "combobox": cb,
                "required": lab.endswith("*"),
            }
            for k, (lab, cb, _) in qs.items()
        ]
        code, body = bridge.handle(
            "POST", "/api/plan", {}, json.dumps({"uid": uids[0], "fields": qf}).encode()
        )
        got = {p["key"]: p.get("value") if p["action"] == "text" else None for p in body["plans"]}
        code, body = bridge.handle(
            "POST",
            "/api/entries",
            {},
            json.dumps({"uid": uids[0], "section": "Education", "required": False}).encode(),
        )
        assert body["count"] == 0, "an optional Education section was filled"
        code, body = bridge.handle(
            "POST",
            "/api/entries",
            {},
            json.dumps({"uid": uids[0], "section": "Education*", "required": True}).encode(),
        )
        assert body["count"] > 0, body
        for k, (lab, _, want) in qs.items():
            if k != "d":
                assert got[k] == want, (lab, got[k], want)
        # A list the site built itself gets the same answers as a text box.
        dd = [{"key": "c", "tag": "dropdown", "type": "dropdown", "label": "Country of residence"}]
        code, body = bridge.handle(
            "POST", "/api/plan", {}, json.dumps({"uid": uids[0], "fields": dd}).encode()
        )
        assert body["plans"][0]["action"] == "choose" and body["plans"][0]["value"] == "Italy", body
        # A street search box: the number is typed too, not cut off at the comma.
        street = [
            {"key": "s", "tag": "input", "type": "text", "label": "Address", "combobox": True}
        ]
        code, body = bridge.handle(
            "POST", "/api/plan", {}, json.dumps({"uid": uids[0], "fields": street}).encode()
        )
        s0 = body["plans"][0]
        assert s0["typed"] == "Via Roma, 74" and "Northport" in s0["hints"], s0
        # Upload boxes named only by the words around them.
        ups = [
            {"key": "p", "tag": "input", "type": "file", "label": "", "context": "Upload a photo"},
            {"key": "r", "tag": "input", "type": "file", "label": "", "context": "Attach your CV"},
        ]
        code, body = bridge.handle(
            "POST", "/api/plan", {}, json.dumps({"uid": uids[0], "fields": ups}).encode()
        )
        got = {p["key"]: p["action"] for p in body["plans"]}
        assert got == {"p": "skip", "r": "file"}, got
        ups = [
            {"key": "p", "tag": "input", "type": "file", "label": ""},
            {"key": "r", "tag": "input", "type": "file", "label": ""},
        ]
        code, body = bridge.handle(
            "POST", "/api/plan", {}, json.dumps({"uid": uids[0], "fields": ups}).encode()
        )
        got = {p["key"]: p["action"] for p in body["plans"]}
        assert got == {"p": "todo", "r": "todo"}, (
            "two nameless uploads: the CV was guessed into one"
        )
        fields = [
            {"key": "a", "tag": "input", "type": "text", "label": "First Name*", "required": True},
            {
                "key": "b",
                "tag": "select",
                "type": "select",
                "label": "Will you require sponsorship?*",
                "required": True,
                "options": ["Select...", "Yes", "No"],
            },
            {"key": "c", "tag": "input", "type": "file", "label": "Resume/CV*"},
            {"key": "d", "tag": "input", "type": "file", "label": "Cover Letter"},
            {"key": "e", "tag": "input", "type": "text", "label": "Location", "combobox": True},
            # You have an answer, but the list doesn't hold it: never pick a neighbour.
            {
                "key": "f",
                "tag": "select",
                "type": "select",
                "label": "Country*",
                "required": True,
                "options": ["Select...", "France", "Spain"],
            },
            {
                "key": "g",
                "tag": "select",
                "type": "select",
                "label": "Country",
                "options": ["Select...", "France", "Spain"],
            },
        ]
        code, body = bridge.handle(
            "POST", "/api/plan", {}, json.dumps({"uid": uids[0], "fields": fields}).encode()
        )
        plans = {p["key"]: p for p in body["plans"]}
        assert plans["a"]["action"] == "text" and plans["a"]["value"] == "Alex", plans["a"]
        assert plans["b"]["action"] == "todo", "sponsorship was guessed"
        assert plans["c"] == {"key": "c", "action": "file", "kind": "cv", "name": "CV.pdf"}, plans[
            "c"
        ]
        assert plans["d"]["kind"] == "letter", plans["d"]
        assert plans["e"]["typed"] == "Northport" and "Italy" in plans["e"]["hints"], plans["e"]
        assert plans["f"]["action"] == "todo", plans["f"]
        assert plans["g"]["action"] == "skip", plans["g"]
        code, body = bridge.handle("GET", f"/api/file?uid={uids[0]}&kind=letter", {}, b"")
        assert code == 200 and base64.b64decode(body["data"]) == b"%PDF-1.4 letter"
        code, body = bridge.handle("GET", f"/api/file?uid={uids[1]}&kind=letter", {}, b"")
        assert code == 404, "a missing letter was not reported as missing"
        code, body = bridge.handle(
            "POST", "/api/status", {}, json.dumps({"uid": uids[0], "status": "deleted"}).encode()
        )
        assert code == 400, "an unknown status was written"

        # --- the queue server, as jobhunt queue starts it ---------------------
        # Twice: an older queue left running takes the first port, and
        # you works from the newer one's page. The extension found the older
        # one first and refused your page as "not the queue page".
        def queue_server():
            for port in range(8766, 8786):
                try:
                    srv_ = submit_queue.QueueServer(("127.0.0.1", port), submit_queue.Handler)
                except OSError:
                    continue
                threading.Thread(target=srv_.serve_forever, daemon=True).start()
                return srv_
            raise AssertionError("no free port for the queue server")

        older = queue_server()
        qs = queue_server()
        assert qs.server_address[1] > older.server_address[1]
        qport = qs.server_address[1]
        req = urllib.request.Request(
            f"http://127.0.0.1:{qport}/api/queue", headers={"Origin": "https://evil.example"}
        )
        try:
            urllib.request.urlopen(req, timeout=5)
            raise AssertionError("a web page's request was answered")
        except urllib.error.HTTPError as exc:
            assert exc.code == 403, exc.code

        def status(uid):
            c = sqlite3.connect(paths.DB_PATH)
            try:
                st, alive = c.execute(
                    "SELECT status, alive FROM jobs WHERE uid=?", (uid,)
                ).fetchone()
            finally:
                c.close()
            # "Posting closed" is recorded as skipped and not alive.
            return "expired" if st == "skipped" and alive == 0 else st

        # --- the extension in a real browser --------------------------------
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            print("selftest: playwright not installed, extension part skipped")
            return
        ext = bridge.EXTENSION_DIR
        with sync_playwright() as p:
            ctx = p.chromium.launch_persistent_context(
                os.path.join(tmp, "profile"),
                channel="chromium",
                headless=True,
                args=[f"--disable-extensions-except={ext}", f"--load-extension={ext}"],
            )
            try:
                sw = (
                    ctx.service_workers[0]
                    if ctx.service_workers
                    else ctx.wait_for_event("serviceworker", timeout=15000)
                )
                assert sw

                def page_at(suffix, timeout=15):
                    end = time.time() + timeout
                    while time.time() < end:
                        for pg in ctx.pages:
                            if pg.url.endswith(suffix):
                                return pg
                        ctx.pages[0].wait_for_timeout(200)  # lets Playwright see new tabs
                    raise AssertionError(f"no tab at {suffix}: {[x.url for x in ctx.pages]}")

                def gone(suffix):
                    return not any(pg.url.endswith(suffix) for pg in ctx.pages)

                def val(pg, sel):
                    return pg.eval_on_selector(
                        sel,
                        "e => e.type === 'file' ? "
                        "(e.files.length ? e.files[0].name : '') : e.value",
                    )

                def wait_for(fn, what, timeout=15):
                    end = time.time() + timeout
                    while time.time() < end:
                        try:
                            if fn():
                                return
                        except Exception:
                            pass
                        ctx.pages[0].wait_for_timeout(250)
                    raise AssertionError(what)

                def panel(pg):
                    return pg.locator("#jobhunt-panel .p").inner_text()

                # the queue page: its "Open application form" now goes
                # through the extension.
                qpage = ctx.pages[0]
                qpage.goto(f"http://127.0.0.1:{qport}/")
                wait_for(
                    lambda: qpage.evaluate("document.documentElement.dataset.jhExtension") == "1",
                    "the extension did not find the queue page",
                )

                def open_job(suffix):
                    wait_for(
                        lambda: qpage.get_attribute("#jh-open", "href").endswith(suffix),
                        f"the queue page is not on {suffix}: " + qpage.url,
                    )
                    qpage.click("#jh-open")
                    pg = page_at(suffix)
                    wait_for(lambda: "Fill this page" in panel(pg), f"no panel on {suffix}")
                    return pg

                def next_job(suffix):
                    # After a job is done the same tab goes on to the next one,
                    # and the queue page moves with it, staying behind.
                    pg = page_at(suffix)
                    wait_for(lambda: "Fill this page" in panel(pg), f"no panel on {suffix}")
                    wait_for(
                        lambda: qpage.get_attribute("#jh-open", "href").endswith(suffix),
                        f"the queue page did not move on to {suffix}",
                    )
                    active = sw.evaluate(
                        "chrome.tabs.query({active: true}).then(t => t.map(x => x.url))"
                    )
                    assert any(u.endswith(suffix) for u in active), (
                        "the queue page came to the front",
                        active,
                    )
                    return pg

                def fill(pg):
                    pg.click("#jobhunt-panel >> button[data-a=fill]")
                    wait_for(
                        lambda: "Filled" in panel(pg), "the panel shows no summary", timeout=40
                    )

                # 1. Greenhouse: nothing typed until you clicks Fill
                pg = open_job("/greenhouse")
                # The site rebuilds its page and throws the panel out (Remix):
                # it comes back.
                pg.evaluate("() => document.getElementById('jobhunt-panel').remove()")
                wait_for(
                    lambda: pg.query_selector("#jobhunt-panel"),
                    "the panel was thrown out and stayed out",
                )
                pg.evaluate(
                    "() => { const b = document.body.cloneNode(true); "
                    "document.documentElement.replaceChildren(document.head, b); }"
                )
                wait_for(
                    lambda: pg.query_selector("#jobhunt-panel"),
                    "the panel did not survive a rebuilt page",
                )
                pg.wait_for_timeout(2500)
                assert val(pg, "#first_name") == "", "it filled the form before you clicked Fill"
                fill(pg)
                assert val(pg, "#resume") == "CV.pdf", "the CV was not attached"
                assert val(pg, "#question_2") == "Because A.", "the drafted answer is missing"
                assert val(pg, "#first_name") == "Alex" and val(pg, "#last_name") == "Morgan"
                assert val(pg, "#email") == "alex@example.com"
                assert val(pg, "#phone") == "+39 000 111", val(pg, "#phone")
                assert val(pg, "#cover_letter") == "cover-letter.pdf"
                assert val(pg, "#question_4") == "Company careers page"
                assert val(pg, "#question_3") == "Select...", "sponsorship was guessed"
                assert val(pg, "#gender") == "Decline", "a diversity answer was chosen"
                assert not pg.is_checked("#consent"), "consent was given"
                assert "3px" in pg.eval_on_selector("#question_3", "e => e.style.outline")
                assert status(uids[0]) == "shortlist", "marked applied before you submitted"
                # The panel hides to a small tab and moves out of the way.
                corner = (
                    "() => { const e = document.elementFromPoint(innerWidth - 200, innerHeight - 60);"
                    " return !!e && e.id === 'jobhunt-panel'; }"
                )
                assert pg.evaluate(corner), "the panel is not where the test expects it"
                pg.click("#jobhunt-panel >> button.hide")
                assert not pg.locator("#jobhunt-panel .p").is_visible(), "the panel did not hide"
                assert (
                    pg.evaluate(
                        "document.getElementById('jobhunt-panel').getBoundingClientRect().width"
                    )
                    < 120
                )
                assert not pg.evaluate(corner), "the hidden panel still covers the page"
                box = pg.locator("#jobhunt-panel .pill").bounding_box()
                pg.mouse.move(box["x"] + 10, box["y"] + 8)
                pg.mouse.down()
                pg.mouse.move(60, 60, steps=5)
                pg.mouse.up()
                assert (
                    pg.evaluate(
                        "document.getElementById('jobhunt-panel').getBoundingClientRect().left"
                    )
                    < 100
                ), "the tab could not be dragged"
                assert not pg.locator("#jobhunt-panel .p").is_visible(), "a drag opened the panel"
                pg.click("#jobhunt-panel >> .pill")
                assert pg.locator("#jobhunt-panel .p").is_visible(), "the panel did not come back"
                # you submits; the site answers with its thank-you page
                pg.evaluate(
                    "() => { document.body.innerHTML = '<h1>Thank you for applying!</h1>'; }"
                )
                wait_for(lambda: status(uids[0]) == "applied", "the thank-you page was not noticed")
                # the queue page moved on by itself, with Undo on offer
                wait_for(
                    lambda: qpage.get_attribute("#jh-open", "href").endswith("/closed"),
                    "the queue page did not move on",
                )
                wait_for(
                    lambda: "Marked applied" in qpage.inner_text("#undobar"), "no Undo offered"
                )

                # 2. The same tab goes straight on to the next job: a closed
                # posting. You clicks "Posting closed".
                pg = next_job("/closed")
                wait_for(lambda: "looks closed" in panel(pg), "a closed posting was not recognised")
                pg.click("#jobhunt-panel >> button[data-a=closed]")
                wait_for(lambda: status(uids[1]) == "expired", "'Posting closed' was not recorded")

                # 3. A location box that only searches on key presses
                pg = next_job("/location_typeahead")
                pg.click("#jobhunt-panel >> button[data-a=fill]")
                wait_for(
                    lambda: (
                        pg.eval_on_selector("#loc", "e => e.dataset.chosen || ''")
                        == "Northport, Westmarch, Italy"
                    ),
                    "the location suggestion in your country was not picked: "
                    + str(pg.eval_on_selector("#loc", "e => e.value")),
                )
                pg.click("#jobhunt-panel >> button[data-a=drop]")
                wait_for(lambda: status(uids[2]) == "skipped", "'Not applying' was not recorded")

                # 4. Yes/No dropdowns, the tools question and the salary
                pg = next_job("/greenhouse_new")
                fill(pg)
                assert pg.eval_on_selector("#q_visa", "e => e.dataset.chosen || ''") == "Yes", (
                    "the visa dropdown was not answered"
                )
                assert pg.eval_on_selector("#q_emp", "e => e.dataset.chosen || ''") == "No"
                assert pg.eval_on_selector("#q_auth", "e => e.dataset.chosen || ''") == "No"
                assert val(pg, "#q_cert1") == "No"
                assert val(pg, "#q_comp") == "$95,000", val(pg, "#q_comp")
                assert val(pg, "#q_where") == "", "Italy was typed into a permit question"
                pg.click("#jobhunt-panel >> button[data-a=done]")
                wait_for(lambda: status(uids[3]) == "applied", "'I submitted it' was not recorded")

                # 5. A photo box before the resume box
                pg = next_job("/photo_first")
                fill(pg)
                assert val(pg, "#photo") == "", "the CV went into the photo box"
                assert val(pg, "#res") == "CV.pdf", "the CV was not attached"
                # You submits and the site moves to its own confirmation page.
                pg.goto(base + "thanks")
                wait_for(
                    lambda: status(uids[4]) == "applied",
                    "the confirmation page after Submit was not noticed",
                )

                # 6. A box that rewrites itself on every key: typing stops at once
                pg = next_job("/merging")
                pg.click("#jobhunt-panel >> button[data-a=fill]")
                wait_for(lambda: "left for you" in panel(pg), "the rewritten box was not reported")
                assert "Tr" not in val(pg, "#where"), "it kept typing: " + val(pg, "#where")
                assert "3px" in pg.eval_on_selector("#where", "e => e.style.outline")
                pg.click("#jobhunt-panel >> button[data-a=drop]")
                wait_for(lambda: status(uids[5]) == "skipped", "the 'merging' job was not recorded")

                # 7. A street address in a box with no <label>
                pg = next_job("/street")
                fill(pg)
                assert val(pg, "#addr") == "Via Roma, 74", "the address box got: " + val(
                    pg, "#addr"
                )
                assert val(pg, "#gh") == "https://github.com/example", val(pg, "#gh")
                # Its own options ("LinkedIn") are not part of its label.
                assert val(pg, "#sp") == "Company careers page", (
                    "a dropdown's options were read as its label"
                )
                pg.click("#jobhunt-panel >> button[data-a=drop]")
                wait_for(lambda: status(uids[6]) == "skipped", "the street job was not recorded")

                # 8. HiBob: its own dropdown, a date box, an "Add file" window
                import datetime

                pg = next_job("/hibob")
                fill(pg)
                assert pg.inner_text("#country") == "Italy", (
                    "the country dropdown got: " + pg.inner_text("#country")
                )
                assert not pg.get_attribute("#country-switcher", "data-clicked"), (
                    "a menu with no label was opened"
                )
                assert val(pg, "#folder") == "", "the CV went into a folder picker"
                tomorrow = datetime.date.today() + datetime.timedelta(days=1)
                assert val(pg, "#date") == tomorrow.strftime("%m/%d/%Y"), val(pg, "#date")
                wait_for(
                    lambda: pg.inner_text("#upname") == "CV.pdf",
                    "the CV was not put in the upload window",
                )
                assert val(pg, "#up2") == "", "the CV went into the folder picker"
                assert "upload window" in panel(pg), panel(pg)
                pg.click("#jobhunt-panel >> button[data-a=fill]")  # again: nothing is added twice
                pg.wait_for_timeout(2500)
                assert pg.locator("#dialog").count() == 1, "the upload window was opened twice"
                pg.click("#jobhunt-panel >> button[data-a=drop]")
                wait_for(lambda: status(uids[7]) == "skipped", "the HiBob job was not recorded")

                # 9. The rest of HiBob: salary, currency, Skills, Add sections
                _, langs = bridge.entries("Languages")
                _, jobs_ = bridge.entries("Experience")
                assert [x["level"] for x in langs] == ["Native", "C1", "A1"], langs
                pg = next_job("/hibob_full")
                pg.click("#jobhunt-panel >> button[data-a=fill]")
                wait_for(
                    lambda: (
                        "Filled" in panel(pg)
                        and pg.locator(".sub").count() == 0
                        and pg.locator(".card").count() == len(langs) + len(jobs_)
                    ),
                    "the Add sections were not filled: "
                    + str(pg.locator(".card").all_inner_texts()),
                    timeout=60,
                )
                assert val(pg, "#salary") == "100000", val(pg, "#salary")
                assert pg.inner_text("#cur") == "EUR €", pg.inner_text("#cur")
                chips = pg.locator("#chips .chip").all_inner_texts()
                assert chips[:1] == ["PyTorch"] and len(chips) >= 5, (
                    "the posting's own skill not first: " + str(chips)
                )
                cards = pg.locator(".card").all_inner_texts()
                assert cards[:3] == [
                    "Spanish — Native",
                    "English — Advanced (C1)",
                    "Italian — Beginner (A1)",
                ], cards
                first = jobs_[0]
                assert first["end"] == "current", first
                want = f"{first['title']} — {first['company']} — {first['start'].strftime('%m/%d/%Y')} — current"
                assert cards[3] == want, (cards[3], want)
                assert not pg.get_attribute("button[data-kind=vol]", "data-clicked"), (
                    "a section facts.md has nothing for was opened"
                )
                assert "3px" in pg.eval_on_selector("button[data-kind=vol]", "e => e.style.outline")
                assert "Volunteer" in panel(pg), panel(pg)
                pg.click("#jobhunt-panel >> button[data-a=drop]")
                wait_for(
                    lambda: status(uids[8]) == "skipped", "the full HiBob job was not recorded"
                )

                # 10. A form embedded in the company's own page (an iframe)
                pg = next_job("/embed")
                pg.click("#jobhunt-panel >> button[data-a=fill]")
                inner = pg.frame_locator("iframe")
                wait_for(
                    lambda: inner.locator("#first_name").input_value() == "Alex",
                    "the form inside the page was not filled",
                )
                pg.click("#jobhunt-panel >> button[data-a=drop]")
                wait_for(
                    lambda: status(uids[9]) == "skipped", "the embedded-form job was not recorded"
                )

                # 11. A job page whose Apply button opens the form in a new tab
                pg = next_job("/board")
                pg.click("#apply")
                child = page_at("/form/greenhouse")
                wait_for(
                    lambda: "Fill this page" in panel(child), "the form's new tab is not the job's"
                )
                # A new tab of your own, opened while a job's tab is in front.
                stray = ctx.new_page()
                stray.goto(base + "closed")
                stray.wait_for_timeout(2500)
                assert not stray.query_selector("#jobhunt-panel"), (
                    "a new tab of your own got the job's panel"
                )
                stray.close()
                child.click("#jobhunt-panel >> button[data-a=drop]")
                wait_for(lambda: status(uids[10]) == "skipped", "the board job was not recorded")
                pg = next_job("/standing")

                # 12. Your standing answers
                fill(pg)
                chosen = {
                    k: pg.eval_on_selector("#" + k, "e => e.dataset.chosen || ''")
                    for k in ("sx", "nat", "race", "yrs", "cos")
                }
                # No Middle Eastern option on this list: the one that declines.
                assert chosen == {
                    "sx": "Decline To Self Identify",
                    "nat": "Italy",
                    "race": "I decline to self-identify",
                    "yrs": "1-3 years",
                    "cos": "3",
                }, chosen
                assert val(pg, "#adult") == "Yes", "the over-18 question was left empty"
                assert val(pg, "#yrs2") == "1-2 years", val(pg, "#yrs2")
                assert val(pg, "#ex") == "No", "a worked-for-us question was not answered No"
                assert val(pg, "#web") == "https://github.com/example", val(pg, "#web")
                assert val(pg, "#why") == "88 out of 100", val(pg, "#why")
                pg.click("#jobhunt-panel >> button[data-a=drop]")
                wait_for(lambda: status(uids[11]) == "skipped", "the last job was not recorded")
                wait_for(
                    lambda: "last job in the queue" in panel(pg),
                    "the end of the queue was not announced",
                )
                wait_for(lambda: gone("/board"), "the job page the form came from was left open")

                # 8. Another page on this computer posing as the queue's cannot open jobs
                fake = ctx.new_page()
                said = []
                fake.on("dialog", lambda d: (said.append(d.message), d.dismiss()))
                fake.goto(base + "fake_queue")
                wait_for(
                    lambda: fake.evaluate("document.documentElement.dataset.jhExtension") == "1",
                    "the look-alike page was not even tried",
                )
                fake.evaluate(
                    f"window.postMessage({{jobhunt: 'open', uid: {json.dumps(uids[4])}}}, '*')"
                )
                wait_for(lambda: said, "the look-alike page got no refusal")
                assert "not the queue page" in said[0], said
                assert gone("/photo_first"), "a look-alike page opened a job"
                fake.close()

                # 9. Any other page: the extension does nothing there
                other = ctx.new_page()
                other.goto(base + "greenhouse")
                other.wait_for_timeout(2500)
                assert val(other, "#first_name") == "", "a page outside the queue was filled"
                assert not other.query_selector("#jobhunt-panel")
            finally:
                ctx.close()
        qs.shutdown()
        older.shutdown()
        srv.shutdown()
    finally:
        (paths.DB_PATH, paths.OUT_DIR, paths.FACTS_PATH, autofill.find_cv, paths.DB_PATH) = saved
        bridge._FACTS.update(mtime=None, facts=None, fields=None)
        shutil.rmtree(tmp, ignore_errors=True)
    print(
        "selftest passed: the API (and its refusal of web pages), and the extension "
        "in a real browser: opened from the queue page, nothing typed before Fill, "
        "hiding and moving the panel, Greenhouse, a closed posting, a location search, "
        "Yes/No dropdowns, a photo box "
        "before the resume, a box that rewrites itself, the thank-you page, the panel "
        "buttons, HiBob's own dropdowns, date box and upload window, pages outside the queue"
    )
