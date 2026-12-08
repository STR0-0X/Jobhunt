# jobhunt

[![tests](https://github.com/STR0-0X/jobhunt/actions/workflows/ci.yml/badge.svg)](https://github.com/STR0-0X/jobhunt/actions/workflows/ci.yml)

A job-search pipeline that runs on your own machine. It collects postings
from public job feeds and company boards, ranks them against your skills,
composes a cover letter and screening answers for each job you pick, checks
every sentence against your own record, and fills the application form in
your own browser through a small extension. **You** click Submit.

![The dashboard, showing sample postings](docs/dashboard.png)
<sub>The dashboard, rendered from invented sample postings.</sub>

```mermaid
flowchart LR
    A[Job feeds and<br/>company boards] --> B[collect<br/>score, de-duplicate,<br/>filter by location]
    B --> C[(SQLite)]
    C --> D[Dashboard<br/>you save jobs]
    D --> E[letters<br/>compose letter<br/>and answers]
    F[facts.md<br/>your record] --> E
    E --> G[fact check<br/>every sentence]
    G --> H[apply<br/>submit queue]
    H --> X[browser extension<br/>fills the form]
    X --> I[You review<br/>and submit]
```

## Highlights

- **No invented claims.** Everything written in your name comes from one
  file, `facts.md`. A final pass reads every sentence of the finished letter
  and removes any claim the file doesn't support: tools, numbers, employers,
  degrees, start dates, salary, work permits.
- **Composed, not generated.** The letter is built from your own record and
  the posting's duties, choosing experience from the job's field. A language
  model is optional and only used for screening questions the composer
  can't answer. Its output goes through the same check.
- **Tested by attack.** Besides unit tests, a fuzzer (`tools/stress.py`)
  plays a misbehaving model that plants lies in hundreds of phrasings. CI
  fails if one reaches a letter.
- **Your browser, your hands.** Forms are filled by an extension in the
  Chrome or Brave you already use, with your own sign-ins, only after you
  click *Fill this page*. It never clicks Submit and never accepts consent
  boxes. No automation tool drives the browser.
- **Honest automation.** It uses public feeds and documented board APIs,
  and leaves out by default the boards that send applicants to paid sign-ups.
- **Small footprint.** Everything runs on Python's standard library. The
  extension is plain JavaScript with no build step. Playwright is only used
  by the tests.

## Quick start

```bash
git clone https://github.com/STR0-0X/jobhunt
cd jobhunt
pip install -e .
cp config.example.json config.json  # where you can work, what to score
cp facts.example.md facts.md        # your record: the only source of claims
jobhunt start                       # collect jobs and open the dashboard
```

Then save the jobs you want in the dashboard, and:

```bash
jobhunt draft --shortlist   # letters and answers for every saved job
jobhunt queue               # the submit queue, one job at a time
```

`jobhunt --help` lists every command. On Windows, `scripts/windows/` has
double-click launchers for the same three steps.

### The form-filling extension

Load it once:

1. Open `chrome://extensions` (or `brave://extensions`) and turn on
   **Developer mode**.
2. Click **Load unpacked** and choose the folder `jobhunt extension` prints
   (`src/jobhunt/apply/extension` in this repository).

Then, with `jobhunt queue` running:

1. Click **Open application form** on the queue page. The form opens in a
   new tab with a small panel in the corner.
2. Click **Fill this page**. Fields are filled from `facts.md`, the drafted
   letter and the posting; your CV and letter are attached. Green outlines
   are filled, red ones are yours.
3. Check the form and click the site's Submit yourself. When the site's
   thank-you page appears, the job is marked applied and the next job's
   form opens in the same tab.

It handles plain forms, React lists that search as you type (Greenhouse),
lists a site builds itself (HiBob), "Add" sections, upload windows, forms
embedded in another page, and Apply buttons that open a new tab. It only
talks to the queue server on your own machine (`127.0.0.1`), and the server
only answers the extension, not web pages.

## Project layout

```
src/jobhunt/
  collect/     sources, scoring, location rules, storage, dashboard
  letters/     facts.md, posting reader, composer, fact check, rendering
  apply/       submit queue, field rules (autofill), the extension's server
               (bridge) and the extension itself (apply/extension/)
  cli.py       the `jobhunt` command
tests/         pytest suite (unit, whole-letter, browser, extension, fuzz)
tools/         stress.py, the adversarial fuzzer
docs/          ARCHITECTURE.md
```

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for how the layers fit
together and why.

## Development

```bash
pip install -e ".[dev]"
python -m playwright install chromium   # for the browser and extension tests
pytest
ruff check src tests
python tools/stress.py 2000             # longer fuzz run, on your own facts.md
```

CI runs the linter and the full test suite on every push, including the
extension loaded into a real Chromium and worked through local copies of
Greenhouse, HiBob, Lever, Ashby and Workable forms, and a 60-letter fuzz
slice.

## Configuration

| file | what it is |
|---|---|
| `facts.md` | your record: experience, skills, education, projects and the answers forms ask for. Lines containing TODO are ignored. |
| `config.json` | where you can work, the words a job is scored on, sources and keys |

Both stay on your machine and are ignored by git, along with `jobs.db` and
`applications/`.

## Limits

- The "I already live nearby" sentence uses a fixed list of home-area place
  names (`_LOCAL_PLACES` in `letters/letter_body.py`).
- Postings are understood in English, Italian and German.
- Forms are filled well on Greenhouse, HiBob, Ashby, Lever and Workable.
  Other forms are filled as far as their labels allow.
- Questions only you can answer (the evidence for a claim, agreements,
  optional demographics) are left outlined in red.

## License

[PolyForm Noncommercial 1.0.0](LICENSE). Free for personal and other
noncommercial use. Commercial use needs a separate license from the author.
This is a source-available license, not an OSI open-source one.

`src/jobhunt/collect/data/boards.csv` is from
[storesignalhq/ats-job-boards](https://github.com/storesignalhq/ats-job-boards)
(snapshot of 16 November 2026), licensed
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), and is not covered
by this project's license.
