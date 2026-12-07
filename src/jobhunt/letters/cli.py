"""Command line for drafting."""

import argparse
import json
import os
import shutil
import sys
import time

from jobhunt import paths
from jobhunt.letters import diagnostics, drafting, evidence_lines, factbase, llm, quality, rendering

# Volume, every run. stress.py writes letters with lies planted in them -
# tools the user never used, numbers, degrees, permits, wrong employers, a
# hundred and more phrasings each - and fails any letter a planted lie
# survives into. Twelve random real letters had fifteen faults; the
# cases already seen are not enough. This is a small slice of it (12
# letters from each of five phrasing banks); `python tools/stress.py 5000`
# runs the full thing.


# ---------------------------------------------------------------- main


def cmd_archive(dry_run=False):
    """Move the folders of jobs you have already applied to into sent/.

    You were clearing applications/ between runs so you could find a specific
    PDF without searching the whole archive. Deleting works, but it throws
    away the letter you sent - which is the thing you want when someone
    replies three weeks later and asks about it.

    This leaves applications/ holding only the current stack and files
    everything you have sent under applications/sent/YYYY-MM/, so the folder
    stays short and nothing is lost. Only jobs marked applied are moved.
    """
    conn = drafting.db()
    rows = conn.execute(
        "SELECT uid, title, company, last_seen, first_seen FROM jobs WHERE status = 'applied'"
    ).fetchall()
    conn.close()
    if not rows:
        print("Nothing marked applied yet, so there is nothing to file away.")
        print("Mark jobs applied in the submit queue (submit.bat) first.")
        return

    moved = missing = clash = 0
    for r in rows:
        folder = os.path.join(paths.OUT_DIR, evidence_lines.slugify(f"{r['company']}-{r['title']}"))
        if not os.path.isdir(folder):
            missing += 1  # already filed, or cleared by hand
            continue
        # Grouped by month, so a year of applications is twelve folders
        # rather than three hundred.
        stamp = (r["first_seen"] or "")[:7] or time.strftime("%Y-%m")
        dest_dir = os.path.join(paths.OUT_DIR, "sent", stamp)
        os.makedirs(dest_dir, exist_ok=True)
        dest = os.path.join(dest_dir, os.path.basename(folder))
        if os.path.exists(dest):
            # Never overwrite a letter you actually sent.
            n = 2
            while os.path.exists(f"{dest}-{n}"):
                n += 1
            dest = f"{dest}-{n}"
            clash += 1
        if dry_run:
            print(f"  would move  {os.path.basename(folder)}  ->  sent/{stamp}/")
        else:
            shutil.move(folder, dest)
        moved += 1

    verb = "would move" if dry_run else "moved"
    print(f"{verb} {moved} applied application(s) into applications/sent/.")
    if missing:
        print(f"{missing} had no folder left (already filed, or cleared by hand).")
    if clash:
        print(f"{clash} already had a folder in sent/ and were kept alongside it.")
    if not dry_run and moved:
        left = [
            d
            for d in os.listdir(paths.OUT_DIR)
            if os.path.isdir(os.path.join(paths.OUT_DIR, d)) and d != "sent"
        ]
        print(f"applications/ now holds {len(left)} folder(s) - the ones still to send.")


