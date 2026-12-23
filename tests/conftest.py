"""The page tests share fake_app.py, also when pytest doesn't put this folder on the path
(the PR check runs it with --import-mode=importlib)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
