"""Job sources: public feeds and documented board APIs."""

import os
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

from jobhunt.collect import company_boards, database, net, postings, scorer

# Keyless, free boards that need no setup. Merged with config.json's
# "sources", because config.json is the user's file and cannot be shipped - without
# this, a new board would never run for anyone who already has a config, which
# is the same bug this project has shipped five times under other names. To
# switch a board off, add it to exclude_domains; that is what jobhunt boards says
# and it is checked before anything is fetched.
# How many postings a board says it holds, when it tells us. Filled during a
# fetch and printed next to the kept count, so "20 of 95,000" is visible
# instead of just "20" - which is how a one-page fetch hid for weeks.
SOURCE_TOTALS = {}


# ---------------------------------------------------------------- sources


def fetch_remotive():
    # No limit parameter. Remotive's default is every active listing; passing
    # limit=200 was capping a feed that would otherwise return the lot.
    # Their guidance is at most ~4 fetches a day and under 2 a minute, which
    # a daily run is comfortably inside.
    data = net.http_json("https://remotive.com/api/remote-jobs")
    out = []
    for j in data.get("jobs", []):
        out.append(
            postings.make_job(
                "remotive",
                postings.pick(j, "title"),
                postings.pick(j, "company_name", "company"),
                ident=str(postings.pick(j, "id")),
                url=postings.pick(j, "url"),
                location=postings.pick(j, "candidate_required_location", "location"),
                posted_at=postings.pick(j, "publication_date", "created_at"),
                salary=postings.pick(j, "salary"),
                tags=postings.pick(j, "tags", "category"),
                description=postings.pick(j, "description"),
            )
        )
    return out


def fetch_remoteok():
    data = net.http_json("https://remoteok.com/api")
    out = []
    for j in data:
        if not isinstance(j, dict) or not j.get("position"):
            continue  # first element is a legal notice, not a job
        out.append(
            postings.make_job(
                "remoteok",
                postings.pick(j, "position", "title"),
                postings.pick(j, "company"),
                ident=str(postings.pick(j, "id", "slug")),
                url=postings.pick(j, "url", "apply_url"),
                location=postings.pick(j, "location"),
                posted_at=postings.pick(j, "date"),
                salary=" ".join(
                    str(postings.pick(j, k))
                    for k in ("salary_min", "salary_max")
                    if postings.pick(j, k)
                ),
                tags=postings.pick(j, "tags"),
                description=postings.pick(j, "description"),
            )
        )
    return out


def fetch_himalayas(pages=12):
    """Himalayas hands over 20 jobs per request, whatever `limit` says.

    Their two documents disagree on how to page: the API reference says
    `cursor` is preferred and `offset` is deprecated, their GitHub README
    says there is no cursor and documents `offset`. Rather than pick a
    winner, follow a cursor when one comes back and fall back to offset when
    it does not - a cursor-only loop against an offset API stops after one
    page and returns 20 jobs, which was the original bug.

    Stops at `totalCount` when the API reports one, and always at `pages`.
    Dedupes on `guid`, which their docs say is stable across refreshes.
    """
    rows, seen = [], set()
    cursor, offset, total = None, 0, None
    # Once a cursor has been seen, its absence means the end of the feed.
    # Having never seen one means this is the offset flavour, where there is
    # no cursor to miss and paging continues on offset alone. Without this
    # distinction the two cases are indistinguishable and one of them breaks.
    cursor_api = False
    for _ in range(max(1, int(pages))):
        url = "https://himalayas.app/jobs/api?limit=20"  # 20 is the maximum
        if cursor:
            url += "&cursor=" + urllib.parse.quote(str(cursor))
        elif offset:
            url += f"&offset={offset}"
        data = net.http_json(url)
        page = data.get("jobs", data if isinstance(data, list) else [])
        if not page:
            break
        for job in page:
            key = str(job.get("guid") or job.get("applicationLink") or "")
            if key and key in seen:
                continue
            if key:
                seen.add(key)
            rows.append(job)
        if isinstance(data, dict):
            cursor = data.get("nextCursor")
            cursor_api = cursor_api or bool(cursor)
            try:
                total = int(data.get("totalCount") or 0) or total
            except (TypeError, ValueError):
                pass
        else:
            cursor = None
        offset += len(page)
        if not cursor:
            if cursor_api:
                break  # cursor feed, and it ended
            if total and offset >= total:
                break  # offset feed, and we have it all
    if total:
        SOURCE_TOTALS["himalayas"] = total
    out = []
    for j in rows:
        out.append(
            postings.make_job(
                "himalayas",
                postings.pick(j, "title"),
                postings.pick(j, "companyName", "company_name", "company"),
                ident=str(postings.pick(j, "guid", "id", "applicationLink")),
                url=postings.pick(j, "applicationLink", "url", "link"),
                location=postings.pick(j, "locationRestrictions", "location"),
                posted_at=postings.pick(j, "pubDate", "publishedDate"),
                salary=postings.pick(j, "salary", "minSalary"),
                tags=postings.pick(j, "categories", "seniority"),
                description=postings.pick(j, "description", "excerpt"),
            )
        )
    return out


