"""Planning and running one collection pass."""

import threading

from jobhunt.collect import company_boards, job_sources, scorer
from jobhunt.models import Config, Job

_KEY_KIND = {v: k for k, v in company_boards._KIND_KEY.items()}


def build_plan(cfg):
    """Which feeds will be called, in order, and with what arguments.

    Separated from collect() so it can be inspected without making a single
    request. Without that, "is the search actually wired in?" can only be
    answered by reading the source, and a deleted line passes every test.
    """
    sources = job_sources.active_sources(cfg)
    # A blocked board is not even asked. Filtering its rows afterwards still
    # spends the request and the time, and for a paywalled board every one of
    # those rows is unusable.
    skipped = [s for s in sources if scorer.source_excluded(s, cfg)]
    if skipped:
        print(
            "  skipping "
            + ", ".join(sorted(skipped))
            + " (blocked in exclude_domains; add to allow_domains to undo)"
        )
        sources = [s for s in sources if s not in skipped]
    plan = []
    if "remotive" in sources:
        plan.append(("remotive", job_sources.fetch_remotive, ()))
    if "remoteok" in sources:
        plan.append(("remoteok", job_sources.fetch_remoteok, ()))
    if "himalayas" in sources:
        plan.append(("himalayas", job_sources.fetch_himalayas, ()))
        # ...and ask it directly for the roles the user actually wants, which the
        # recent-jobs feed will almost never happen to contain.
        plan.append(
            (
                "himalayas-search",
                job_sources.fetch_himalayas_search,
                (job_sources.search_queries(cfg),),
            )
        )
    if "jobicy" in sources:
        plan.append(("jobicy", job_sources.fetch_jobicy, (job_sources.search_queries(cfg),)))
    if "wwr" in sources and cfg.get("wwr_feeds"):
        plan.append(("weworkremotely", job_sources.fetch_wwr, (cfg["wwr_feeds"],)))
    if "arbeitnow" in sources:
        plan.append(("arbeitnow", job_sources.fetch_arbeitnow, (cfg.get("arbeitnow_pages", 2),)))
    if "jooble" in sources:
        plan.append(("jooble", job_sources.fetch_jooble, (cfg.get("jooble", {}),)))
    # Adzuna stays OFF unless it is named in "sources", even though
    # config.json holds a key, four queries, Italy and a radius. Registration
    # gives 25 calls and then it is a paid monthly plan, and that config
    # spends 8 calls a fetch - three launches and the trial is gone, with the
    # next one wanting a card. The budget on this project is zero, not cents,
    # so having credentials is NOT consent to spend them. Listing "adzuna"
    # in sources is.
    if "adzuna" in sources:
        plan.append(("adzuna", job_sources.fetch_adzuna, (cfg.get("adzuna", {}),)))
    # Company boards: a rotating slice, not all of them. There are 15,647 in
    # the bundled list and polling every one on every fetch is not a thing
    # that can happen. select_boards puts the ones that have actually
    # produced scoring jobs first.
    for kind, token in company_boards.select_boards(cfg):
        plan.append(
            (
                f"{kind}/{token}",
                company_boards.BOARD_FETCHERS[company_boards._KIND_KEY[kind]],
                (token,),
            )
        )
    return plan


# How many requests may be open at once to each site during a fetch. The
# fetch used to make every request one after another - about 120 of them,
# each up to 25 seconds when a server hangs - so start.bat sat for minutes
# waiting on single slow boards. Different sites now run side by side, and
# each site gets only a few connections: Workable blocks for a day after a
# burst, so it stays at one. A feed (Himalayas, Jobicy...) pages through
# itself in order, so it is one task and one connection.
SITE_LIMITS = {
    "greenhouse": 4,
    "lever": 4,
    "ashby": 4,
    "recruitee": 4,
    "smartrecruiters": 2,
    "workable": 1,
}


FETCH_WORKERS = 12  # open sockets in total, across every site


def plan_site(name):
    """The site a plan entry talks to: "greenhouse/acme" -> "greenhouse"."""
    site = str(name).split("/", 1)[0]
    # The search and the recent-jobs feed are two entries on one server.
    return {"himalayas-search": "himalayas"}.get(site, site)


def run_plan(plan, report=print, limits=None, workers=None):
    """Run (name, fn, args) entries in parallel, politely, per site.

    Returns {name: list of jobs | Exception}. One worker pool per site, so a
    queue of Workable boards waits for Workable and never holds up anyone
    else; a global cap keeps the total number of sockets small.
    """
    import queue as _queue

    limits = SITE_LIMITS if limits is None else limits
    gate = threading.BoundedSemaphore(workers or FETCH_WORKERS)
    lock = threading.Lock()
    results = {}
    by_site = {}
    for entry in plan:
        by_site.setdefault(plan_site(entry[0]), []).append(entry)

    def worker(q):
        while True:
            try:
                name, fn, args = q.get_nowait()
            except _queue.Empty:
                return
            try:
                with gate:
                    got = fn(*args)
                line = f"  {name}: {len(got)}"
            except Exception as exc:  # one dead feed must not kill the run
                got, line = exc, f"  ! {name} failed: {exc}"
            with lock:
                results[name] = got
                report(line)

    threads = []
    for site, entries in by_site.items():
        q = _queue.Queue()
        for entry in entries:
            q.put(entry)
        for _ in range(max(1, min(int(limits.get(site, 1)), len(entries)))):
            t = threading.Thread(target=worker, args=(q,), daemon=True)
            t.start()
            threads.append(t)
    # Joined in short steps, not with a bare join(): on Windows a plain
    # join() can sit through Ctrl+C, and start.bat relies on Ctrl+C to stop
    # early and open the dashboard.
    for t in threads:
        while t.is_alive():
            t.join(0.2)
    return results


def collect(cfg: Config, plan=None) -> list[Job]:
    plan = build_plan(cfg) if plan is None else plan
    results = run_plan(plan, report=lambda line: print(line, flush=True))
    jobs = []
    # Kept in plan order, not finishing order, so which copy of a duplicate
    # posting is stored first does not depend on which server answered first.
    for name, _fn, _args in plan:
        got = results.get(name)
        if isinstance(got, list):
            jobs.extend(got)
    return jobs
