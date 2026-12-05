"""Run an engine over every sample email and write a dated report.

    python scripts/evaluate.py                      # offline engine
    python scripts/evaluate.py --engine model       # language model engine (needs a key, costs money)
    python scripts/evaluate.py --engine model:<key from config/settings.yaml>

Writes reports/<date>-<engine>.md and .json.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.evaluate import evaluate, to_markdown  # noqa: E402


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--engine", default="offline", help="offline, model or model:<key from config/settings.yaml>")
    ap.add_argument("--out", default=str(ROOT / "reports"), help="folder for the report files")
    a = ap.parse_args(argv)

    def progress(n, total, r):
        state = "WRONG, not flagged" if r["wrong_not_flagged"] else ("wrong, flagged" if r["wrong"] else "ok")
        print(f"[{n:2}/{total}] {r['id']}  {str(r['category']):16} {str(r['urgency']):6} "
              f"{'flagged' if r['flagged'] else '       '}  {state}  {r['seconds']} s", flush=True)

    rep = evaluate(a.engine, progress=progress)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    stem = f"{date.today().isoformat()}-{re.sub(r'[^a-z0-9-]+', '-', a.engine.lower())}"
    (out / f"{stem}.json").write_text(json.dumps(rep, indent=2, ensure_ascii=False), encoding="utf-8")
    (out / f"{stem}.md").write_text(to_markdown(rep), encoding="utf-8")
    s = rep["summary"]
    print(f"\nCategory {s['category_right']}/{s['emails']}, urgency {s['urgency_right']}/{s['emails']}, "
          f"wrong facts in {s['replies_with_wrong_fact']} replies, risky flagged {s['risky_flagged']}/{s['risky']}, "
          f"wrong and not flagged {s['wrong_not_flagged']}, planted faults caught {s['planted_caught']}/{s['planted_faults']}.")
    print(f"Report: {out / stem}.md")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
