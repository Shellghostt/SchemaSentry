"""Run only the trusted Action revision, ignoring the caller's Python path."""

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from schemasentry.ci import run

raise SystemExit(run(os.environ))
