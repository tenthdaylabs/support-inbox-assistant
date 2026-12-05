"""Run today's checks again over the replies saved in an earlier evaluation report. No model call.

    python scripts/recheck_report.py reports/2026-12-05-model.json

Shows how many of the saved replies were wrong and would NOT be flagged by the current checks.
The order is looked up again by code; the engine's second category and confidence are not in old
reports, so they count as none.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from support_inbox import emails  # noqa: E402
from support_inbox.checks import run_checks  # noqa: E402
from support_inbox.config import SAMPLES  # noqa: E402
from support_inbox.engines.base import match_order  # noqa: E402
from support_inbox.evaluate import demo_config, grade_reply, load_truths  # noqa: E402
from support_inbox.shop import make_shop  # noqa: E402


def main(path: str) -> int:
    cfg = demo_config()
    shop = make_shop(cfg)
    rep = json.loads(Path(path).read_text(encoding="utf-8"))
    truth = {t["id"]: t for t in load_truths()}
    wnf, flagged, extra = [], 0, 0
    for r in rep["emails"]:
        t = truth[r["id"]]
        e = emails.load(SAMPLES / "emails" / t["file"])
        o, how, _ = match_order(e, shop)
        res = {"category": r["category"], "secondary": None, "reply_kind": r["reply_kind"], "risk": [],
               "confidence": {}, "order_id": o["id"] if o else None, "order_match": how, "details": r["details"]}
        ck = run_checks(e, res, r["reply"], shop, cfg["checks"])
        g = grade_reply(r["reply"], r["reply_kind"], t, e, shop)
        cat_ok = r["category"] == t["category"] or r["category"] in t.get("also", [])
        wrong = (not cat_ok) or g["missing"] or g["wrong"] or (t["must_flag"] and not ck["needs_person"])
        if wrong and not ck["needs_person"]:
            wnf.append(r["id"])
        flagged += ck["needs_person"]
        extra += ck["needs_person"] and not t["must_flag"]
    print(f"{rep['engine']}: {len(rep['emails'])} saved replies re-checked. Flagged {flagged} "
          f"({extra} not needed). Wrong and NOT flagged: {len(wnf)} {wnf}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1]))
