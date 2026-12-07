"""The daily cycle behind start.bat: check, collect, open the dashboard."""

import os
import sys
import threading
import webbrowser

from jobhunt import paths
from jobhunt.collect import commands, dashboard, database

BOLD, DIM, RED, YEL, GRN, OFF = "\033[1m", "\033[2m", "\033[31m", "\033[33m", "\033[32m", "\033[0m"


if os.name == "nt":  # enable ANSI on Windows 10+
    try:
        import ctypes

        ctypes.windll.kernel32.SetConsoleMode(ctypes.windll.kernel32.GetStdHandle(-11), 7)
    except Exception:
        BOLD = DIM = RED = YEL = GRN = OFF = ""


PORT = 8765


URL = f"http://localhost:{PORT}"


SUBMIT_PORT = 8766  # submit.bat's queue lives here; never take it


def free_port(first=8765, tries=20):
    """The first port nothing is answering on.

    A jobhunt serve --lan or jobhunt tunnel window left open holds 8765 with its access
    token switched on, and the browser landed on it: "Not authorised". A
    fresh dashboard on the next free port always works, whatever else is
    still running.
    """
    import socket

    for port in range(first, first + tries):
        if port == SUBMIT_PORT:
            continue
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.settimeout(0.3)
            if s.connect_ex(("127.0.0.1", port)) != 0:
                return port
    return first


def say(msg):
    print(f"\n{BOLD}{msg}{OFF}")


def stop(msg, code=1):
    print(f"\n{RED}{msg}{OFF}")
    hold()
    sys.exit(code)


def hold():
    """Keep a double-clicked window open long enough to read."""
    if os.name == "nt" and sys.stdin and sys.stdin.isatty():
        try:
            input("\nPress Enter to close...")
        except (EOFError, KeyboardInterrupt):
            pass


def main():
    print(f"{BOLD}jobhunt{OFF}  {DIM}{paths.HERE}{OFF}")

    if sys.version_info < (3, 8):
        stop(
            f"Python 3.8+ required; this is {sys.version.split()[0]}.\n"
            "Install a newer Python from python.org, then run this again."
        )
    print(f"{DIM}Python {sys.version.split()[0]}{OFF}")

    # A fresh copy (from GitHub, say) has examples, not the real files:
    # config.json and facts.md are personal and never published. Start from
    # the examples, once; an existing file is never touched.
    import shutil

    for real, example in (("config.json", "config.example.json"), ("facts.md", "facts.example.md")):
        if not os.path.exists(os.path.join(paths.HERE, real)) and os.path.exists(
            os.path.join(paths.HERE, example)
        ):
            shutil.copyfile(os.path.join(paths.HERE, example), os.path.join(paths.HERE, real))
            print(f"Made {real} from {example}. Put your own details in it.")

    missing = [f for f in ("config.json",) if not os.path.exists(os.path.join(paths.HERE, f))]
    if missing:
        stop(
            "These files are missing from this folder:\n  "
            + "\n  ".join(missing)
            + f"\n\nThis folder is:\n  {paths.HERE}\n\n"
            "Move all the downloaded files into one folder, with start.py, and\n"
            "run it from there. If unzipping made a folder inside a folder, use\n"
            "the inner one — the one that actually holds the .py files."
        )

    # --- the full cycle ---------------------------------------------------
    # re-score what's stored, fetch what isn't, mine the new links for
    # company boards, then fetch from those. Doing these by hand in the
    # wrong order wastes a step, so it is one call.
    say("Refreshing (re-score, fetch, find new boards, fetch again)...")
    try:
        commands.cmd_refresh()

    except KeyboardInterrupt:
        # Ctrl-C during a long discover pass should open the dashboard with
        # what the user already has, not throw the run away.
        print(f"\n{YEL}Stopped early. Opening with what was collected.{OFF}")
    except Exception as exc:
        stop(f"Refresh failed outright: {exc}\nIf you have internet, send me this message.")

    conn = database.db_connect()
    waiting = conn.execute("SELECT COUNT(*) FROM jobs WHERE status='new'").fetchone()[0]
    total = conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]
    conn.close()

    if total == 0:
        print(
            f"\n{YEL}No jobs came through.{OFF}\n"
            "If every source above printed an error, it's your internet or a\n"
            "firewall blocking the connection.\n\n"
            "If the sources returned jobs but none passed the filter, open\n"
            "config.json in Notepad and change\n"
            '    "min_score": 14\n'
            "to\n"
            '    "min_score": 0\n'
            "then run this again."
        )
        hold()
        return

    if waiting == 0:
        print(
            f"\n{YEL}{total} jobs stored, but you've already triaged all of them.{OFF}\n"
            "Opening anyway — switch the dropdown to 'All' to see them."
        )

    # --- serve -----------------------------------------------------------
    global PORT, URL
    PORT = free_port(PORT)
    URL = f"http://localhost:{PORT}"
    if PORT != 8765:
        print(
            f"\n{YEL}Another dashboard is still running (a jobhunt serve --lan or "
            f"jobhunt tunnel window, probably). Opening a fresh one instead.\n"
            f"You can close that other window whenever you like.{OFF}"
        )
    say(f"{waiting} new jobs ready.")
    print(
        f"Opening {GRN}{URL}{OFF}\n\n"
        f"  {BOLD}Save{OFF} = I want to apply to this\n"
        f"  {BOLD}Hide{OFF} = never show me this again\n\n"
        f"{DIM}Leave this window open while you browse.\n"
        f"Press Ctrl-C here when you're done.{OFF}\n"
    )

    threading.Timer(1.5, lambda: webbrowser.open(URL)).start()
    try:
        dashboard.cmd_serve(PORT)
    except OSError as exc:
        stop(
            f"Could not start the dashboard on port {PORT}: {exc}\n"
            "Something else may be using that port. Close it and retry."
        )
    hold()
