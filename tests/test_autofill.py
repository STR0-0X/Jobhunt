import os
import shutil
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import fixtures

from jobhunt import paths
from jobhunt.apply import autofill
from jobhunt.letters import factbase, work_record

# ---------------------------------------------------------------- selftest

FIXTURES = {
    # Shaped after the real boards: Greenhouse's ids, Ashby's system fields,
    # Lever's names, Workable's names. Field names are what the boards use.
    "greenhouse": """<form id="application-form">
      <label for="first_name">First Name<span>*</span></label><input id="first_name" name="first_name" required>
      <label for="last_name">Last Name<span>*</span></label><input id="last_name" name="last_name" required>
      <label for="email">Email<span>*</span></label><input id="email" type="email" required>
      <label for="phone">Phone</label><input id="phone" type="tel">
      <div><label>Resume/CV*</label><input type="file" id="resume" style="display:none"><button type=button>Attach</button></div>
      <div><label>Cover Letter</label><input type="file" id="cover_letter" style="display:none"></div>
      <label for="question_1">LinkedIn Profile</label><input id="question_1">
      <label for="question_2">Why do you want to join Acme?*</label><textarea id="question_2" required></textarea>
      <label for="question_3">Will you now or in the future require sponsorship?*</label>
        <select id="question_3" required><option>Select...</option><option>Yes</option><option>No</option></select>
      <label for="question_4">How did you hear about us?</label>
        <select id="question_4"><option>Select...</option><option>LinkedIn</option><option>Company careers page</option><option>Referral</option></select>
      <label for="gender">Gender</label><select id="gender"><option>Decline</option><option>Male</option></select>
      <label><input type="checkbox" id="consent" required> I agree to the privacy policy*</label>
      <input type="hidden" name="token" value="t">
      <input name="email_confirm" style="display:none">
      <button type="submit">Submit application</button></form>""",
    "ashby": """<form>
      <label for="_systemfield_name">Name *</label><input id="_systemfield_name" required>
      <label for="_systemfield_email">Email *</label><input id="_systemfield_email" type="email" required>
      <label for="_systemfield_resume">Resume *</label><input id="_systemfield_resume" type="file" required>
      <label for="loc">Location</label><input id="loc" role="combobox" aria-autocomplete="list">
      <ul id="opts"></ul>
      <label for="q1">What are you looking for in your next role?</label><textarea id="q1"></textarea>
      <label for="q2">Company name of your current employer</label><input id="q2">
      <button>Submit Application</button></form>
      <script>document.getElementById('loc').addEventListener('input', e => {
        document.getElementById('opts').innerHTML = '<li role="option">Northport, Westmarch, Italy</li>';
        document.querySelector('[role=option]').onclick = () => { e.target.value = 'Northport, Westmarch, Italy'; };
      });</script>""",
    "lever": """<form>
      <label>Full name ✱<input name="name" required></label>
      <label>Email ✱<input name="email" type="email" required></label>
      <label>Phone<input name="phone"></label>
      <label>Current company<input name="org"></label>
      <label>LinkedIn URL<input name="urls[LinkedIn]"></label>
      <label>Resume/CV ✱<input type="file" name="resume" id="resume-upload-input"></label>
      <label>Additional information<textarea name="comments"></textarea></label>
      <button>Submit application</button></form>""",
    # Greenhouse's new boards, as Wardline's form came back: yes/no
    # questions are typeahead dropdowns (an input with role=combobox and a
    # menu that appears as you type), questions about tools and
    # certifications are required text boxes.
    "greenhouse_new": """<form>
      <div><label id="l_emp" for="q_emp">Are you a current or former Wardline Security employee?<span>*</span></label>
        <input id="q_emp" role="combobox" aria-autocomplete="list" aria-required="true"><div class="menu"></div></div>
      <div><label id="l_auth" for="q_auth">Are you legally authorized to work in the United States? <span>*</span></label>
        <input id="q_auth" role="combobox" aria-autocomplete="list" aria-required="true"><div class="menu"></div></div>
      <div><label id="l_visa" for="q_visa">Will you now or in the future require an employment visa to work in the US?<span>*</span></label>
        <input id="q_visa" role="combobox" aria-autocomplete="list" aria-required="true"><div class="menu"></div></div>
      <label for="q_tools">Tell us about your experience with Cribl, Onum, Observo, Darabahn, or similar tools?*</label>
        <textarea id="q_tools" required></textarea>
      <label for="q_cert1">Do you hold any data pipeline or routing certification from Cribl, Onum, Observo, Databahn, or comparable provider? If yes, please list. *</label>
        <textarea id="q_cert1" required></textarea>
      <label for="q_cert2">Do you hold any observability certifications from Datadog, Dynatrace, Splunk, Elastic, or comparable provider? If yes, please list. *</label>
        <textarea id="q_cert2" required></textarea>
      <label for="q_comp">What is your expected annual compensation? *</label><input id="q_comp" required>
      <label for="q_where">Are you legally authorized to work in the country where you live?*</label><input id="q_where" required>
      <button>Submit application</button></form>
      <script>for (const inp of document.querySelectorAll('[role=combobox]')) {
        const menu = inp.nextElementSibling;
        inp.addEventListener('input', () => {
          const typed = inp.value.toLowerCase();
          menu.innerHTML = '';
          for (const o of ['Yes', 'Not applicable', 'No']) if (o.toLowerCase().includes(typed)) {
            const d = document.createElement('div'); d.setAttribute('role', 'option'); d.textContent = o;
            d.onclick = () => { inp.value = o; inp.dataset.chosen = o; menu.innerHTML = ''; };
            menu.appendChild(d);
          }
        });
      }</script>""",
    # Cookie banners. Each button records that it was pressed.
    "cookies_onetrust": """<div id="onetrust-banner-sdk"><p>We use cookies.</p>
      <button id="onetrust-accept-btn-handler" onclick="document.body.dataset.pressed='accept'">Accept All Cookies</button>
      <button id="onetrust-reject-all-handler" onclick="document.body.dataset.pressed='reject'">Reject All</button></div>
      <form><label for="n">First name</label><input id="n"></form>""",
    "cookies_late": """<form><label for="n">First name</label><input id="n">
      <label>Gender</label><button type="button" onclick="document.body.dataset.form='declined'">Decline</button>
      </form>
      <div><p>Meeting invite</p><button onclick="document.body.dataset.form='declined'">Decline</button></div>
      <script>setTimeout(() => { const d = document.createElement('div'); d.className = 'cookie-notice';
        d.innerHTML = '<p>This site uses cookies to improve your experience.</p>'
          + '<button onclick="document.body.dataset.pressed=\\'accept\\'">Accept</button>'
          + '<button onclick="document.body.dataset.pressed=\\'necessary\\'">Only necessary cookies</button>';
        document.body.appendChild(d); }, 1500);</script>""",
    "cookies_shadow": """<div id="usercentrics-root"></div>
      <script>const r = document.getElementById('usercentrics-root').attachShadow({mode: 'open'});
        r.innerHTML = '<div><p>We value your privacy</p><button data-testid="uc-accept-all-button">Accept all</button>'
          + '<button data-testid="uc-deny-all-button">Deny</button></div>';
        r.querySelector('[data-testid="uc-deny-all-button"]').onclick = () => { document.body.dataset.pressed = 'deny'; };
        r.querySelector('[data-testid="uc-accept-all-button"]').onclick = () => { document.body.dataset.pressed = 'accept'; };</script>""",
    "cookies_accept_only": """<div class="cookie-banner"><p>We use cookies.</p>
      <button onclick="document.body.dataset.pressed='accept'">Got it</button>
      <button onclick="document.body.dataset.pressed='accept'">Accept</button></div>
      <form><button type="button" onclick="document.body.dataset.form='declined'">Decline</button></form>""",
    # A location search box like the ones that did not work: suggestions
    # appear only after real key presses, a moment later, and only for what
    # was typed so far - "Northport, Italy" in full matches nothing. The
    # Texas one is listed first, so only the country can pick the right one.
    "location_typeahead": """<form>
      <label for="loc">Location*</label>
      <input id="loc" role="combobox" aria-autocomplete="list" aria-required="true">
      <div id="menu"></div><button>Submit application</button></form>
      <script>
      const places = ['Northport, Texas, United States', 'Northport, Westmarch, Italy',
                      'Treviso, Veneto, Italy'];
      const inp = document.getElementById('loc'), menu = document.getElementById('menu');
      inp.addEventListener('keyup', () => {
        const typed = inp.value.toLowerCase();
        setTimeout(() => {
          menu.innerHTML = '';
          if (typed.length < 3) return;
          for (const p of places) if (p.toLowerCase().includes(typed)) {
            const d = document.createElement('div'); d.setAttribute('role', 'option'); d.textContent = p;
            d.onclick = () => { inp.value = p; inp.dataset.chosen = p; menu.innerHTML = ''; };
            menu.appendChild(d);
          }
        }, 300);
      });
      </script>""",
    "thanks": "<h1>Thank you for applying!</h1><p>We've received your application.</p>",
    "closed": "<h1>This job is no longer accepting applications</h1>",
    "board": """<h1>Data Analyst at Acme</h1>
      <a id="apply" href="/form/greenhouse" target="_blank">Apply now</a>""",
}