def fetch_wwr(feeds):
    out = []
    for feed in feeds:
        try:
            root = ET.fromstring(net.http_text(feed))
        except (ET.ParseError, urllib.error.URLError, OSError) as exc:
            print(f"  ! wwr feed failed ({feed}): {exc}")
            continue
        for item in root.iter("item"):
            raw_title = (item.findtext("title") or "").strip()
            company, _, title = raw_title.partition(":")
            if not title:
                company, title = "", raw_title
            out.append(
                postings.make_job(
                    "wwr",
                    title.strip(),
                    company.strip(),
                    ident=(item.findtext("link") or raw_title).strip(),
                    url=(item.findtext("link") or "").strip(),
                    location=(item.findtext("region") or "Remote").strip(),
                    posted_at=(item.findtext("pubDate") or "").strip(),
                    description=item.findtext("description") or "",
                )
            )
    return out


# Role-shaped queries for the Himalayas search endpoint. The browse feed
# returns the most recent jobs in order, so paging it is a lottery: 240 of
# ~95,000 is a quarter of one percent and a "data analyst" posting is
# essentially never in that window. Searching asks the board for the work
# instead of downloading a slice and hoping. Merged with config.json's
# "search_queries", so a new default needs no config edit.
DEFAULT_SEARCH_QUERIES = (
    "data analyst",
    "data scientist",
    "data engineer",
    "python developer",
    "machine learning engineer",
    "ai engineer",
    "backend engineer",
    "software engineer",
)


def search_queries(cfg):
    """Your search_queries first, then the defaults. Merged, not replaced."""
    out, seen = [], set()
    for query in list(cfg.get("search_queries") or []) + list(DEFAULT_SEARCH_QUERIES):
        query = str(query or "").strip()
        if query and query.lower() not in seen:
            seen.add(query.lower())
            out.append(query)
    return out


def fetch_himalayas_search(queries, pages=2):
    """Ask Himalayas for each query, a couple of pages deep.

    Geography is deliberately NOT filtered here. Passing worldwide=true
    would drop the Europe and EMEA postings the user can also take; the scoring
    rules already decide what is reachable, and they do it better.
    """
    out, seen = [], set()
    failures, last_error = 0, None
    for query in queries:
        try:
            for page in range(1, max(1, int(pages)) + 1):
                url = (
                    "https://himalayas.app/jobs/api/search?q="
                    + urllib.parse.quote(query)
                    + f"&page={page}&sort=recent"
                )
                data = net.http_json(url)
                rows = (
                    data.get("jobs")
                    if isinstance(data, dict)
                    else data
                    if isinstance(data, list)
                    else []
                ) or []
                if not rows:
                    break  # that query is exhausted
                for j in rows:
                    if not isinstance(j, dict):
                        continue
                    key = str(postings.pick(j, "guid", "id", "applicationLink") or "")
                    if key and key in seen:
                        continue
                    if key:
                        seen.add(key)
                    out.append(
                        postings.make_job(
                            "himalayas",  # REMOTE_ONLY_SOURCES keys off this
                            postings.pick(j, "title"),
                            postings.pick(j, "companyName", "company_name", "company"),
                            ident=str(postings.pick(j, "guid", "id", "applicationLink")),
                            url=postings.pick(j, "applicationLink", "url", "link"),
                            location=postings.pick(j, "locationRestrictions", "location"),
                            posted_at=postings.pick(j, "pubDate", "publishedDate"),
                            salary=postings.pick(j, "salary", "minSalary"),
                            tags=postings.pick(j, "categories", "seniority"),
                            description=postings.pick(j, "description", "excerpt"),
                        )
                    )
        except Exception as exc:
            # One bad query must not take the whole source down, but if
            # every one fails the caller needs to hear about it.
            failures += 1
            last_error = exc
    if queries and failures == len(queries) and last_error is not None:
        raise last_error
    return out


