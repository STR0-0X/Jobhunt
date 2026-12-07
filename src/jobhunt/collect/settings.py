"""config.json: defaults merged under the user's settings."""

import json
import os

from jobhunt import paths
from jobhunt.models import Config

# ---------------------------------------------------------------- config

DEFAULT_CONFIG = {
    "remote_terms": [],
    "locations": [],
    "score_terms": {},
    "bonus_terms": {},
    "penalty_terms": {},
    "min_relevance": 0,
    "exclude_terms": [],
    "exclude_remote_only": [],
    "exclude_companies": [],
    "min_score": 0,
    "greenhouse_boards": [],
    "lever_boards": [],
    "ashby_boards": [],
    "sources": ["remotive", "remoteok", "himalayas", "wwr"],
    "wwr_feeds": [],
    "adzuna": {},
    "jooble": {},
    "arbeitnow_pages": 2,
}


def load_config() -> Config:
    cfg = dict(DEFAULT_CONFIG)
    if os.path.exists(paths.CONFIG_PATH):
        with open(paths.CONFIG_PATH, "r", encoding="utf-8") as fh:
            cfg.update(json.load(fh))
    # Accept the old single-gate config so an existing config.json keeps working.
    if cfg.get("must_have_any") and not cfg.get("remote_terms"):
        cfg["remote_terms"] = cfg["must_have_any"]
    return cfg