answers = [
    {"question": "Why are you interested in this role?", "answer": "Because A."},
    {"question": "What are you looking for in your next role?", "answer": "B."},
    {"question": "Why remote / why Northport?", "answer": "C."},
]

fields = {
    "first_name": "Alex",
    "last_name": "Morgan",
    "email": "a@b.c",
    "phone_country_code": "+39",
    "phone": "351 000",
    "city": "Northport",
    "country": "Italy",
    "current_employer": "Northport University",
    "how_did_you_hear": "Company careers page",
}

gp = {
    "title": "SecOps Data & Analytics Engineer",
    "company": "wardlinesecurity",
    "uid": "gp1",
    "salary": "",
    "url": "https://x/gp",
    "description": "<p>Route security telemetry with Python and SQL.</p>"
    "<p>The base salary range is $95,000 - $125,000 per year; "
    "in New York $110,000 - $140,000.</p>",
}

saved_profile = autofill.PROFILE_DIR


def test_autofill_form_url():
    assert (
        autofill.form_url("https://jobs.ashbyhq.com/acme/0f1e2d3c-aaaa-bbbb-cccc-1234567890ab")
        == "https://jobs.ashbyhq.com/acme/0f1e2d3c-aaaa-bbbb-cccc-1234567890ab/application"
    )