def fetch_jobicy(queries=None, pages=3):
    """Jobicy, searched rather than browsed.

    Three things were wrong here at once: the path api/v2/remote-jobs is not
    the documented one, count was 50 when both the maximum and the default
    are 100, and it only browsed. `tag` searches title and description, and
    the rate limit is 30 requests a second - far and away the most headroom
    of any board in this file, and none of it was being used.

    geo is deliberately left unfiltered: the scoring rules judge what is
    reachable, and filtering here would drop Europe-restricted postings.
    """
    out, seen = [], set()

    def collect_rows(url):
        rows = []
        cursor = None
        for _ in range(max(1, int(pages))):
            full = url + (f"&cursor={urllib.parse.quote(str(cursor))}" if cursor else "")
            data = net.http_json(full)
            page = (
                data.get("jobs")
                if isinstance(data, dict)
                else data
                if isinstance(data, list)
                else []
            ) or []
            if not page:
                break
            rows.extend(page)
            cursor = data.get("nextCursor") if isinstance(data, dict) else None
            if not cursor:
                break
        return rows

    base = "https://jobicy.com/api/jobs?count=100"  # 100 is the maximum
    requests = [base]  # a browse pass first,
    for query in queries or []:  # then each keyword
        requests.append(base + "&tag=" + urllib.parse.quote(str(query)))

    failures, last_error = 0, None
    for url in requests:
        try:
            rows = collect_rows(url)
        except Exception as exc:
            failures += 1
            last_error = exc
            continue
        for j in rows:
            if not isinstance(j, dict):
                continue
            key = str(postings.pick(j, "id", "url") or "")
            if key and key in seen:
                continue
            if key:
                seen.add(key)
            out.append(
                postings.make_job(
                    "jobicy",
                    postings.pick(j, "jobTitle", "title"),
                    postings.pick(j, "companyName", "company"),
                    ident=str(postings.pick(j, "id", "url")),
                    url=postings.pick(j, "url", "jobUrl"),
                    location=postings.pick(j, "jobGeo", "jobLocation", "location"),
                    posted_at=postings.pick(j, "pubDate", "date"),
                    salary=postings.as_text(postings.pick(j, "annualSalaryMin", "salary")),
                    tags=postings.as_text(postings.pick(j, "jobIndustry", "jobType", "jobLevel")),
                    description=postings.pick(j, "jobExcerpt", "jobDescription", "description"),
                )
            )
    if requests and failures == len(requests) and last_error is not None:
        raise last_error
    return out


def fetch_workable(token):
    """Keyless. Workable returns 429 after short bursts and the block can
    last a day, so it gets a small share of each fetch (see BOARD_SHARE)."""
    data = net.http_json(f"https://apply.workable.com/api/v1/widget/accounts/{token}?details=true")
    rows = (
        data.get("jobs") if isinstance(data, dict) else data if isinstance(data, list) else []
    ) or []
    out = []
    for j in rows:
        if not isinstance(j, dict):
            continue
        loc = j.get("location")
        if isinstance(loc, dict):
            loc = ", ".join(str(loc.get(k)) for k in ("city", "country") if loc.get(k))
        out.append(
            postings.make_job(
                f"workable:{token}",
                postings.pick(j, "title", "shortcode"),
                postings.pick(j, "company", "account_name") or token,
                ident=str(postings.pick(j, "id", "shortcode", "url")),
                url=postings.pick(j, "url", "application_url", "shortlink"),
                location=postings.as_text(loc) or postings.pick(j, "country", "city"),
                posted_at=postings.pick(j, "published_on", "created_at"),
                tags=postings.as_text(postings.pick(j, "department", "employment_type")),
                description=postings.pick(j, "description", "requirements", "benefits"),
            )
        )
    return out


