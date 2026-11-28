"""Entry point for the scanner API.

    uvicorn api:app --app-dir pipeline --reload
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from scanner.api import app  # noqa: E402,F401
