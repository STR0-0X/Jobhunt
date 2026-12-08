"""Command line: `jobhunt <command>` (or `python -m jobhunt <command>`)."""

import sys

USAGE = """usage: jobhunt <command> [options]

The daily run
  start              re-score, collect, find new boards, open the dashboard

Finding jobs
  fetch              one collection pass over every source
  refresh            re-score stored jobs, fetch, discover boards, fetch again
  discover [N]       find company job boards in the postings already stored
  check [N]          check whether stored postings are still open
  retag              re-score stored jobs after editing config.json
  gaps               what applied-to jobs ask for that facts.md can't answer
  find "TEXT"        search the boards for one title or company
  boards             which board each posting came from
  learn [--apply]    suggest scoring terms from the jobs you applied to
  export             write jobs.csv
  serve [--lan]      the dashboard only
  tunnel             the dashboard over the internet, behind a token

Applying
  draft [options]    write letters and answers for saved jobs (draft --help)
  queue              the submit queue; with the browser extension loaded, it
                     fills each form when you click Fill. You click Submit.
  extension          print the folder to load as an unpacked extension

Setup
  doctor             diagnose a broken setup
"""

COLLECT = {
    "fetch",
    "refresh",
    "discover",
    "check",
    "retag",
    "gaps",
    "find",
    "boards",
    "learn",
    "export",
    "serve",
    "tunnel",
    "probe",
}


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(USAGE)
        return 0
    cmd, rest = argv[0], argv[1:]
    if cmd in COLLECT:
        from jobhunt.collect import commands

        sys.argv = ["jobhunt", cmd] + rest
        commands.main()
    elif cmd == "start":
        from jobhunt import daily

        sys.argv = ["jobhunt start"] + rest
        daily.main()
    elif cmd == "draft":
        from jobhunt.letters import cli

        sys.argv = ["jobhunt draft"] + rest
        cli.main()
    elif cmd == "queue":
        from jobhunt.apply import submit_queue

        sys.argv = ["jobhunt queue"] + rest
        submit_queue.main()
    elif cmd == "extension":
        from jobhunt.apply import bridge

        print(bridge.EXTENSION_DIR)
    elif cmd == "doctor":
        from jobhunt import doctor

        doctor.main()
    else:
        print(f"unknown command: {cmd}\n\n{USAGE}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