def fetch_smartrecruiters(token, pages=2):
    """Keyless, 100 postings a page. An unknown company returns an empty
    list with HTTP 200 - identical to a real company with nothing open - so
    a dead slug cannot be told apart from a quiet one. Treated as quiet."""
    out = []
    for page in range(int(max(1, pages))):
        data = net.http_json(
            f"https://api.smartrecruiters.com/v1/companies/{token}/postings"
            f"?limit=100&offset={page * 100}"
        )
        rows = (
            data.get("content")
            if isinstance(data, dict)
            else data
            if isinstance(data, list)
            else []
        ) or []
        if not rows:
            break
        for j in rows:
            if not isinstance(j, dict):
                continue
            loc = j.get("location") or {}
            where = ", ".join(str(loc.get(k)) for k in ("city", "region", "country") if loc.get(k))
            if loc.get("remote"):
                where = (where + " remote").strip()
            out.append(
                postings.make_job(
                    f"smartrecruiters:{token}",
                    postings.pick(j, "name", "title"),
                    (j.get("company") or {}).get("name") or token,
                    ident=str(postings.pick(j, "id", "uuid", "ref")),
                    url=postings.pick(j, "applyUrl", "ref", "postingUrl"),
                    location=where,
                    posted_at=postings.pick(j, "releasedDate", "createdOn"),
                    tags=postings.as_text((j.get("function") or {}).get("label")),
                    # The posting list carries no description; fetching one costs
                    # a request per job, which is not worth it at this volume.
                    description=postings.as_text(postings.pick(j, "jobAd", "typeOfEmployment")),
                )
            )
    return out


def fetch_recruitee(token):
    """Keyless, descriptions included in the list response."""
    data = net.http_json(f"https://{token}.recruitee.com/api/offers/")
    rows = (
        data.get("offers") if isinstance(data, dict) else data if isinstance(data, list) else []
    ) or []
    out = []
    for j in rows:
        if not isinstance(j, dict):
            continue
        where = ", ".join(str(j.get(k)) for k in ("city", "country") if j.get(k))
        if j.get("remote"):
            where = (where + " remote").strip()
        out.append(
            postings.make_job(
                f"recruitee:{token}",
                postings.pick(j, "title", "position"),
                postings.pick(j, "company_name") or token,
                ident=str(postings.pick(j, "id", "slug")),
                url=postings.pick(j, "careers_url", "careers_apply_url", "url"),
                location=where or postings.pick(j, "location"),
                posted_at=postings.pick(j, "published_at", "created_at"),
                tags=postings.as_text(postings.pick(j, "department", "employment_type_code")),
                description=postings.pick(j, "description", "requirements"),
            )
        )
    return out


def fetch_greenhouse(token):
    data = net.http_json(f"https://boards-api.greenhouse.io/v1/boards/{token}/jobs?content=true")
    out = []
    for j in data.get("jobs", []):
        out.append(
            postings.make_job(
                f"greenhouse:{token}",
                postings.pick(j, "title"),
                token,
                ident=str(postings.pick(j, "id")),
                url=postings.pick(j, "absolute_url"),
                location=(j.get("location") or {}).get("name", ""),
                posted_at=postings.pick(j, "updated_at", "first_published"),
                description=postings.pick(j, "content"),
            )
        )
    return out


LEVER_HOSTS = ("api.lever.co", "api.eu.lever.co")


