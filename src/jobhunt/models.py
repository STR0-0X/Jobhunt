"""Shapes passed between the layers.

The code passes plain dicts and sqlite rows; these names say which one a
function expects.
"""

import sqlite3
from typing import Any

Job = dict[str, Any]  # one posting: title, company, location, url, description, tags, ...
Config = dict[str, Any]  # config.json merged over the defaults
Sections = dict[str, Any]  # facts.md, parsed by section
Draft = dict[str, Any]  # one job's letter, screening answers and audit fields
Row = sqlite3.Row