def test_autofill_form_url_2():
    assert autofill.form_url(
        "https://jobs.eu.lever.co/acme/0f1e2d3c-aaaa-bbbb-cccc-1234567890ab?lever-source=x"
    ).endswith("/apply")


def test_autofill_form_url_3():
    assert (
        autofill.form_url("https://job-boards.greenhouse.io/acme/jobs/123")
        == "https://job-boards.greenhouse.io/acme/jobs/123"
    )


def test_autofill_form_url_4():
    assert (
        autofill.form_url("https://himalayas.app/companies/x/jobs/y")
        == "https://himalayas.app/companies/x/jobs/y"
    )


def test_autofill_answer_for():
    assert autofill.answer_for("Why do you want to join Acme?", answers) == "Because A."


def test_autofill_answer_for_2():
    assert autofill.answer_for("What are you looking for in your next role?", answers) == "B."


def test_autofill_answer_for_3():
    assert autofill.answer_for("Describe a conflict", answers) is None


def test_autofill_best_option():
    assert (
        autofill.best_option(
            ["Select...", "LinkedIn", "Company careers page"], "Company careers page"
        )
        == "Company careers page"
    )


def test_autofill_best_option_2():
    assert autofill.best_option(["Select...", "Yes", "No"], "Italy") is None


def test_autofill_what_facts_md_settles_permits_past_employers_certificates_pa():
    ctx = {
        "fields": fields,
        "cv": "/x/CV.pdf",
        "cv_used": False,
        "letter": "Dear team, ...",
        "letter_pdf": "/x/cover-letter.pdf",
        "answers": answers,
        "drafted": True,
    }
    P = lambda **kw: autofill.plan(
        dict(
            {"tag": "input", "type": "text", "name": "", "id": "", "value": "", "label": ""}, **kw
        ),
        ctx,
    )
    assert P(label="First Name*") == ("text", "Alex")
    assert P(label="Full name ✱", name="name") == ("text", "Alex Morgan")
    assert P(label="Company name of your current employer") == ("text", "Northport University")
    assert P(label="Name of your manager") is None
    assert P(label="Phone") == ("text", "+39 351 000")
    # links only where the form insists
    ctx["fields"]["linkedin_url"] = "https://www.linkedin.com/in/x/"
    assert P(label="LinkedIn Profile") is None, "an optional LinkedIn box was filled"
    assert P(label="LinkedIn Profile*", required=True) == ("text", "https://www.linkedin.com/in/x/")
    del ctx["fields"]["linkedin_url"]
    # nothing the user has not stated: permit, salary, consent, diversity
    assert P(label="Will you require visa sponsorship?", tag="select") is None
    assert P(label="Desired salary") is None
    assert P(label="I agree to the privacy policy", type="checkbox") is None
    assert P(label="Gender", tag="select") is None
    # a field a rule would fill, inside a question it must not answer
    assert P(label="Race/Ethnicity - country of origin") is None
    assert P(label="Type your full name to confirm you agree to the terms") is None
    assert P(label="First name", value="Already typed") is None
    # nobody's sentence answered with a guess
    assert P(label="Describe a time you disagreed with a manager?", tag="textarea") is None
    assert autofill.plan(
        {
            "tag": "textarea",
            "type": "textarea",
            "name": "comments",
            "id": "",
            "value": "",
            "label": "Additional information",
        },
        dict(ctx, has_letter_field=False),
    ) == ("text", "Dear team, ...")
    # --- what facts.md settles: permits, past employers, certificates, pay -
    # Wardline's form came back with all of these red. Each is answered
    # from facts.md or the posting, and nothing else.
    fx = factbase.parse_facts(factbase.strip_todos(fixtures._FIXTURE_FACTS))
    fctx = dict(
        ctx,
        job=gp,
        sections=fx,
        certs=[],
        weights=({}, 1.0),
        employers=[
            e["org"] for e in work_record.record_entries(fx) if e["section"] == "experience"
        ],
        fields=dict(fields, authorized_to_work_in="Italy"),
    )
    F = lambda **kw: autofill.plan(
        dict(
            {
                "tag": "input",
                "type": "text",
                "name": "",
                "id": "",
                "value": "",
                "label": "",
                "required": True,
            },
            **kw,
        ),
        fctx,
    )
    assert F(label="Are you a current or former Wardline Security employee?*") == ("text", "No")
    assert F(label="Have you ever worked for Northwind before?") is None, (
        "said No about a company he did work for"
    )
    assert F(label="Are you related to anyone employed at Wardline?") is None
    assert F(label="Have you or a family member ever worked for Wardline?") is None
    assert (
        autofill.plan(
            dict(
                tag="input",
                type="text",
                name="",
                id="",
                value="",
                label="Are you a current or former employee?",
            ),
            dict(fctx, job=dict(gp, company="Contoso")),
        )
        is None
    ), "said No to having worked at a company he lists under experience"
    assert F(label="Are you legally authorized to work in the United States? *") == ("text", "No")
    assert F(
        label="Will you now or in the future require an employment visa to work in the US?*"
    ) == ("text", "Yes")
    assert F(label="Are you authorized to work in Italy?", tag="select") == ("select", "Yes")
    assert F(label="Do you require sponsorship to work in Italy?") == ("text", "No")
    for _q in (
        "Are you authorized to work in the UK?",
        "Right to work in the U.K.?",
        "Are you eligible to work in the United Kingdom?",
    ):
        assert autofill.places_in(_q) == ["uk"], (_q, autofill.places_in(_q))
        assert F(label=_q) == ("text", "No"), _q
    assert F(label="Are you legally authorized to work in the United States or Italy?") is None, (
        "a mixed answer was forced to Yes or No"
    )
    for _q in (
        "Do you require sponsorship to work in the EU?",
        "Are you authorized to work in the country where this job is located?",
        "Will you require visa sponsorship?",
        "Are you legally authorized to work in the country where you live?",
    ):
        assert F(label=_q) is None, f"guessed a permit answer: {_q}"
    _tools = F(
        label="Tell us about your experience with Cribl, Onum, Observo, "
        "Darabahn, or similar tools?*",
        tag="textarea",
    )
    assert _tools and _tools[1].startswith("I haven't used Cribl, Onum, Observo or Darabahn"), (
        _tools
    )
    assert "Northwind" in _tools[1] or "Contoso" in _tools[1] or "Egypt" in _tools[1], _tools
    _py = F(label="Describe your experience with Python, Kubernetes and Terraform.", tag="textarea")
    assert (
        _py
        and _py[1].startswith("I've used Python")
        and "haven't used Kubernetes or Terraform yet" in _py[1]
    ), _py
    assert F(label="How many years of experience do you have with Python?") is None
    for _q in (
        "Do you hold any data pipeline or routing certification from Cribl, "
        "Onum, Observo, Databahn, or comparable provider? If yes, please list. *",
        "Do you hold any observability certifications from Datadog, Dynatrace, "
        "Splunk, Elastic, or comparable provider? If yes, please list. *",
    ):
        assert F(label=_q, tag="textarea") == ("text", "No"), _q
    assert F(label="Do you have any certifications?", tag="textarea") is None
    assert (
        autofill.plan(
            dict(
                tag="textarea",
                type="textarea",
                name="",
                id="",
                value="",
                label="Do you hold a Splunk certification? If yes, list.",
            ),
            dict(fctx, certs=["Splunk Core Certified User (2025)"]),
        )
        is None
    ), "denied a certification he lists"
    # Pay: the bottom of what the posting offers, as the user asked.
    assert F(label="What is your expected annual compensation? *") == ("text", "$95,000")
    assert F(label="Expected salary", type="number") == ("text", "95000")
    assert (
        autofill.plan(
            dict(tag="input", type="text", name="", id="", value="", label="Desired salary"),
            dict(fctx, job=dict(gp, description="Python.")),
        )
        is None
    ), "a salary was typed for a posting that states none"
    assert autofill.plan(
        dict(tag="input", type="text", name="", id="", value="", label="Desired salary"),
        dict(fctx, fields=dict(fctx["fields"], desired_salary="€32,000")),
    ) == ("text", "€32,000"), "his own figure did not win over the posting's"
    for _d, _want in (
        ("USD 120000-150000", (120000.0, "$", "year")),
        ("€40k–€50k", (40000.0, "€", "year")),
    ):
        assert autofill.posted_salary({"salary": _d}) == _want, (
            _d,
            autofill.posted_salary({"salary": _d}),
        )
    for _d, _want in (
        ("RAL 30.000 - 35.000 € lordi annui", (30000.0, "€", "year")),
        ("Pay: $30 - $40/hr depending on experience", (30.0, "$", "hour")),
        ("Salary: 2.000 - 2.500 € al mese", (2000.0, "€", "month")),
        ("Salary: £38,000", (38000.0, "£", "year")),
        ("We raised $25M - $40M in funding.", None),
        ("3 - 5 years of experience. 20 - 25 days PTO.", None),
        ("Revenue grew from $1,000,000 - $2,000,000 last year.", None),
        ("Our clients save $50,000 - $80,000 each year.", None),
    ):
        assert autofill.posted_salary({"description": _d}) == _want, (
            _d,
            autofill.posted_salary({"description": _d}),
        )
    # Yes and No in a dropdown by their first word, never "no" inside "not"
    assert (
        autofill.best_option(["Select...", "Yes, I am not a former employee", "No"], "No") == "No"
    )
    assert (
        autofill.best_option(
            ["Select...", "Yes - I do not need a visa", "No - I will need one"], "No"
        )
        == "No - I will need one"
    )
    assert (
        autofill.best_option(
            ["Select...", "Yes - I do not need a visa", "No - I will need one"], "Yes"
        )
        == "Yes - I do not need a visa"
    )
    assert autofill.best_option(["Select...", "Yes", "None of the above"], "No") is None, (
        "No picked an option that only starts with the letters n-o"
    )
    # A vendor's name is not a diversity question.
    assert not autofill._NEVER.search("certifications from Datadog, Dynatrace, Splunk")
    assert autofill._NEVER.search("Race/Ethnicity")

    tmp = tempfile.mkdtemp(prefix="autofill-")
    try:
        open(os.path.join(tmp, "CV_Alex.pdf"), "wb").write(b"%PDF-1.4")
        open(os.path.join(tmp, "notes.pdf"), "wb").write(b"%PDF-1.4")
        assert autofill.find_cv(tmp).endswith("CV_Alex.pdf")
        os.remove(os.path.join(tmp, "CV_Alex.pdf"))
        open(os.path.join(tmp, "alex_morgan_cv.pdf"), "wb").write(b"%PDF")
        open(os.path.join(tmp, "cover-letter.pdf"), "wb").write(b"%PDF")
        open(os.path.join(tmp, "recv_notes.pdf"), "wb").write(b"%PDF")
        assert autofill.find_cv(tmp).endswith("alex_morgan_cv.pdf"), autofill.find_cv(tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    # --- a real browser on pages shaped like the boards --------------------
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("selftest: playwright not installed, browser part skipped")
        print("selftest passed: form urls, field plans, answers, options, CV")
        return

    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            key = self.path.strip("/").split("/")[-1]
            body = "<html><body>" + FIXTURES.get(key, "<p>404</p>") + "</body></html>"
            self.send_response(200 if key in FIXTURES else 404)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(body.encode())

        def log_message(self, *a):
            pass

    srv = HTTPServer(("127.0.0.1", 0), H)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{port}/form/"
    tmp = tempfile.mkdtemp(prefix="autofill-")
    cv = os.path.join(tmp, "CV.pdf")
    open(cv, "wb").write(b"%PDF-1.4 cv")
    letter_pdf = os.path.join(tmp, "cover-letter.pdf")
    open(letter_pdf, "wb").write(b"%PDF-1.4 letter")
    ctx = dict(ctx, cv=cv, letter_pdf=letter_pdf)
    os.environ["JH_HEADLESS"] = "1"
    autofill.PROFILE_DIR = os.path.join(tmp, "profile")
    try:
        with sync_playwright() as p:
            b = autofill.launch(p)
            page = b.new_page()

            def val(sel):
                return page.eval_on_selector(
                    sel,
                    "e => e.type === 'file' ? (e.files.length ? e.files[0].name : '') : e.value",
                )

            page.goto(base + "greenhouse")
            filled, todo = autofill.fill_page(page, dict(ctx, cv_used=False))
            assert val("#first_name") == "Alex" and val("#last_name") == "Morgan"
            assert val("#email") == "a@b.c" and val("#phone") == "+39 351 000"
            assert val("#resume") == "CV.pdf", val("#resume")
            assert val("#cover_letter") == "cover-letter.pdf", val("#cover_letter")
            assert val("#question_2") == "Because A.", val("#question_2")
            assert val("#question_4") == "Company careers page"
            assert val("#question_3") == "Select...", "sponsorship was guessed"
            assert val("#gender") == "Decline", "a diversity answer was chosen for him"
            assert not page.is_checked("#consent"), "consent was given for him"
            assert val("[name=email_confirm]") == "", "a hidden field was filled"
            assert any("sponsorship" in t for t in todo), todo
            assert any("privacy" in t.lower() for t in todo), todo
            assert "3px" in page.eval_on_selector("#question_3", "e => e.style.outline")
            assert "2px" in page.eval_on_selector("#first_name", "e => e.style.outline")

            # "Thanks for applying!" above the form is not a submission
            page.set_content("<p>Thanks for applying! Fill in the form.</p>" + FIXTURES["lever"])
            autofill.fill_page(page, dict(ctx, cv_used=False))
            assert not autofill.submitted(page), "marked applied with the form still open"
            page.evaluate("() => { document.body.innerHTML = '<h1>Application submitted</h1>'; }")
            assert autofill.submitted(page)

            # Cookie banners: refused where they can be, never accepted.
            pressed = lambda: page.evaluate("() => document.body.dataset.pressed || ''")
            page.goto(base + "cookies_onetrust")
            page.wait_for_timeout(1500)
            assert pressed() == "reject", "OneTrust's Reject All was not pressed: " + pressed()
            page.goto(base + "cookies_late")
            page.wait_for_timeout(3500)
            assert pressed() == "necessary", "a late banner was not refused: " + pressed()
            assert page.evaluate("() => document.body.dataset.form || ''") == "", (
                "a Decline button on the form was pressed as if it were a cookie banner"
            )
            page.goto(base + "cookies_shadow")
            page.wait_for_timeout(1500)
            assert pressed() == "deny", "a banner inside a shadow root was not refused"
            page.goto(base + "cookies_accept_only")
            page.wait_for_timeout(2000)
            assert (
                pressed() == "" and page.evaluate("() => document.body.dataset.form || ''") == ""
            ), "cookies were accepted, or a form button pressed, on a banner with no refuse"

            page.goto(base + "greenhouse_new")
            filled, todo = autofill.fill_page(page, dict(fctx, cv_used=False))
            for _sel, _want in (("#q_emp", "No"), ("#q_auth", "No"), ("#q_visa", "Yes")):
                assert page.eval_on_selector(_sel, "e => e.dataset.chosen || ''") == _want, (
                    _sel,
                    val(_sel),
                    todo,
                )
            assert val("#q_tools").startswith("I haven't used Cribl"), val("#q_tools")
            assert val("#q_cert1") == "No" and val("#q_cert2") == "No"
            assert val("#q_comp") == "$95,000", val("#q_comp")
            assert val("#q_where") == "", "Italy was typed into a permit question"
            assert todo == ["Are you legally authorized to work in the country where you live?*"], (
                todo
            )

            # Location typeaheads: typed key by key, the city only, and the
            # suggestion in the user's country picked.
            page.goto(base + "location_typeahead")
            filled, todo = autofill.fill_page(page, dict(ctx, cv_used=False))
            assert (
                page.eval_on_selector("#loc", "e => e.dataset.chosen || ''")
                == "Northport, Westmarch, Italy"
            ), (val("#loc"), filled, todo)

            page.goto(base + "ashby")
            autofill.fill_page(page, dict(ctx, cv_used=False))
            assert val("#_systemfield_name") == "Alex Morgan"
            assert val("#_systemfield_resume") == "CV.pdf"
            assert val("#q1") == "B.", val("#q1")
            assert val("#q2") == "Northport University"
            assert val("#loc") == "Northport, Westmarch, Italy", (
                "the typeahead's own suggestion was not picked: " + val("#loc")
            )

            page.goto(base + "lever")
            autofill.fill_page(page, dict(ctx, cv_used=False))
            assert val("[name=name]") == "Alex Morgan"
            assert val("[name=org]") == "Northport University"
            assert val("[name=resume]") == "CV.pdf"
            assert val("[name=comments]") == "Dear team, ...", "Lever's box got no letter"
            assert val("[name='urls[LinkedIn]']") == "", "a LinkedIn URL was invented"
            page.close()
            b.close()

        # --- the whole run: queue, panel, thank-you page, statuses -------
        dbdir = os.path.join(tmp, "db")
        os.makedirs(dbdir)
        saved = (paths.DB_PATH, paths.OUT_DIR)
        paths.DB_PATH = os.path.join(dbdir, "jobs.db")
        paths.OUT_DIR = os.path.join(dbdir, "applications")
        import sqlite3

        con = sqlite3.connect(paths.DB_PATH)
        con.execute(
            "CREATE TABLE jobs (uid TEXT, title TEXT, company TEXT, url TEXT,"
            " status TEXT, score INT, status_at TEXT)"
        )
        jobs = [
            ("j1", "Data Analyst", "Acme", base + "greenhouse"),
            ("j2", "Analyst", "Closedco", base + "closed"),
            ("j3", "Engineer", "Boardco", base + "board"),
        ]
        for uid, t, c, u in jobs:
            con.execute("INSERT INTO jobs VALUES (?,?,?,?, 'shortlist', 1, NULL)", (uid, t, c, u))
        con.commit()
        con.close()
        rows = [dict(uid=u, title=t, company=c, url=u2) for u, t, c, u2 in jobs]
        seen = []

        def him(job, page, state):
            # What the user does at the keyboard. Acme: submits the form, and the
            # site answers with its thank-you page. Closedco: "Posting
            # closed". Boardco: clicks the board's Apply link, which opens
            # the form in a new tab, then "Not now" once it is filled.
            seen.append((job["uid"], page.url))
            ticks = sum(1 for u, _ in seen if u == job["uid"])
            if job["uid"] == "j1" and ticks == 1:
                page.evaluate(
                    "() => { document.body.innerHTML = '<h1>Thank you for applying!</h1>'; }"
                )
            elif job["uid"] == "j2" and ticks == 1:
                state["action"] = "closed"
            elif job["uid"] == "j3":
                if page.url.endswith("/board") and ticks == 1:
                    page.click("#apply")
                elif page.url.endswith("/greenhouse"):
                    page.wait_for_timeout(200)
                    filled = page.eval_on_selector("#first_name", "e => e.value")
                    seen.append(("j3-filled", filled))
                    state["action"] = "later"

        try:
            with sync_playwright() as p:
                log = autofill.run(
                    jobs=rows, fields=fields, cv=cv, playwright=p, max_seconds=90, script=him
                )
            con = sqlite3.connect(paths.DB_PATH)
            st = dict(con.execute("SELECT uid, status FROM jobs"))
            con.close()
            assert st["j1"] == "applied", (st, log)
            assert st["j2"] == "skipped", (st, log)
            assert st["j3"] == "shortlist", (st, log)
            assert ("j3", "later") in log, log
            assert ("j3-filled", "Alex") in seen, (
                "the form opened from the board's Apply link was not filled"
            )
        finally:
            paths.DB_PATH, paths.OUT_DIR = saved
    finally:
        autofill.PROFILE_DIR = saved_profile
        os.environ.pop("JH_HEADLESS", None)
        srv.shutdown()
        shutil.rmtree(tmp, ignore_errors=True)
    print(
        "selftest passed: form urls, field plans, answers, options, CV, "
        "three board shapes in a real browser, the queue run end to end"
    )