def fetch_lever(token):
    """Lever serves EU-hosted companies from api.eu.lever.co, and a company
    on one host 404s on the other. Try both before giving up - otherwise
    every European Lever board looks like a dead token."""
    data, last = None, None
    for host in LEVER_HOSTS:
        try:
            data = net.http_json(f"https://{host}/v0/postings/{token}?mode=json")
            if data:
                break
        except Exception as exc:
            last = exc
    if data is None:
        if last:
            raise last
        return []
    out = []
    for j in data:
        cats = j.get("categories") or {}
        out.append(
            postings.make_job(
                f"lever:{token}",
                postings.pick(j, "text", "title"),
                token,
                ident=str(postings.pick(j, "id")),
                url=postings.pick(j, "hostedUrl", "applyUrl"),
                location=cats.get("location", ""),
                posted_at=str(postings.pick(j, "createdAt")),
                tags=cats.get("team", ""),
                description=postings.pick(j, "descriptionPlain", "description"),
            )
        )
    return out


def fetch_ashby(token):
    data = net.http_json(f"https://api.ashbyhq.com/posting-api/job-board/{token}")
    out = []
    for j in data.get("jobs", []):
        out.append(
            postings.make_job(
                f"ashby:{token}",
                postings.pick(j, "title"),
                token,
                ident=str(postings.pick(j, "id")),
                url=postings.pick(j, "jobUrl", "applyUrl"),
                location=postings.pick(j, "location"),
                posted_at=postings.pick(j, "publishedAt"),
                tags=postings.pick(j, "department", "team"),
                description=postings.pick(j, "descriptionPlain", "description"),
            )
        )
    return out


def fetch_arbeitnow(pages=2):
    """Free, no key. European coverage including Italy.

    Field names are read defensively via pick() because this feed's exact
    shape is the one I could not verify before shipping — run
    `jobhunt probe` arbeitnow` if it returns nothing.
    """
    out = []
    for page in range(1, max(1, int(pages)) + 1):
        data = net.http_json(f"https://www.arbeitnow.com/api/job-board-api?page={page}")
        rows = data.get("data") if isinstance(data, dict) else data
        if not rows:
            break
        for j in rows:
            if not isinstance(j, dict):
                continue
            remote = j.get("remote")
            loc = postings.pick(j, "location", "city")
            tags = postings.as_text(postings.pick(j, "tags", "job_types", "categories"))
            if remote is True:
                tags = (tags + ", remote").strip(", ")
            out.append(
                postings.make_job(
                    "arbeitnow",
                    postings.pick(j, "title", "position", "name"),
                    postings.pick(j, "company_name", "company", "companyName"),
                    ident=str(postings.pick(j, "slug", "id", "url")),
                    url=postings.pick(j, "url", "apply_url", "link"),
                    location=loc,
                    posted_at=str(postings.pick(j, "created_at", "created", "date")),
                    tags=tags,
                    description=postings.pick(j, "description", "excerpt"),
                )
            )
    return out


def fetch_jooble(conf):
    """Free: 100 requests/day per key, no card. Register on the Jooble site for
    YOUR country (it.jooble.org for Italy) — the key is country-specific and a
    key from the wrong domain silently returns the wrong country's jobs."""
    key = conf.get("api_key") or os.environ.get("JOOBLE_API_KEY", "")
    if not key:
        raise RuntimeError(
            "no api_key — register free at it.jooble.org/api/about (no card), "
            'then put the emailed key in config.json under "jooble"'
        )
    host = conf.get("host", "it.jooble.org")
    location = conf.get("location", "Northport")
    radius = conf.get("radius_km", 40)
    pages = max(1, int(conf.get("pages", 1)))
    per_page = int(conf.get("results_per_page", 50))
    all_queries = conf.get("queries") or [""]
    # Only a window of the list runs on any one fetch; the next fetch takes the
    # next window. Over a week the whole vocabulary gets asked, at the same
    # price per day. conf["_offset"] is set by the caller from the database.
    queries = database.rotate(
        all_queries, conf.get("_offset", 0), conf.get("queries_per_fetch", len(all_queries))
    )
    conf["_asked"] = list(queries)

    out, seen, used = [], set(), 0
    for what in queries:
        for page in range(1, pages + 1):
            body = {
                "keywords": what,
                "location": location,
                "radius": str(radius),
                "page": str(page),
                "ResultOnPage": str(per_page),
            }
            data = net.http_post_json(f"https://{host}/api/{key}", body)
            used += 1
            conf["_requests"] = used  # read back by the caller to bill it
            rows = data.get("jobs") or []
            if not rows:
                break
            for j in rows:
                ident = str(postings.pick(j, "id", "link"))
                if ident in seen:
                    continue
                seen.add(ident)
                out.append(
                    postings.make_job(
                        "jooble",
                        postings.pick(j, "title"),
                        postings.pick(j, "company"),
                        ident=ident,
                        url=postings.pick(j, "link"),
                        location=postings.pick(j, "location"),
                        posted_at=str(postings.pick(j, "updated")),
                        salary=postings.pick(j, "salary"),
                        tags=", ".join(
                            filter(
                                None,
                                [
                                    str(postings.pick(j, "type", default="")),
                                    str(postings.pick(j, "source", default="")),
                                ],
                            )
                        ),
                        description=postings.pick(j, "snippet", "description"),
                    )
                )
    return out


