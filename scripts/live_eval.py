"""Run the language model engine over every sample email with a spend check first.

    python scripts/live_eval.py --ledger spend.csv --budget-inr 40 --cap-inr 100 --dry-run
    python scripts/live_eval.py --ledger spend.csv --budget-inr 40 --cap-inr 100

The dry run only estimates the cost from the prices in config/settings.yaml and needs no key.
A real run reads the key from the environment variable named in the config (never printed),
tries one email first, stops if the provider rejects the call, and then appends one row to the
ledger: date_ist,tool,run,model,tokens_in,tokens_out,usd,inr. The ledger is only ever appended to.
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import emails as email_io  # noqa: E402
from app.config import load_config, shop_paths  # noqa: E402
from app.engines.base import get_engine  # noqa: E402
from app.evaluate import SAMPLES, evaluate, load_truths, to_markdown  # noqa: E402
from app.shop import Shop  # noqa: E402

IST = timezone(timedelta(hours=5, minutes=30))
HEADER = ["date_ist", "tool", "run", "model", "tokens_in", "tokens_out", "usd", "inr"]
TOOL = "support-inbox-assistant"


def spent_today(ledger: Path, today: str) -> tuple[float, float]:
    total = mine = 0.0
    if ledger.exists():
        for row in csv.DictReader(ledger.open(encoding="utf-8")):
            if row.get("date_ist", "").startswith(today):
                v = float(row.get("inr") or 0)
                total += v
                if row.get("tool") == TOOL:
                    mine += v
    return total, mine


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--engine", default="model")
    ap.add_argument("--ledger", required=True)
    ap.add_argument("--budget-inr", type=float, required=True, help="this tool's budget for today")
    ap.add_argument("--cap-inr", type=float, required=True, help="cap for all tools together today")
    ap.add_argument("--inr-per-usd", type=float, default=88.0)
    ap.add_argument("--out", default=str(ROOT / "reports"))
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)

    cfg = load_config()
    shop = Shop(*shop_paths(cfg))
    eng = get_engine(a.engine, shop, cfg)
    mails = [email_io.load(SAMPLES / "emails" / t["file"]) for t in load_truths()]
    est = [eng.estimate(m) for m in mails]
    est_usd = sum(e["usd"] for e in est)
    est_inr = est_usd * a.inr_per_usd * 1.3  # 30% margin for the rough token count
    ledger = Path(a.ledger)
    today = datetime.now(IST).date().isoformat()
    total, mine = spent_today(ledger, today)
    print(f"Model {eng.model['id']}: estimate {sum(e['tokens_in'] for e in est)} tokens in, "
          f"{sum(e['tokens_out'] for e in est)} out, ${est_usd:.4f} (Rs {est_inr:.2f} with margin) for {len(mails)} emails.")
    print(f"Spent today (IST {today}): all tools Rs {total:.2f} of {a.cap_inr:.0f}, this tool Rs {mine:.2f} of {a.budget_inr:.0f}.")
    if mine + est_inr > a.budget_inr or total + est_inr > a.cap_inr:
        print("STOP: the estimate does not fit the budget.")
        return 2
    if a.dry_run:
        print("Dry run: no call made.")
        return 0

    probe = get_engine(a.engine, shop, cfg)
    try:
        r = probe.process(mails[0])
    except Exception as exc:
        print(f"STOP: the first call failed: {exc}")
        return 3
    probe_usage = r.usage

    rep = evaluate(a.engine, engine=eng,
                   progress=lambda n, k, row: print(f"[{n:2}/{k}] {row['id']} {row['category']} "
                                                    f"{'ERROR ' + row['error'][:60] if row['error'] else ''}", flush=True))
    s = rep["summary"]
    tin = s["tokens_in"] + probe_usage.get("tokens_in", 0)
    tout = s["tokens_out"] + probe_usage.get("tokens_out", 0)
    usd = s["cost_usd"] + probe_usage.get("cost_usd", 0)
    new = not ledger.exists() or ledger.stat().st_size == 0
    with ledger.open("a", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        if new:
            w.writerow(HEADER)
        w.writerow([datetime.now(IST).isoformat(timespec="seconds"), TOOL, f"evaluate {len(mails)} emails + 1 probe",
                    eng.model["id"], tin, tout, f"{usd:.6f}", f"{usd * a.inr_per_usd:.2f}"])
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    stem = f"{today}-{re.sub(r'[^a-z0-9-]+', '-', a.engine.lower())}"
    (out / f"{stem}.json").write_text(json.dumps(rep, indent=2, ensure_ascii=False), encoding="utf-8")
    (out / f"{stem}.md").write_text(to_markdown(rep), encoding="utf-8")
    print(f"Done: ${usd:.4f} (Rs {usd * a.inr_per_usd:.2f}) including the probe, errors {s['errors']}. "
          f"Report {out / stem}.md. Ledger row appended.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
