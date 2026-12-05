"""Run an engine over every sample email and write a dated report.

    python scripts/evaluate.py                      # offline engine
    python scripts/evaluate.py --engine combined    # model sorts, code fills the facts (needs a key, costs money)
    python scripts/evaluate.py --engine model       # model writes the whole reply (needs a key, costs money)

Same as `support-inbox eval`. Writes reports/<date>-<engine>.md and .json.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from support_inbox.evaluate import cli  # noqa: E402

if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--engine", default="offline")
    ap.add_argument("--out", default=str(ROOT / "reports"))
    a = ap.parse_args()
    raise SystemExit(cli(a.engine, a.out))