def fetch_adzuna(conf):
    """NOT free: registration gives 25 test calls, then it is a paid monthly
    plan. Left in because the trial calls are enough to judge whether its Italy
    coverage is worth paying for. Country 'it' covers Italy."""
    app_id = conf.get("app_id") or os.environ.get("ADZUNA_APP_ID", "")
    app_key = conf.get("app_key") or os.environ.get("ADZUNA_APP_KEY", "")
    if not app_id or not app_key:
        raise RuntimeError(
            "no app_id/app_key — adzuna is a paid API (25 trial calls, then a "
            'monthly fee). Add keys under "adzuna" only if you decide to use it'
        )
    country = conf.get("country", "it")
    where = conf.get("where", "")
    radius = conf.get("distance_km", 40)
    per_page = min(int(conf.get("results_per_page", 50)), 50)
    pages = max(1, int(conf.get("pages", 2)))
    queries = conf.get("queries") or [""]

    out = []
    for what in queries:
        for page in range(1, pages + 1):
            params = {
                "app_id": app_id,
                "app_key": app_key,
                "results_per_page": per_page,
                "content-type": "application/json",
            }
            if what:
                params["what"] = what
            if where:
                params["where"] = where
                params["distance"] = radius
            url = (
                f"https://api.adzuna.com/v1/api/jobs/{country}/search/{page}?"
                + urllib.parse.urlencode(params)
            )
            data = net.http_json(url)
            rows = data.get("results", [])
            if not rows:
                break
            for j in rows:
                loc = j.get("location") or {}
                comp = j.get("company") or {}
                cat = j.get("category") or {}
                sal = [
                    str(int(j[k]))
                    for k in ("salary_min", "salary_max")
                    if isinstance(j.get(k), (int, float))
                ]
                out.append(
                    postings.make_job(
                        f"adzuna:{country}",
                        postings.pick(j, "title"),
                        comp.get("display_name", ""),
                        ident=str(postings.pick(j, "id")),
                        url=postings.pick(j, "redirect_url"),
                        location=loc.get("display_name", "") or ", ".join(loc.get("area", [])),
                        posted_at=postings.pick(j, "created"),
                        salary="-".join(sal),
                        tags=", ".join(
                            filter(
                                None,
                                [
                                    cat.get("label", ""),
                                    postings.pick(j, "contract_time"),
                                    postings.pick(j, "contract_type"),
                                ],
                            )
                        ),
                        description=postings.pick(j, "description"),
                    )
                )
    return out


def active_sources(cfg):
    """Config sources plus the keyless defaults, in config order first."""
    out, seen = [], set()
    for name in list(cfg.get("sources") or []) + list(scorer.DEFAULT_SOURCES):
        name = str(name or "").strip().lower()
        if name and name not in seen:
            seen.add(name)
            out.append(name)
    return out


company_boards.BOARD_FETCHERS.update(
    {
        "greenhouse_boards": fetch_greenhouse,
        "lever_boards": fetch_lever,
        "ashby_boards": fetch_ashby,
        "workable_boards": fetch_workable,
        "smartrecruiters_boards": fetch_smartrecruiters,
        "recruitee_boards": fetch_recruitee,
    }
)
