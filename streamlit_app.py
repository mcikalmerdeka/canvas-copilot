"""Streamlit Community Cloud entrypoint for Canvas Copilot.

Community Cloud runs this file from the repository root. The package lives
under ``src/`` and is normally installed by ``uv sync``; adding ``src`` to the
path keeps imports working even when the cloud runner does not install the
project itself.

``runpy.run_path`` executes ``app.py`` fresh on every Streamlit rerun. A plain
``import canvas_copilot.app`` would be cached in ``sys.modules`` and the app
would stop responding after its first successful render.
"""

from __future__ import annotations

import runpy
import sys
from pathlib import Path

SRC_DIR = Path(__file__).resolve().parent / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

APP_PATH = SRC_DIR / "canvas_copilot" / "app.py"
runpy.run_path(str(APP_PATH), run_name="__main__")
