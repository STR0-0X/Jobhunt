"""Where the user's own files live: the folder jobhunt runs from.

Set JOBHUNT_HOME to use another folder. Nothing here is ever written next to
the code itself.
"""

import os

HERE = os.path.abspath(os.environ.get("JOBHUNT_HOME") or os.getcwd())
DB_PATH = os.path.join(HERE, "jobs.db")
CONFIG_PATH = os.path.join(HERE, "config.json")
FACTS_PATH = os.path.join(HERE, "facts.md")
OUT_DIR = os.path.join(HERE, "applications")
