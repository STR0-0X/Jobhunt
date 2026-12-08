# Architecture

jobhunt is three layers joined by a SQLite database and a folder of drafts.
Each layer can run on its own, and each is tested on its own.

```mermaid
flowchart TB
    subgraph collect [jobhunt.collect]
        S[job_sources<br/>feeds and board APIs] --> P[pipeline<br/>plan and run a pass]
        CB[company_boards<br/>discovery and rotation] --> P
        P --> SC[scorer<br/>term_match, geography]
        SC --> DB[(database)]
        L[liveness<br/>expired postings] --> DB
        DB --> D[dashboard]
    end
    subgraph letters [jobhunt.letters]
        F[factbase<br/>facts.md] --> C[composer<br/>advert, work_record]
        C --> SA[screening<br/>answers]
        C --> FC[factcheck<br/>every sentence]
        SA --> FC
        FC --> R[rendering<br/>letter, PDF, CV]
    end
    subgraph apply [jobhunt.apply]
        Q[submit_queue<br/>local server]
        B[bridge<br/>answers the extension]
        A[autofill<br/>field rules]
        Q --> B
        A --> B
    end
    X[browser extension<br/>in your Chrome / Brave]
    D -- saved jobs --> C
    R -- applications/ --> Q
    B <-- fields / answers --> X
```

## Layers

### `jobhunt.collect`: finding jobs

