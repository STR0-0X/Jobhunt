"""Every test run gets its own empty working folder, so no test can read or
write a real jobs.db, facts.md or config.json."""

import os
import shutil
import tempfile

_ROOT = os.path.dirname(os.path.abspath(__file__))
_HOME = tempfile.mkdtemp(prefix="jobhunt-tests-")
for real, example in (("config.json", "config.example.json"), ("facts.md", "facts.example.md")):
    shutil.copyfile(os.path.join(_ROOT, example), os.path.join(_HOME, real))
os.environ["JOBHUNT_HOME"] = _HOME
os.environ.setdefault("JH_HEADLESS", "1")
