"""The fact check under attack: letters written by a model that plants lies
(tools never used, numbers, degrees, permits, wrong employers) in a hundred
phrasings. A lie that survives into a letter fails the test."""

import importlib.util
import os


def _stress():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    spec = importlib.util.spec_from_file_location(
        "stress", os.path.join(root, "tools", "stress.py")
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_planted_lies_never_reach_a_letter():
    stress = _stress()
    results = []
    for k, bank in enumerate("ABCDE"):  # 12 letters from each phrasing bank
        results += stress._work((0, 12, 101 + k, bank, 0.6))
    bad = [
        (i, f)
        for i, fails, *_ in results
        for f in fails
        if f[0] in ("leak", "crash", "cut") or (f[0] == "lint" and not f[1].startswith("letter is"))
    ]
    assert len(results) == 60
    assert not bad, bad[:8]
