"""`draft --check`: is the whole chain ready?"""

import json
import os
import sqlite3
import sys
import time

from jobhunt import paths
from jobhunt.letters import evidence_lines, factbase, fit_paragraph, llm, prompts

# ---------------------------------------------------------------- selftest


class _StubModel:
    """Replaces the network so the pipeline can be tested offline."""

    def __init__(self, cheat=False):
        self.cheat = cheat

    def __call__(self, prompt, system="", max_tokens=1600, json_mode=True):
        if self.cheat == "paraphrase":
            # Reproduces the real failure: the model summarises every bullet
            # in its own words, so the verbatim guard rejects all of them.
            return json.dumps(
                {
                    "requirements": ["Python"],
                    "matched": [],
                    "gaps": [],
                    "resume_bullets": [
                        "Experience building ML sensors for moisture monitoring",
                        "Published work on AI and machine learning",
                    ],
                    "headline": "AI Researcher",
                    "cover_letter": "Short letter.",
                    "screening_answers": [],
                }
            )
        if "strict fact-checker" in system:
            bad = "Led a team of 40 engineers" in prompt
            return json.dumps(
                {
                    "unsupported": (
                        [{"claim": "Led a team of 40 engineers", "why": "not in facts"}]
                        if bad
                        else []
                    )
                }
            )
        bullets = [
            "Handled 60+ inbound seller calls a week",
            "Built the call-logging pipeline in Python",
        ]
        if self.cheat:
            bullets.append("Managed a $4M portfolio")  # not in facts
        return json.dumps(
            {
                "requirements": ["Remote", "Python"],
                "matched": [
                    {
                        "requirement": "Python",
                        "evidence": "Built the call-logging pipeline in Python",
                    }
                ],
                # "Python" also appears in matched: it must not survive in gaps
                "gaps": ["Kubernetes", "Python"],
                "resume_bullets": bullets,
                "headline": "Lead Manager",
                "cover_letter": (
                    "I handled 60+ inbound seller calls a week and built "
                    "the call-logging pipeline in Python."
                    + (" Led a team of 40 engineers." if self.cheat else "")
                ),
                "screening_answers": [
                    {
                        "question": "Why remote?",
                        "answer": (
                            "I work remote-only."
                            + (" I led a team of 40 engineers." if self.cheat else "")
                        ),
                    }
                ],
            }
        )


def _marks():
    """Windows consoles vary in what they can print; fall back to ASCII rather
    than showing the person a row of mojibake."""
    enc = getattr(sys.stdout, "encoding", None) or "ascii"
    try:
        "✓✗~".encode(enc)
        return "✓", "✗", "~"
    except (UnicodeEncodeError, LookupError):
        return "OK", "XX", "--"


def check():
    """Does this actually work on this machine? Answers that and nothing else."""
    ok = True
    YES, NO, MEH = _marks()

    # 1. facts file
    if not os.path.exists(paths.FACTS_PATH):
        print(f"{NO} facts.md   missing at {paths.FACTS_PATH}")
        ok = False
    else:
        raw = open(paths.FACTS_PATH, encoding="utf-8").read()
        sections = factbase.parse_facts(factbase.strip_todos(raw))
        n = len(factbase.all_fact_strings(sections))
        ident = factbase.identity_from_text(raw)
        if factbase.facts_is_filled(sections):
            print(f"{YES} facts.md   {n} usable facts, name: {ident.get('name', '(unset)')}")
        else:
            print(f"{NO} facts.md   only {n} usable facts - too thin to draft from")
            ok = False

    # 2. database
    if not os.path.exists(paths.DB_PATH):
        print(f"{NO} jobs.db    missing - run: `jobhunt fetch`")
        ok = False
    else:
        conn = sqlite3.connect(paths.DB_PATH)
        conn.row_factory = sqlite3.Row
        total = conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]
        saved = conn.execute("SELECT COUNT(*) FROM jobs WHERE status='shortlist'").fetchone()[0]
        conn.close()
        print(f"{YES} jobs.db    {total} jobs collected, {saved} saved for drafting")
        if total == 0:
            print("             (empty - run: `jobhunt fetch`)")

    # 3. model backend - the part that can't be tested without your machine
    backend = os.environ.get("MODEL_BACKEND", "ollama")
    model = os.environ.get("MODEL_NAME", "llama3.1" if backend == "ollama" else "(default)")
    if backend == "ollama":
        ctx = int(os.environ.get("OLLAMA_NUM_CTX", "8192"))
        # Measured against the facts file in front of us, not a number
        # typed in once. A fixed figure was reported while the real one
        # was ~4,190, which made a perfectly good setting look marginal.
        try:
            with open(os.path.join(paths.HERE, "facts.md"), encoding="utf-8") as fh:
                _f = factbase.strip_todos(fh.read())
            _b = "\n".join(evidence_lines.candidate_bullets(factbase.parse_facts(_f)))
            need = (
                len(prompts.SYSTEM) + len(prompts.DRAFT_PROMPT) + len(_f) + len(_b) + 4000
            ) // 4 + 400
        except OSError:
            need = 0
        print(
            f"  context window: {ctx} tokens"
            f"{' (set OLLAMA_NUM_CTX to change)' if ctx == 8192 else ''}"
        )
        if need and need <= ctx:
            print(f"  a draft of your facts.md needs ~{need:,} tokens, so {ctx - need:,} spare")
        elif need:
            print(
                f"  a draft of your facts.md needs ~{need:,} tokens, over "
                f"the window - it is raised automatically per draft up to "
                f"{llm.CTX_CEILING:,}, so nothing gets cut"
            )
    print(
        f"  samples per paragraph: {fit_paragraph.SAMPLES} "
        f"(DRAFT_SAMPLES=1 is ~3x faster and noticeably worse)"
    )

    t0 = time.time()
    try:
        reply = llm.call_model(
            'Reply with exactly this JSON and nothing else: {"ok": true}',
            system="Return only JSON.",
            max_tokens=64,
        )
        data = llm.extract_json(reply)
        dt = time.time() - t0
        if data.get("ok") is True:
            print(f"{YES} model      {backend}/{model} responded in {dt:.1f}s with valid JSON")
        else:
            print(
                f"{MEH} model      {backend}/{model} replied in {dt:.1f}s but JSON was odd: {data}"
            )
            print("             usually fine; a bigger model follows instructions better")
    except llm.ModelError as exc:
        print(f"{NO} model      {backend}/{model} unreachable - {exc}")
        if backend == "ollama":
            print("             start it:  ollama serve")
            print(f"             pull it:   ollama pull {model}")
        ok = False
    except Exception as exc:
        print(f"{NO} model      {backend}/{model} returned something unusable - {exc}")
        ok = False

    print()
    print(
        "Ready. Next: draft.bat (or jobhunt draft --shortlist)"
        if ok
        else f"Fix the {NO} lines above, then run --check again."
    )
    return ok