def main():
    ap = argparse.ArgumentParser(description="Draft tailored applications.")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--shortlist", action="store_true", help="draft for every saved job")
    ap.add_argument(
        "--archive",
        action="store_true",
        help="file applications you have already sent into "
        "applications/sent/, keeping the folder short",
    )
    ap.add_argument(
        "--dry-run",
        action="store_true",
        help="with --archive, list what would move and move nothing",
    )
    ap.add_argument(
        "--include-dead",
        action="store_true",
        help="draft saved jobs the liveness check found closed (the check can be wrong)",
    )
    g.add_argument(
        "--auto", action="store_true", help="draft for every NEW job above --min-score, no clicking"
    )
    g.add_argument("--uid", help="draft for one job by uid")
    g.add_argument("--list", action="store_true", help="show saved jobs")
    g.add_argument(
        "--check", action="store_true", help="verify facts, database and model backend are working"
    )
    g.add_argument(
        "--europass",
        action="store_true",
        help="write cv-europass.html from facts.md (no model needed)",
    )
    g.add_argument(
        "--pdf", action="store_true", help="re-make PDFs from every HTML already generated"
    )
    g.add_argument("--selftest", action="store_true")
    g.add_argument(
        "--smoke",
        action="store_true",
        help="draft whole letters for invented postings "
        "against models that misbehave, and check "
        "the letters that come out",
    )
    ap.add_argument(
        "--min-score",
        type=int,
        default=None,
        help="with --auto: score floor (default: config min_score + 10)",
    )
    ap.add_argument(
        "--limit", type=int, default=10, help="with --auto: max drafts per run (default 10)"
    )
    ap.add_argument("--regress", action="store_true", help="run the real-letter regression cases")
    ap.add_argument("--no-verify", action="store_true", help="skip the fact-check pass")
    ap.add_argument("--force", action="store_true", help="redraft even if a folder exists")
    args = ap.parse_args()

    if args.selftest:
        sys.exit("The tests live in tests/: run  python -m pytest")

    if args.regress:
        rows = quality.run_regressions()

        shipped = [r for r in rows if r[1] == "SHIPPED"]

        unproven = [r for r in rows if r[1] == "unproven"]

        for name, verdict, detail in rows:
            mark = {"SHIPPED": "SHIP", "unproven": "  ? "}.get(verdict, "ok  ")

            print(f"  [{mark}] {name}")

            if verdict == "SHIPPED":
                print(f"         still in the letter: {detail!r}")

        print(
            f"\n{len(rows) - len(shipped) - len(unproven)} of {len(rows)} "
            f"proven caught, {len(unproven)} unproven "
            f"(pass here AND on builds that shipped them, so they are "
            f"assertions not evidence), {len(shipped)} still shipping."
        )

        raise SystemExit(1 if shipped else 0)

    if args.smoke:
        sys.exit(1 if quality.smoketest() else 0)

    if args.check:
        sys.exit(0 if diagnostics.check() else 1)

    if args.pdf:
        exe = rendering.find_browser()
        if not exe:
            sys.exit(
                "No Edge or Chrome found. On Windows, Edge is normally at\n"
                r"  C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
                "\nOpen the HTML files and use Ctrl-P, 'Save as PDF' instead."
            )
        print(f"using {exe}\n")
        targets = []
        for name in ("cv-europass.html",):
            if os.path.exists(os.path.join(paths.HERE, name)):
                targets.append(os.path.join(paths.HERE, name))
        for root, _dirs, files in os.walk(paths.OUT_DIR):
            targets += [os.path.join(root, f) for f in files if f == "cover-letter.html"]
        if not targets:
            sys.exit("Nothing to convert yet — run draft.bat first.")
        ok = 0
        for src in targets:
            out = rendering.html_to_pdf(src, browser=exe)
            rel = os.path.relpath(src, paths.HERE)
            print(f"  {'ok  ' if out else 'FAIL'} {rel}")
            ok += 1 if out else 0
        print(f"\n{ok}/{len(targets)} converted.")
        if ok < len(targets):
            print("For any that failed, open the HTML and use Ctrl-P, 'Save as PDF'.")
        return

    if args.europass:
        if not os.path.exists(paths.FACTS_PATH):
            sys.exit(f"No facts file at {paths.FACTS_PATH}")
        raw = open(paths.FACTS_PATH, encoding="utf-8").read()
        sections = factbase.parse_facts(factbase.strip_todos(raw))
        ident = factbase.identity_from_text(raw)
        out = os.path.join(paths.HERE, "cv-europass.html")
        with open(out, "w", encoding="utf-8") as fh:
            fh.write(rendering.render_europass(sections, ident))
        print(f"wrote {out}")
        pdf = rendering.html_to_pdf(out)
        if pdf:
            print(f"wrote {pdf}")
        else:
            print("No Edge or Chrome found to make the PDF — open the HTML in a")
            print("browser and use Ctrl-P, 'Save as PDF'.")
        print("It is your full CV, identical every time - Europass is a standard")
        print("document, not a per-job one. The tailoring lives in the cover")
        print("letter and screening answers.")
        return

    if args.archive:
        cmd_archive(args.dry_run)
        return

    conn = drafting.db()
    if args.list:
        rows = drafting.saved_jobs(conn)
        if not rows:
            print("Nothing saved yet. Open the dashboard and click Save on jobs worth applying to.")
        for r in rows:
            folder = os.path.join(
                paths.OUT_DIR, evidence_lines.slugify(f"{r['company']}-{r['title']}")
            )
            print(
                f"  [{'drafted' if os.path.isdir(folder) else '  new  '}] "
                f"{r['score']:>4}  {r['title']} — {r['company']}"
            )
        return

    if not os.path.exists(paths.FACTS_PATH):
        sys.exit(f"No facts file at {paths.FACTS_PATH}")
    raw_facts = open(paths.FACTS_PATH, encoding="utf-8").read()
    facts_text = factbase.strip_todos(raw_facts)
    sections = factbase.parse_facts(facts_text)
    ident = factbase.identity_from_text(raw_facts)
    if not factbase.facts_is_filled(sections):
        sys.exit(
            "facts.md is still mostly empty — fill it in first, or every "
            "draft will come back blank."
        )

    if args.auto:
        floor = args.min_score
        if floor is None:
            try:
                floor = (
                    json.load(open(os.path.join(paths.HERE, "config.json"), encoding="utf-8")).get(
                        "min_score", 0
                    )
                    + 10
                )
            except (OSError, ValueError):
                floor = 0
        rows, held = drafting.split_cooled(conn, drafting.auto_jobs(conn, floor, args.limit))
        print(f"auto mode: new jobs scoring {floor}+, up to {args.limit} this run\n")
        if held:
            print(f"{len(held)} held: their company is on cooldown.\n")
        if not rows:
            sys.exit(f"Nothing new at score {floor}+. Run fetch, or lower --min-score.")
    else:
        rows, held = drafting.split_cooled(
            conn,
            drafting.saved_jobs(conn, args.uid, include_dead=args.include_dead),
            explicit=bool(args.uid),
        )
        if held:
            # Said out loud for the same reason as the closed postings below:
            # drafting fewer jobs than you saved, silently, looks like loss.
            names = sorted({str(r["company"]) for r in held})
            print(
                f"{len(held)} saved job(s) held - the company is on cooldown: {', '.join(names)}."
            )
            print(
                "They stay saved and get drafted once the cooldown ends. "
                "The dashboard's Cooldown tab shows when.\n"
            )
        skipped_dead = 0 if args.include_dead else drafting.dead_saved_count(conn)
        if skipped_dead:
            # Said out loud, because silently drafting fewer jobs than you
            # saved would look like the drafter losing them.
            print(
                f"{skipped_dead} saved job(s) the liveness check found closed - not drafting those."
            )
            print(
                "They are under 'Expired / skipped' in the dashboard. Use "
                "--include-dead to draft them anyway.\n"
            )
        if not rows:
            if held:
                sys.exit(
                    "Nothing else to draft: every saved job left is waiting on a company cooldown."
                )
            sys.exit(
                "Nothing to draft. Save some jobs in the dashboard first, "
                "or use --auto to skip the clicking."
            )

    for r in rows:
        folder = os.path.join(paths.OUT_DIR, evidence_lines.slugify(f"{r['company']}-{r['title']}"))
        if os.path.isdir(folder) and not args.force:
            # A folder drafted by an OLDER tailor.py is redrafted without
            # being asked. This is the trap that cost two rounds: draft.bat
            # does not pass --force, so after an update every job already in
            # applications/ kept its old letter - and the old letter is what
            # gets read, judged and sent. "Is this the current build?" should
            # never be a question you have to answer.
            stale = rendering.drafter_mtime() > rendering._folder_drafted_at(folder) + 1
            if not stale:
                print(f"skip (already drafted): {r['title']} — {r['company']}")
                continue
            print(f"redrafting (drafter is newer): {r['title']}")
        print(f"drafting: {r['title']} — {r['company']}")
        try:
            draft = drafting.draft_for_job(dict(r), facts_text, sections, verify=not args.no_verify)
        except llm.ModelError as exc:
            print(f"  ! model call failed: {exc}")
            continue
        pdfs = rendering.write_outputs(dict(r), draft, ident, folder)
        flags = len(draft.get("_unsupported", [])) + len(draft.get("_dropped_bullets", []))
        YES, NO, _ = diagnostics._marks()
        print(
            f"  -> {folder}" + (f"   [!] {flags} thing(s) to check" if flags else f"   {YES} clean")
        )
        if pdfs:
            print(f"     PDFs: {', '.join(pdfs)}")

    print(
        "\nEach folder has cover-letter.md (to paste) and cover-letter.pdf "
        "(to upload).\nAnything to check is flagged on that job in "
        "submit.bat."
    )