| module | responsibility |
|---|---|
| `job_sources` | one fetcher per source: Remotive, Himalayas, Jobicy, Arbeitnow, Jooble (free key), and the Greenhouse, Lever, Ashby, Workable, SmartRecruiters and Recruitee board APIs. Fetchers for RemoteOK and We Work Remotely exist but are off by default: their listings send applicants to paid sign-ups. |
| `company_boards` | finds company boards in links already collected, seeds from a list of ~15,000 known boards ([credit](#credits)), rotates through them so no pass is too long |
| `pipeline` | plans a pass (which sources, how many boards per host) and runs it with a bounded thread pool |
| `term_match` | whole-word, negation-aware matching; short terms ("ai" is Italian for "to the") need supporting evidence |
| `geography` | remote vs local, and who a posting is open to: the location field, the title ("Remote in the U.S.") and eligibility statements in the text |
| `scorer` | relevance from the user's terms, then bonuses and penalties; irrelevant jobs never qualify on location alone |
| `database` | schema, migrations, de-duplication across boards, upserts that keep the longest description |
| `liveness` | detects expired postings from HTTP status and page text, re-checks saved jobs in the background |
| `cooldowns` | per-company waiting periods after an application |
| `dashboard` | local web UI; token-protected when served to a phone or through a tunnel |
| `commands` | the collector's command-line verbs |

### `jobhunt.letters`: writing applications

| module | responsibility |
|---|---|
| `factbase` | parses `facts.md`; a line containing TODO never reaches any output |
| `advert` | splits a posting into duties, requirements and extras (English, Italian, German headings), turns duties into clauses |
| `work_record` | the user's entries and bullets, weighted against the posting with IDF from the collected corpus |
| `composer` | builds the letter: the matching experience for the job's field, the duties it speaks to, the user's own lines reworded the way a person says them |
| `screening` | answers to screening questions, including "experience with X?" from the tools the record shows |
| `factcheck` | the final gate: each sentence is read again as the finished text and removed if it claims something the record doesn't support |
| `vocabulary`, `prose`, `fit_paragraph`, `letter_body`, `evidence_lines`, `phrasing` | stems and synonyms, sentence cleaning, the guards each paragraph type needs, banned phrases |
| `llm`, `prompts` | optional model backends (Ollama, Anthropic, OpenAI-compatible) for questions the composer can't answer |
| `rendering` | writes each job's folder: letter in Markdown, HTML and PDF, answers, a Europass CV |
| `quality` | whole-letter runs over fixed postings and recorded real-letter regressions |

### `jobhunt.apply`: applying

| module | responsibility |
|---|---|
| `submit_queue` | a local server: the page that serves saved jobs one at a time with copy buttons and status actions, and the `/api/` routes the extension calls |
| `autofill` | the field rules: from a field's label, type and options, what `facts.md`, the drafted letter and the posting settle, and what is left to the user |
| `bridge` | answers the extension: the queue, a plan for every field of a form (with the user's standing answers, "Add" sections, uploads, start dates and salary), the CV and letter files, and status changes. Only requests from an extension origin are answered. |
| `extension/` | a Manifest V3 extension. `background.js` knows which tab belongs to which job and moves on to the next job; `content.js` reads the form, fills it when the user clicks *Fill this page*, notices the site's thank-you page, and keeps its panel alive on pages that rebuild themselves. It never submits. |

## Decisions

**One source of claims.** Everything said about the user comes from
`facts.md`. The composer only rewords the user's own lines ("Assisted in" →
"helped with", never upgraded), and the fact check runs on the finished text
whatever route a sentence took. A model's answer is held to the same rule.

**Composed letters over generated ones.** Early versions asked a model for
the whole letter. The failures were consistent: invented outcomes, flattery,
"the city offers a vibrant tech community". A deterministic composer seeded
per job reads naturally, varies between jobs, and can be tested exactly.

**Field gating.** A security posting should not be answered with sensor
data analysis just because both mention Python. Each posting and each line
of the record is classified by field (security, IT, data, ML, embedded, ...)
and evidence must come from the posting's field or a neighbouring one.

**Location from three places.** Boards often say only "Remote". The real
restriction is in the title or a sentence near the end of the advert. All
three are read, and statements about benefits or pay ("US only medical
coverage") are told apart from statements about hiring.

**An extension, not an automated browser.** Filling forms from a
Playwright-driven browser worked, but sites behind bot protection refused
it, and it meant a separate browser without the user's sign-ins. The
extension runs in the user's own browser and only acts on a click, so the
site sees an ordinary visitor filling in its form. The intelligence stays in
Python: the extension sends the fields it found and gets back what to do
with each, so the same rules serve every form and are tested without a
browser.

**Questions are not profile boxes.** A keyword rule that answers "School"
must not answer "How did you perform in mathematics at high school?". On a
question, only answers about that question are kept: drafted answers, the
permit, salary and tool rules, and the user's standing answers.

**Shared state through modules.** Settings such as `paths.DB_PATH` and the
model hook `llm.call_model` are module attributes, referenced as
`module.name`, so a test can replace one in a single place.

## Testing

- **Unit and behaviour tests** in `tests/`, one module per layer. Many pin a
  defect that once reached a real letter; the comments say which.
- **Whole-letter checks** (`letters.quality`) draft letters for fixed
  postings under eleven simulated model behaviours and check the finished
  text, not the pieces.
- **Browser tests** run the field rules against local copies of Greenhouse,
  Lever, Ashby and Workable forms, including typeahead dropdowns and cookie
  banners.
- **Extension test** loads the real extension into Chromium and works a
  queue of eleven jobs from the queue page: nothing typed before *Fill*,
  a panel the page throws out coming back, React and self-built lists,
  "Add" sections, upload windows, iframes, Apply buttons that open a new
  tab, the thank-you page after a navigation, and a look-alike page that
  must not be able to open jobs.
- **Adversarial fuzzing**: `tools/stress.py` plays a model that plants
  lies in hundreds of phrasings; a lie that survives into a letter fails.
- **Mutation testing during development**: each guard was checked by
  breaking it on purpose and confirming a test failed.

## Adding a source

Write a fetcher in `collect/job_sources.py` that returns jobs built with
`postings.make_job(...)`, add it to the plan in `pipeline.build_plan` under a
source name, list that name in `sources` in `config.json`, and add its host
to `scorer.SOURCE_DOMAINS` so it can be switched off with `exclude_domains`. Scoring,
de-duplication, location rules and expiry checks then apply to it unchanged.

## Credits

`src/jobhunt/collect/data/boards.csv` is a snapshot (16 November 2026) of
[storesignalhq/ats-job-boards](https://github.com/storesignalhq/ats-job-boards),
licensed [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). It is not
covered by this project's license.
